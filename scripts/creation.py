"""Local per-board revision journal. Capture the save channel, never infer authorship from owner."""
from contextlib import closing
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import uuid

channel = ContextVar("handoffdeck_input", default="automation")
FIELDS = {"profile", "profile-plan", "canvas", "canvas-lean", "journey"}
SECRET = re.compile(r"(?i)(?:\b(?:sk|ghp|xoxb|github_pat)[_-][\w-]{12,}|-----BEGIN .{0,35}KEY|"
                    r"(?:api.?key|token|password|密码|密钥|bearer)\s*[:= ]\s*\S+|\bAKIA[A-Z0-9]{16}\b)")
VERSION = re.compile(r"(?<![A-Za-z0-9.])v\d+(?:\.\d+){1,3}(?:-[a-zA-Z0-9.-]+)?(?![a-zA-Z0-9.])", re.I)
TASK = re.compile(r"(?<![0-9A-Za-z])U-[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}(?![0-9A-Za-z])", re.I)


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def protect(value):
    # Never make a second copy of an apparent credential.
    if isinstance(value, dict):
        return {k: protect(v) for k, v in value.items()}
    if isinstance(value, list):
        return [protect(v) for v in value]
    if isinstance(value, str) and SECRET.search(value):
        return "〔疑似凭据已省略〕"
    return value


