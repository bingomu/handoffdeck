"""Local version milestones and an on-demand, metadata-only index of deliverables."""
from contextlib import closing
from datetime import date
import json
import os
from pathlib import Path
import plistlib
import re
import sqlite3
import stat
import subprocess
import sys
from xml.parsers.expat import ExpatError

from board import Problem
from scripts import creation

KEY = "project-milestones"
MAX_TAGS = 200
MAX_FILES = 1200
MAX_VISITS = 12000
KINDS = {
    "package": ".zip .dmg .pkg .app .msi .exe .apk .aab .ipa .deb .rpm .appimage .msix .vsix .xpi",
    "web": ".html .htm",
    "document": ".pdf .doc .docx .xlsx .xls .pptx .ppt .pages .numbers .keynote .odt .md .txt",
    "design": ".png .jpg .jpeg .webp .gif .svg .psd .fig .sketch .ai .avif .heic",
    "media": ".mov .mp4 .m4v .webm .mkv .mp3 .m4a .wav .flac .ogg",
}
EXTENSIONS = {suffix: kind for kind, suffixes in KINDS.items() for suffix in suffixes.split()}
FOLDERS = set(("outputs output dist releases release exports export build deliverables bundles artifacts "
               "reports docs documents design media packaging productions previews screenshots demos "
               "成品 交付 交付物 发布包 发布 安装包 资料 文档 设计 导出 报告 预览 截图 演示").split())
SKIP = set(("assets cache caches temp tmp work workspace vendor node_modules bower_components lib libs src "
            "sources tests test fixtures logs scripts data dev private config credentials coverage obj "
            "debug deps intermediate intermediates icons fonts resources metadata archives backups "
            "agent agents instructions designsources merchant-kit licenses secrets auth").split())
PRIVATE = re.compile(
    r"password|passwd|api[-_ ]?key|secret|access[-_ ]?key|token|authenticat|cookies?|credential|private|"
    r"confidential|restricted|personal[-_ ]?data|account|banking|passport|backup|recovery|license[-_ ]?key|"
    r"conversation|transcript|chat[-_ ]?log|creation[-_ ]?(log|archive)|source[-_ ]?code|\.env\b|"
    r"public[-_ ]?key|licen[sc]e|cost[-_]validation|billing|pricing|revenue|financial|business[-_ ]?analysis|"
    r"all[-_ ]?projects|multi[-_ ]?project|customer[-_ ]?data|user[-_ ]?data|payment|waffo|invoice|"
    r"私密|隐私|密钥|口令|密码|令牌|凭据|证件|身份证|护照|账号|账户|银行卡|手机号|私钥|恢复码|"
    r"激活码|卡密|授权码|登录|通讯录|名单|凭证|经营者|账单|备份|源码|源代码|创作档案|版权档案|"
    r"商业分析|商业草案|财务|营收|收入|收款|发票|交易明细|对话记录|待核对|测算|报价|推广预算|"
    r"多项目|所有项目|全项目|个人信息|客户|公钥|首测记录|"
    r"[^\s/]+@[^\s/]+\.[a-z]{2,}|[\x00-\x1f\x7f\ud800-\udfff\u202a-\u202e\u2066-\u2069]", re.I)
VERSION = re.compile(r"v?[0-9]+(?:\.[0-9]+){1,3}(?:[-+][a-z0-9.-]+){0,2}", re.I)


def _allowed(name):
    return (not name.startswith(".") and not PRIVATE.search(name) and not creation.SECRET.search(name)
            and "\\" not in name and "/" not in name and name.isprintable())


def _listed(name, prefixes):
    if not prefixes:
        return _allowed(name)
    # A bound outputs folder may also contain HandoffDeck's own exports.
    # Match their exact generated names only; never list similarly named private files.
    exports = ("项目商业分析报告.pdf", "历史创作档案-待核对.pdf")
    return (name.startswith(prefixes) and _allowed(name)
            or any(name == prefix + suffix for prefix in prefixes for suffix in exports))


