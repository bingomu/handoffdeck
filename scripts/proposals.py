"""Generate private, reviewable proposals and prefill new, untouched boards."""
from concurrent.futures import ThreadPoolExecutor
import os
import re
import sqlite3
import stat

from board import Problem, check_profile, check_version, empty_profile
from scripts.assist import available
from scripts.brief import suggest

# Keep batch connections responsive and use one local model at a time.
_jobs = ThreadPoolExecutor(max_workers=1)


def _readme(board, snapshot, home, lang):
    """Use a short, local product description only when a board has no other context."""
    if snapshot["demo"] or snapshot["profile"]["summary"].strip() or snapshot["items"] or not available(home):
        return ""
    if not hasattr(os, "O_NOFOLLOW"):
        return ""
    root = board.folder.parent
    names = ("README.zh-CN.md", "README.md")
    for name in names if lang == "zh" else reversed(names):
        try:
            path = root / name
            if not path.is_file() or path.resolve() != path:
                continue
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as file:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    continue
                text = file.read(6144).decode("utf-8-sig", errors="ignore")
        except (OSError, RuntimeError):
            continue
        lines = []
        fence = ""
        for line in text.splitlines():
            line = line.strip()
            if line.startswith(("```", "~~~")):
                if not fence or line.startswith(fence):
                    fence = "" if fence else line[:3]
                continue
            if fence or not line or re.search(
                    r"(?i)https?://|<|!\[|`|secret|passw|token|api[_ -]?key|密钥|密码|凭据|私钥|口令|授权码", line):
                continue
            lines.append(line.strip("#* "))
        excerpt = " ".join(lines).strip()[:500]
        if excerpt:
            return excerpt
    return ""


def proposal(board, home, data):
    if (set(data) - {"lang", "version", "context", "mode"} or data.get("lang") not in ("en", "zh")
            or data.get("mode", "fill") not in ("fill", "position")
            or not isinstance(data.get("context", ""), str) or len(data.get("context", "")) > 800):
        raise Problem("请检查起草选项，补充说明最多 800 字。")
    check_version(data)
    snapshot = board.board()
    current = snapshot["profile"]
    if current["version"] != data["version"]:
        raise Problem("项目资料已更改，请核对后再保存。", 409, code="profile_conflict", profile=current)
    context = data.get("context", "").strip()
    if data.get("mode") == "position":
        # A deliberate rewrite is preview-only. Never regenerate existing metrics, pricing or actuals.
        context = (context + "\n" + current["summary"]).strip()[:800]
        if context:
            # Tester tasks are often about the prototype, not the purpose of the product.
            snapshot["items"] = []
        snapshot["profile"] = dict(current, summary="", mission="", vision="")
    context = context or _readme(board, snapshot, home, data["lang"])
    result = suggest(snapshot, home, data["lang"], context=context)
    plan = result["profile"]
    if data.get("mode") == "position":
        plan = result["profile"] = dict(current, **{k: plan[k] for k in ("summary", "mission", "vision")})
    plan["draft"] = True
    check_profile(plan)
    return result


def _prefill(hub, instance, lang):
    from scripts.hub import registered_path
    from scripts.launch import project_board
    try:
        with hub.registry() as db:
            row = db.execute("SELECT path FROM projects WHERE instance=?", (instance,)).fetchone()
        if not row:
            return
        board = project_board(registered_path(row[0]), instance)
        snapshot = board.board()
        if snapshot["demo"] or snapshot["profile"] != empty_profile():
            return
        result = suggest(snapshot, hub.folder, lang, context=_readme(board, snapshot, hub.folder, lang))
        if result["engine"] != "qwen":
            return
        # Never write if the project was disconnected, moved, replaced or edited mid-generation.
        with hub.registry(write=True) as db:
            if db.execute("SELECT path FROM projects WHERE instance=?", (instance,)).fetchone() == row:
                board = project_board(registered_path(row[0]), instance)
                board.update_profile(dict(result["profile"], draft=True, version=0))
    except (Problem, OSError, ValueError, sqlite3.Error):
        # Opening the project offers a fresh preview if it still has no profile.
        return


def enqueue(hub, instance, lang):
    _jobs.submit(_prefill, hub, instance, lang)
