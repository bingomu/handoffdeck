"""Small offline source index. Never run project code or embed source in the diagram."""
from collections import Counter, defaultdict
import html
import json
import os
from pathlib import Path
import posixpath
import re
import stat

from scripts.code_workspace import _DIRS, _EXCLUDE, _safe_name, _read, WorkspaceError

# Only well-known, generic source names can leave the index as examples.
_EXAMPLES = set("""
index app launch home main server api router store model models hub board game ui engine sim
appdelegate scene window data view dashboard profile settings analytics database routes auth
campaign battle audio match season workflow actions users files shell gallery service core board roadmap backlog focus dispatch journey relay library reader browser keyboard controls window events
billing payment payments storage localstore savestore savemanager client editor planner canvas
""".split())
_LANGS = dict(js="JS", mjs="JS", cjs="JS", ts="TS", jsx="JSX", tsx="TSX", vue="Vue",
              svelte="Svelte", html="HTML", htm="HTML", py="Python", swift="Swift",
              kt="Kotlin", go="Go", rs="Rust", gd="GDScript", cs="C#", java="Java",
              cpp="C++", cc="C++", h="C", c="C", m="Obj-C", rb="Ruby", dart="Dart", php="PHP")
_SKIP = _EXCLUDE | set("docs spec checks demos demo tests test __tests__ examples snapshots fixtures "
                       "samples scripts-backup design resources tools qa packages-cache".split())
_ROOTS = _DIRS | set("native services mac ios android win windows assets-src desktop ui widgets "
                     "feature features store application appsrc domain infrastructure".split())
_PRIVATE = re.compile(r"(?:^|[._ -])(?:config|test|tests|spec|fixture|keys?|mock|qa|backup|credentials)(?:$|[._ -])"
                      r"|^test_|\.min\.|\.d\.ts$|^package\.swift$|^setup\.py$|^dist-|^review-", re.I)
_MAX_FILES, _MAX_ENTRIES, _MAX_DIRS = 360, 6500, 150
_MAX_BYTES = 9 * 1024 * 1024


def _sources(root):
    """Limit directory/entry/file/byte work, even for an unexpected project root."""
    sources = {}
    if root is None:
        return sources, False
    partial = False
    entries, dirs, total = 0, 0, 0
    if not hasattr(os, "O_NOFOLLOW") or os.scandir not in os.supports_fd:
        return {}, True
    directory = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY

    def visit(fd, parent, level):
        nonlocal entries, dirs, total, partial
        dirs += 1
        files, children = [], []
        with os.scandir(fd) as listing:
            for ent in listing:
                entries += 1
                if entries > _MAX_ENTRIES:
                    partial = True
                    break
                name, key = ent.name, ent.name.casefold()
                if level and name in {".git", ".handoffdeck", ".relayboard"}:
                    return  # Respect nested project boundaries.
                # Some tools put the app in <product>-local/. Only allow this suffix
                # on an outer manifest-bearing directory, never on a source file.
                check = (name[:-6] if not level and key.endswith("-local")
                         and ent.is_dir(follow_symlinks=False) else name)
                if not check or not _safe_name(check) or _PRIVATE.search(name) or key in _SKIP:
                    continue
                if ent.is_dir(follow_symlinks=False):
                    if level < 6:
                        children.append(name)
                    else:
                        partial = True
                elif (ent.is_file(follow_symlinks=False) and Path(key).suffix[1:] in _LANGS
                      and (not key.endswith((".htm", ".html")) or key in ("index.html", "app.html", "hub.html"))):
                    files.append(name)
        for name in sorted(files):
            if len(sources) >= _MAX_FILES or total >= _MAX_BYTES:
                partial = True
                break
            try:
                meta = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or
                        meta.st_size > min(256 * 1024, _MAX_BYTES - total)):
                    partial = True
                    continue
                total += meta.st_size
                data = _read(fd, name)
                if data:
                    sources[parent / name] = data[0].decode()
                else:
                    partial = True
            except (OSError, WorkspaceError):
                partial = True
        for name in sorted(children, key=lambda k: (k.lower() not in _ROOTS, k)):
            if dirs >= _MAX_DIRS or entries >= _MAX_ENTRIES or len(sources) >= _MAX_FILES or total >= _MAX_BYTES:
                partial = True
                break
            try:
                child = os.open(name, directory, dir_fd=fd)
                try:
                    if not level and name.lower() not in _ROOTS:
                        # A single wrapping folder can contain the actual app.
                        if not any(_manifest(child, m) for m in ("package.json", "Package.swift", "pyproject.toml")):
                            continue
                    visit(child, parent / name, level + 1)
                finally:
                    os.close(child)
            except OSError:
                partial = True
    try:
        root = Path(root)
        if not root.is_absolute() or root.resolve() != root or root.parent == root or root == Path.home():
            return {}, True
        descriptor = os.open(root, directory)
        try:
            visit(descriptor, Path(), 0)
        finally:
            os.close(descriptor)
    except (OSError, RuntimeError):
        partial = True
    return sources, partial


