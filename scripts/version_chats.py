"""Extract scoped, local handoff evidence from final Codex replies, never from requests."""
from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from urllib.parse import unquote

from scripts import creation_sources as cs, project_library as library, version_sources
from scripts.creation import digest

_VERSION = re.compile(
    r"(?<![a-z0-9.])v?(\d{1,2}\.\d{1,3}\.\d{1,3}(?:-(?:rc|alpha|beta|demo|preview)(?:[.-]?\d+)?)?)"
    r"(?![a-z0-9]|-(?!arm|x64)|\.\d)", re.I)
_LINK = re.compile(r"\]\(\s*(?:<(/[^<>\n]{1,1024})>|(/[^\s()<>]{1,1024}))\s*\)")
_ACTUAL = re.compile(
    r"(?:已(?:经)?(?:成功|全部|正式|重新|在本机)?(?:完成|做[好完]|交付|安装|更新|升级|上线|启用|加入|"
    r"实现|打包|发布|改好|修复|启动|打开|就绪|生成)|已经可以|做好了|更新[到至]|升级[到至]|"
    r"可以(?:完整|直接)试玩|重新试玩修复版|(?:completed|delivered|shipped|implemented|built|installed|released)\b)", re.I)
_IGNORE = re.compile(
    r"未(?:完成|能|修复|安装|发布|实现|启动|验证|测试|更新|打包|上线)|不(?:会|能|打算)|"
    r"待(?:办|确认|审核|测试|实现|发布|开发|验证|上线)|建议|预计|准备|可能|计划|"
    r"之后再|如果|后续|接下来|下一步|以后再|可以考虑|供参考|暂缓|打算|尚未|暂未|待定|未通过|"
    r"即将|准备好后|将(?:要|会|来|更新|升级|发布|支持|在)|打算|预计|打个比方|假设|示例版本|预期|暂不|"
    r"(?:没有|还没|无法|并非|只是|仅是|仍需)|失败|[?？]|\b(?:not|todo|pending|failed|will|plan|proposal|could|should|would|might)\b", re.I)
_DEPENDENCY = re.compile(
    r"Archify|macOS|SDK|Skill|Codex|依赖|插件|工具链|运行环境|库版本|版本要求|开发工具|第三方|(?:node|python|chrome|xcode|npm|android|ios)\b", re.I)
_PRIVATE = re.compile(
    r"〔地址省略〕|[/\\@<>|`]|https?:|(?:[a-z0-9-]+\.)+(?:com|net|org|cn|io|app|dev)\b|"
    r"[a-z0-9_-]{28,}|(?:\d[ -]?){10,}|"
    r"secret|credential|username|cookie|keychain|login|address|passphrase|api.?key|token|"
    r"私钥|帐号|账号|地址|手机号|密码|卡密|密钥|口令|凭据|激活码|邮箱|收款|银行卡|交易号|身份证|验证码|联系方式|电话", re.I)
_CHECK = re.compile(
    r"测试|检查|校验|验证|自测|实测|验收|回归|通过 \d|下载|打开新版|直接打开|点击打开|已安装|"
    r"已发布|已上线|已部署|已交付|[0-9]+ 项|版本号|提交记录|[￥¥$]|额度|费用|GitHub|"
    r"已(?:经)?打开|你当前|当前页面|已在右侧|已在左侧|已请求|已切换到|刷新|重新打开|需要你|还需|你可以|你只|我已|我可以|我建议|按你|现在可以正式|待办|"
    r"支付|购买同一|付款|交易|到账|发码|销售|买家|上线|生产环境|部署|发布到|付费|定价|"
    r"^我|^你现在|下一版|判断错了|本机新版|已停在|原画布打开|^可以直接试|可以直接体验|"
    r"^(?:这次改了什么|这版主要改了什么|重新分析的结论|现在的工作方式|数据来源|这次重点.+个(?:体验|问题)|已有的\s*\d+\s*组)|"
    r"本次已完成本地 Git 版本归档|^可以直接玩$|^这次严格按照你|^真实背景效果由你|^本次新增\s*\d+\s*条|"
    r"真实项目报告|^之前|^目前已经|切换到了|本次采用.*发布|两个问题都|独立模拟|可以直接挑|"
    r"我特意|浏览器的安全|已确认|刚才|不代表|已成功发布|正式发布|发布了|向外发布|我保留|"
    r"应该|要不要|准备好|等到|你需要|要求|已获|都找到了|[一二三四五六七八九]个方面|只需要|授权|营销|发给|"
    r"可直接试玩|直接试玩|可以试玩|本次保留现有|是否|反馈|截图|可继续|从未|不会自动花费|就绪后|\btests?\b", re.I)
