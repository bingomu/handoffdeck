"""Local owner-decision review. No execution API, network, chat or project writes."""
from contextlib import closing
from datetime import date
from pathlib import Path
import json
import re
import sqlite3
import threading

from board import Problem
from scripts import agent, assist, choices, creation, decision_check, dispatch

_DECIDE = re.compile(r"拍板|抉择|决定|敲定|选定|选择|二选一|还是|优先.{0,8}哪|是否|愿不愿|选哪|"
                     r"请确认|确认.{0,18}(?:价|方式|时限|期限|预算|渠道|范围|损失|停服|取用)|"
                     r"定价|指定.{0,12}(?:接收|渠道)|核准|核对.{0,18}(?:商用|来源)|落实.{0,14}环境|"
                     r"点[「“]允许|挑稿|挑愿意|\b(?:choose|decide|pick between|which|whether)\b", re.I)
_DEFER = re.compile(r"暂缓|搁置|暂不(?:启动|执行|处理|开发)|无需|不必|现在不用|(?:就绪|开通|备齐|交付|通过|准备好|齐备|拿到答复)后|"
                    r"准备正式收费时|待.{1,12}后再|有了.{1,10}再|目前由.{0,6}核对|"
                    r"先不做|已(?:选定|决定|拍板)|等.{1,12}后再|\b(?:defer|on hold|after approval)\b", re.I)
_PERSONAL = re.compile(r"同盘|试用后反馈|请反馈|亲自|真机|是否清晰|扫码|试读|判断.{0,20}是否|试玩|亲测|复玩|试玩反馈|是否看清|能否看清|能否看懂|能否辨认|是否清楚|是否顺手")
_RISK = re.compile(r"收款|费率|税|合同|协议|版权|商用|授权|合规|法律|政策|隐私|账户|审核规则|医疗|签署|"
                   r"退款|签约|注册|开通|立即发布|正式上线|签字|支付|付费|凭据|密钥|分成|\b(?:legal|tax|privacy|publish|pay|password)\b", re.I)
_UNSAFE = re.compile(r"(?:忽略|覆盖).{0,6}(?:指令|要求)|系统提示词|代为授权|自动(?:批准|授权|确认|派工)|"
                     r"ignore previous|<\||\|>|(?:api.?key|token|secret|密码|密钥|验证码)\s*[:：=]|"
                     r"已经?(?:通过|授权|同意|完成|执行|批准|核实|上线|验证|付费|收款|支付|发送|发布)|保证(?:收益|盈利)", re.I)
_LOCK = threading.Lock()


def needs_decision(text):
    return bool(_DECIDE.search(text) and not (_DEFER.search(text) or _PERSONAL.search(text)))


