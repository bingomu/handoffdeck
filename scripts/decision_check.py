"""One local evidence pass for the owner inbox and resume. No inference or execution."""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import re

from board import Problem
from scripts import creation, daily_scope
from scripts.agent import _PRIVATE
from scripts.creation_sources import _SENSITIVE


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS decision_checks (
        instance TEXT NOT NULL, path TEXT NOT NULL, revision INTEGER NOT NULL, facts TEXT NOT NULL,
        PRIMARY KEY(instance,path,revision))""")


def read(db, uid, path):
    if db is not None and db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='decision_checks' AND type='table'").fetchone():
        row = db.execute("SELECT revision,facts FROM decision_checks WHERE instance=? AND path=? "
                         "ORDER BY revision DESC LIMIT 1", (uid, str(path))).fetchone()
        if row:
            facts = json.loads(row[1])
            for fact in facts.values():
                if "review" in fact["stamp"]:
                    version = db.execute("SELECT MAX(id) FROM backlog_reviews WHERE instance=? AND path=?",
                                         (uid, str(path))).fetchone()[0]
                    fact["outdated"] = version != fact["stamp"]["review"]
            return row[0], facts
    return 0, {}


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# Constrain a proposal to its question, not the entire project. Common verbs and
# generic labels cannot establish a connection to a different subject.
_GENERIC = re.compile(r"项目|请确认|是否|建议|选择|如何|使用|还是|优先|先用|采用|确认|怎么|需要|决定|核对|方案|改用|继续|处理|正式|实际|当前|首选|保留")
_TOPIC = (
    r"主机|托管|服务器|云厂商|cloudflare|hosting|server|cloud provider",
    r"素材|模板|可售|版权|授权范围|商用|图像来源|美术|著作权|license|licensing|copyright|artwork",
    r"定价|价格|售价|报价|买断|pricing|price",
    r"备份|恢复点|数据恢复|backup|restore",
    r"告警|故障通知|报警|监控|alerting|alerts?",
    r"缩略图|原图|目录访问|文件权限|thumbnail",
)


def terms(text):
    for word in re.findall(r"[a-z0-9][a-z0-9_-]+|[\u4e00-\u9fff]+", _GENERIC.sub(" ", text.lower())):
        if word.isascii():
            yield word
        else:
            yield from (word[i:i+2] for i in range(len(word)-1))


def topics(text):
    return {i for i, pattern in enumerate(_TOPIC) if re.search(pattern, text, re.I)}


def related(subject, text):
    left, right = topics(subject), topics(text)
    if left and right:
        return bool(left & right)
    return bool(set(terms(subject)).intersection(terms(text)))


def grounded(subject, proposal, *, automatic=False):
    question = proposal["question"]
    labels = [o["label"] for o in proposal["options"]]
    context = topics(subject)
    if any(topics(part) and not topics(part) & context for part in (question, *labels)):
        return False
    if not automatic:
        return True
    # Explicit binary alternatives can be a single character, e.g. 选甲还是乙.
    return (all(x in subject for x in labels) or
            related(subject, question))


def board_context(board, db, tasks, *, saved=None, journey=None):
    from scripts.continuity import read_saved
    uid = board._info(db)["instance"]
    saved = saved or read_saved(board, db, uid)
    votes = {}
    if board._has_workspace(db):
        for key, raw in db.execute("SELECT id,data FROM workspace WHERE id GLOB 'owner-choice:*'"):
            votes[key[len("owner-choice:"):]] = json.loads(raw)
    journey = journey or board._journey(db)
    steps = {} if journey.get("draft") else journey.get("steps", {})
    return dict(tasks={t["id"]: t for t in tasks}, saved=saved, votes=votes, steps=steps)


_AUTH = re.compile(r"授权|获准|撤销|不允许|只允许|吊销|取消许可|只许|只限|仅限|不再允许|权限|不得|先别|禁止|不开放|不发布|仅供|失效|"
                   r"revok|permission|authori[sz]|denied|no longer", re.I)
_CHANGE = re.compile(r"改为|改用|变更|改变|撤回|新证据|到期|超支|超预算|涨价|重新选择|批准|获批|驳回|补件通知|拒绝|已回复|已答复|收到回复|取消|重新决定|"
                     r"reopen|replac|expired|over budget", re.I)


# Remove only the negated phrase. An adjacent revocation still matters.
_UNCHANGED = re.compile(
    r"(?:无须|无需|不用|不必|不需要|没有|(?:并)?未(?=新增|变更|扩大|追加|撤销|撤回))(?:再|另行|额外)?(?:新增|变更|更改|扩大|申请|请求|追加|撤销|撤回)?"
    r"(?:新的?|额外的?)?(?:授权|权限|许可)|"
    r"(?:授权|权限|许可)(?:范围)?(?:保持不变|不变|未变更|未变化?|没有变化|无变化|没有变更|未撤销|未撤回)|"
    r"no (?:new |additional )?(?:authorization|permissions?) (?:needed|required)|permissions? unchanged", re.I)
_NEW_SCOPE = re.compile(r"(?:撤销|撤回|收回|取消|停用|缩小|扩大|新增|变更|更改|移除|更换|改为).{0,9}(?:权限|授权|许可|沙盒|测试)|"
                        r"(?:授权|权限|许可).{0,10}(?:失效|到期|改为|变更|撤回|取消|收回|撤销|已过期)|"
                        r"(?:仅|只)(?:允许|授权)|不再允许|revoked|access denied|permission changed", re.I)
_LAUNCH = re.compile(r"准备(?:正式)?(?:上线|开放|开售|发布|收款)|即将(?:上线|开放|开售|发布|收款)|审核(?:已)?通过|ready to launch", re.I)


def _signals(ctx):
    saved = ctx["saved"]
    return [*saved.get("decisions", []), *saved.get("paused", []),
            saved.get("needs", ""), saved.get("next", ""), saved.get("progress", "")]


def _binding(task):
    return digest([task.get(k) for k in ("title","owner","human_step","status","ends","starts","priority")])


def _stamp(ctx, key, fact):
    task = ctx["tasks"].get(key)
    return dict(task=_binding(task) if task else "", note=digest(task["note"]) if task else "",
                length=len(task["note"]) if task else 0,
                signals=[digest(s) for s in _signals(ctx) if s],
                refs={k: ctx["tasks"][k]["version"] for k in fact.get("refs", []) if k in ctx["tasks"]})


def _text(value, size):
    return (isinstance(value, str) and 0 < len(value) <= size and value.strip() == value and value.isprintable()
            and not (_PRIVATE.search(value) or creation.SECRET.search(value) or _SENSITIVE.search(value)))


def _money(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", value))


def _valid(row, ctx):
    if not isinstance(row, dict):
        return False
    kind = row.get("kind")
    base = {"kind","subject","summary","source"}
    extras = dict(settled={"key","refs"}, later={"key","refs","until_stage"}, manual={"key","refs"},
                  verify={"key","refs"}, budget={"currency","limit","spent","committed","forecast","as_of"},
                  deadline={"at","hours"}, authority={"changed"})
    if not isinstance(kind, str) or kind not in extras or not base <= row.keys() <= base | extras[kind]:
        return False
    if not all(_text(row[k], n) for k,n in (("subject",75),("summary",180),("source",96))):
        return False
    if kind == "budget":
        try:
            if date.fromisoformat(row["as_of"]) > date.today() + timedelta(days=1):
                return False
        except (KeyError, TypeError, ValueError):
            return False
        return (re.fullmatch("[A-Z]{3}", str(row.get("currency"))) and _money(row.get("limit"))
                and Decimal(row["limit"]) > 0 and all(k in row and (row[k] is None or _money(row[k]))
                for k in ("spent","committed","forecast")) and _text(row.get("as_of"),40))
    if kind == "deadline":
        try:
            return (_text(row["at"],40) and datetime.fromisoformat(row["at"]).tzinfo is not None
                    and type(row["hours"]) is int
                    and 0 < row["hours"] <= 8760)
        except (KeyError,TypeError,ValueError):
            return False
    if kind == "authority":
        return type(row.get("changed")) is bool
    key = row.get("key")
    refs = row.get("refs", [])
    return (isinstance(key,str) and (key in ctx["tasks"] or re.fullmatch("plan:[0-9a-f]{64}",key))
            and isinstance(refs,list) and all(isinstance(k,str) and k in ctx["tasks"] for k in refs)
            and ("until_stage" not in row or row["until_stage"] in ("ready","released","operating")))


def review(hub, uid, data=None):
    """Versioned local evidence, scoped to an existing daily member. Never write a project."""
    from scripts.choices import _board, stale
    with hub.registry(write=data is not None) as db:
        if uid not in daily_scope.read(db)["instances"]:
            stale()
        board, path = _board(hub, db, uid)
        revision, facts = read(db, uid, path)
        with closing(board.connect()) as source:
            source.execute("BEGIN")
            ctx = board_context(board, source, board._items(source))
        stage = hub.read_stage(db, uid)
        plan_id = db.execute("SELECT MAX(id) FROM backlog_reviews WHERE instance=? AND path=?", (uid, path)).fetchone()[0]
        marker = digest([revision,ctx["tasks"],ctx["saved"],ctx["votes"],stage,plan_id])
        if data is not None:
            if (not isinstance(data,dict) or set(data) != {"token","changes"} or data["token"] != marker
                    or not isinstance(data["changes"],dict) or not data["changes"]):
                stale()
            for name, row in data["changes"].items():
                if not isinstance(name, str) or not re.fullmatch("[a-z0-9_-]{1,64}",name):
                    stale()
                if row is None and name in facts:
                    del facts[name]
                    continue
                if not _valid(row,ctx):
                    raise Problem("核对记录缺少有效的来源、范围、期限或金额。")
                key = row.get("key","")
                stamp = _stamp(ctx,key,row)
                if key.startswith("plan:"):
                    stamp["review"] = plan_id
                    from scripts import backlog
                    if not any(r["id"] == key[5:] and r["title"] == row["subject"]
                               for r in backlog._roadmap(backlog._project(db,uid),date.today())):
                        stale()
                previous = facts.get(name)
                if previous and previous["kind"] == row["kind"] == "authority" and any(
                        previous[k] != row[k] for k in ("subject","summary")):
                    row = dict(row, changed=True)
                facts[name] = dict(row, stamp=stamp)
            for fact in facts.values():
                fact.pop("outdated", None)
            keys = [r["key"] for r in facts.values() if "key" in r]
            if len(set(keys)) != len(keys):
                stale()
            db.execute("INSERT INTO decision_checks VALUES (?,?,?,?)",
                       (uid,path,revision+1,json.dumps(facts,ensure_ascii=False)))
            return dict(revision=revision+1,count=len(facts))
        return dict(token=marker,revision=revision,
                    facts={k:{f:v for f,v in r.items() if f not in ("stamp","outdated")} for k,r in facts.items()})


def _risk(row, now):
    if row["kind"] == "deadline":
        due = datetime.fromisoformat(row["at"])
        when = due.strftime("%Y-%m-%d %H:%M %z")
        state = "expired" if now >= due else "soon" if now >= due-timedelta(hours=row["hours"]) else "watch"
        return state, when
    if row["kind"] == "authority":
        return ("changed" if row["changed"] else "scope"), ""
    # Forecast is the estimated total for this period, not an additional charge.
    limit = Decimal(row["limit"])
    values = [row[k] for k in ("spent","committed","forecast")]
    known = max(Decimal(values[0] or 0)+Decimal(values[1] or 0),Decimal(values[2] or 0))
    amount = f'{row["currency"]} {known:f} / {limit:f}'
    if known >= limit:
        return "limit",amount
    if known >= limit*Decimal("0.80"):
        return "near",amount
    if None in values[:2] or date.fromisoformat(row["as_of"]) < now.astimezone().date()-timedelta(days=1):
        return "unknown",f'{row["currency"]} {limit:f}'
    return "watch",amount


def _changes(note, stamp):
    # Appending a progress note must not resurrect an old authorization word.
    n = stamp["length"]
    return note[n:] if digest(note[:n]) == stamp["note"] else note


def _stage_due(row, stage):
    stages = ("ready", "released", "operating")
    target = row.get("until_stage")
    return target in stages and stage in stages and stages.index(stage) >= stages.index(target)


def evaluate(ctx, facts, stage, now=None, *, access=()):
    """No authority is inferred. Only an exact, unchanged binding can retire a question."""
    from scripts.continuity import held, short
    now = now or datetime.now(timezone.utc)
    items, mapped = [], set()
    # A change is a warning only. Never infer an approval or amount from prose.
    messages = {digest(s): _UNCHANGED.sub("", s) for s in _signals(ctx) if s}
    scopes = [r for r in facts.values() if r["kind"] == "authority"]
    alerts = {s.strip(" 。；，,") for k,s in messages.items() if _NEW_SCOPE.search(s) and
              not any(k in r["stamp"]["signals"] for r in scopes)}
    # The checkpoint's owner step may include several unrelated decisions.
    # Surface just the access clause and never turn it into a permission grant.
    for clause in re.split(r"[。！？；，,]", _UNCHANGED.sub("",ctx["saved"].get("needs",""))):
        if _NEW_SCOPE.search(clause):
            continue
        if (re.search(r"登录|授权|权限|sign in|permission|authorize", clause, re.I)
                and not re.search(r"无需|无待|没有|不必|不用|暂不|未授权|已授权|不授权|止于|仅限|仅供|只限|不得|禁止|no need", clause, re.I)):
            items.append(dict(id=digest(clause), category="authority", state="access", subject="需要本人核对授权",
                              summary=short(clause,120), source="项目接续点"))
    if access:
        items.append(dict(id="access",category="authority",state="changed",subject="读取权限待恢复",
                          summary="、".join(access),source="本机同步记录"))
    for name,row in facts.items():
        key = row.get("key","")
        state = row["kind"]
        record = dict(id=name,subject=row["subject"],summary=row["summary"],source=row["source"])
        old = row["stamp"]
        task = ctx["tasks"].get(key)
        changed = [s for k,s in messages.items() if k not in old["signals"]]
        for message in changed:
            if state == "authority" and _AUTH.search(message) and related(row["subject"],message):
                alerts.add(message)
            if state in ("budget","deadline") and related(row["subject"],message) and _CHANGE.search(message):
                alerts.add(message)
        if state in ("budget","deadline","authority"):
            level, detail = _risk(row, now)
            items.append(dict(record,state=level,category=state,detail=detail,as_of=row.get("as_of","")))
        else:
            fresh = _stamp(ctx,key,row)
            if task and task["status"] == "done":
                continue
            delta = _UNCHANGED.sub("", _changes(task["note"],old)) if task and old["note"] != fresh["note"] else ""
            if (state == "later" and any(_LAUNCH.search(s) for s in changed)
                    or old["task"] != fresh["task"] or old["refs"] != fresh["refs"] or row.get("outdated")
                    or _stage_due(row,stage) or _AUTH.search(delta) or _CHANGE.search(delta)
                    or any(related(row["subject"],s) and (_AUTH.search(s) or _CHANGE.search(s)) for s in changed)):
                state = "recheck"
                record["summary"] = "请先核对新依据。原记录为「" + row["summary"] + "」"
            mapped.add(key)
            items.append(dict(record,key=key,state=state,category="task"))
    # Earlier receipts remain evidence of a preference after a note-only edit,
    # never evidence of approval of an external step.
    for key,v in ctx["votes"].items():
        t = ctx["tasks"].get(key)
        if key in mapped or not t or t["status"] == "done":
            continue
        marker = "本人选择「"+v["label"]+"」"
        intact = t["status"] == "active" and marker in t["note"]
        stale = (v.get("binding") and v["binding"] != _binding(t)) or any(
            ctx["tasks"].get(ref,{}).get("version") != ver for ref,ver in v.get("refs",{}).items())
        delta = _UNCHANGED.sub("", t["note"].split(marker)[-1].partition("本次拍板未授权代办、派工或发布。")[-1])
        if not intact:
            continue
        new = (s for k,s in messages.items() if k not in v.get("signals", messages))
        changed = stale or _CHANGE.search(delta) or _AUTH.search(delta) or any(
            related(t["title"],s) and (_AUTH.search(s) or _CHANGE.search(s)) for s in new)
        items.append(dict(id=key,key=key,category="task",state="recheck" if changed else "settled",subject=short(t["title"],75),
                          source="首页拍板 · "+v["day"], summary=short(v["label"]+"。"+v["next"],180)))
    today = now.astimezone().date()
    for key, t in ctx["tasks"].items():
        if (t["owner"] not in ("human","joint") or t["status"] == "done" or not t["ends"]
                or t["starts"] > today.isoformat() or held(t,ctx["saved"]["paused"])):
            continue
        days = (date.fromisoformat(t["ends"]) - today).days
        if days <= 1:
            items.append(dict(id="due-"+key, task=key, category="deadline", state="expired" if days<0 else "soon",
                              subject=short(t["title"],75), detail=t["ends"], source="任务计划",
                              summary="请核对截止时间和未完成事项。"))
    for key, step in ctx.get("steps", {}).items():
        if (not step["due"] or step["state"] in ("skip","proven") or step["owner"] == "ai"
                or step.get("task_id") and step["due"] == ctx["tasks"].get(step["task_id"],{}).get("ends")):
            continue
        days = (date.fromisoformat(step["due"]) - today).days
        if days <= 1:
            items.append(dict(id="step-"+key, step=key, category="deadline", state="expired" if days<0 else "soon",
                              subject=short(step["action"],75), detail=step["due"], source="商业环节",
                              summary="核对当前环节的完成依据。"))
    for message in sorted(alerts):
        items.append(dict(id=digest(message),category="evidence",state="changed",subject="接续依据有变",
                          summary=short(message,180),source="项目接续点"))
    return items


def blocked(items):
    return {r["key"] for r in items if "key" in r and r["state"] != "recheck"}
