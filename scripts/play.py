"""Owner-installed, offline playtest builds. Separate loopback origin, aggregate counts only."""
from contextlib import closing
from datetime import date
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import tempfile
import threading
import time
import zipfile

from board import Problem
from scripts import pulse
from scripts.launch import check_file, project_board

SCOPES = ("round", "match", "night", "campaign")
EVENTS = ("start", "finish", "again")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css",
         ".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".ogg": "audio/ogg"}
MAX_SIZE = 64 * 1024 * 1024
POLICY = ("default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; "
          "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
          "font-src 'self' data:; media-src 'self' data: blob:; connect-src 'self'")
# The nonce and sequence live only for the open tab. They are never included in stored data.
CLIENT = b"""(() => {
  let seq = 0, tail = Promise.resolve();
  const id = crypto.randomUUID();
  window.handoffPlay = (event) => {
    if (window.qaTick || window.isAutomatedPlayback || navigator.webdriver) return;
    if (!['start','finish','again'].includes(event)) return;
    const body = JSON.stringify({event,id,seq:++seq});
    const send = () => fetch('./_event', {method:'POST', keepalive:true, headers:{'Content-Type':'application/json'},body})
      .then(r=>{ if (!r.ok) throw new Error('Local playtest offline'); });
    tail = tail.then(send).catch(send).catch(()=>console.warn('Local playtest stats unavailable'));
  };
})();\n"""


def _reject():
    raise Problem("无法核对试玩版本，请让 AI 重新接入。", 409, code="play_unavailable")


def _archive(path):
    if not isinstance(path, Path) or path.resolve() != path:
        _reject()
    check_file(path)
    if not path.exists() or path.stat().st_size > MAX_SIZE:
        _reject()
    return path.read_bytes()


def _contents(raw):
    files = {}
    try:
        with zipfile.ZipFile(BytesIO(raw)) as z:
            if len(z.infolist()) > 256 or sum(f.file_size for f in z.infolist()) > MAX_SIZE:
                _reject()
            for info in z.infolist():
                name = info.filename
                if (name in files or not re.fullmatch(r"(?:[a-zA-Z0-9_-]+/){0,5}[a-zA-Z0-9_.-]{1,100}", name)
                        or Path(name).suffix not in TYPES or name in ("_counter.js", "_event")
                        or stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1
                        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    _reject()
                files[name] = z.read(info)
    except (zipfile.BadZipFile, ValueError, OSError, RuntimeError):
        _reject()
    if not (b"</body>" in files.get("index.html", b"") and b"handoffPlay" in files.get("events.js", b"")):
        _reject()
    files["index.html"] = files["index.html"].replace(
        b"</body>", b'<script src="_counter.js"></script><script src="events.js"></script></body>', 1)
    files["_counter.js"] = CLIENT
    return files


def install(hub, uid, archive, scope, version):
    """Explicit CLI operation, never an HTTP upload or an implicit execution of discovered code."""
    path = pulse._get(hub, uid)[0]
    if (scope not in SCOPES or not isinstance(version, str) or
            not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,29}", version)):
        _reject()
    raw = _archive(archive)
    _contents(raw)
    digest = hashlib.sha256(raw).hexdigest()
    folder = hub.folder / "playtests"
    if folder.resolve() != folder:
        _reject()
    folder.mkdir(mode=0o700, exist_ok=True)
    build = folder / (digest + ".zip")
    if build.exists():
        if _archive(build) != raw:
            _reject()
    else:
        with tempfile.NamedTemporaryFile(dir=folder) as tmp:
            tmp.write(raw)
            tmp.flush()
            os.link(tmp.name, build)
    with hub.registry(write=True) as db:
        if (not db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (uid, path)).fetchone()
                or project_board(Path(path), uid).info()["demo"]):
            _reject()
        old = binding(db, uid, path)
        if old and old[0] != scope:
            _reject()
        db.execute("INSERT OR REPLACE INTO playtests VALUES(?,?,?,?,?)", (uid, path, scope, version, digest))
    return dict(instance=uid, scope=scope, version=version)


def binding(db, uid, path):
    return db.execute("SELECT scope,version,digest FROM playtests WHERE instance=? AND path=?",
                      (uid, path)).fetchone()


def source(hub, uid, path, previous, checked):
    with hub.registry() as db:
        record = binding(db, uid, path)
    if not record:
        return
    scope, version, digest = record
    item = pulse._source("play", "local", scope, "ready", last=checked)
    item["version"] = version
    build = hub.folder / "playtests" / (digest + ".zip")
    if not build.is_file() or build.resolve() != build:
        item.update(state="error", last="")
    elif any(r["provider"] == "play" for r in previous["signals"]):
        item.update(state="synced")
    return item


