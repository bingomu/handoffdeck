"""On-demand, read-only project name lookup. No user text is used to build paths."""
import json
import os
import re
import sqlite3
import stat
import unicodedata
from contextlib import closing
from itertools import islice
from pathlib import Path

from board import Problem

SKIP = {
    "node_modules", "vendor", "venv", "env", "__pycache__", "target", "build", "dist", "out", "coverage",
    "cache", "deriveddata", "archives", "pods", "work", "temp", "tmp", "logs", "releases", "artifacts",
    "demo", "demos", "example", "examples", "tests", "test", "fixtures", "samples", "dependencies",
}
BACKUP = re.compile(r"备份|副本|存档|快照|(?:^|[-_. ])(?:backups?|bak|copy|archive|snapshot|old)(?:$|[-_. 0-9])", re.I)
MARKERS = {
    ".git", "package.json", "pyproject.toml", "Cargo.toml", "Package.swift", "go.mod", "pom.xml",
    "build.gradle", "build.gradle.kts", "index.html", "project.godot", "project.config.json",
    "CMakeLists.txt", "requirements.txt", "pubspec.yaml", "README.md", "README.zh-CN.md",
}
PREFIX = re.compile(
    r"^(?:(?:请|帮我|帮忙|麻烦|给我|我想|一下|把|将|这些项目|以下项目|查找|搜索|找出|接入|连接|添加|导入|加入|"
    r"please\b|find\b|search\b|for\b|connect\b|add\b|projects\b)\s*)+[：:]?\s*", re.I)
SUFFIX = re.compile(r"\s*(?:这些项目|这几个项目|等项目|(?:接入|添加|连接|加入|导入)到?(?:接力板|项目总览)|"
                    r"\s+(?:to|in)\s+handoffdeck)\s*$", re.I)


def key(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def parse_query(query):
    """Extract distinct project names without splitting spaces inside a product name."""
    error = Problem("请提供最多 24 个项目名，每个名称不超过 120 字。", code="invalid_query")
    if not isinstance(query, str) or len(query) > 1500 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", query):
        raise error
    if not query.strip():
        return []
    text = SUFFIX.sub("", query.strip().rstrip("。？！?!"))
    names = {}
    for part in re.split(r"[,，、;；\n\r\t]+|以及|还有|(?<=[a-z0-9])和(?=\w)|\s+(?:and|和|与|&)\s+", text, flags=re.I):
        part = re.sub(r"^\s*(?:[-*•]|\d+[.、)])\s+", "", part)
        name = PREFIX.sub("", part.strip()).strip(" \t:：'‘’\"“”`《》【】。")
        if len(name) > 120:
            raise error
        if key(name):
            names.setdefault(key(name), name)
    if not 1 <= len(names) <= 24:
        raise error
    return list(names.values())


def roots():
    if "HANDOFFDECK_SEARCH_ROOTS" in os.environ:
        paths = [Path(p) for p in os.environ["HANDOFFDECK_SEARCH_ROOTS"].split(os.pathsep) if p]
        if any(not p.is_absolute() or ".." in p.parts or p.parent == p for p in paths):
            raise Problem("搜索目录必须是项目所在的绝对路径。", code="invalid_search_roots")
        return paths
    return [Path.home() / suffix for suffix in (
        "VibeCoding", "CrommaCodeProject", "orca/projects", "Projects", "Developer", "Code",
        "Documents/ChatGPT", "Documents/Projects", ".codex/worktrees", "Documents/Codex")]


def regular(path):
    try:
        info = path.lstat()
        return stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    except OSError:
        return False


def aliases(path, entries):
    # Match only short labels, never expose a manifest, README text or other project content.
    if "package.json" in entries and regular(path / "package.json"):
        try:
            with (path / "package.json").open("rb") as f:
                data = json.loads(f.read(65536))
            if isinstance(data, dict):
                for field in ("name", "title", "displayName", "productName"):
                    value = data.get(field)
                    if isinstance(value, str) and len(value) <= 120:
                        yield value.split("/")[-1]
        except (OSError, ValueError, RecursionError):
            pass
    for name in ("README.md", "README.zh-CN.md"):
        if name in entries and regular(path / name):
            try:
                with (path / name).open("rb") as f:
                    title = re.search(r"^#[ \t]+([^\r\n]{1,120})\r?$", f.read(4096).decode("utf-8-sig", "ignore"), re.M)
                if title:
                    yield title.group(1)
            except OSError:
                pass


def board_identity(path):
    # Immutable mode cannot create journals or lock files during discovery.
    db = path / "tasks.sqlite3"
    if not regular(db):
        return None
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.set_progress_handler(lambda: 1, 10000)
            row = conn.execute("SELECT substr(name,1,120), substr(instance,1,36), demo FROM project LIMIT 1").fetchone()
            if row and isinstance(row[0], str) and isinstance(row[1], str):
                return row
    except (OSError, sqlite3.Error):
        pass
    return None


EXAMPLE = re.compile(r"示例|样例|演示|截图|资料包|(?:^|[-_. ])(?:demos?|examples?|samples?|docs?|screenshots?|"
                     r"preview|third[-_ ]?party)(?:$|[-_. 0-9])", re.I)


def scan(collect, *, skip_examples=False):
    """Traverse known development roots once. Stop descending at each project boundary."""
    seen = set()
    truncated = False

    def visit(path, depth):
        nonlocal truncated
        if path in seen or path.is_symlink() or not path.is_dir():
            return
        if len(seen) >= 3000:
            truncated = True
            return
        seen.add(path)
        try:
            with os.scandir(path) as stream:
                entries = {entry.name: entry for entry in islice(stream, 1501) if not entry.is_symlink()}
            stores = [s for s in (".handoffdeck", ".relayboard") if s in entries and entries[s].is_dir(follow_symlinks=False)]
            if stores or MARKERS.intersection(entries) or any(n.endswith((".xcodeproj", ".sln")) for n in entries):
                collect(path, entries, stores)
                return
            if depth <= 0:
                return
            if len(entries) > 1500:
                truncated = True
            for n, entry in sorted(entries.items(), reverse=True):
                if n.startswith(".") or n.casefold() in SKIP or BACKUP.search(n) or n.endswith((".app", ".bundle")):
                    continue
                if skip_examples and EXAMPLE.search(n):
                    continue
                if not entry.is_dir(follow_symlinks=False):
                    continue
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.name):
                    if not (path / n).is_symlink():
                        visit(path / n / "outputs", 2)
                else:
                    visit(path / n, depth - 1)
        except OSError:
            return

    for root in roots():
        try:
            if root.is_dir() and not root.is_symlink():
                visit(root.resolve(), 3)
        except (OSError, RuntimeError):
            continue
    return truncated


