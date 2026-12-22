"""Local version evidence from release notes, manifests and the actual Git ancestry.

Return short, attributable change descriptions. No release status, code execution,
model requests, arbitrary README excerpts, absolute paths or raw diffs.
"""
from collections import defaultdict
from datetime import date
from pathlib import Path
import re

from scripts import creation, project_library as library

OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
NUMBER = r"\d{1,6}(?:\.\d{1,6}){1,3}(?:-[a-z][a-z0-9.-]{0,39})?(?:\+[a-z0-9.-]{1,32})?"
TAIL = re.compile(r"(?:^|[-_/])v?(" + NUMBER + r")$", re.I | re.ASCII)
DOC_VERSION = re.compile(r"(?<![\w.+/-])v?(" + NUMBER + r")(?![\w.+/-])", re.I | re.ASCII)
DAY = re.compile(r"\b(?:19|20)\d\d-\d\d-\d\d\b", re.ASCII)
HEADER = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.{1,220})$")
LOG_NAMES = ("CHANGELOG.md", "RELEASE.md")
PRIVATE = re.compile(
    r"(?i)://|(?:^|\s)(?:www\.|~/)|/(?:Users|home|tmp|var|private)/|[a-z]:[\\/]|"
    r"[\w.+-]+@[\w.-]+|(?:\+?\d[\s()-]*){10,}|\b[0-9a-z_-]{28,}\b|"
    r"\b(?:Authorization|password|passwd|secret|credential|token|cookie|api[ _-]?key|"
    r"client[ _-]?id|private[ _-]?key|bearer|sk-[\w-]+)\b|"
    r"密钥|私钥|口令|密码|凭据|身份证|银行卡|卡密|激活码|令牌|验证码|手机号|"
    r"[<>\\\x00-\x1f\x7f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")
NOISE = re.compile(
    r"(?i)^(?:待(?:办|做|开发|验证|确认|上线)|计划|接下来|下一步|建议|将(?:会|要|在)|尚未|"
    r"未(?:发布|上线|开启|完成|改动|启用)|需要|历史构建|回退|回滚|运行 |使用 `|"
    r"(?:todo|planned|wip|bump|merge|revert|rollback|how to|run|chore\(release\))\b)|"
    r"(?i:上传前|生产部署|上传未部署|部署成功|已发布到|上线成功|正式发布于|确认发布|发布成功|"
    r"(?:部署|切换|发布|上传)到生产|已上线|已部署|已上架|已获批|"
    r"对话存证|Wrangler|CSRF|TLS 会话|域名 .*通过|项(?:测试|检查)?(?:全部)?通过|"
    r"\b(?:passed|passing|tests? pass|production release|production deployment)\b|"
    r"ignore (?:previous|prior)|system prompt|忽略(?:此前|以上|之前|先前).*指令)")
KINDS = [
    ("fixed", re.compile(r"(?i)\b(?:fix(?:ed|es)?|bugfix|repair|resolve[ds]? (?:an? )?(?:bug|issue|crash))\b|"
                         r"修复|修正|修补|纠正|校正|解决|消除|不再(?:会|错误|误|重复|丢失|导致|出现|崩溃)|避免(?:重复|丢失|误)")),
    ("improved", re.compile(r"(?i)\b(?:perf|improve[ds]?|refactor|optimi[sz]e[ds]?|enhance[ds]?|"
                            r"update[ds]?|change[ds]?|adjust|remove[ds]?|simplify|align|restore|keep|redesign)\b|"
                            r"优化|改进|不再|改为|改成|改版|调整|重构|提升|减少|统一|加强|增强|简化|切换为|"
                            r"取消|移除|去掉|保留|恢复|更新|修改|重做|改写|重绘|改用|完善|适配|精简|重排|兼容|更换|区分")),
    ("added", re.compile(r"(?i)\b(?:feat|feature|added|add|allow|enable|support|introduce|implement|build|"
                         r"create|offer|provide|deliver|show|render|play|host|include)\b|"
                         r"新增|新建|加入|增加|添加|接入|接通|接续|引入|建立|支持|允许|提供|实现|"
                         r"补充|补齐|启用|完成|创建|搭建|加入|绘制|串联|接上|可以|可在|可用|可选|开放|首次|^让|^为.+?增加")),
]
GROUPS = {"新增": "added", "优化": "improved", "修复": "fixed", "added": "added",
          "changed": "improved", "improved": "improved", "fixed": "fixed", "removed": "improved"}