def _count(hub, uid, path, identity, event):
    if event not in EVENTS or project_board(Path(path), uid).info()["demo"]:
        _reject()
    with hub.registry(write=True) as db:
        if (binding(db, uid, path) != identity or not db.execute(
                "SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (uid, path)).fetchone()):
            _reject()
        rev, doc, _, enabled = pulse.read(db, uid, path)
        entry = next((s for s in doc["sources"] if s["provider"] == "play"), None)
        if not enabled or not entry or entry["scope"] != identity[0] or entry["version"] != identity[1]:
            _reject()
        day = str(date.today())
        metrics = next((r["metrics"] for r in doc["signals"] if r["provider"] == "play" and r["date"] == day),
                       dict.fromkeys(EVENTS, 0))
        metrics[event] += 1
        pulse._merge(doc, "play", [dict(provider="play", date=day, metrics=metrics)])
        entry.update(state="synced", last=pulse._stamp())
        db.execute("UPDATE pulse SET rev=?,summary=? WHERE instance=? AND path=?",
                   (rev + 1, json.dumps(doc), uid, path))


def _serve(hub, uid, path, identity, files):
    base = "/" + secrets.token_urlsafe(24) + "/"
    seen = {}
    lock = threading.Lock()

    class Preview(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, status, content=b"", mime="text/plain"):
            self.send_response(status)
            for header, value in (("Content-Type", mime), ("Content-Length", str(len(content))),
                                  ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                                  ("Content-Security-Policy", POLICY), ("X-Content-Type-Options", "nosniff"),
                                  ("Cross-Origin-Opener-Policy", "same-origin")):
                self.send_header(header, value)
            self.end_headers()
            self.wfile.write(content)

        def valid(self):
            return self.headers.get("Host") == host and self.path.startswith(base)

        def do_GET(self):
            name = self.path[len(base):].partition("?")[0] or "index.html"
            if not self.valid() or name not in files:
                return self.reply(404)
            server.last = time.monotonic()
            self.reply(200, files[name], TYPES[Path(name).suffix])

        def do_POST(self):
            if (not self.valid() or self.path != base + "_event" or self.headers.get("Origin") != origin
                    or self.headers.get("Content-Type") != "application/json"):
                return self.reply(403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 180:
                    return self.reply(400)
                self.connection.settimeout(3)
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict) or set(data) != {"event", "seq", "id"}:
                    return self.reply(400)
                seq, key = data["seq"], data["id"]
                if (type(seq) is not int or not 1 <= seq <= 100000 or data["event"] not in EVENTS
                        or not isinstance(key, str) or not re.fullmatch("[a-f0-9-]{36}", key)):
                    return self.reply(400)
                with lock:
                    if key not in seen and len(seen) >= 1024:
                        return self.reply(429)
                    if seq > seen.get(key, 0):
                        _count(hub, uid, path, identity, data["event"])
                        seen[key] = seq
                    server.last = time.monotonic()
            except (ValueError, Problem, sqlite3.Error, OSError, RuntimeError):
                return self.reply(409)
            self.reply(204)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Preview)
    host = "127.0.0.1:%d" % server.server_port
    origin = "http://" + host
    server.url = origin + base
    server.last = time.monotonic()
    server.timeout = 2
    return server


_SERVERS = {}
_LOCK = threading.Lock()


def _run(server, key):
    try:
        while time.monotonic() - server.last < 7200:
            server.handle_request()
    finally:
        server.server_close()
        with _LOCK:
            _SERVERS.pop(key, None)


def launch(hub, data, board=None):
    if not isinstance(data, dict) or set(data) != {"instance"} or not isinstance(data["instance"], str):
        _reject()
    uid = data["instance"]
    path = pulse._get(hub, uid)[0]
    if board and (board.info()["instance"] != uid or str(board.folder.parent) != path):
        _reject()
    if project_board(Path(path), uid).info()["demo"]:
        _reject()
    with hub.registry() as db:
        identity = binding(db, uid, path)
    if not identity or not re.fullmatch("[a-f0-9]{64}", identity[2]):
        _reject()
    key = (hub.instance, uid, path, identity)
    with _LOCK:
        if key not in _SERVERS:
            raw = _archive(hub.folder / "playtests" / (identity[2] + ".zip"))
            if hashlib.sha256(raw).hexdigest() != identity[2]:
                _reject()
            server = _serve(hub, uid, path, identity, _contents(raw))
            _SERVERS[key] = server
            threading.Thread(target=_run, args=(server, key), daemon=True).start()
        server = _SERVERS[key]
        server.last = time.monotonic()
        return dict(url=server.url)
