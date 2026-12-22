"""Link only project-scoped output identities, never a chat-supplied filesystem path."""
from collections import defaultdict
import hashlib
import os
from pathlib import Path
import plistlib
import re
import stat
from urllib.parse import unquote
from xml.parsers.expat import ExpatError

from scripts import creation, project_library as library

# Do not coerce release candidates into the corresponding stable version. A build
# suffix like "-60-arm64" is part of the file name rather than a semantic version.
NUMBER = re.compile(
    r"(?<![0-9.])v?(\d{1,6}(?:\.\d{1,6}){2}(?:\.\d{1,6})?"
    r"(?:-(?:alpha|beta|rc|demo|preview|dev|snapshot|build|local)(?:[.-]?\d{1,6})?)?)"
    r"(?!\d|\.\d)", re.I)
TITLE = re.compile(r"<title(?:\s[^>]*)?>([^<>]{1,250})</title>", re.I)
LINK = re.compile(r"\[[^]\r\n]{1,100}\]\((?:\./)?([^()\r\n:?#]{1,240})\)")
ORDER = {"package": 0, "web": 1, "document": 2, "media": 3, "design": 4}
UNNUMBERED = "未编号交付"


def readme_files(board, snapshot):
    """A prototype or a service may have real deliverables but no software version."""
    allowed = {f["path"] for f in snapshot["files"]}
    try:
        text = library._read_small(board.folder.parent / "README.md").decode("utf-8-sig")
    except (OSError, ValueError, RuntimeError):
        return []
    return list(dict.fromkeys(unquote(m) for m in LINK.findall(text) if unquote(m) in allowed))


def _inspect(path, row, uid):
    """Only inspect a version field/title or calculate an exact Git blob identity."""
    if path.resolve() != path:
        raise OSError
    info = path.lstat()
    if library._file_id(uid, path, info) != row["id"]:
        raise OSError
    if path.suffix.lower() == ".app":
        try:
            value = library._version(path / "Contents" / "Info.plist")
            return {"bundle": value} if isinstance(value, str) and library.VERSION.fullmatch(value) else {}
        except (OSError, ValueError, AttributeError, TypeError, ExpatError, plistlib.InvalidFileException):
            return {}
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or row["kind"] not in ("web", "document"):
        return {}
    local = not row["path"].startswith("@outputs-")
    if not local and row["kind"] != "web":
        return {}
    result = {}
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as src:
        if not os.path.samestat(info, os.fstat(src.fileno())):
            raise OSError
        prefix = src.read(8192)
        if row["kind"] == "web":
            match = TITLE.search(prefix.decode("utf-8", errors="ignore"))
            if match:
                result["title"] = NUMBER.findall(match.group(1))
        if local and info.st_size <= 32 * 1024 * 1024:
            # Hash the working file directly. Git filters must not be executed.
            blob = hashlib.sha1(("blob %d\0" % info.st_size).encode())
            blob.update(prefix)
            for chunk in iter(lambda: src.read(262144), b""):
                blob.update(chunk)
            if library._file_id(uid, path, os.fstat(src.fileno())) != row["id"]:
                raise OSError
            result["blob"] = blob.hexdigest()
    return result


def _git_files(root, rows, metadata, cache):
    """Which version first contains the exact bytes still present at this path?"""
    paths = {r["path"]: metadata[r["id"]]["blob"] for r in rows if metadata[r["id"]].get("blob")}
    if not paths:
        return {}, {}
    fingerprint = creation.digest(creation.encoded(paths))
    previous = cache.get("hits", {}) if fingerprint == cache.get("key") else {}
    hits = {}
    def lookup(commit):
        if commit not in hits:
            if commit in previous:
                hits[commit] = previous[commit]
            else:
                found = []
                names = sorted(paths)
                for start in range(0, len(names), 64):
                    tree = creation.git(root, "--literal-pathspecs", "-c", "core.quotePath=false",
                                        "ls-tree", "-r", commit, "--", *names[start:start+64])
                    for line in tree:
                        head, _, path = line.partition("\t")
                        if path in paths and head.endswith(" blob " + paths[path]):
                            found.append(path)
                hits[commit] = found
        return hits[commit]
    return lookup, dict(key=fingerprint, hits=hits)


