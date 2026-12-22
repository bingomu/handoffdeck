"""Find a local Archify and compare versions with public stable release metadata."""
import http.client
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import stat
import time

VERSION = "0.47.0"
TTL = 24 * 60 * 60
MAX_BYTES = 128 * 1024
ARCHIFY = "tt-a1i/archify"
HANDOFFDECK = "bingomu/handoffdeck"
CORE = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")


def _number(version):
    if isinstance(version, str) and CORE.fullmatch(version):
        return tuple(map(int, version.split(".")))
    return ()


def _package(root):
    # Only the installation selected by the machine owner is eligible to execute.
    if not root.is_absolute() or str(root).startswith(("//", "\\\\")):
        return None
    try:
        package = root / "package.json"
        cli = root / "bin" / "archify.mjs"
        for path in (root, root / "bin", package, cli):
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                return None
            if os.name == "posix" and (info.st_uid not in (0, os.getuid()) or info.st_mode & 0o022):
                return None
        if not (cli.is_file() and os.access(cli, os.R_OK) and package.is_file()
                and package.stat().st_size <= MAX_BYTES):
            return None
        data = json.loads(package.read_bytes())
        if isinstance(data, dict) and data.get("name") == "archify" and _number(data.get("version")):
            return data["version"]
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _installation():
    override = os.environ.get("HANDOFFDECK_ARCHIFY")
    if override is not None:
        roots = [Path(override)] if override else []
    else:
        roots = [Path.home() / base / "skills" / "archify" for base in (".agents", ".codex")]
    candidates = ((root, _package(root)) for root in roots)
    return max(((p, v) for p, v in candidates if v), key=lambda pair: _number(pair[1]),
               default=(None, None))


def archify_root():
    return _installation()[0]


def archify_version():
    return _installation()[1]


def _get(host, path, *, location=False):
    # No cookies, credentials, local versions, project data or redirect following.
    try:
        with closing(http.client.HTTPSConnection(host, timeout=2.5)) as connection:
            connection.request("GET", path, headers={"User-Agent": "HandoffDeck-Update-Check"})
            response = connection.getresponse()
            if location:
                return response.getheader("Location", "") if response.status in (301, 302, 307, 308) else ""
            if response.status == 200:
                body = response.read(MAX_BYTES + 1)
                if len(body) <= MAX_BYTES:
                    data = json.loads(body)
                    if isinstance(data, dict):
                        return data
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        pass
    return "" if location else {}


def _latest(product):
    if product == "archify":
        data = _get("archify.si", "/skill-updates/archify/stable.json")
        source, version = data.get("source"), data.get("version")
        if (data.get("schemaVersion") == 1 and data.get("skillId") == "archify"
                and data.get("channel") == "stable" and _number(version)
                and isinstance(source, dict) and source.get("repository") == f"https://github.com/{ARCHIFY}"
                and source.get("ref") == f"v{version}"):
            return version
        repo = ARCHIFY
    else:
        repo = HANDOFFDECK
    # GitHub's latest release excludes drafts and prereleases. Accept only this
    # repository's exact release tag, even if the service redirects elsewhere.
    prefix = f"https://github.com/{repo}/releases/tag/"
    release = _get("api.github.com", f"/repos/{repo}/releases/latest")
    if release:
        tag = release.get("tag_name")
        if (release.get("draft") is not False or release.get("prerelease") is not False
                or not isinstance(tag, str) or release.get("html_url") != prefix + tag):
            return None
    else:
        target = _get("github.com", f"/{repo}/releases/latest", location=True)
        tag = target.removeprefix(prefix) if target.startswith(prefix) else ""
    version = tag.removeprefix("v")
    return version if _number(version) else None


def _state(installed, latest=None, checked=None, *, cached=False, stale=False):
    status = "unknown" if installed else "missing"
    if latest and installed and not stale:
        current, upstream = _number(installed), _number(latest)
        status = "update" if current < upstream else "ahead" if current > upstream else "current"
    return dict(installed=installed, latest=latest, status=status, checked_at=checked,
                cached=cached, stale=stale)


def _check(path, product, installed, refresh):
    if not installed:
        return _state(installed)
    if product == "archify" and (os.environ.get("ARCHIFY_UPDATE_CHECK_DISABLED") == "1"
                                 or os.environ.get("ARCHIFY_UPDATE_NOTICE_DISABLED") == "1"):
        return dict(_state(installed), disabled=True)
    try:
        with closing(sqlite3.connect(path, timeout=1)) as db:
            # Share the cooldown across project servers. Claim before making an
            # external request and keep the previous success if this attempt fails.
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS checks (product TEXT PRIMARY KEY, "
                           "latest TEXT, checked INTEGER, attempted REAL, failed INTEGER)")
                row = db.execute("SELECT latest, checked, attempted, failed FROM checks WHERE product=?",
                                 (product,)).fetchone()
                latest, checked, attempted, failed = row or (None, None, None, 0)
                if not _number(latest) or type(checked) is not int:
                    latest, checked = None, None
                now = time.time()
                if not refresh and isinstance(attempted, (float, int)) and 0 <= now - attempted < TTL:
                    return _state(installed, latest, checked, cached=bool(latest), stale=bool(failed and latest))
                db.execute("INSERT OR REPLACE INTO checks VALUES (?,?,?,?,1)",
                           (product, latest, checked, now))
            version = _latest(product)
            if not version:
                return _state(installed, latest, checked, cached=bool(latest), stale=bool(latest))
            checked = int(time.time())
            with db:
                db.execute("UPDATE checks SET latest=?, checked=?, failed=0 WHERE product=? AND attempted=?",
                           (version, checked, product, now))
            return _state(installed, version, checked)
    except (sqlite3.Error, OSError):
        return _state(installed)


def versions(home, refresh=False):
    products = {"handoffdeck": VERSION, "archify": archify_version()}
    local = {key: _state(value) for key, value in products.items()}
    if os.environ.get("HANDOFFDECK_UPDATE_CHECK_DISABLED") == "1":
        return {key: dict(value, disabled=True) for key, value in local.items()}
    try:
        home = Path(home)
        if not home.is_absolute() or home.is_symlink():
            return local
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = home / "versions.sqlite3"
        for suffix in ("", "-journal", "-shm", "-wal"):
            try:
                info = (home / (path.name + suffix)).lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return local
    except OSError:
        return local
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = {key: pool.submit(_check, path, key, value, refresh) for key, value in products.items()}
        return {key: job.result() for key, job in pending.items()}
