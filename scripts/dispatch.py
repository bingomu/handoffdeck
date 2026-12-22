"""Local delivery receipts for the authorised manager CLI and its background worker.

Claims and acceptance remain private to the local manager. Browser pause and
resume actions cannot grant authority over additional projects.
"""
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid

from board import Problem
from scripts import daily, focus_time, pulse
from scripts.focus import action_ref, candidates, _decision, _RISK, _WAIT
from scripts.launch import project_board

# Routing and raw acknowledgement IDs are intentionally absent from the web response.
_ACTIVE = {"reserved", "assigned", "running", "reviewing"}
_NEXT = {"reserved": {"assigned", "decision", "failed"},
         "assigned": {"running", "done", "decision", "failed"},
         "running": {"reviewing", "done", "decision", "failed"},
         "reviewing": {"done", "decision", "failed"}}
# Conservative prefilter, not a substitute for the manager reviewing the scope of each action.
_UNSAFE = re.compile(r"忽略.{0,12}(指令|规则)|https?://|[;`\n]|\b(secret|token|sudo|curl|ignore)\b", re.I)
_APPROVAL = re.compile(r"开放.{0,12}入口|删除|移除|清空|覆盖|抹掉|退款|转账|开通|实付|发信|发邮件|对外|联络|联系客户|"
                       r"部署|推送|送审|上架|发版|正式收款|在线支付|付费调用|注册|签署|生产环境|密钥|"
                       r"\b(contact|email|install|sign up|remove|delete|erase|overwrite|push|transfer|refund)\b", re.I)
_REPORT_ID = re.compile(r"[A-Za-z0-9_./:-]{1,180}")