def _safe_root(path):
    return (path.is_absolute() and not str(path).startswith(("//", "\\\\"))
            and path.resolve() == path and path.is_dir())


def _bindings(dirs):
    if not isinstance(dirs, list) or len(dirs) > 12:
        raise ValueError
    for item in dirs:
        if not isinstance(item, dict) or set(item) != {"path", "prefixes"}:
            raise ValueError
        folder, prefixes = item["path"], item["prefixes"]
        if (not isinstance(folder, str) or Path(folder).name.lower() != "outputs"
                or not isinstance(prefixes, list) or not 1 <= len(prefixes) <= 32
                or not all(isinstance(p, str) and 3 <= len(p.strip()) <= 100 and _allowed(p) for p in prefixes)):
            raise ValueError
    return dirs


def bind_outputs(hub, board, dirs):
    """Local operator only. A project or browser cannot nominate external paths."""
    info = board.info()
    uid, path = board.expect_instance, str(board.folder.parent)
    try:
        if not uid or info["instance"] != uid or info["demo"]:
            raise ValueError
        if not all(_safe_root(Path(r["path"])) for r in _bindings(dirs)):
            raise ValueError
    except (ValueError, OSError, RuntimeError):
        raise Problem("请核对本机项目和输出目录。") from None
    with hub.registry(write=True) as db:
        if not db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (uid, path)).fetchone():
            raise Problem("请先接入这个项目。")
        db.execute("CREATE TABLE IF NOT EXISTS project_outputs (instance TEXT PRIMARY KEY, path TEXT, dirs TEXT)")
        db.execute("INSERT OR REPLACE INTO project_outputs VALUES(?,?,?)", (uid, path, json.dumps(dirs)))


def unbind(db, instance):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_outputs'").fetchone():
        db.execute("DELETE FROM project_outputs WHERE instance=?", (instance,))


def _extra(uid, root, auto=None):
    from scripts.hub import data_folder
    from scripts.launch import check_file
    file = data_folder() / "projects.sqlite3"
    if not file.is_file() or file.resolve() != file:
        return []
    for candidate in [file, *file.parent.glob("projects.sqlite3-*")]:
        check_file(candidate)
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=.3)) as db:
        if auto is not None:
            from scripts.version_history import read
            auto.update(read(db,uid,str(root)) or {})
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_outputs'").fetchone():
            return []
        row = db.execute("SELECT dirs FROM project_outputs JOIN projects USING(instance,path) "
                         "WHERE instance=? AND path=? AND demo=0", (uid, str(root))).fetchone()
        return _bindings(json.loads(row[0])) if row else []


def _day(timestamp):
    try:
        return date.fromtimestamp(int(timestamp)).isoformat()
    except (OSError, ValueError, OverflowError):
        return ""


def _git(board):
    root = board.folder.parent
    head = creation.head(board)
    dates = creation.git(root, "log", "--no-show-signature", "--no-notes", "--max-parents=0",
                         "--format=%ct", "HEAD", "--") if head else []
    first = min((_day(t) for t in dates if t.isdigit()), default="")
    fmt = "%(refname:strip=2)%00%(creatordate:unix)%00%(objecttype)%00%(objectname)%00%(*objecttype)%00%(*objectname)"
    tags = []
    for line in creation.git(root, "for-each-ref", "--sort=-creatordate", "--format="+fmt, "refs/tags"):
        fields = line.split("\0")
        if len(fields) != 6:
            continue
        name, stamp, obj, oid, peeled, target = fields
        if obj == "tag":
            obj, oid = peeled, target
        if (obj == "commit" and re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", oid)
                and len(name) <= 180 and name.isprintable() and not creation.SECRET.search(name)):
            tags.append(dict(name=name, date=_day(stamp), commit=oid))
    return dict(head=head, firstCommit=first, tags=tags[:MAX_TAGS], tagCount=len(tags))