def token(name):
    """Keep prereleases distinct. Component namespaces stay in the original name."""
    if isinstance(name, str) and len(name) <= 180:
        match = TAIL.search(name)
        if match:
            return match[1].lower()
    return ""


def _safe(text):
    return (isinstance(text, str) and not creation.SECRET.search(text)
            and not PRIVATE.search(text) and text.isprintable())


def _day(raw):
    try:
        result = date.fromisoformat(raw)
        return raw if result <= date.today() else ""
    except (TypeError, ValueError):
        return ""


def documents(snapshot):
    """Only recognized release documents and direct siblings of component manifests."""
    paths = list(LOG_NAMES)
    for row in snapshot.get("changelog", []):
        path = Path(row["path"])
        if len(path.parts) == 1 and path.name == "README.md":
            paths.append(path.name)
        elif (len(path.parts) == 2 and path.name in LOG_NAMES
              and path.parts[0].lower() in ("docs", "review-site")):
            paths.append(row["path"])
    for row in snapshot.get("manifests", []):
        path = Path(row["path"])
        if (len(path.parts) == 2 and path.name in ("package.json", "Info.plist")
                and library._allowed(path.parts[0]) and path.parts[0].lower() not in library.SKIP):
            paths.extend(str(path.parent / name) for name in LOG_NAMES)
    return list(dict.fromkeys(paths))


def _heading(text, readme):
    matches = DOC_VERSION.findall(text)
    if len(matches) != 1:
        return ""
    code = matches[0]
    if (readme and not re.search(r"\bv" + re.escape(code), text, re.I | re.ASCII)
            or re.match(r"^\d+\.\d+\.\d+\.\d+$", code)
            or code.count('.') < 2 and not text.lower().startswith(('v'+code, code))
            or not _safe(text.replace("\u3000", " "))
            or re.search(r"(?i)\b(?:archify|node|python|cli tools|dependencies|requires)\b", text)):
        return ""
    return code.lower()


def _change(raw, source, group=""):
    if not raw or len(raw) > 460:
        return None
    text = raw.strip().replace("\u3000", " ")
    if not _safe(text) or NOISE.search(text):
        return None
    if re.search(r"(?i)^(?:record|document|verify|update|prepare) .*(?:production|deploy|rollback|recovery|DNS|release|QA)|"
                 r"^记录.*(?:本机|验收|生产|回退|恢复)|^更新本机启动器|^接力板 [\d.]+ .*(?:启动器|包版本)|"
                 r"^(\d{1,2}:\d{2} )|^检查|^验证|^回归|^([A-Z]\w* )?公网|^WebKit |^Chrome |"
                 r"^(?:本地应用类型检查|当前网络|验收的|复验|历史资料)|[0-9]+ (?:项|个用例|档|轮).*通过|"
                 r"(?:^|\s)(?:npm|node|python3|bash|sh|git) |`(?:node|npm|python3|bash|git) |"
                 r"(?:^|\s)[|#]|(?:^|\s)~[/\\]|\b(?:archify|handoffdeck)\b.*\d+\.\d+|同步.*接力板", text):
        return None
    # Restrict Markdown to short visible text. Do not expose destinations or inline commands.
    text = re.sub(r"!?\[([^]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"`[^`]*`|\*\*|__", "", text)
    text = re.sub(r"\s+", " ", text).strip(" 。·-")
    if len(text) > 145:
        parts = re.split(r"(?<=[。！？])|(?<=[.!?])\s", text)
        text = parts[0].strip()
    if not 4 <= len(text) <= 180 or not re.search(r"[\u3400-\u9fff]|[A-Za-z]{3}", text):
        return None
    if re.fullmatch(r"(?i)(?:release |version |版本|发布|更新至|升级至)?v?" + NUMBER, text):
        return None
    if re.search(r"(?i)^(?:docs|tests?|chore|ci)\b|^归档|^整理.+验收|^核验|^验收|^更新本机启动器|^\d+:\d+ ", text):
        kind = "other"
    else:
        hits = [(match.start(), key) for key, pattern in KINDS if (match := pattern.search(text))]
        kind = group or ("fixed" if any(key == "fixed" for _, key in hits)
                         else min(hits)[1] if hits else "other")
    text = re.sub(r"(?i)^(?:feat|fix|perf|refactor|chore|docs|test|build)(?:\([^)]*\))?!?:\s*", "", text)
    return dict(kind=kind, text=text, source=source) if text else None


def _sections(root, path):
    """Stop at the next peer heading, including unnumbered future work."""
    try:
        file = root / path
        if file.parent != root and any((file.parent / x).exists() for x in library._NESTED):
            return []
        lines = library._read_small(file).decode("utf-8-sig").splitlines()
    except (OSError, RuntimeError, UnicodeError):
        return []
    result = []
    current = None
    group, fence = "", ""
    for i, line in enumerate(lines, 1):
        trimmed = line.strip()
        mark = trimmed[:3]
        if mark in ("```", "~~~") and (not fence or mark == fence):
            fence = "" if fence else mark
            continue
        if fence or not trimmed:
            continue
        heading = HEADER.fullmatch(line)
        source = f"{path}:{i}"
        if heading:
            level = len(heading[1])
            title = heading[2].strip()
            version = _heading(title, path == "README.md") if level <= 3 else ""
            group = GROUPS.get(title.lower(), "")
            if version:
                match = DAY.search(title)
                current = dict(version=version, path=path, level=level, source=source,
                               date=_day(match[0]) if match else "", changes=[])
                if len(result) >= library.MAX_TAGS:
                    break
                if path.endswith("RELEASE.md") or path == "README.md":
                    topic = DAY.sub("", DOC_VERSION.sub("", title)).strip(" []·：:—-")
                    caption = _change(topic, source)
                    if caption:
                        current["changes"].append(caption)
                result.append(current)
            elif current and (level <= current["level"] or not group):
                current = None
            continue
        if not current or len(current["changes"]) >= 12 or line.startswith(("    ", "\t")):
            continue
        line = re.sub(r"^(?:[-*+]|\d+[.)、])\s+", "", trimmed)
        if path == "README.md" and line.startswith("["):
            continue
        if path != "README.md" and line == trimmed and not any(p.search(line) for _, p in KINDS):
            continue
        change = _change(line, source, group)
        if change:
            current["changes"].append(change)
    return result