def _manifest(fd, name):
    try:
        return stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode)
    except FileNotFoundError:
        return False


# One file belongs to exactly one responsibility. Capability nodes are evidence
# of a reference in a source file, never a claim about an active service.
_ROLES = {
    "web": (0, "用户网页入口", "Web interface"),
    "app": (0, "应用启动", "App entry"),
    "server": (0, "服务端入口", "Server entry"),
    "view": (1, "界面与交互", "Views & controls"),
    "render": (1, "图形与声音", "Graphics & sound"),
    "content": (1, "内容与素材", "Content & assets"),
    "game": (2, "游戏规则", "Game rules"),
    "jobs": (2, "任务与调度", "Tasks & scheduling"),
    "insights": (2, "分析与评估", "Analytics"),
    "order": (2, "订单与计费", "Orders & billing"),
    "create": (2, "创作与生成", "Creation"),
    "access": (2, "账号与访问", "Account & access"),
    "connect": (2, "接口与服务", "APIs & services"),
    "logic": (2, "应用逻辑", "App logic"),
    "base": (3, "数据与模型", "Data & models"),
    "lib": (3, "公共组件", "Shared code"),
    "sqlite": (4, "SQLite", "SQLite"),
    "databases": (4, "数据库驱动", "DB drivers"),
    "disk": (4, "文件系统", "File system"),
    "browser": (4, "浏览器存储", "Browser storage"),
    "apple": (4, "设备存储", "Device storage"),
    "network": (5, "网络请求", "Network APIs"),
    "models": (5, "模型 SDK", "Model SDKs"),
    "payment": (5, "支付 SDK", "Payment SDKs"),
    "cloud": (5, "云服务 SDK", "Cloud SDKs"),
}
_GROUPS = [
    ("jobs", "task tasks backlog agent relay dispatch development runner workflow launchplan scheduling"),
    ("insights", "analytics insights investment value metric metrics research report pulse dashboard charts"),
    ("order", "payment payments checkout billing credits pricing orders order subscription wallet"),
    ("access", "auth login account accounts authorization session permission roles"),
    ("create", "generate generator generation creative prompts prompt ai writer editor chat edits"),
    ("content", "content assets art library files gallery collection folders photos images atlas media"),
    ("render", "sound audio draw paint music sprite video render graphics motion animation fx"),
    ("view", "ui view views window menu controls toolbar pages components forms settings layout panel screen web shell ui screen appkit"),
    ("game", "game gameplay battle season match pitch engine sim combat moves player cards ghosts stalls levels scene campaign"),
    ("base", "data db database store storage schema models model persist persistence saved cache save repository"),
    ("connect", "server client network api routes route controllers services service backend router http"),
    ("lib", "utils common lib libs shared util constants helpers types support i18n locale"),
]
_CAPS = {
    "sqlite": r"\b(?:sqlite3|SQLite3|better-sqlite3|node:sqlite|SQLiteDatabase|GRDB)\b",
    "databases": r"\b(?:pg|prisma|psycopg2?|pymongo|mongoose|mysql2?|redis)\b",
    "disk": r"\b(?:FileManager\.default|FileHandle|node:fs|fs\.(?:readFile|writeFile)|\.(?:read_bytes|write_bytes|read_text|write_text)\()",
    "browser": r"\b(?:localStorage\.|sessionStorage\.|indexedDB\.)",
    "apple": r"\b(?:UserDefaults\.|SwiftData|CoreData|NSPersistentContainer)\b",
    "network": r"\b(?:fetch\(|XMLHttpRequest|axios\.|URLSession\.|urllib\.request|requests\.(?:get|post)\()",
    "models": r"(?:@google/genai|@anthropic-ai/sdk|\b(?:openai|google\.generativeai|anthropic)\b)",
    "payment": r"(?:@stripe/stripe-js|\b(?:Stripe|StoreKit|stripe|paypalrestsdk)\b)",
    "cloud": r"(?:@supabase/|@aws-sdk/|\b(?:firebase|boto3|CloudKit)\b)",
}
_CAPS = {key: re.compile(pattern) for key, pattern in _CAPS.items()}


def _role(path, text):
    if path.suffix in (".html", ".htm"):
        return "web"
    if path.stem.lower() == "server" or re.search(
            r"(?m)^(?:from http\.server import .*BaseHTTPRequestHandler|(?:const|let|var)\s+\w+\s*=\s*express\()", text):
        return "server"
    if path.stem.lower() in ("index", "main", "launch", "app") or re.search(r"(?m)^@main\b", text):
        return "app"
    for part in (path.stem, *reversed(path.parts[:-1])):
        values = set(re.findall("[a-z0-9]+", re.sub("([a-z])([A-Z])", r"\1 \2", part).lower()))
        for role, words in _GROUPS:
            if values.intersection(words.split()):
                return role
    return "logic"