_KINDS = (
    ("fixed", re.compile(r"修复|修正|改正|纠正|解决了.{1,30}(?:问题|错误)|不再(?:会|误|重复|丢失|导致|出现|崩溃)|修好|\bfix(?:ed|es)?\b", re.I)),
    ("added", re.compile(r"新增|(?<!最近)加入|(?<!不再)(?:增加|支持|添加|补充|允许|引入|提供)|上线了|\b(?:add(?:ed)?|introduc(?:e|ed)|support(?:s|ed)?)\b", re.I)),
    ("improved", re.compile(r"优化|调整|不再|改[为成进]|重做|改[善版]|移除|取消|简化|更新了|统一|改[好动]了|"
                            r"增强|强化|替换|改写|缩[短小]|扩大|合并|区分|默认|重新|"
                            r"\b(?:improv|updat|enhanc|simplifi|chang|remov)(?:ed|e)\b", re.I)),
    ("other", re.compile(r"现在|已[经可]|本次|这[版次]|可以|能够|自动|可直接|即可|可选|会显示|直接展示|\bnow\b", re.I)),
)


def _file_names(text):
    """Only local, explicit delivery links. Do not follow them or keep paths."""
    result = []
    for match in _LINK.finditer(text):
        raw = unquote((match[1] or match[2]).split("#")[0].split("?")[0])
        name = Path(raw).name
        if (raw.startswith("//") or not 2 < len(name) <= 180 or not library._allowed(name)
                or Path(name).suffix.lower() not in library.EXTENSIONS
                or cs._SENSITIVE.search(name) or name in result):
            continue
        result.append(name)
        if len(result) >= 40:
            break
    return result


def _delivery(text):
    """Require a completed handoff close to the number, not a future or earlier version."""
    found = {}
    plain = re.sub(r"[*`]", "", text)
    for match in _VERSION.finditer(plain):
        start, end = match.span()
        before = re.split(r"[。!！?？\n;；]", plain[max(0, start-52):start])[-1]
        after = re.split(r"[。!！?？\n;；]", plain[end:end+46])[0]
        nearby = before + match[0] + re.split(r"[,，](?:暂未加入|未包含)", after)[0]
        if (_IGNORE.search(nearby) or _DEPENDENCY.search(nearby) or
                re.search(r"(?:从|基于|旧版|原版|(?:from|previous)\s+)\s*$", before, re.I)):
            continue
        # Do not attach a delivery claim to a different version further along the line.
        left = list(_VERSION.finditer(before))
        right = _VERSION.search(after)
        prefix = before[left[-1].end():] if left else before
        suffix = after[:right.start()] if right else after
        linked_demo = ("试玩" in suffix and "打开" in prefix and
                       re.search(r"已经改好了[。!！]?", plain[max(0, start-50):start]))
        if not linked_demo and not _ACTUAL.search(prefix + " " + suffix):
            continue
        code = match[1].lower()
        found[code] = found.get(code, False) or match[0].lower().startswith("v")
    if len(found) == 1:
        return next(iter(found.items()))
    return None


def _changes(text):
    """Retain individual short result clauses, excluding instructions and validation claims."""
    picked = []
    block = skip_section = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            block = not block
            continue
        if block or line.lstrip().startswith((">", "!", "<")):
            continue
        if (line.lstrip().startswith("#") or line.rstrip().rstrip("*").endswith((":", "：")) or
                re.search(r"^(?:下一步|后续|未完成|待确认|建议|计划|next steps)", line.strip("* "), re.I)):
            skip_section = bool(re.search(
                r"定价|复测|实测结果|验证结果|自动化测试|下一步|建议|还需要|后续|待办|计划|费用|"
                r"已知问题|未完成|未实现|未验证|未测试|尚未|仍需|未上线|限制|待确认|风险|剩余|to.?do|next steps|future|planned", line, re.I))
        if skip_section:
            continue
        if line.strip().startswith("|"):
            # Retain a short feature/value pair, never a cost or test matrix.
            cells = [c.strip() for c in line.strip(" |").split("|")]
            if (len(cells) != 2 or not cells[0] or not cells[1] or len(cells[0]) > 18 or
                    cells[0] in ("操作", "内容", "名称", "项目", "功能", "类型", "玩家操作")):
                continue
            line = "：".join(cells)
        line = re.sub(r"^(?:[ #•*-]+|\d+[.)、]\s*|[一二三四五六七八九]、)+", "", line.strip())
        line = re.sub(r"\*{1,2}", "", line)
        for value in re.split(r"[。！!；;\n]|(?<=\.)\s+", line):
            value = " ".join(value.split()).strip(" .，,。")
            if not value:
                continue
            if _VERSION.search(value):
                if _IGNORE.search(value):
                    continue
                value = re.sub(r"^.*?[,，]", "", value, count=1)
            if (not 4 <= len(value) <= 98 or _VERSION.search(value)
                    or re.fullmatch(r"(?:已经?|都已)?(?:改好|改动|做好|修复|优化|调整|完成|更新)了?", value)
                    or _IGNORE.search(value) or _PRIVATE.search(value) or _CHECK.search(value)
                    or version_sources.NOISE.search(value) or not version_sources._safe(value)
                    or value.endswith(("：", ":"))):
                continue
            kind = next((key for key, rule in _KINDS if rule.search(value)), None)
            if kind and (kind, value) not in picked:
                picked.append((kind, value))
                if len(picked) >= 10:
                    break
        if len(picked) >= 10:
            break
    # Prefer concrete changes to context and commentary.
    return [dict(kind=kind, text=value) for kind, value in sorted(picked, key=lambda r: r[0] == "other")[:5]]