def _read_small(file):
    if file.resolve() != file:
        return b""
    info = file.lstat()
    if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode) or info.st_size > 256_000:
        return b""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(file, flags), "rb") as f:
        if not os.path.samestat(info, os.fstat(f.fileno())):
            return b""
        return f.read(256_000)


def _version(file):
    """Read declarative version fields only. Never import or run project code."""
    data = _read_small(file)
    if not data:
        return None
    if file.name == "package.json":
        return json.loads(data).get("version")
    if file.name == "Info.plist":
        return plistlib.loads(data).get("CFBundleShortVersionString")
    text = data.decode("utf-8").strip()
    if file.name == "VERSION":
        return text
    if file.name == "versions.py":
        match = re.search(r"""(?m)^VERSION\s*=\s*['"]([^'"]+)['"]\s*$""", text)
        return match[1] if match else None
    section = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section in ("[project]", "[package]", "[tool.poetry]"):
            match = re.match(r"""version\s*=\s*['"]([^'"]+)['"]""", line)
            if match:
                return match[1]
    return None


def _manifests(root, children):
    names = ["package.json", "Info.plist", "VERSION", "pyproject.toml", "Cargo.toml", "scripts/versions.py"]
    names.extend(f"{d}/{base}" for d in children for base in ("package.json", "Info.plist"))
    versions = []
    for path in names:
        try:
            value = _version(root / path)
            if isinstance(value, str) and len(value) <= 80 and VERSION.fullmatch(value) and _allowed(value):
                versions.append(dict(name=value, path=path))
        except (OSError, ValueError, RuntimeError, TypeError, AttributeError, ExpatError, plistlib.InvalidFileException):
            continue
    return versions


_TITLE = re.compile(r"^ {0,3}#{1,3}[ \t]+(.{1,200})$")
_RELEASE = re.compile(
    r"(?<![\w.+/-])v?[0-9]{1,6}(?:\.[0-9]{1,6}){2}"
    r"(?:-(?:alpha|beta|rc|demo|preview|dev|snapshot|build)(?:[.-]?[0-9]{1,6})?)?"
    r"(?![\w.+/-])", re.I)


def _changelog(root, children):
    """One release document per project, in source order. Return version tokens only."""
    sources = ["CHANGELOG.md", "RELEASE.md", "README.md"]
    sources.extend(f"{d}/RELEASE.md" for d in children if d.lower() in ("docs", "review-site"))
    for path in sources:
        try:
            lines = _read_small(root / path).decode("utf-8-sig").splitlines()
        except (OSError, ValueError, RuntimeError):
            continue
        records, seen, fence = [], set(), ""
        for number, line in enumerate(lines, 1):
            marker = line.lstrip()[:3]
            if marker in ("```", "~~~") and (not fence or marker == fence):
                fence = "" if fence else marker
                continue
            heading = _TITLE.fullmatch(line)
            if fence or not heading or creation.SECRET.search(line):
                continue
            matches = _RELEASE.findall(heading[1])
            if len(matches) != 1:
                continue
            name = matches[0]
            if path == "README.md" and not name.lower().startswith("v"):
                continue
            key = name.lower().lstrip("v")
            if key not in seen:
                records.append(dict(name=name, path=path, line=number))
                seen.add(key)
                if len(records) == MAX_TAGS:
                    break
        if records:
            return records
    return []


_IGNORE = {"agents.md", "claude.md", "skill.md", "tasks.md", "cmakelists.txt", "requirements.txt",
           "prompts.md", "sha256sums.txt"}
_NESTED = (".git", ".handoffdeck", ".relayboard")


def _file_id(uid, path, info):
    # If a delivery gets replaced at the same location, an old selection must fail.
    return creation.digest(json.dumps([uid, str(path), info.st_dev, info.st_ino,
                                       info.st_size, info.st_mtime_ns, info.st_ctime_ns]))