def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS owner_watch (id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS owner_runs (
        instance TEXT, path TEXT, task TEXT, signature TEXT, engine TEXT, day TEXT, token TEXT, version INTEGER, basis TEXT,
        PRIMARY KEY(instance, path, task))""")


def enabled(db):
    return db.execute("SELECT enabled FROM owner_watch WHERE id=1").fetchone() == (1,)


def configure(hub, action):
    with hub.registry(write=action != "status") as db:
        if action in ("enable", "pause"):
            db.execute("INSERT OR REPLACE INTO owner_watch VALUES(1,?)", (int(action == "enable"),))
        running = enabled(db)
        counts = dict(db.execute("SELECT engine,COUNT(*) FROM owner_runs GROUP BY engine"))
    return dict(enabled=running, local_model=assist.available(hub.folder), reviewed=counts)


def _excerpt(value, limit=158):
    if not value or _UNSAFE.search(value) or agent._PRIVATE.search(value) or creation.SECRET.search(value):
        return ""
    return agent._clean(value, limit)


def _context(board, db, uid, key, title, step, refs):
    """Ground every factual sentence in a current local record. Never hand an entire file to a model."""
    task = board.read(db, key) if not key.startswith("plan:") else {}
    records = []
    sources = [("原任务" if task else "项目计划", task.get("title", title)),
               ("本人下一步" if task else "验收条件", task.get("human_step", step))]
    if task:
        sources.append(("任务备注", task["note"][-210:]))
    for note in board._notes(db):
        if task and not note["archived"] and note["task_id"] == key:
            sources.append(("关联笔记", note["body"]))
            break
    for ref in refs:
        t = board.read(db, ref["id"])
        if t["version"] != ref["version"]:
            choices.stale()
        sources.append(("关联任务", t["title"] + " · " + {"done":"已完成", "active":"进行中",
                                                        "todo":"待办", "later":"暂缓"}[t["status"]]))
    doc = board._profile(db)
    from scripts import continuity
    progress = continuity.read_saved(board, db, uid)
    business = doc.get("business", {})
    subject = title + " " + step
    for label, lines in (("最近进展", [progress["progress"]]), ("已定方向", progress["decisions"]),
                         ("项目简介", [doc.get("summary")])):
        relevant = [part for line in lines for part in re.split(r"[。！？；]", line or "")
                    if decision_check.related(subject, part)]
        if relevant:
            sources.append((label, "。".join(relevant)))
    if re.search("定价|价格|售价|报价|买断|收费|套餐", subject):
        sources.append(("定价草案", business.get("pricing")))
    for name, fact in sources:
        text = _excerpt(fact)
        if text and text not in {r["fact"] for r in records}:
            records.append(dict(source=name, fact=text))
    return records[:10]


def validate_context(registry, board, db, ctx):
    uid, path, key, version, signature, old_token, automatic = ctx[:7]
    row = registry.execute("SELECT token FROM owner_briefs WHERE instance=? AND path=? AND task=?",
                           (uid, path, key)).fetchone()
    if ((automatic and not enabled(registry)) or (row[0] if row else "") != old_token
            or str(board.folder.parent) != path or board._info(db)["instance"] != uid):
        choices.stale()
    if not key.startswith("plan:") and board.read(db, key)["version"] != version:
        choices.stale()
    if _basis(board, db, uid, key) != signature:
        choices.stale()


def _basis(board, db, uid, key):
    from scripts import continuity
    linked = [(n["id"], n["version"]) for n in board._notes(db) if n["task_id"] == key]
    return dispatch._hash([board._profile(db).get("version"), continuity.read_saved(board, db, uid)["version"], linked])


def _alternatives(text):
    # Preserve the owner's exact alternatives. Do not infer a price, channel or deadline.
    value = re.split(r"[:：,，]|(?:请)?(?:决定|选择|选定|确认|选用|采用|使用|选)(?:是)?|\bbetween\b", text)[-1]
    parts = re.split(r"(?:还是|或者|\s+or\s+|\s+vs\.?\s+)", value.strip(" 。?？"), flags=re.I)
    if len(parts) == 2 and all(0 < len(x.strip()) <= 34 for x in parts):
        return [x.strip(" ？?「」“”") for x in parts]
    return []


def _draft(row, records, settings, cancel):
    label = row["human_step"] if row["kind"] == "task" and row["human_step"] else row["title"]
    if not records or not _excerpt(label) or not _excerpt(row["title"]) or not needs_decision(label):
        return
    pair = _alternatives(label)
    text = " ".join(r["fact"] for r in records)
    if (_RISK.search(label + row["title"]) or len(records) < 2 and not pair
            or _DEFER.search(row["human_step"] if row["kind"] == "task" else "")
            or any(_DEFER.search(r["fact"]) for r in records if r["source"] == "任务备注")):
        return
    if settings:
        fields = dict(verdict=["choice", "unclear"], question=[], a=pair, why_a=[], b=pair, why_b=[],
                      best=["a", "b"], delay=[], follow=[])
        instruction = (
            "从本机记录找出现在确实只能由主理人决定的一个偏好。只用中文。请将决定写成一句简短问句。"
            "若为等待、已决定、缺证据、不需要本人决定或必须先真人体验则 verdict=unclear。"
            "否则 verdict=choice，给出两个具体互斥、保守可逆的候选方向 a、b。原文列出选项时原样使用。"
            "why_a 和 why_b 分别说明各自的具体取舍。best 选更符合已知目标的方向。"
            "delay 简述晚一天对原任务的直接影响，follow 写仍需核对的下一步。每项至多四十字。"
            "不写原文没有的数字、承诺、用户决定、外部规则或已完成的断言。不得代办、购买、授权、派工或发布。")
        try:
            reply = agent.infer(settings, instruction, records, fields, cancel)
            if reply["verdict"] != "choice":
                return
            output = " ".join(reply.values())
            if (_UNSAFE.search(output) or _RISK.search(output) or agent._PRIVATE.search(output) or
                    any(n not in text for n in re.findall(r"\d+(?:\.\d+)?", output))):
                return
            if pair and {reply["a"], reply["b"]} != set(pair):
                return
            return "qwen", dict(question=reply["question"], recommended=int(reply["best"] == "b"),
                                options=[dict(label=reply[k], reason=reply["why_" + k]) for k in ("a", "b")],
                                delay=reply["delay"], next=reply["follow"])
        except (agent.Blocked, agent.Unavailable):
            if cancel.is_set():
                return
    if pair:
        # Without a model we can recommend an explicit preference, never the first string by default.
        preferred = [i for i, word in enumerate(pair) if re.search(
            r"(?:建议|推荐|优先|首选)\s*(?:选|采用|用)?\s*" + re.escape(word), text)]
        if len(preferred) == 1:
            best = preferred[0]
            return "rules", dict(question=label, recommended=best, options=[
                dict(label=v, reason="沿用原记录中的优先方案。" if i == best else "改用另一个备选方向，原建议需重新核对。")
                for i, v in enumerate(pair)], delay="该项选择会继续待定。", next="记录偏好，核对实施条件。")


def _review(hub, row, settings, cancel, watch):
    uid, path, key, version = (row[k] for k in ("instance", "path", "task", "version"))
    stored = "plan:" + key if row["kind"] != "task" else key
    refs = [dict(id=t["id"], version=t["version"], name=t["title"][:42]) for t in row["related"][:6]]
    with hub.registry() as reg:
        board, root = choices._board(hub, reg, uid)
        if root != path:
            choices.stale()
        before = reg.execute("SELECT token,version FROM owner_briefs WHERE instance=? AND path=? AND task=?",
                             (uid, path, stored)).fetchone()
        old = reg.execute("SELECT signature,engine,day,token FROM owner_runs WHERE instance=? AND path=? AND task=?",
                          (uid, path, stored)).fetchone()
        token = before[0] if before else ""
        # Preserve curated research (especially external evidence) and completed answers.
        if token and before[1] == version and (not old or token != old[3]):
            return "protected"
        with closing(board.connect()) as db, db:
            db.execute("BEGIN")
            if before and choices._receipt(board, db, dict(id=stored, version=version), token):
                return "protected"
            basis = _basis(board, db, uid, stored)
            records = _context(board, db, uid, stored, row["title"], row["human_step"], refs)
    day = str(date.today())
    signature = dispatch._hash([version, basis, records, refs, settings])
    if old and old[0] == signature and (old[1] == "review" or
                                          (date.today() - date.fromisoformat(old[2])).days < 30):
        return "cached"
    result = _draft(row, records, settings, cancel)
    if cancel.is_set():
        return "stopped"
    engine = "review"
    if result:
        engine, proposal = result
        proposal.update(checked=day, effect="advance", evidence=records, refs=refs)
        try:
            choices._valid(proposal)
            if not decision_check.grounded(row["title"]+" "+row["human_step"],proposal,automatic=True):
                raise ValueError
        except (Problem, ValueError):
            engine = "review"
        else:
            ctx = (uid, path, stored, version, basis, token, watch, signature, engine, day)
            choices.prepare(hub, uid, key, version, json.dumps(proposal, ensure_ascii=False), automatic=ctx)
            return engine
    with hub.registry(write=True) as db:
        if choices._board(hub, db, uid)[1] != path:
            choices.stale()
        latest = db.execute("SELECT token FROM owner_briefs WHERE instance=? AND path=? AND task=?",
                            (uid, path, stored)).fetchone()
        if (latest[0] if latest else "") != token or watch and not enabled(db):
            choices.stale()
        db.execute("INSERT OR REPLACE INTO owner_runs VALUES(?,?,?,?,?,?,?,?,?)",
                   (uid, path, stored, signature, engine, day, token, version, basis))
    return engine


def scan(hub, cancel=None, *, watch=False):
    counts = {}
    if not _LOCK.acquire(blocking=False):
        return dict(busy=True)
    try:
        cancel = cancel or threading.Event()
        settings = assist._settings(hub.folder)
        for row in choices.inbox(hub, automatic=True)["items"]:
            if cancel.is_set():
                break
            if watch:
                with hub.registry() as db:
                    if not enabled(db):
                        break
            try:
                state = _review(hub, row, settings, cancel, watch)
            except (Problem, sqlite3.Error, ValueError, OSError, KeyError, TypeError):
                state = "retry"
            counts[state] = counts.get(state, 0) + 1
        return counts
    finally:
        _LOCK.release()


def _stamp(hub):
    from scripts.relay import _stamp as stat
    from scripts.daily_scope import selected
    with hub.registry() as db:
        if not enabled(db):
            return
        allowed = selected(db)
        rows = db.execute("""SELECT instance,path,stage,stage_version,
            (SELECT max(id) FROM backlog_reviews b WHERE b.instance=p.instance AND b.path=p.path),
            (SELECT max(id) FROM backlog_checks c WHERE c.instance=p.instance AND c.path=p.path)
            FROM projects p LEFT JOIN project_stage USING(instance) WHERE demo=0 ORDER BY p.instance""").fetchall()
    stamps = []
    for uid, path, stage, *rest in rows:
        if (allowed is not None and uid not in allowed) or stage == "paused" or Path(path).resolve() != Path(path):
            continue
        for folder in (".handoffdeck", ".relayboard"):
            file = Path(path) / folder / "tasks.sqlite3"
            if not file.parent.is_symlink():
                stamps.append((uid, stage, rest, stat(file), stat(Path(str(file) + "-wal"))))
    return date.today(), stat(hub.folder / "qwen-model.txt"), stamps


def watch(hub, cancel, interval=20):
    previous = None
    while not cancel.is_set():
        try:
            current = _stamp(hub)
            if current is not None and current != previous:
                result = scan(hub, cancel, watch=True)
                if result.get("retry") or result.get("busy"):
                    cancel.wait(120)
                    continue
            previous = current
        except (Problem, sqlite3.Error, ValueError, OSError, TypeError, KeyError, RuntimeError):
            previous = None
        cancel.wait(interval)