_JS = re.compile(r"""(?:\bfrom\s*|\bimport\s*(?:\(\s*)?|\brequire\s*\(\s*)["']([./][\w./@-]{0,180})["']""")
_SRC = re.compile(r"""<script\b[^>]{0,300}?\bsrc\s*=\s*["']([\w./@-]{1,180})["']""", re.I)
_PY = re.compile(r"(?m)^[ \t]*(?:from\s+([.\w]+)\s+import\s+(\w+)|import\s+([\w.]+))")
_SWIFT = re.compile(r"\b(?:struct|enum|class|protocol|actor)\s+([A-Z]\w{2,60})\b")
_IMPORT = re.compile(r"(?m)^[ \t]*(?:import |from |(?:const|var|let) .{0,180}?require\().{0,250}")
_COMMENTS = re.compile(r"(?m)^[ \t]*(?:#|//)[^\n]*|/\*.*?(?:\*/|\Z)|<!--.*?(?:-->|\Z)", re.S)


def _dependencies(path, code, files, swift):
    if path.suffix == ".swift":
        for symbol in set(re.findall(r"\b[A-Z]\w{2,60}\b", code)):
            target = swift.get(symbol)
            if target:
                yield target, "symbol"
    elif path.suffix == ".py":
        for package, member, direct in _PY.findall(code):
            ref = direct or package
            target = Path()
            if ref.startswith("."):
                target = path.parent
                for _ in range(len(ref) - len(ref.lstrip(".")) - 1):
                    target = target.parent
            target = target / ref.lstrip(".").replace(".", "/")
            for candidate in ([target / member, target] if member else [target]):
                if not candidate.name:
                    continue
                match = candidate.with_suffix(".py")
                if match in files:
                    yield match, "import"
                    break
    elif path.suffix.lower() in (".html", ".htm", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".vue", ".svelte"):
        for ref in _JS.findall(code) + _SRC.findall(code):
            base = Path() if ref.startswith("/") else path.parent
            target = Path(posixpath.normpath((base / ref.lstrip("/")).as_posix()))
            for candidate in (target, Path(str(target) + ".ts"), Path(str(target) + ".tsx"),
                              Path(str(target) + ".js"), Path(str(target) + ".jsx"),
                              target / "index.ts", target / "index.tsx", target / "index.js"):
                if candidate in files:
                    yield candidate, "script" if path.suffix == ".html" else "import"
                    break


def inspect(root, en):
    sources, partial = _sources(root)
    groups, edges, tech, names = Counter(), Counter(), defaultdict(Counter), defaultdict(set)
    swift = {}
    files = {}
    for path, text in sources.items():
        code = _COMMENTS.sub("", text)
        if path.suffix == ".swift":
            for symbol in _SWIFT.findall(code):
                swift[symbol] = path if symbol not in swift else None
        files[path] = (_role(path, code), code)
    for path, (role, code) in files.items():
        groups[role] += 1
        tech[role][_LANGS[path.suffix[1:].lower()]] += 1
        if path.stem.lower() in _EXAMPLES:
            names[role].add(path.name)
        for target, kind in set(_dependencies(path, code, files, swift)):
            destination = files[target][0]
            if destination != role:
                edges[role, destination, kind] += 1
        imports = "\n".join(m.group(0) for m in _IMPORT.finditer(code))
        signals = re.sub(r"""(?m)(?<!\w)(?:r|f|b)?(["'])(?:\\.|[^"'\n\\])*\1""", '""', code)
        for capability, pattern in _CAPS.items():
            scope = imports if capability in ("databases", "models", "payment", "cloud") else signals
            if capability == "apple" and path.suffix not in (".m", ".swift"):
                continue
            if pattern.search(scope) or capability in ("sqlite", "disk") and pattern.search(imports):
                groups[capability] += 1
                edges[role, capability, "signal"] += 1
                tech[capability][_LANGS[path.suffix[1:].lower()]] += 1
    nodes = [dict(id=key, layer=row[0], name=row[1 + en], count=groups[key],
                  languages=list(tech[key]), examples=sorted(names[key])[:3])
             for key, row in _ROLES.items() if key in groups]
    links = [dict(src=a, dst=b, kind=k, count=n) for (a, b, k), n in sorted(edges.items())]
    return dict(nodes=nodes, links=links, files=len(files), partial=partial)


def render(snapshot, root, lang, redact):
    en = lang == "en"
    model = inspect(root, en)
    items = snapshot["items"]
    done = sum(t["status"] == "done" for t in items)
    active = sum(t["status"] == "active" for t in items)
    progress = f"{done}/{len(items)} done · {active} active" if en else f"完成 {done}/{len(items)} · 进行 {active}"
    title = redact(snapshot["project"], 60)
    data = json.dumps(model, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    template = Path(__file__).with_name("architecture.html").read_text(encoding="utf-8")
    return (template.replace("@@LANG@@", "en" if en else "zh-CN")
            .replace("@@MODEL@@", data).replace("@@PROGRESS@@", progress)
            .replace("@@TITLE@@", html.escape(title))).encode("utf-8")