def _introduced(root, tip, path, versions):
    """A commit adding a single version header can date a log-only milestone.

    Ignore bulk imports, historical rewrites, reintroductions and headings that
    already have tag evidence. Never use today's HEAD as a historical snapshot.
    """
    if not versions or not OID.fullmatch(tip):
        return {}
    lines = creation.git(root, "log", "--no-show-signature", "--no-notes", "--no-ext-diff",
                         "--no-color", "--no-textconv", "--no-renames", "--diff-filter=AM",
                         "--format=%H%x00%ct", "-n", "500", "-U0", "-p", tip, "--", path)
    candidates = defaultdict(set)
    headers = defaultdict(set)
    removed = set()
    oid = stamp = ""
    for line in lines:
        if "\0" in line:
            oid, stamp = line.split("\0", 1)
            continue
        if line[:1] not in ("+", "-") or not OID.fullmatch(oid) or not stamp.isdigit():
            continue
        heading = HEADER.fullmatch(line[1:])
        if heading:
            version = _heading(heading[2].strip(), path == "README.md")
            if version and line.startswith("-"):
                removed.add(version)
            elif version:
                headers[oid].add(version)
                candidates[version].add((oid, library._day(stamp)))
    found = {}
    for version in versions - removed:
        if len(candidates[version]) == 1:
            oid, day = next(iter(candidates[version]))
            if len(headers[oid]) == 1:
                found[version] = (oid, day)
    return found


def _subjects(root, rows):
    """Propagate ownership to ancestors, stopping at earlier release boundaries.

    Do not assign a shared ancestor to unrelated branches or trust dates to
    establish lineage. Mixed component histories retain direct evidence only.
    """
    targets = defaultdict(list)
    for row in rows:
        if row["commit"] and OID.fullmatch(row["commit"]):
            targets[row["commit"]].append(row)
    if not targets:
        return
    families = {row["name"][:-len(token(row["name"]))].lower() for row in rows if row["commit"]}
    mixed = len(families) > 1
    lines = creation.git(root, "log", "--no-show-signature", "--no-notes", "--topo-order",
                         "--format=%H%x00%P%x00%s", "-n", "4096",
                         *(["--name-only", "--no-renames"] if mixed else []), *targets, "--")
    matches = defaultdict(set)
    for row in rows:
        for source in row["sources"]:
            if "/" in source:
                matches[row["commit"]].add(source.split("/")[0])
    owners = defaultdict(set)
    graph, touched = [], defaultdict(set)
    for line in lines:
        fields = line.split("\0")
        if len(fields) == 3 and OID.fullmatch(fields[0]):
            graph.append(fields)
        elif mixed and graph and "/" in line:
            touched[graph[-1][0]].add(line.lstrip('"').split("/", 1)[0])
    for oid, parents, subject in graph:
        own = {oid} if oid in targets else owners.pop(oid, set())
        if len(own) == 1:
            version = next(iter(own))
            scoped = not mixed or oid in targets or touched[oid] & matches[version]
            change = _change(subject, "Git · " + oid[:9]) if scoped else None
            if change:
                for row in targets[version]:
                    if len(row["changes"]) < 32:
                        row["changes"].append(change)
        for parent in parents.split():
            owners[parent].update(own)


