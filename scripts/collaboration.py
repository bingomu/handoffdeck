"""Private, on-demand observations from cited human / assistant exchanges.

All matching is on the user side. Assistant text only supplies conversation
context. Neither raw logs nor the resulting analysis are persisted here.
"""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, date, timedelta
import re
import sqlite3

from board import Problem
from scripts import agent, creation_review, creation_sources
from scripts.launch import project_board


# Only observable actions. Keys are rendered in the current interface language.
SIGNALS = {
    "habit": {
        "iterate": r"再改|优化(?!了什么)|调整(?!了什么)|换成|改为|改成|加上|再加|改一下|完善(?!型)|能不能再|\b(?:revise|adjust|improve)\b",
        "delegate": r"你来定|你决定|你认为|你说的|你的建议|你觉得|给我建议|帮我选|推荐方案|你判断|按你|you decide|recommend",
        "compare": r"对比|比较|哪个更|几个方案|几种方案|优缺点|利弊|compare|trade.?off",
    },
    "preference": {
        "friction": r"(?<!不要)(?<!禁止)自动|一键|直接在|不用我|还需要.{0,6}手动|点击.*就|省去|减少操作|不懂怎么|少一[次步]|automati|one.click",
        "visual": r"可视化|图解|效果图|样稿|配色|颜色|排版|美感|好看|看起来|太[暗亮]|文字.*清楚|视觉|布局|图表|layout|visual",
        "economy": r"周额度|额度|免费|不要花钱|不付费|成本|预算|省钱|少消耗|budget|quota|cost",
    },
    "strength": {
        "scenario": r"比如|举个例|以.+为例|举例|当.{1,25}时|打开.{1,16}就|如果.{1,38}就|for example|when .{1,30}then",
        "boundary": r"先别|先不|先只|暂缓|搁置|我确认|我批准|不要.{0,6}(?:开发|执行|发布|上传|自动|付费)|回[到归].{0,5}主线|hold off|wait for my",
        "proof": r"实测|验收|亲测|真实数据|实机|核对|验证|原始证据|核实|真实用户|verify|test on",
    },
    "risk": {
        "scope": r"(?:顺便|此外|另外|除此之外|同时).{0,14}(?:增加|加一|帮我|设计|做一|也要|再做)|再增加|再加一|also add",
        "reframe": r"我的意思|我说的是|我指的是|我想要的是|没理解|理解错|怎么还是|我不是要|不是这个|what I meant|I mean\b",
        "implicit": r"^(?:那就|那|好[的吧]?[,， ]*|可以[,， ]*)?(?:按你说的|按这个|就这样|继续|你来定|go ahead|continue)[吧做改来执行了。！!,.，\s]{0,8}$",
    },
}
_PATTERNS = [(category, key, re.compile(expr, re.I))
             for category, group in SIGNALS.items() for key, expr in group.items()]
_SKIP = re.compile(r"<(?:environment_context|codex_delegation|instructions|response-annotations)|"
                   r"^# (?:AGENTS|Response annotations)|(?:api.?key|密码|口令|验证码|密钥|bearer|password|授权码|token|"
                   r"身份证|银行卡|私钥|收件地址|联系电话|[^\s@]+@[^\s@]+)", re.I)
_SCOPE_LIMIT = re.compile(r"只做|暂缓|先别|下次|以后再|稍后|先不|不做|仅限|本轮只|优先级|先.{1,12}再|排期|later|defer", re.I)


def _safe(raw):
    if not isinstance(raw, str) or len(raw) > 1600 or _SKIP.search(raw) or agent._PRIVATE.search(raw):
        return ""
    return agent._clean(creation_sources._clean(raw), 320)


def _messages(state, since, today):
    """Deduplicate references, including grouped and subsequently confirmed entries."""
    rows = {}
    for draft in state["drafts"]:
        if draft.get("status") not in ("confirmed", "pending"):
            continue
        for e in draft["evidence"]:
            role = e.get("type")
            if role not in ("user", "assistant") or not e.get("thread") or not e.get("id"):
                continue
            text = _safe(e.get("text"))
            if not text or not isinstance(e["id"], str) or not isinstance(e["thread"], str):
                continue
            try:
                at = datetime.fromisoformat(e["at"].replace("Z", "+00:00")).astimezone()
            except (AttributeError, ValueError, KeyError, OverflowError):
                continue
            if not since <= at.date() <= today:
                continue
            row = dict(role=role, at=at, text=text, thread=e["thread"], confirmed=draft["status"] == "confirmed")
            if row["confirmed"] or e["id"] not in rows:
                rows[e["id"]] = row
    return rows