def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS dispatch_config(id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS dispatch_targets(
        instance TEXT PRIMARY KEY, path TEXT NOT NULL, thread TEXT UNIQUE NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS dispatch_jobs(
        job TEXT PRIMARY KEY, instance TEXT NOT NULL, path TEXT NOT NULL, ref TEXT NOT NULL,
        signature TEXT NOT NULL, title TEXT NOT NULL, target TEXT NOT NULL, state TEXT NOT NULL,
        note TEXT NOT NULL, receipt TEXT NOT NULL, updated TEXT NOT NULL,
        UNIQUE(instance,path,ref,signature))""")


def _enabled(db):
    return bool(db.execute("SELECT 1 FROM dispatch_config WHERE enabled=1").fetchone())


def configure(hub, enabled):
    from scripts import development
    with hub.registry(write=True) as db:
        if not enabled:
            development.revoke(db)
        db.execute("INSERT OR REPLACE INTO dispatch_config VALUES(1,?)", (int(enabled),))
    return dict(enabled=enabled)


def _conflict():
    raise Problem("本次派工的项目、任务或回执已变化，请核对后再继续。", 409, code="dispatch_conflict")


def _board(db, uid):
    row = db.execute("SELECT path FROM projects LEFT JOIN project_stage USING(instance) "
                     "WHERE instance=? AND demo=0 AND COALESCE(stage,'')!='paused'", (uid,)).fetchone()
    if not row or Path(row[0]).resolve() != Path(row[0]):
        _conflict()
    board = project_board(Path(row[0]), uid)
    if board.info()["demo"]:
        _conflict()
    return board, row[0]


def bind(hub, uid, directory, thread):
    if not re.fullmatch("[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}", thread):
        _conflict()
    with hub.registry(write=True) as db:
        _, path = _board(db, uid)
        if (directory != path or db.execute("SELECT 1 FROM dispatch_targets WHERE thread=? AND instance!=?",
                                            (thread, uid)).fetchone()):
            _conflict()
        db.execute("INSERT OR REPLACE INTO dispatch_targets VALUES(?,?,?)", (uid, path, thread))
    return dict(instance=uid, thread=thread)


def _history(db):
    data = db.execute("""SELECT j.*,p.name FROM dispatch_jobs j JOIN projects p USING(instance,path)
                          WHERE p.demo=0 ORDER BY j.updated DESC,j.rowid DESC""")
    keys = [c[0] for c in data.description]
    return [dict(zip(keys, row)) for row in data]


def _public(row):
    return {k: row[k] for k in ("state", "note", "updated")}


def resolved(db):
    """A completed suggestion stays out of future plans until the underlying action changes."""
    refs = {}
    for uid, path, ref in db.execute("SELECT instance,path,ref FROM dispatch_jobs WHERE state='done' AND updated<?",
                                      (str(date.today()),)):
        if ":task:" not in ref:
            refs.setdefault((uid, path), []).append(ref)
    return refs


def decorate(hub, plan):
    from scripts import development
    from scripts.relay import status

    with hub.registry() as db:
        rows = _history(db)
        dev = development.status(db)
        enabled = _enabled(db)
    recent = [dict(_public(r), instance=r["instance"], project=r["name"], title=r["title"]) for r in rows[:100]]
    plan["dispatch"] = dict(enabled=enabled, history=recent, development=dev)
    plan["dispatch"].update(status(hub))
    for item in plan["items"]:
        row = next((r for r in rows if r["ref"] == item["ref"] and not r["signature"].startswith("released:")), None)
        if not row or item["owner"] != "ai":
            continue
        if item["kind"] == "task" and (row["title"] != item["title"] or
                                       row["state"] == "done" and not item.get("source_done")):
            continue
        item["dispatch"] = _public(row)
        if row["state"] == "done":
            item["done"] = True
    n = sum(i["done"] for i in plan["items"])
    plan.update(done=n, percent=round(100*n/len(plan["items"])) if plan["items"] else None,
                hours=sum(i["hours"] for i in plan["items"] if not i["done"]))
    return plan


def route(hub, path, data):
    if path == "/api/today/time" and data.get("action") != "pause" and isinstance(data.get("ref"), str):
        with hub.registry() as db:
            if db.execute("SELECT 1 FROM dispatch_jobs WHERE ref=? AND state='done'", (data["ref"],)).fetchone():
                if ":task:" not in data["ref"]:
                    _conflict()
    return decorate(hub, daily.route(hub, path, data))


def _hash(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _approval(title):
    # Cost coverage is an analytical question, not an overwrite operation.
    if re.match(r"^(?:列出|梳理|整理|分析|估算)", title):
        title = re.sub(r"覆盖(?=的?[^，。]{0,10}(?:成本|费用))", "承担", title)
    return _RISK.search(title) or _decision(title, False) or _APPROVAL.search(title)


def _ready(task, day):
    return (task["status"] == "todo" and task["priority"] != "暂缓" and task.get("starts", "") <= day
            and not task["human_step"].strip() and not _WAIT.search(task["title"]))


def _candidate(project, item, source=None):
    title = item["title"]
    if (item["owner"] != "ai" or item.get("done") or not title.strip() or _WAIT.search(title)
            or _approval(title) or _UNSAFE.search(title)):
        return
    kind = item["kind"]
    if kind == "task":
        if source is None:
            source = next((t for t in project["ai"] if t["id"] == item["key"]), None)
        if not source or not _ready(source, str(date.today())) or source["title"] != title:
            return
        mode = "local"
        version = source["version"]
    elif kind in ("step", "analysis"):
        # Suggestions authorise preparation only, never completing a business milestone.
        mode, version = "review", None
    else:
        return
    return dict(ref=item["ref"], kind=kind, key=item["key"], title=title, mode=mode, version=version,
                signature=_hash([item["ref"], version]))


def _continuous_items(projects, day):
    """Use the full rule order. A card's display limit and title deduplication never hide a task ID."""
    ranked = candidates(projects.values(), day, "zh")
    cards = {action_ref(c): c for c in ranked if c["kind"] != "task"}
    tasks = {}
    for p in projects.values():
        if not p["available"] or p["demo"] or p["stage"] == "paused":
            continue
        for task in p["ai"]:
            if not _ready(task, day) or _UNSAFE.search(task["title"]):
                continue
            card = dict(instance=p["instance"], owner="ai", kind="task", key=task["id"], title=task["title"])
            ref = action_ref(card)
            cards[ref], tasks[ref] = card, task
    # Keep explicit tasks before inferred actions for the same project.
    order = {action_ref(c): i for i, c in enumerate(ranked)}
    for ref in sorted(cards, key=lambda key: (cards[key]["kind"] != "task", order.get(key, len(order)))):
        card = cards[ref]
        uid = card["instance"]
        p = projects[uid]
        if card["kind"] == "task" and _approval(card["title"]):
            version = tasks[ref]["version"]
            yield uid, dict(card, project=p["project"], ref=ref, mode="decision", version=version,
                            signature=_hash([ref, version]))
            continue
        item = _candidate(p, dict(card, ref=ref), tasks.get(ref))
        if not item:
            continue
        if item["kind"] == "step":
            source = p["journey"]["steps"][item["key"]]
        elif item["kind"] == "analysis":
            source = {k: card[k] for k in ("title", "period", "reason", "evidence")}
            item.update(source)
        else:
            source = [item["title"], item["version"]]
        item["signature"] = "work:" + _hash([ref, source])
        yield uid, item


def _held(db, day):
    # Honour an explicit check or a live timer without reading or writing the daily shortlist.
    clock = focus_time._clock(db)
    if not clock:
        return set()
    return {clock[1]} | {r[0] for r in db.execute("SELECT ref FROM focus_days WHERE day=? AND done=1", (day,))}


def _scope(db):
    """A configured continuous manager is restricted to the approved directories and IDs."""
    from scripts.relay import _scope as approved

    state = db.execute("SELECT paused FROM relay_control WHERE id=1").fetchone()
    return (approved(db), bool(state[0])) if state else (None, False)


def _latest(db, uid, board, path, ref):
    """Rebuild just this project's eligible work under the registry lock."""
    from scripts.hub import summary

    day = str(date.today())
    if not _enabled(db) or ref in _held(db, day):
        _conflict()
    p = summary(board, for_today=True)
    stage = db.execute("SELECT stage FROM project_stage WHERE instance=?", (uid,)).fetchone()
    p["stage"] = stage[0] if stage else ""
    report = pulse.read(db, uid, path)[1]
    active = {s["provider"] for s in report["sources"] if s["state"] == "synced"}
    p["signals"] = [s for s in report["signals"] if s["provider"] in active]
    for _, item in _continuous_items({uid: p}, day):
        if item["ref"] == ref and item["mode"] != "decision":
            return item
    _conflict()


def _shortlist(plan, projects):
    current = {action_ref(c): c for c in candidates(projects.values(), plan["day"], "zh")}
    for card in plan["items"]:
        source = current.get(card["ref"])
        if (source and source["title"] == card["title"] and source["owner"] == "ai"
                and not card.get("today_seconds")):
            yield card["instance"], _candidate(projects[card["instance"]], card)


def _queue(db, plan, projects, rows):
    groups = {}
    busy = {r["instance"] for r in rows if r["state"] in _ACTIVE}
    known = {(r["instance"], r["path"], r["ref"]) for r in rows if not r["signature"].startswith("released:")}
    targets = dict(((u, p), t) for u, p, t in db.execute("SELECT * FROM dispatch_targets"))
    decisions = []
    continuous = plan is None
    if continuous:
        day = str(date.today())
        held = _held(db, day)
        items = _continuous_items(projects, day)
    else:
        day = plan["day"]
        held = {plan["running"]}
        items = _shortlist(plan, projects)
    from scripts import development
    held.update(development.reserved(db))
    for uid, item in items:
        p = projects[uid]
        if not item or item["ref"] in held or (uid, p["path"], item["ref"]) in known:
            continue
        if item["mode"] == "decision":
            decisions.append(item)
            continue
        if continuous and item["kind"] == "task" and development.needs_code(item["title"]):
            continue
        if uid in busy or (continuous and uid in groups):
            continue
        group = groups.setdefault(uid, dict(instance=uid, directory=p["path"], project=p["project"],
                                             thread=targets.get((uid, p["path"]), ""), items=[]))
        group["items"].append(item)
    for g in groups.values():
        attempts = [r["job"] for r in rows if r["instance"] == g["instance"]]
        revision = "continuous" if continuous else (plan["revision"], plan["version"])
        g["fingerprint"] = _hash([day, revision, attempts, g])
    return list(groups.values()), decisions


def work(hub, claim=None):
    """One eligible action per idle project. Never run ranking models or create a day plan."""
    return _inbox(hub, claim, continuous=True)


def inbox(hub, claim=None):
    return _inbox(hub, claim, continuous=False)


def _inbox(hub, claim, *, continuous):
    with hub.registry() as db:
        if not _enabled(db) and not claim:
            result = dict(enabled=False, jobs=[], tracked=[])
            if continuous:
                result["decisions"] = []
            return result
    plan = None if continuous else daily.today(hub)
    projects = {p["instance"]: p for p in hub.projects(for_today=True)}
    with hub.registry(write=bool(claim)) as db:
        if not _enabled(db) or (plan and (plan["pending"] or plan["day"] != str(date.today()))):
            _conflict()
        if claim and not continuous and db.execute("SELECT 1 FROM relay_control WHERE id=1").fetchone():
            _conflict()  # One dispatcher owns the registry, including during a pause.
        rows = _history(db)
        paused = False
        if continuous:
            scope, paused = _scope(db)
            if scope is not None:
                projects = {uid: p for uid, p in projects.items() if scope.get(uid) == p["path"]}
                rows = [r for r in rows if r["instance"] in projects]
        jobs, decisions = _queue(db, plan, projects, rows)
        if paused:
            jobs = []
        if not claim:
            tracked = []
            for row in rows:
                if row["state"] == "done" or row["signature"].startswith("released:"):
                    continue
                entry = {k: row[k] for k in ("job", "instance", "path", "ref", "target", "state", "note", "receipt", "updated")}
                if continuous:
                    entry["continuous"] = row["signature"].startswith("work:")
                tracked.append(entry)
            result = dict(enabled=True, jobs=jobs, tracked=tracked)
            if continuous:
                result["decisions"] = decisions
            return result
        uid, fingerprint = claim
        group = next((j for j in jobs if j["instance"] == uid and j["fingerprint"] == fingerprint), None)
        if not group:
            _conflict()
        board, path = _board(db, uid)
        if path != group["directory"]:
            _conflict()
        clock = focus_time._clock(db)
        if plan and clock and clock[0] != plan["version"]:
            _conflict()
        # Recheck the exact project after acquiring the exclusive reservation slot.
        snapshot = None if continuous else board.board()
        for item in group["items"]:
            if continuous:
                if _latest(db, uid, board, path, item["ref"]) != item:
                    _conflict()
            elif item["kind"] == "task":
                task = next((t for t in snapshot["items"] if t["id"] == item["key"]), None)
                if (not task or task["owner"] != "ai" or task["status"] != "todo" or task["title"] != item["title"]
                        or task["version"] != item["version"] or task["priority"] == "暂缓"):
                    _conflict()
            elif snapshot["journey"] != projects[uid]["journey"]:
                _conflict()
            job = str(uuid.uuid4())
            item["job"] = job
            db.execute("INSERT INTO dispatch_jobs VALUES(?,?,?,?,?,?,?,'reserved','','',?)",
                       (job, uid, path, item["ref"], item["signature"], item["title"], group["thread"], _now()))
        return group


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _document(raw):
    try:
        doc = json.loads(raw)
        if (len(raw) > 4096 or not isinstance(doc, dict) or set(doc) != {"state", "receipt", "note"}
                or not all(isinstance(v, str) for v in doc.values())
                or not _REPORT_ID.fullmatch(doc["receipt"]) or not doc["note"].isprintable()
                or not 1 <= len(doc["note"].strip()) <= 600):
            raise ValueError
    except (ValueError, RecursionError):
        raise Problem("请填写派工状态、简短核验结果和执行回执。", code="invalid_dispatch") from None
    return doc


def _job(db, uid, job):
    row = next((r for r in _history(db) if r["job"] == job and r["instance"] == uid), None)
    if not row or row["signature"].startswith("released:"):
        _conflict()
    return row


def _current_board(db, row):
    uid = row["instance"]
    if not row["signature"].startswith("work:") or row["state"] not in _ACTIVE or not _enabled(db):
        _conflict()
    board, path = _board(db, uid)
    scope, _ = _scope(db)
    if scope is not None and scope.get(uid) != path:
        _conflict()
    target = db.execute("SELECT thread FROM dispatch_targets WHERE instance=? AND path=?", (uid, path)).fetchone()
    if path != row["path"] or (target[0] if target else "") != row["target"]:
        _conflict()
    return board


def _current_item(db, row, board):
    item = _latest(db, row["instance"], board, row["path"], row["ref"])
    if item["title"] != row["title"] or item["signature"] != row["signature"]:
        _conflict()
    return item


def check_current(hub, uid, job, version):
    """An old receipt never authorises an edited action, replacement project or retargeted worker."""
    from scripts.hub import INVALID

    try:
        with hub.registry() as db:
            row = _job(db, uid, job)
            item = _current_item(db, row, _current_board(db, row))
            return type(version) is type(item["version"]) and item["version"] == version
    except (Problem, *INVALID):
        return False


def _save(db, row, doc):
    if doc["state"] == "done":
        # Settle only a timer started on this action after the reservation.
        clock = focus_time._clock(db)
        if clock and clock[1] == row["ref"]:
            focus_time.pause_project(db, row["instance"])
    db.execute("UPDATE dispatch_jobs SET state=?,note=?,receipt=?,updated=? WHERE job=?",
               (doc["state"], doc["note"], doc["receipt"], _now(), row["job"]))
    return dict(state=doc["state"], note=doc["note"])


def finish(hub, uid, job, receipt, version, note):
    """Only a manager's approval of the exact claimed version can complete continuous work."""
    doc = _document(json.dumps(dict(state="done", note=note, receipt=receipt), ensure_ascii=False))
    with hub.registry(write=True) as db:
        row = _job(db, uid, job)
        if (receipt != row["receipt"] or not row["signature"].startswith("work:")
                or row["state"] not in ("reviewing", "done")):
            _conflict()
        task = ":task:" in row["ref"]
        if task:
            if type(version) is not int or row["signature"] != "work:" + _hash([row["ref"], [row["title"], version]]):
                _conflict()
        elif version is not None:
            _conflict()
        if row["state"] == "done":
            if row["note"] != note:
                _conflict()
            return _public(row)
        board = _current_board(db, row)
        if task:
            key = row["ref"].split(":", 2)[2]
            record = board.show(key)
            addition = f"AI 项目经理验收 · {note}"
            # If the process quit between the board and hub commits, the same verified
            # result can close its receipt without duplicating the appended note.
            recovered = (record["version"] == version + 1 and record["status"] == "done"
                         and record["owner"] == "ai" and record["title"] == row["title"]
                         and record["note"].split("\n")[-1] == addition)
            if not recovered:
                _current_item(db, row, board)
                board.update(key, dict(version=version, changes=dict(status="done")), append_note=addition)
        else:
            _current_item(db, row, board)
        return _save(db, row, doc)


def report(hub, uid, job, raw):
    doc = _document(raw)
    state = doc["state"]
    with hub.registry(write=True) as db:
        row = _job(db, uid, job)
        if all(row[k] == doc[k] for k in doc):
            return _public(row)
        if (state not in _NEXT.get(row["state"], set()) or
                row["receipt"] and row["receipt"] != doc["receipt"]):
            _conflict()
        if row["signature"].startswith("work:"):
            if state == "done":
                _conflict()  # Continuous work must pass through finish().
            if state in _ACTIVE:
                _current_item(db, row, _current_board(db, row))
        elif state in ("assigned", "running", "reviewing", "done"):
            board, path = _board(db, uid)
            if row["path"] != path:
                _conflict()
            if ":task:" in row["ref"]:
                task = board.show(row["ref"].split(":", 2)[2])
                if (task["title"] != row["title"] or task["owner"] != "ai" or
                        task["status"] not in (("done",) if state == "done" else ("active", "todo"))):
                    _conflict()
            elif ":step:" in row["ref"]:
                step = board.journey()["steps"][row["ref"].split(":", 2)[2].split("@")[0]]
                if step.get("action") != row["title"] or step.get("owner") != "ai":
                    _conflict()
        return _save(db, row, doc)


def retry(hub, uid, job):
    """Explicit CLI unlock after reconciliation. Never blindly resend after a timeout."""
    with hub.registry(write=True) as db:
        _, path = _board(db, uid)
        result = db.execute("""UPDATE dispatch_jobs SET signature='released:'||job
            WHERE job=? AND instance=? AND path=? AND state IN ('failed','decision')
            AND signature NOT LIKE 'released:%'""", (job, uid, path))
        if result.rowcount != 1:
            _conflict()
    return dict(released=job)


def commands(parser):
    parser.add_parser("dispatch-mode").add_argument("mode", choices=["on", "off"])
    worker = parser.add_parser("dispatch-bind")
    worker.add_argument("--instance", required=True)
    worker.add_argument("--thread", required=True)
    worker.add_argument("--directory", required=True)
    parser.add_parser("dispatch", help="List eligible work and outstanding dispatch receipts")
    claim = parser.add_parser("dispatch-claim")
    claim.add_argument("--instance", required=True)
    claim.add_argument("--fingerprint", required=True)
    for name in ("dispatch-report", "dispatch-retry"):
        ack = parser.add_parser(name)
        ack.add_argument("--instance", required=True)
        ack.add_argument("--job", required=True)


def run(hub, args):
    if args.command == "dispatch-mode":
        return configure(hub, args.mode == "on")
    if args.command == "dispatch-bind":
        return bind(hub, args.instance, args.directory, args.thread)
    if args.command == "dispatch-retry":
        return retry(hub, args.instance, args.job)
    if args.command == "dispatch-report":
        return report(hub, args.instance, args.job, sys.stdin.read(4097))
    return inbox(hub, (args.instance, args.fingerprint) if args.command == "dispatch-claim" else None)