def _extract(items, known, deferred):
    answers = []
    for item in items:
        if item["role"] != "assistant":
            continue
        evidence = _delivery(item["text"])
        if not evidence:
            continue
        code, explicit = evidence
        # Installation reports can describe a different product with the same version.
        if re.search(r"^.{0,45}已(?:经)?安装", item["text"]):
            continue
        if code not in known and not explicit:
            deferred.add(code)
            continue
        day = str(datetime.fromisoformat(item["at"].replace("Z", "+00:00")).astimezone().date())
        files = [f for f in item.get("files", [])
                 if not _VERSION.search(f) or _VERSION.search(f)[1].lower() == code]
        changes = _changes(item["text"])
        if files or changes or explicit:
            answers.append(dict(code=code, explicit=explicit, date=day, changes=changes, files=files))
    return answers


def _index(board, links, coverage):
    root = str(board.folder.parent)
    pairs = cs._threads(root)
    bound = defaultdict(set)
    for directory, ident, segment in links:
        path = Path(directory)
        if (not path.is_absolute() or path.resolve() != path or not cs._ID.fullmatch(ident)
                or segment and not cs._ID.fullmatch(segment)):
            raise ValueError
        matches = [(t, f) for t, f in cs._threads(path, bound=True) if t == ident]
        if not matches:
            coverage["errors"] += 1
            continue
        pairs.extend(matches)
        bound[ident].add((str(path), segment))
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
    paths = cs._segments(home, pairs, coverage)
    for thread, parts in paths.items():
        seen = set()
        for path in sorted(parts):
            segment = path.name.split(".jsonl")[0][-36:]
            if segment in seen:
                continue
            directory = root
            if thread in bound:
                dirs = {d for d, s in bound[thread] if not s or s == segment}
                if len(dirs) != 1:
                    continue
                directory = next(iter(dirs))
            seen.add(segment)
            yield thread, path, directory, thread in bound


def _combine(versions, evidence):
    aliases = defaultdict(set)
    for version in versions:
        name = version["name"]
        code = version_sources.token(name)
        if code:
            aliases[code].add(name)
    results = {}
    for answer in sorted(evidence, key=lambda a: a["date"]):
        code = answer["code"]
        names = aliases.get(code, set())
        if len(names) > 1:
            # A generic version cannot resolve two independently numbered components.
            continue
        if not names and not answer["explicit"]:
            continue
        name = next(iter(names), "v" + code)
        row = results.setdefault((name, answer["date"]),
                                 dict(name=name, date=answer["date"], sources=[], changes=[], files=[]))
        source = "Codex · " + answer["date"]
        if source not in row["sources"]:
            row["sources"].append(source)
        for change in answer["changes"]:
            if not any(c["text"] == change["text"] for c in row["changes"]) and len(row["changes"]) < 8:
                row["changes"].append(dict(change, source=source))
        row["files"].extend(f for f in answer["files"] if f not in row["files"])
    return list(results.values())


def collect(board, links, versions, previous=None):
    """Rescan only changed segments. The private cache stores sanitized evidence, not whole replies."""
    coverage = dict(errors=0, skipped=0, truncated=0)
    cache = {}
    previous = previous or {}
    evidence = []
    known = {version_sources.token(row["name"]) for row in versions}
    try:
        for thread, path, directory, bound in _index(board, links, coverage):
            try:
                stat = path.stat()
                key = digest(json.dumps([7, board.expect_instance, directory, thread, bound, str(path),
                                         stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_ctime_ns,
                                         time.tzname, time.timezone]))
                saved = previous.get(key)
                before = coverage.copy()
                # A previously unnumbered handoff can acquire independent evidence
                # when its tag or release notes arrive. Only revisit relevant logs.
                if saved is None or known.intersection(saved["deferred"]):
                    deferred = set()
                    items = cs._scan(thread, path, directory, coverage, bound=bound, file_names=_file_names)
                    rows = _extract(items, known, deferred)
                    saved = dict(rows=rows, deferred=sorted(deferred))
                evidence.extend(saved["rows"])
                if before["errors"] == coverage["errors"] and before["truncated"] == coverage["truncated"]:
                    cache[key] = saved
            except (OSError, ValueError, TypeError, RuntimeError, OverflowError, subprocess.SubprocessError):
                coverage["errors"] += 1
    except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
        coverage["errors"] += 1
    return _combine(versions, evidence), cache, bool(coverage["errors"] or coverage["truncated"])