def discover(query, projects):
    names = parse_query(query)
    terms = {key(n): n for n in names}
    matches = {token: [] for token in terms}
    registered = {p["path"]: p["project"] for p in projects}
    if not names:
        return dict(candidates=[dict(path=p, name=n, connected=True, has_board=True, matched="", source="registry")
                                for p, n in registered.items()], unmatched=[], truncated=False)

    def consider(path, has_board, labels, repository=False, modified=0):
        linked = str(path) in registered
        for label, source in labels:
            value = key(label)
            for token, group in matches.items():
                if value != token and not (len(token) >= 2 and value.startswith(token) and len(value) <= len(token) + 24):
                    continue
                # A product alias in a repo and its folder name are both useful signals.
                # Recent activity breaks ties between checkouts, never authorizes a connection.
                word = key(re.split(r"[\s·|:：]+", label, maxsplit=1)[0])
                rank = (not linked, source != "registry", value != token and token != word, not has_board, not repository,
                        -modified, value != token, source == "metadata", str(path))
                name = registered.get(str(path)) or (terms[token] if source == "metadata" and value != token else label)
                if len(name) > 120:
                    name = terms[token]
                group.append((rank, dict(name=name, path=str(path), connected=linked,
                                         has_board=has_board, source=source)))

    for path, name in registered.items():
        consider(Path(path), True, [(name, "registry"), (Path(path).name, "folder")])

    def inspect(path, entries, stores):
        labels = [(info[0], "board") for s in stores if (info := board_identity(path / s))]
        labels.append((path.name, "folder"))
        labels.extend((alias, "metadata") for alias in aliases(path, entries))
        consider(path, bool(stores), labels, ".git" in entries, path.stat().st_mtime)

    truncated = scan(inspect)
    candidates, unmatched, listed = [], [], set()
    for name in names:
        options = matches[key(name)]
        if not options:
            unmatched.append(name)
        count = 0
        for _, option in sorted(options, key=lambda pair: pair[0]):
            if option["path"] in listed:
                continue
            if count >= 12:
                truncated = True
                break
            candidates.append(dict(option, matched=name))
            listed.add(option["path"])
            count += 1
    return dict(candidates=candidates, unmatched=unmatched, truncated=truncated)


def is_engineering_project(entries):
    manifests = MARKERS - {".git", "README.md", "README.zh-CN.md", "index.html", "requirements.txt"}
    if manifests.intersection(entries) or any(n.endswith((".xcodeproj", ".sln")) for n in entries):
        return True
    if not {".git", "requirements.txt"}.intersection(entries):
        return False
    source = {"src", "sources", "apps", "app", "lib", "web", "frontend", "backend", "server", "packages"}
    return any(n.casefold() in source or n.endswith((".py", ".ts", ".js", ".swift", ".rs", ".go", ".cpp"))
               or n == "index.html" for n in entries)


def suggestions(projects):
    """Offer unconnected boards and likely source projects only after an explicit request."""
    paths = {p["path"] for p in projects}
    instances = {p.get("instance") for p in projects}
    known = {key(n) for p in projects for n in (p["project"], Path(p["path"]).name)}
    found = []

    def inspect(path, entries, stores):
        if str(path) in paths or key(path.name) in known or EXAMPLE.search(path.name):
            return
        name = path.name
        if stores:
            info = board_identity(path / stores[0]) if len(stores) == 1 else None
            if not info or info[1] in instances or info[2]:
                return
            name = info[0]
        elif not is_engineering_project(entries):
            return
        if not key(name) or len(name) > 120 or key(name) in known:
            return
        found.append((-path.stat().st_mtime, str(path), name, bool(stores)))

    truncated = scan(inspect, skip_examples=True)
    # Keep distinct locations available for manual selection, including parallel checkouts.
    groups, labels = {}, {}
    for _, path, name, has_board in sorted(found):
        folder, product = key(Path(path).name), key(name)
        match = labels.get(folder) or labels.get(product) or name
        labels[folder] = labels[product] = match
        if match not in groups and len(groups) >= 20:
            truncated = True
            continue
        group = groups.setdefault(match, [])
        if len(group) >= 12:
            truncated = True
            continue
        group.append(dict(name=name, path=path, connected=False, has_board=has_board, matched=match,
                          source="board" if has_board else "folder"))
    return dict(candidates=[c for group in groups.values() for c in group], unmatched=[], truncated=truncated)