def _sort(row):
    number = token(row["name"])
    main = re.split(r"[-+]", number)[0]
    key = tuple(int(n) for n in main.split("."))
    suffix = number[len(main):]
    return (row["date"], key, not suffix, re.sub(r"\d+", lambda m: m[0].zfill(8), suffix))


def _component(path):
    parent = Path(path).parent
    return Path(".") if parent.name.lower() in ("packaging", "scripts", "native", "docs") else parent


def collect(board, snapshot):
    root = board.folder.parent
    versions = {}
    aliases = defaultdict(list)

    def add(name, source, day="", commit=""):
        key = name.casefold()
        if key not in versions:
            versions[key] = dict(name=name, date=day, commit=commit, sources=[], changes=[])
            aliases[token(name)].append(versions[key])
        row = versions[key]
        if source not in row["sources"]:
            row["sources"].append(source)
        return row

    for tag in snapshot.get("tags", []):
        name = tag["name"]
        if (not token(name) or not OID.fullmatch(tag["commit"]) or not _safe(name)
                or re.match(r"(?i)(?:backup|snapshot-backup|archive|tmp|test|wip|vendor|deps)[-_/]", name)):
            continue
        add(name, "Git · " + tag["commit"][:9], _day(tag.get("date")), tag["commit"])

    paths = documents(snapshot)
    docs = {p: _sections(root, p) for p in paths}
    for path, sections in docs.items():
        for section in sections:
            code = section["version"]
            if code.count(".") == 1 and not aliases[code] and len(aliases[code + ".0"]) == 1:
                section["version"] = code + ".0"
    components = defaultdict(set)
    for path, sections in docs.items():
        for section in sections:
            components[section["version"]].add(_component(path))
    for entry in snapshot.get("manifests", []):
        components[token(entry["name"])].add(_component(entry["path"]))

    def match(code, path, source):
        parent = _component(path)
        possible = aliases[code]
        if len(possible) == 1 and (len(components[code]) == 1 or parent == Path(".")):
            row = possible[0]
            if source not in row["sources"]:
                row["sources"].append(source)
            return row
        prefix = ""
        if parent != Path("."):
            if len(components[code]) > 1:
                prefix = parent.name + "-"
            elif not path.endswith("RELEASE.md") and any(t["name"].lower().startswith("app-v") for t in versions.values()):
                prefix = "app-"
        return add(prefix + "v" + code, source)

    for path, sections in docs.items():
        needs = {s["version"] for s in sections if not aliases[s["version"]]}
        introduced = _introduced(root, snapshot.get("head", ""), path, needs)
        for section in sections:
            code = section["version"]
            row = match(code, path, section["source"])
            commit, day = introduced.get(code, ("", ""))
            if commit and not row["commit"]:
                row["commit"] = commit
                row["sources"].append("Git · " + commit[:9])
            if not row["date"]:
                row["date"] = section["date"] or day
            row["changes"].extend(section["changes"])

    for manifest in snapshot.get("manifests", []):
        code = token(manifest["name"])
        path = manifest["path"]
        if code and _safe(path) and _safe(code):
            match(code, path, path)
    _subjects(root, versions.values())
    for row in versions.values():
        changes = {}
        for change in row["changes"]:
            key = re.sub(r"\W+", "", change["text"].casefold())
            if key:
                changes.setdefault(key, change)
        row["changes"] = sorted(changes.values(), key=lambda c: c["kind"] == "other")[:12]
    return sorted(versions.values(), key=_sort, reverse=True)
