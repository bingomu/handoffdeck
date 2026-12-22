"""Render the task workflow with Archify and a separate, local system architecture."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import unicodedata

from board import Problem

STAGES = {"define": ("确定范围", "Scope"), "build": ("实现功能", "Build"),
          "verify": ("测试验收", "Verify"), "ship": ("版本交付", "Release")}
STATUS = {"active": ("进行中", "In progress"), "todo": ("待处理", "To do"),
          "later": ("暂缓", "Later"), "done": ("已完成", "Done")}


def _text(value, limit=64):
    # The diagram is portable. Leave paths, contacts, opaque credentials and markup out.
    value = re.sub(r"(?i)https?://\S+|[\w.+-]+@[\w.-]+|(?:/Users/|/home/|~/|[a-z]:\\)\S+"
                   r"|[a-z0-9_=-]{24,}|(?<![a-z0-9])(?:sk-|ghp_|bearer\s+)[\w-]+"
                   r"|(?:password|api[_-]?key|token|secret)\s*[:=]\s*\S+|\+?\d(?:[- ().]*\d){9,}", "…", value)
    value = " ".join(value.split())
    value = "".join(c for c in value if unicodedata.category(c)[0] != "C")
    value = value.translate(str.maketrans("<>&", "＜＞＆"))
    return value[:limit-1] + "…" if len(value) > limit else value or "…"


def _candidate(snapshot, kind, lang):
    en = lang == "en"
    rows = snapshot["items"]
    if not rows:
        raise Problem("请先添加待办。", 409, code="diagram_empty")
    title = "Task workflow" if en else "待办流程"
    meta = dict(title=_text(snapshot["project"], 36) + " · " + title,
                locale="en" if en else "zh-CN", output="diagram.html",
                quality_profile="showcase", legend=dict(mode="hidden"))
    cards = []
    diagram = dict(diagram_type=kind, meta=meta, cards=cards)

    def node(key, label, group, color="backend", icon="briefcase", **placement):
        active = sum(i["status"] == "active" for i in group)
        done = sum(i["status"] == "done" for i in group)
        progress = (f"{done}/{len(group)} done · {active} active" if en else
                    f"完成 {done}/{len(group)} · 进行 {active}")
        if not group:
            progress = "No tasks" if en else "暂无待办"
        ranked = sorted(group, key=lambda i: (("active", "todo", "later", "done").index(i["status"]),
                                               i["priority"] or "P3"))
        examples = [STATUS[t["status"]][en] + " · " + _text(t["title"]) for t in ranked[:5]]
        if examples:
            placement["explanation"] = "\n".join(examples)
        return dict(id=key, type=color, icon=icon, label=label, sublabel=progress, **placement)

    lanes = [dict(id="plan", label="Stages" if en else "推进环节")]
    nodes = [node("board", "All tasks" if en else "全部待办", rows, "frontend", "flag", lane="plan", col=0)]
    path, edges = ["board"], []
    for col, (key, names) in enumerate(STAGES.items(), 1):
        members = [t for t in rows if t["stage"] == key]
        main = [t for t in members if t["track"] == "main"]
        branch = [t for t in members if t["track"] == "branch"]
        detail = node(key, names[en], members, lane="plan", col=col)
        if members:
            detail["tag"] = f"{len(main)} main" if en else f"主干 {len(main)}"
        nodes.append(detail)
        edges.append({"id": "stage-" + key, "from": path[-1], "to": key, "variant": "emphasis"})
        path.append(key)
        if branch:
            nodes.append(node("extra-" + key, names[en] + (" branch" if en else "分支"),
                              branch, "messagebus", lane="extra", col=col))
            edges.append({"id": "split-" + key, "from": key, "to": "extra-" + key,
                          "variant": "dashed", "role": "branch"})
    missing = [t for t in rows if not t["stage"]]
    if missing:
        nodes.append(node("unsorted", "No stage" if en else "未分环节", missing, "security",
                          "waiting", lane="extra", col=0))
        edges.append({"id": "pending", "from": "board", "to": "unsorted",
                      "variant": "dashed", "role": "branch"})
    if len(nodes) > len(path):
        lanes.append(dict(id="extra", label="Side work" if en else "分支与待归类"))
    diagram.update(schema_version=2, lanes=lanes, mainPath=path, nodes=nodes, edges=edges)
    scope = ("Stages include branches. Arrows show the planning order, not task dependencies." if en
             else "各环节包含所属分支。箭头表示推进顺序，具体依赖以项目记录为准。")
    cards.append(dict(dot="cyan", title="Reading the map" if en else "读图说明", items=[scope]))
    for state, dot in [("active", "emerald"), ("todo", "amber")]:
        selected = [i for i in rows if i["status"] == state]
        if selected:
            cards.append(dict(dot=dot, title=f"{STATUS[state][en]} · {len(selected)}",
                              items=[_text(i["title"], 50) for i in selected[:3]]))
    return diagram


_TIMEOUT = 45
# A burst of iframe reloads must not spawn a second Chrome for the same view.
_SLOTS = [threading.Lock() for _ in range(32)]
_WORKERS = threading.BoundedSemaphore(2)


def _fingerprint(engine):
    """Detect in-place edits as well as version upgrades and installation changes."""
    digest = hashlib.sha256(os.fsencode(engine))
    sources = [engine / name for name in ("package.json", "skill-release.json")]
    for name in ("bin", "assets", "renderers", "schemas", "locales"):
        sources.extend(sorted((engine / name).rglob("*")))
    for path in sources:
        if path.is_file() and not path.is_symlink():
            stat = path.stat()
            digest.update(os.fsencode(path.relative_to(engine)))
            digest.update(f":{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}\n".encode())
    return digest.digest()


def _finalize(node, engine, directory, kind, candidate):
    (directory / "candidate.json").write_bytes(candidate)
    # No project cwd, credentials, user browser profile, inherited Node options or remote update checks.
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "ProgramFiles", "ProgramFiles(x86)")
           if k in os.environ}
    env["PATH"] = os.path.dirname(node) + os.pathsep + env.get("PATH", os.defpath)
    env.update(HOME=str(directory), USERPROFILE=str(directory), TMPDIR=str(directory),
               TEMP=str(directory), TMP=str(directory), ARCHIFY_UPDATE_CHECK_DISABLED="1")
    cmd = [node, str(engine / "bin/archify.mjs"), "finalize", kind, "candidate.json",
           "diagram.html", "--quality", "showcase", "--json"]
    with subprocess.Popen(cmd, cwd=directory, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=True) as process:
        try:
            output, _ = process.communicate(timeout=_TIMEOUT)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            raise Problem("图表生成超时，请稍后重试。", 504, code="diagram_timeout") from None
        if process.returncode:
            raise Problem("Archify 未能完成图表验证，请检查 Node 和本机浏览器。", 503, code="diagram_failed")
    receipt = json.loads(output)
    artifact = directory / "diagram.html"
    if (not isinstance(receipt, dict) or receipt.get("ok") is not True or receipt.get("type") != kind
            or not all(receipt["gates"].get(gate) == "pass" for gate in ("validate", "deliver", "check", "browser-check"))
            or artifact.is_symlink() or not artifact.is_file()):
        raise Problem("图表未通过完整检查。", 503, code="diagram_failed")
    data = artifact.read_bytes()
    if not data or hashlib.sha256(data).hexdigest() != receipt["artifact"]["sha256"]:
        raise Problem("图表内容与校验结果不符。", 503, code="diagram_failed")
    return data


def _cached_render(snapshot, kind, lang, engine, cache_dir, node):
    candidate = json.dumps(_candidate(snapshot, kind, lang), ensure_ascii=False).encode()
    project = hashlib.sha256(snapshot["instance"].encode()).hexdigest()
    if cache_dir.is_symlink():
        raise OSError
    cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = cache_dir / project
    if root.is_symlink():
        raise OSError
    root.mkdir(mode=0o700, exist_ok=True)
    slot = root / (kind + "-" + lang + ".cache")
    lock = _SLOTS[hash(slot) % len(_SLOTS)]
    if not lock.acquire(timeout=_TIMEOUT + 5):
        raise Problem("此视图仍在生成。", 503, code="diagram_busy")
    try:
        # Bind the cache to the complete task revision even when only sample titles fit.
        revision = json.dumps([(t["id"], t["version"]) for t in snapshot["items"]]).encode()
        engine_id = _fingerprint(engine)
        key = hashlib.sha256(project.encode() + engine_id + revision + candidate).digest()
        if slot.is_file() and not slot.is_symlink() and slot.stat().st_nlink == 1:
            cached = slot.read_bytes()
            if cached[:32] == key and cached[32:64] == hashlib.sha256(cached[64:]).digest():
                return cached[64:]
        if not _WORKERS.acquire(timeout=3):
            raise Problem("有其他图表正在生成，请稍后再试。", 503, code="diagram_busy")
        try:
            with tempfile.TemporaryDirectory(dir=root) as temporary:
                directory = Path(temporary).resolve()
                data = _finalize(node, engine, directory, kind, candidate)
                if engine_id != _fingerprint(engine):
                    raise Problem("Archify 已变更，请重新生成。", 409, code="diagram_failed")
                # One atomic, replaceable private cache per project, mode and language.
                staged = directory / "result.cache"
                staged.touch(mode=0o600, exist_ok=False)
                staged.write_bytes(key + hashlib.sha256(data).digest() + data)
                os.replace(staged, slot)
                return data
        finally:
            _WORKERS.release()
    finally:
        lock.release()


def render(snapshot, kind, lang, engine, cache_dir, *, root=None):
    """Return a self-contained snapshot. Only the server may supply the source root."""
    if kind not in ("architecture", "workflow") or lang not in ("en", "zh"):
        raise Problem("图表类型或语言无效。", 400, code="diagram_invalid")
    if kind == "architecture":
        from scripts import architecture
        try:
            return architecture.render(snapshot, root, lang, _text)
        except (OSError, ValueError, TypeError, KeyError):
            raise Problem("无法生成项目架构图。", 503, code="diagram_failed") from None
    node = shutil.which("node")
    if not node and sys.platform == "darwin":
        # Finder launchers can lack the interactive shell's package-manager PATH.
        node = shutil.which("node", path="/opt/homebrew/bin:/usr/local/bin")
    if not node or not engine or not (Path(engine) / "bin/archify.mjs").is_file():
        raise Problem("未找到本机 Archify 或 Node。", 503, code="diagram_unavailable")
    try:
        return _cached_render(snapshot, kind, lang, Path(engine).resolve(), Path(cache_dir), node)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        raise Problem("无法生成本机图表，请核对项目和 Archify 安装。", 503, code="diagram_failed") from None