def _snippet(text, start):
    left = max(0, start - 25)
    right = left + 88
    return ("…" if left else "") + text[left:right] + ("…" if right < len(text) else "")


def _signals(rows):
    """Pair with the nearest archived answer in this thread only, never infer acceptance."""
    grouped = defaultdict(list)
    for row in rows.values():
        grouped[row["instance"], row["thread"]].append(row)
    hits = defaultdict(list)
    count = paired = confirmed = 0
    for thread in grouped.values():
        previous = None
        ordered = sorted(thread, key=lambda x: x["at"])
        for i, row in enumerate(ordered):
            if row["role"] == "assistant":
                previous = row
                continue
            count += 1
            confirmed += row["confirmed"]
            followup = previous and row["at"] - previous["at"] <= timedelta(days=2)
            reply = ordered[i + 1] if i + 1 < len(ordered) else None
            if reply and (reply["role"] != "assistant" or reply["at"] - row["at"] > timedelta(days=2)):
                reply = None
            paired += int(bool(reply))
            for category, key, pattern in _PATTERNS:
                match = pattern.search(row["text"])
                if not match or (key in ("iterate", "reframe") and not followup):
                    continue
                if key == "scope" and _SCOPE_LIMIT.search(row["text"]):
                    continue
                before = key in ("iterate", "reframe") or (not reply and followup)
                context = previous if before else reply
                hits[category, key].append(dict(instance=row["instance"], day=row["at"].date().isoformat(),
                    human=_snippet(row["text"], match.start()), ai=_snippet(context["text"], 0) if context else "",
                    before=bool(before), confirmed=row["confirmed"]))
    result = []
    for category in SIGNALS:
        # One salient pattern per dimension. Prefer repeated, cross-project evidence.
        options = [(key, hits[category, key]) for key in SIGNALS[category]]
        key, samples = max(options, key=lambda pair: (len(pair[1]), len({s["instance"] for s in pair[1]})))
        if not samples:
            continue
        recent = sorted(samples, key=lambda s: (s["confirmed"], bool(s["ai"]), s["day"]), reverse=True)
        examples, shown = [], set()
        for sample in recent:
            if sample["instance"] not in shown:
                shown.add(sample["instance"])
                examples.append(sample)
        examples.extend(s for s in recent if s not in examples)
        result.append(dict(category=category, signal=key, count=len(samples), projects=len(shown), examples=examples[:3]))
    return dict(messages=count, paired=paired, confirmed=confirmed, findings=result)


def analyze(hub, params):
    if (not isinstance(params, dict) or set(params) - {"instance", "days"}
            or not isinstance(params.get("instance", ""), str)
            or type(params.get("days", 0)) is not int or params.get("days", 0) not in (0, 30, 90)):
        raise Problem("请核对协作诊断的范围。")
    uid, days = params.get("instance"), params.get("days", 0)
    today = date.today()
    since = today - timedelta(days=days - 1) if days else date.min
    from scripts.hub import registered_path
    with hub.registry() as db:
        sources = db.execute("""SELECT instance, path FROM projects LEFT JOIN project_stage USING(instance)
            WHERE demo=0 AND COALESCE(stage,'') != 'paused' ORDER BY projects.rowid""").fetchall()
    if uid:
        sources = [(i, path) for i, path in sources if i == uid]
        if not sources:
            raise Problem("所选项目不可用。")
    combined, covered, unavailable = {}, set(), 0
    for i, path in sources:
        try:
            board = project_board(registered_path(path), i)
            with closing(board.connect()) as db, db:
                db.execute("BEGIN")
                if board._info(db)["demo"]:
                    raise ValueError()
                records = _messages(creation_review.read(board, db), since, today)
            for ident, row in records.items():
                if ident not in combined:
                    combined[ident] = dict(row, instance=i)
                    if row["role"] == "user":
                        covered.add(i)
        except (OSError, RuntimeError, Problem, TypeError, ValueError, AttributeError, KeyError, sqlite3.Error):
            unavailable += 1
    days_seen = [r["at"].date().isoformat() for r in combined.values() if r["role"] == "user"]
    return dict(_signals(combined), covered=len(covered), projects=len(sources), unavailable=unavailable,
                first=min(days_seen, default=""), last=max(days_seen, default=""))