def _inventory(uid, root, extra):
    """Breadth-first. External roots are strictly prefix-filtered and never recursed."""
    rows, children, pending = [], [], [(root, 0, (), "")]
    for i, item in enumerate(extra, 1):
        pending.append((Path(item["path"]), 0, tuple(item["prefixes"]), f"@outputs-{i}/"))
    partial = False
    visited = 0
    for folder, depth, prefixes, label in pending:
        if visited >= MAX_VISITS:
            partial = True
            break
        try:
            if not _safe_root(folder):
                partial = True
                continue
            with os.scandir(folder) as entries:
                for entry in entries:
                    visited += 1
                    if visited > MAX_VISITS:
                        partial = True
                        break
                    name = entry.name
                    lower = name.lower()
                    if (not _listed(name, prefixes)
                            or lower in SKIP or lower in _IGNORE or lower.startswith(("previous.", "stage."))):
                        continue
                    path = Path(entry.path)
                    try:
                        if entry.is_symlink():
                            continue
                        directory = entry.is_dir(follow_symlinks=False)
                        if directory and path.suffix.lower() != ".app":
                            if prefixes or any((path / marker).exists() for marker in _NESTED):
                                continue
                            if depth == 0:
                                if len(children) < 64:
                                    children.append(name)
                                if (lower not in FOLDERS and not lower.endswith("首测")
                                        and not lower.startswith(("dist-", "release-", "design-", "review-site"))):
                                    continue
                            if depth < 5:
                                pending.append((path, depth+1, (), label + name + "/"))
                            else:
                                partial = True
                            continue
                        kind = EXTENSIONS.get(path.suffix.lower())
                        if not kind:
                            continue
                        info = entry.stat(follow_symlinks=False)
                        # Build tools may hard-link disk images across staging folders.
                        # Only expose the installer name and Finder location; never read it.
                        disk_image = path.suffix.lower()==".dmg" and label.lower().startswith("dist/")
                        if not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 and not disk_image):
                            continue
                        data = dict(id=_file_id(uid, path, info), path=label+name, name=name, kind=kind,
                                    date=_day(info.st_mtime), size=None if directory else info.st_size)
                        rows.append((info.st_mtime_ns, data, path))
                    except (OSError, RuntimeError):
                        partial = True
        except (OSError, RuntimeError):
            partial = True
    rows.sort(key=lambda row: (-row[0], row[1]["path"]))
    paths, files = {}, []
    for stamp, data, path in rows:
        if data["id"] in paths:
            continue
        if len(files) >= MAX_FILES:
            partial = True
            break
        paths[data["id"]] = path
        files.append(data)
    return files, paths, sorted(children), partial