def git(root, *args):
    if not (root / ".git").exists() or (root / ".git").is_symlink():
        return []
    env = dict(PATH=os.defpath + ":/usr/local/bin:/opt/homebrew/bin", GIT_ALLOW_PROTOCOL="",
               GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_CEILING_DIRECTORIES=str(root.parent))
    exe = shutil.which("git", path=env["PATH"])
    if exe:
        try:
            out = subprocess.check_output(
                [exe, "--no-pager", "--no-replace-objects", "-c", "core.fsmonitor=false",
                 "-c", "core.hooksPath="+os.devnull, "-C", str(root), *args],
                env=env, timeout=2, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return out.decode("utf-8", "replace").splitlines()
        except (OSError, subprocess.SubprocessError):
            pass
    return []


def head(board):
    result = git(board.folder.parent, "rev-parse", "--verify", "HEAD")
    return result[0] if result and re.fullmatch("[a-f0-9]{40,64}", result[0]) else ""


def exists(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='creation_log'").fetchone())


def _append(db, instance, key, value, source, commit="", *, link="", kind=None, baseline=False):
    kind = kind or ("note" if key.startswith("N-") else "task" if key.startswith("U-") else "workspace")
    row = db.execute("SELECT entry FROM creation_log WHERE entity=? AND kind=? ORDER BY seq DESC LIMIT 1",
                     (key, kind)).fetchone()
    old = json.loads(row[0]) if row else {}
    fingerprint = digest(encoded(value))
    if fingerprint == old.get("content"):
        return
    data = protect(value)
    if not isinstance(data, dict):
        data = {"entries": data}
    fields = sorted(k for k in set(data) | set(old.get("data", {}))
                    if old.get("data", {}).get(k) != data.get(k))
    if not fields and fingerprint != old.get("content"):
        fields = ["redacted"]
    text = "\n".join(data.get(k, "") for k in ("title", "body", "note") if isinstance(data.get(k), str))
    task_ids = set(TASK.findall(text))
    if data.get("task_id"):
        task_ids.add(data["task_id"])
    if kind == "task":
        task_ids.add(key)
    tasks = sorted(t for t in task_ids if db.execute("SELECT 1 FROM items WHERE id=?", (t,)).fetchone())
    if kind == "note" and "body" in fields and not baseline:
        prior = db.execute("SELECT entry FROM creation_log WHERE entity=? AND kind='draft' ORDER BY seq DESC LIMIT 1",
                           (key,)).fetchone()
        if prior and json.loads(prior[0])["data"].get("prompt") == value["body"]:
            source = "draft_"+json.loads(prior[0])["source"]
    seq, parent = db.execute("SELECT seq,checksum FROM creation_log ORDER BY seq DESC LIMIT 1").fetchone() or (0, "")
    event = dict(seq=seq+1, previous=parent, instance=instance, id=key, kind=kind,
                 saved=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                 source=source, revision=data.get("version"), fields=fields, content=fingerprint,
                 data=data, head=commit, tasks=tasks, from_note=link, versions=sorted(set(VERSION.findall(text))),
                 baseline=baseline)
    payload = encoded(event)
    db.execute("INSERT INTO creation_log VALUES(?,?,?,?,?)", (seq+1, key, kind, payload, digest(payload)))


def prepare(board, db, *, reconcile=False):
    """Initialize before a change. Existing rows are observations, not reconstructed edits."""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    if exists(db) and not reconcile:
        return
    instance = board._info(db)["instance"]
    db.execute("CREATE TABLE IF NOT EXISTS creation_log(seq INTEGER PRIMARY KEY, entity TEXT NOT NULL,"
               "kind TEXT NOT NULL, entry TEXT NOT NULL, checksum TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS creation_entity ON creation_log(entity, kind, seq)")
    for row in board._items(db) + board._notes(db):
        _append(db, instance, row["id"], row, "legacy", baseline=True)
    if board._has_workspace(db):
        for key, raw in db.execute("SELECT id,data FROM workspace ORDER BY id"):
            if key in FIELDS:
                _append(db, instance, key, json.loads(raw), "legacy", baseline=True)


def observe(board, db, old):
    # An older client may have saved between two visits. Preserve its last visible state.
    prepare(board, db)
    _append(db, board._info(db)["instance"], old["id"], old, "legacy", baseline=True)


def record(board, db, key, value, *, source=None, link="", kind=None):
    _append(db, board._info(db)["instance"], key, value, source or channel.get(), head(board),
            link=link, kind=kind)


def checkpoint(board):
    from board import Problem
    if not board.expect_instance:
        raise Problem("请指定要归档的项目实例。")
    with closing(board.connect()) as db, db:
        prepare(board, db, reconcile=True)
        return summary(db, board.expect_instance)


def records(db, instance):
    if not exists(db):
        return
    prev = ""
    for n, (seq, key, kind, payload, check) in enumerate(db.execute(
            "SELECT seq,entity,kind,entry,checksum FROM creation_log ORDER BY seq"), 1):
        item = json.loads(payload)
        if (seq != n or item["seq"] != n or item["previous"] != prev or item["instance"] != instance
                or item["id"] != key or item["kind"] != kind or digest(payload) != check):
            raise sqlite3.DatabaseError("接力板创作记录校验失败")
        prev = check
        yield item, check


def summary(db, instance):
    counts = {}
    last = ""
    for event, last in records(db, instance):
        key = event["kind"]
        counts[key] = counts.get(key, 0)+1
    return dict(instance=instance, counts=counts, checksum=last)


def git_context(root, rows, keys, *, by_key=None):
    # Only resolve literal, unique commit IDs visible on this project's HEAD history.
    # Never interpret a note as a git expression or invoke the shell with user-supplied text.
    candidates = set()
    for event in rows:
        if event["id"] in keys:
            for k in ("title", "body", "note"):
                text = event["data"].get(k)
                if isinstance(text, str):
                    candidates.update(re.findall(r"(?<![a-zA-Z0-9-])[0-9a-f]{7,40}(?![a-zA-Z0-9-])", text))
    refs = {}
    matches = {}
    tags = {}
    for line in git(root, "for-each-ref", "--format=%(refname:strip=2) %(objectname) %(*objectname)", "refs/tags"):
        parts = line.split()
        if len(parts) in (2, 3) and not SECRET.search(parts[0]):
            tags.setdefault(parts[-1], []).append(parts[0])
    # Propagate the nearest version label backwards along actual parent links.
    nearest = {}
    sizes = set(map(len, candidates))
    fmt = "%H%x00%P%x00%(trailers:key=Handoff-Task,key=Handoff-Note,valueonly,separator=%x20)"
    for line in git(root, "log", "--topo-order", "--format="+fmt, "HEAD"):
        fields = line.split("\0")
        if len(fields) != 3:
            continue
        oid, parents, ids = fields
        for key in keys.intersection(ids.split()):
            refs[oid] = True
            if by_key is not None:
                by_key.setdefault(key, []).append(oid)
        for size in sizes:
            short = oid[:size]
            if short in candidates:
                matches[short] = None if short in matches else oid
        direct = [v for v in tags.get(oid, []) if VERSION.fullmatch(v)]
        if direct:
            nearest[oid] = (0, sorted(direct)[0])
        if oid in nearest:
            distance, version = nearest[oid]
            for parent in parents.split():
                candidate = (distance+1, version)
                nearest[parent] = min(candidate, nearest.get(parent, candidate))

    def describe(oid):
        result = dict(commit=oid, tags=tags.get(oid, []))
        if oid in nearest and nearest[oid][0]:
            result["contains"] = nearest[oid][1]
        return result
    cited = [describe(oid) for oid in dict.fromkeys(matches.values()) if oid]
    return tags, [describe(oid) for oid in refs], cited


def view(board, key):
    from board import Problem
    if not isinstance(key, str) or not re.fullmatch("[UN]-[a-f0-9-]{36}", key, re.I):
        raise Problem("请核对记录编号。")
    with closing(board.connect()) as db, db:
        db.execute("BEGIN")
        rows = [item for item, _ in records(db, board._info(db)["instance"])]
        selected = [e for e in rows if e["id"] == key]
        tasks = {t for e in selected for t in e["tasks"]}
        titles = {t["id"]: protect(t["title"]) for t in board._items(db) if t["id"] in tasks}
        # A later conversion also connects earlier note revisions without rewriting them.
        mentions = {v for e in rows if e["id"] in tasks or e["id"]==key for v in e["versions"]}
        tags, refs, cited = git_context(board.folder.parent, rows, {key} | tasks)
        return dict(entries=[dict(e, tags=tags.get(e["head"], [])) for e in reversed(selected)],
                    tasks=titles, mentions=sorted(mentions),
                    references=refs, mentioned_commits=cited)


def draft(board, ref, original, result):
    # Only a draft explicitly tied to an unchanged saved note. Never archive unrelated previews.
    if not isinstance(ref, dict) or set(ref) != {"id", "version"} or type(ref["version"]) is not int:
        return
    with closing(board.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        note = board._note(db, ref["id"])
        if not note or note["version"]!=ref["version"] or note["body"]!=original["body"] or note["kind"]!=original["kind"]:
            return
        prepare(board, db)
        text = result["prompt"] if result.get("reason")!="sensitive" else "〔敏感内容未归档〕"
        record(board, db, note["id"], dict(version=note["version"], prompt=text, task_id=note["task_id"]),
               source=result["source"], kind="draft")


LIMITS = dict(title=100, human=2400, ai=1600, review=1600, artifact=320)


def statement(board, data):
    """Append a self-report with exact local provenance. Never edit the earlier statement."""
    from board import Problem
    fields = LIMITS
    if (set(data) - {"draft"} != set(fields) | {"confirmed", "ref", "corrects"} or data["confirmed"] is not True
            or any(not isinstance(data[k], str) or not 0 < len(data[k].strip()) <= limit
                   or SECRET.search(data[k]) or "\x00" in data[k] for k, limit in fields.items())):
        raise Problem("请填写具体贡献和核对结果，移除凭据后确认。", code="statement_invalid")
    ref, corrects = data["ref"], data["corrects"]
    if (type(corrects) is not int or corrects < 0 or not isinstance(ref, dict) or
            (ref and (set(ref) != {"id", "version"} or type(ref["version"]) is not int
                      or not isinstance(ref["id"], str) or not re.fullmatch("[UN]-[a-f0-9-]{36}", ref["id"])))):
        raise Problem("请核对关联项。")
    with closing(board.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prepare(board, db)
        instance = board._info(db)["instance"]
        earlier = [row for row, check in records(db, instance) if row["kind"] == "statement"]
        if corrects and (not any(e["seq"] == corrects for e in earlier)
                         or any(e["data"]["corrects"] == corrects for e in earlier)):
            raise Problem("记录已更正，请查看最新版本。", 409, code="statement_conflict")
        linked = None
        if ref:
            key = ref["id"]
            rows = board._items(db) if key.startswith("U-") else board._notes(db)
            row = next((item for item in rows if item["id"] == key), None)
            if not row or row["version"] != ref["version"]:
                raise Problem("关联记录已更新，请核对最新版本。", 409, code="statement_conflict")
            observe(board, db, row)
            seq, check = db.execute("SELECT seq,checksum FROM creation_log WHERE entity=? AND "
                                    "kind IN ('task','note') ORDER BY seq DESC LIMIT 1", (key,)).fetchone()
            linked = dict(ref, seq=seq, checksum=check)
        value = {k: data[k].strip() for k in fields}
        value.update(corrects=corrects, ref=linked)
        if "draft" in data:
            from scripts import creation_review
            if corrects:
                raise Problem("更正时保留原始引用。")
            state = creation_review.read(board, db)
            candidate = creation_review.find(state, data["draft"])
            value.update(draft=candidate["id"], date=candidate["date"], category=candidate["kind"],
                         links=[{k:v for k,v in e.items() if k != "text"} for e in candidate["evidence"]])
        elif corrects:
            original = next(e["data"] for e in earlier if e["seq"] == corrects)
            value.update({k: original[k] for k in ("draft", "date", "category", "links") if k in original})
        record(board, db, "D-"+str(uuid.uuid4()), value, kind="statement")
        if "draft" in data:
            candidate.update(status="confirmed", unseen=False, seq=db.execute("SELECT MAX(seq) FROM creation_log").fetchone()[0])
            creation_review.save(board, db, state)
        return dict(saved=True)


def archive(board):
    """Local editor response. Private review excerpts are excluded from statement exports."""
    from scripts import creation_review
    with closing(board.connect()) as db, db:
        db.execute("BEGIN")
        info = board._info(db)
        review = creation_review.read(board, db)
        review.pop("seen", None)
        counts, imports, statements, last, first, recent = {}, 0, [], "", "", []
        for event, last in records(db, info["instance"]):
            kind = event["kind"]
            counts[kind] = counts.get(kind, 0)+1
            imports += int(event["baseline"])
            first = first or event["saved"]
            if kind in ("task", "note") and not event["baseline"]:
                recent = [item for item in recent if item["id"] != event["id"]][-2:]
                recent.append({k: event[k] for k in ("id", "seq", "source", "saved", "revision", "head")})
            if kind == "statement":
                statements.append(dict(seq=event["seq"], saved=event["saved"], checksum=last,
                                       channel=event["source"], head=event["head"], **event["data"]))
    links = {}
    keys = {r["ref"]["id"] for r in statements if r["ref"]}
    if keys:
        git_context(board.folder.parent, [], keys, by_key=links)
    for row in statements:
        key = row["ref"]["id"] if row["ref"] else ""
        row["commits"] = links.get(key, [])
    return dict(project=protect(info["project"]), instance=info["instance"], demo=info["demo"],
                review=review, first=first, recent=recent[::-1], checksum=last, counts=counts, imported=imports, statements=statements[::-1])