def attach(board, snapshot, paths, versions, messages, token, old, decisions, cache):
    """Resolve independent evidence before offering only actionable ambiguities."""
    rows = snapshot["files"]
    prior_meta = cache.get("meta", {})
    meta, partial = {}, False
    for file in rows:
        key = file["id"]
        try:
            meta[key] = (prior_meta[key] if key in prior_meta and not file["name"].endswith(".app")
                         else _inspect(paths[key], file, board.expect_instance))
        except (OSError, RuntimeError, ValueError):
            meta[key] = {}
            partial = True
    lookup, trees = _git_files(board.folder.parent, rows, meta, cache.get("trees", {}))
    git, numbers, compact, chat, manual = {}, defaultdict(set), defaultdict(set), defaultdict(set), {}
    docs = defaultdict(list)
    readme = set(readme_files(board, snapshot)) if any(v["name"] == UNNUMBERED for v in versions) else set()
    by_id = {v["id"]:v for v in versions}
    for v in versions:
        number = token(v["name"])
        if number:
            numbers[number].add(v["id"])
            compact[number.replace(".", "")].add(v["id"])
        for src in v["sources"]:
            doc,_,line = src.rpartition(":")
            if line.isdigit() and doc.lower().endswith(".md"):
                docs[doc].append(v["id"])
        for m in messages.get(v["id"], ()):
            for file in m.get("files", []):
                chat[file].add((v["id"],m["date"]))
        for m in snapshot["milestones"]:
            if m["name"] == v["name"] or (number and token(m["name"])==number and
                    sum(token(x["name"])==number for x in versions)==1):
                manual.update({file["id"]:v["id"] for file in m["files"]})
        # Process newest first; the oldest unchanged occurrence wins.
        if lookup and re.fullmatch("[0-9a-f]{40,64}", v["commit"]):
            for path in lookup(v["commit"]):
                git[path] = v["id"]
    previous = {(v["id"],f["path"]): f for v in old for f in v["files"]}
    chosen = set()
    def link(ident, row, reason, pending=False):
        key = ident + ":" + row["id"]
        if decisions.get(key) is False or (ident,row["id"]) in chosen:
            return
        if decisions.get(key):
            reason, pending = "confirmed", False
        old_file = previous.get((ident,row["path"]))
        if old_file and old_file["id"] != row["id"] and reason not in ("confirmed","manual","git","bundle","document"):
            reason, pending = "changed", True
        by_id[ident]["suggestions" if pending else "files"].append(
            dict(id=row["id"],path=row["path"],reason=reason))
        chosen.add((ident,row["id"]))

    catalog = {f["id"]:f for f in rows}
    for key, accepted in decisions.items():
        ident, _, fid = key.partition(":")
        if accepted and ident in by_id and fid in catalog:
            link(ident, catalog[fid], "confirmed")
    for file in sorted(rows, key=lambda f:ORDER[f["kind"]]):
        key, path, name = file["id"], file["path"], file["name"]
        if key in manual:
            link(manual[key],file,"manual")
            continue
        if path in docs:
            # The same release document can contain many independently identified headings.
            for ident in docs[path]:
                link(ident,file,"document")
            continue
        if path in readme:
            link(next(v["id"] for v in versions if v["name"] == UNNUMBERED),file,"document")
            continue
        def matched(tokens):
            return {i for n in tokens for i in numbers.get(n.lower(), ())}
        explicit = NUMBER.findall(name)
        folder = NUMBER.findall(str(Path(path).parent))
        direct = matched(explicit)
        dirs = matched(folder)
        title = matched(meta[key].get("title", ()))
        bundle = matched([meta[key].get("bundle","")])
        if not dirs and not (direct or title or bundle):
            for segment in path.split("/")[:-1]:
                if re.fullmatch(r"v\d{3,8}", segment):
                    ids = compact.get(segment[1:], set())
                    if len(ids)==1:
                        dirs.update(ids)
        strong = direct | dirs | title | bundle
        if len(strong)==1:
            reason = "bundle" if bundle else "name" if direct else "document" if title else "folder"
            link(next(iter(strong)),file,reason)
        elif strong:
            for ident in strong:
                link(ident,file,"ambiguous",True)
        elif explicit or folder or meta[key].get("title") or meta[key].get("bundle"):
            # A foreign version in a nested sample isn't an update of its host product.
            continue
        elif path in git:
            link(git[path],file,"git")
        else:
            refs = {i for i,day in chat.get(name, ()) if day and file["date"] and file["date"] <= day}
            if len(refs) == 1 and sum(f["name"]==name for f in rows) == 1:
                link(next(iter(refs)),file,"chat")
    # Preserve a historical identity when the file is missing or replaced. Never
    # silently move an old milestone to the replacement at the same path.
    for pair, item in previous.items():
        ident, path = pair
        if ident in by_id and item["id"] not in catalog and (ident,item["id"]) not in chosen:
            if not any(f["path"]==path for f in by_id[ident]["files"]):
                by_id[ident]["files"].append(item)
    return dict(meta=meta,trees=trees), partial