def _reveal(uid, root, paths, selected):
    if sys.platform != "darwin":
        raise Problem("本机暂不支持文件定位。", 400, code="reveal_unavailable")
    path = root if selected == "root" else paths.get(selected)
    try:
        if (not path or path.resolve() != path or not path.exists()
                or selected != "root" and _file_id(uid, path, path.lstat()) != selected):
            raise Problem("文件已变动，请刷新后重新选择。", 409, code="file_changed")
        # Finder selection only. Do not launch packages, apps or documents.
        subprocess.run(["/usr/bin/open", "-R", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=4, check=True)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        raise Problem("无法定位文件，请核对文件是否仍在本机。", 409, code="reveal_failed") from None
    return {"ok": True}


def _milestone(data, files, tags):
    if set(data) - {"action", "version", "name", "summary", "date", "stage", "files"}:
        raise Problem("版本里程碑字段不正确。")
    name, summary = data.get("name"), data.get("summary", "")
    stage, day = data.get("stage"), data.get("date")
    if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or not name.strip().isprintable()
            or not isinstance(summary, str) or len(summary) > 800 or creation.SECRET.search(name + "\n" + summary)
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", summary)):
        raise Problem("版本名称须为 1–80 字，摘要不超过 800 字，请勿包含凭据。")
    if stage not in ("local", "candidate", "released"):
        raise Problem("请核对版本类型。")
    try:
        parsed = date.fromisoformat(day)
        if parsed.isoformat() != day or parsed > date.today():
            raise ValueError
    except (ValueError, TypeError):
        raise Problem("请填写不晚于今天的实际日期。") from None
    index = {f["id"]: f["path"] for f in files}
    chosen = data.get("files", [])
    if (not isinstance(chosen, list) or len(chosen) > 100
            or not all(isinstance(i, str) and i in index for i in chosen) or len(set(chosen)) != len(chosen)):
        raise Problem("请选择不超过 100 个当前项目的文件，若文件已变动请刷新。", 409, code="file_changed")
    # A user can record earlier versions. Today's HEAD is not proof of a historical commit.
    commit = next((t["commit"] for t in tags if t["name"] == name.strip()), "")
    return dict(name=name.strip(), date=day, stage=stage, summary=summary.strip(), commit=commit,
                files=[dict(id=i, path=index[i]) for i in chosen])


def _state(board, data, files, tags):
    with closing(board.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE" if data else "BEGIN")
        row = (db.execute("SELECT data FROM workspace WHERE id=?", (KEY,)).fetchone()
               if board._has_workspace(db) else None)
        state = json.loads(row[0]) if row else dict(version=0, milestones=[])
        if data:
            if type(data.get("version")) is not int or data["version"] != state["version"]:
                raise Problem("版本记录已更新，请刷新后重新核对。", 409, code="library_conflict")
            state["milestones"].insert(0, _milestone(data, files, tags))
            state["milestones"].sort(key=lambda m: m["date"], reverse=True)
            state["version"] += 1
            board._store(db, KEY, state)
        return state


def request(board, data):
    """Board-local route, never accepts a path or a command from the caller."""
    if not isinstance(data, dict) or (data and data.get("action") not in ("add","reveal","sync","pause","review")):
        raise Problem("请核对版本与输出物操作。")
    if data.get("action") in ("sync","pause","review"):
        from scripts import version_history
        if board.info()["instance"] != board.expect_instance:
            raise Problem("请重新打开对应的项目。",409,code="project_mismatch")
        version_history.action(board,data)
        data = {}
    result, paths = snapshot(board,data,with_auto=True)
    if data.get("action") == "reveal":
        if set(data) != {"action", "id"} or not isinstance(data["id"], str):
            raise Problem("请选择要定位的文件。")
        return _reveal(result["instance"], board.folder.parent, paths, data["id"])
    if result.get("auto"):
        from scripts import version_history
        auto = result["auto"]
        previous = auto.pop("_signature", "")
        if (previous and auto["enabled"] and not auto["busy"] and not auto["error"]
                and not result["partial"] and not data.get("action") == "pause"
                and previous != version_history.fingerprint(result)):
            # New builds or commits can arrive between daily scans. Never do the
            # heavy analysis in this HTTP request or follow an untrusted path.
            version_history.action(board, {"action":"sync"})
            auto["busy"] = True
    return result


def snapshot(board, data=None, *, with_auto=False):
    info = board.info()
    uid, root = info["instance"], board.folder.parent
    if uid != board.expect_instance:
        raise Problem("请重新打开对应的项目。", 409, code="project_mismatch")
    missing = False
    auto = dict(enabled=False, checked="", busy=False, partial=False, error=False, revision=0, pending=0, versions=[])
    try:
        extra = [] if info["demo"] else _extra(uid, root, auto if with_auto else None)
    except (OSError, Problem, ValueError, RuntimeError, sqlite3.Error):
        extra, missing = [], True
    files, paths, children, partial = _inventory(uid, root, extra)
    if data and data.get("action") == "reveal":
        return dict(instance=uid), paths
    git = _git(board)
    state = _state(board, data, files, git["tags"])
    return dict(instance=uid, auto=None if info["demo"] else auto, **git, **state, manifests=_manifests(root, children), changelog=_changelog(root, children),
                files=files, partial=partial or missing or git["tagCount"] > MAX_TAGS, reveal=sys.platform == "darwin"), paths
