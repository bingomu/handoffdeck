"""Opt-in Codex development. A draft, daily plan or registered project is never consent."""
from contextlib import closing, nullcontext
from datetime import date
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
import uuid

from board import Problem
from scripts import agent, dispatch, relay

MAX_ROUNDS = 3
_APPROVAL_KEY = secrets.token_bytes(32)
_APPROVAL_TTL = 3600
_PENDING = "('waiting','queued','quota','developing','reviewing','fixing')"
_TEST_ONLY = re.compile(r"^(?:仅测试|只运行测试|只测试|test only\b|run tests only\b)", re.I)
_CODE = re.compile(r"修复|修正|修好|修补|修.{0,3}bug|开发|重构|实现|代码|添加测试|补测试|编写测试|运行测试|单元测试|回归测试|"
                   r"自动化测试|修改文件|改造|新增功能|排查故障|\b(?:code|implement|develop|patch|fix|debug|refactor|bug|tests?)\b", re.I)
_CRITERIA = "Codex 验收要求 · "
_DEVICE = re.compile(r"真机|实机|在.{0,6}Windows.{0,8}(?:环境|机器|设备|电脑|验证)|on (?:a )?windows (?:device|pc)", re.I)
_OFFLINE = "请先恢复本机项目经理和派工，再重新确认。"
_CHANGED = "项目或待办已变化，请核对后重新确认。"
_ACCESS = "请限定为本机开发或测试，不要包含凭据、外发、付费或上线操作。"
_FAILURES = (Problem, OSError, sqlite3.Error, ValueError, KeyError, TypeError, RuntimeError)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS development(
        job TEXT PRIMARY KEY, instance TEXT NOT NULL, path TEXT NOT NULL, project TEXT NOT NULL,
        task TEXT NOT NULL, version INTEGER NOT NULL, title TEXT NOT NULL, criteria TEXT NOT NULL,
        state TEXT NOT NULL, phase TEXT NOT NULL DEFAULT 'develop', attempt INTEGER NOT NULL DEFAULT 1,
        note TEXT NOT NULL DEFAULT '', tests TEXT NOT NULL DEFAULT '', feedback TEXT NOT NULL DEFAULT '',
        files TEXT NOT NULL DEFAULT '[]', summary TEXT NOT NULL DEFAULT '', digest TEXT NOT NULL DEFAULT '',
        created TEXT NOT NULL, updated TEXT NOT NULL)""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(development)")}
    if "source_id" not in columns:
        db.execute("ALTER TABLE development ADD COLUMN source_id TEXT NOT NULL DEFAULT ''")
    if "create_pending" not in columns:
        db.execute("ALTER TABLE development ADD COLUMN create_pending INTEGER NOT NULL DEFAULT 0")
    if "source_priority" not in columns:
        db.execute("ALTER TABLE development ADD COLUMN source_priority TEXT NOT NULL DEFAULT ''")
    if "plan_digest" not in columns:
        db.execute("ALTER TABLE development ADD COLUMN plan_digest TEXT NOT NULL DEFAULT ''")
        # Earlier partial indexes excluded pre-approved steps that were waiting.
        db.execute("DROP INDEX IF EXISTS dev_source")
        db.execute("DROP INDEX IF EXISTS dev_task")
    if "rank_score" not in columns:
        db.execute("ALTER TABLE development ADD COLUMN rank_score INTEGER NOT NULL DEFAULT 0")
    db.execute(f"""CREATE UNIQUE INDEX IF NOT EXISTS dev_source ON development(instance,path,source_id)
                    WHERE source_id!='' AND state IN {_PENDING}""")
    db.execute(f"""CREATE UNIQUE INDEX IF NOT EXISTS dev_task ON development(instance,path,task)
                    WHERE state IN {_PENDING}""")
    db.execute("""CREATE TABLE IF NOT EXISTS development_quota(
        id INTEGER PRIMARY KEY CHECK (id=1), state TEXT, reset INTEGER, note TEXT, checked REAL)""")


def reserved(db):
    # Never hand an opted-in task back to the text-only worker, even after cancellation.
    return {u + ":task:" + task for u, task in db.execute("SELECT DISTINCT instance,task FROM development")}


def needs_code(title):
    return bool(_CODE.search(title) or _TEST_ONLY.search(title))


def _row(db, job):
    cur = db.execute("SELECT * FROM development WHERE job=?", (job,))
    row = cur.fetchone()
    if not row:
        raise Problem(_CHANGED, 409)
    return dict(zip([d[0] for d in cur.description], row))


def _set(db, job, **values):
    values["updated"] = dispatch._now()
    db.execute("UPDATE development SET " + ",".join(k + "=?" for k in values) + " WHERE job=?",
               (*values.values(), job))


def revoke(db, instance=None):
    condition = " AND instance=?" if instance is not None else ""
    db.execute(f"UPDATE development SET state='cancelled', note=?, updated=? WHERE "
               f"(state IN {_PENDING} OR state='decision')" + condition,
               ("已撤销本次开发授权。", dispatch._now()) + ((instance,) if instance is not None else ()))


def _connected(db):
    return dispatch._enabled(db) and db.execute(
        "SELECT 1 FROM relay_control WHERE id=1 AND paused=0").fetchone()


def _scope(db, uid):
    path = relay._scope(db).get(uid)
    board, verified = dispatch._board(db, uid)
    if not path or verified != path:
        raise Problem(_CHANGED, 409)
    return board, path


def _safe(text):
    return (isinstance(text, str) and text.strip() and text.replace("\u3000", " ").isprintable()
            and not (dispatch._approval(text) or dispatch._UNSAFE.search(text)
                     or agent._PRIVATE.search(text) or agent._HOLD.search(text)
                     or dispatch._WAIT.search(text)))


def _eligible(task):
    return (task["owner"] == "ai" and dispatch._ready(task, str(date.today()))
            and _safe(task["title"]) and not agent._HOLD.search(task["note"])
            and not _DEVICE.search(task["title"]))


def _project(db, uid, session):
    board, path = _scope(db, uid)
    busy = {k for k, in db.execute(f"SELECT task FROM development WHERE instance=? AND state IN {_PENDING}", (uid,))}
    held = dispatch._held(db, str(date.today()))
    held.update(r for r, in db.execute("SELECT ref FROM dispatch_jobs WHERE instance=? AND "
                                        "state IN ('reserved','assigned','running','reviewing')", (uid,)))
    tasks, excluded = [], []
    for task in board.items():
        if task["status"] == "done" or task["owner"] != "ai" or task["id"] in busy:
            continue
        if task["status"] == "active" or uid+":task:"+task["id"] in held:
            reason = "busy"
        elif task["status"] == "later" or task["priority"] == "暂缓":
            reason = "deferred"
        elif _DEVICE.search(task["title"]):
            reason = "device"
        elif not dispatch._ready(task, str(date.today())) or agent._HOLD.search(task["note"]):
            reason = "waiting"
        elif not _eligible(task):
            reason = "approval"
        else:
            item = {k: task[k] for k in ("id", "version", "title", "priority")}
            if task["note"].startswith(_CRITERIA):
                original = task["note"][len(_CRITERIA):].split("\n", 1)[0]
                if len(original) <= 400 and _safe(original):
                    item["criteria"] = original
            tasks.append(item)
            continue
        excluded.append(dict(title=agent._clean(task["title"], 170), reason=reason))
    tasks.sort(key=lambda t: t["priority"] or "P3")
    name = board.info()["project"]
    revision = db.execute("SELECT COUNT(*) FROM development WHERE instance=?", (uid,)).fetchone()[0]
    token = dispatch._hash([session, uid, path, name, revision, tasks])
    return board, path, dict(instance=uid, project=name, token=token, tasks=tasks, excluded=excluded)


def _quota(db):
    row = db.execute("SELECT state,reset,note,checked FROM development_quota WHERE id=1").fetchone()
    if row:
        return dict(zip(("state", "reset", "note", "checked"), row))
    return dict(state="unknown", reset=0, note="", checked=0)


def _save_quota(db, info):
    db.execute("INSERT OR REPLACE INTO development_quota VALUES(1,?,?,?,?)",
               (info["state"], info["reset"], info["note"], time.time()))


def status(db):
    cols = "job,instance,project,title,criteria,state,attempt,note,tests,feedback,files,updated"
    jobs = []
    for row in db.execute(f"SELECT {cols} FROM development JOIN projects USING(instance,path) "
                          f"WHERE demo=0 ORDER BY CASE WHEN state IN {_PENDING} THEN 0 "
                          "WHEN state='decision' THEN 1 ELSE 2 END, "
                          "state='waiting',CASE WHEN state IN ('developing','reviewing','fixing') THEN 0 ELSE 1 END, "
                          f"CASE WHEN state IN {_PENDING} THEN -rank_score ELSE 0 END, "
                          f"CASE WHEN state IN {_PENDING} THEN development.rowid ELSE -development.rowid END"):
        job = dict(zip(cols.split(","), row))
        job["files"] = json.loads(job["files"])
        jobs.append(job)
        if len(jobs) >= 100 and job["state"] in {"blocked", "done", "cancelled"}:
            break
    quota = _quota(db)
    if (time.time() - quota["checked"] > 300 and not any(job["state"] == "quota" for job in jobs)
            and not (quota["state"] == "quota" and quota["reset"] > time.time())):
        quota = dict(state="unknown", reset=0, note="", checked=0)
    return dict(jobs=jobs, quota=quota)


def _same_title(title, others):
    from scripts.backlog import _key

    key = _key(title)
    return any(_key(other) == key for other in others)


def _queued_title(db, uid, path, title):
    queued = db.execute(f"SELECT title FROM development WHERE instance=? AND path=? AND state IN {_PENDING}",
                        (uid, path))
    return _same_title(title, (name for name, in queued))


def _enqueue(db, uid, path, name, task, criteria, *, source="", create=False,
             priority="", score=0, digest="", waiting=False):
    now = dispatch._now()
    db.execute("UPDATE development SET state='cancelled',updated=? WHERE instance=? AND task=? AND state='decision'",
               (now, uid, task["id"]))
    db.execute("""INSERT INTO development
               (job,instance,path,project,task,version,title,criteria,state,created,updated,
                source_id,create_pending,source_priority,plan_digest,rank_score,note)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (str(uuid.uuid4()), uid, path, name, task["id"], task["version"], task["title"],
                criteria, "waiting" if waiting else "queued", now, now, source, int(create), priority,
                digest, score, "已确认，前置全部完成后自动排队。" if waiting else ""))


def _submit(db, data, session):
    items, uid = data["items"], data["instance"]
    if not isinstance(uid, str) or not isinstance(items, list) or not items:
        raise Problem("请选择同项目的任务。")
    if not _connected(db):
        raise Problem(_OFFLINE, 409)
    board, path, project = _project(db, uid, session)
    if project["token"] != data["token"]:
        raise Problem(_CHANGED, 409)
    from scripts import backlog
    backlog.filter_single(db, project)
    tasks = {t["id"]: t for t in project["tasks"]}
    approved = []
    custom = None
    for item in items:
        if not isinstance(item, dict) or not _safe(item.get("criteria")) or len(item["criteria"]) > 400:
            raise Problem(_ACCESS)
        if len(items) == 1 and set(item) == {"title", "criteria"}:
            title = item["title"]
            if not _safe(title) or len(title) > 160 or _DEVICE.search(title):
                raise Problem(_ACCESS)
            if (_queued_title(db, uid, path, title)
                    or any(t["title"].strip() == title.strip() and t["status"] != "done" for t in board.items())):
                raise Problem("已有同名待办，请核对原任务。", 409)
            custom = dict(title=title.strip(), owner="ai", module="core", id="U-" + str(uuid.uuid4()),
                          note=_CRITERIA + item["criteria"].strip())
            task = dict(custom, version=0)
        elif (set(item) == {"id", "version", "criteria"} and isinstance(item["id"], str)
              and item["id"] in tasks and type(item["version"]) is int
              and item["version"] == tasks[item["id"]]["version"]):
            task = tasks.pop(item["id"])
        else:
            raise Problem(_CHANGED, 409)
        if custom:
            backlog.guard(db, uid, task["id"], task["title"])
        approved.append((task, item["criteria"].strip()))
    if data["action"] == "save":
        if not custom:
            raise Problem("只能把一项新任务存为待办。")
        board.add(custom)
        return
    for task, criteria in approved:
        score = {"P0": 90, "P1": 75, "P2": 50}.get(task.get("priority"), 60)
        _enqueue(db, uid, path, project["project"], task, criteria, score=score)
    if custom:
        board.add(custom)


def _approval_token(db, session, listing, issued):
    # Bind the entire ordered proposal, including acceptance text, to this session.
    # A committed batch invalidates every outstanding copy even if later cancelled.
    generation = db.execute("SELECT COUNT(*) FROM development").fetchone()[0]
    digest = dispatch._hash([session, issued, relay._scope(db), generation, listing])
    return f"{issued}." + hmac.digest(_APPROVAL_KEY, digest.encode(), "sha256").hex()


def _verify_token(db, session, token, listing):
    if not isinstance(token, str) or not re.fullmatch(r"[0-9]{1,12}\.[0-9a-f]{64}", token):
        raise Problem(_CHANGED, 409)
    issued = int(token.partition(".")[0])
    if (not 0 <= int(time.time()) - issued <= _APPROVAL_TTL
            or not hmac.compare_digest(token, _approval_token(db, session, listing, issued))):
        raise Problem("清单已更新或确认已过期，请刷新后重新勾选。", 409)


def _approve(db, session, data, listing):
    ids, token = data["ids"], data["token"]
    if (not isinstance(ids, list) or not ids
            or not all(isinstance(k, str) and k for k in ids) or len(set(ids)) != len(ids)):
        raise Problem("请勾选任务，且不要重复选择。")
    if not _connected(db):
        raise Problem(_OFFLINE, 409)
    _verify_token(db, session, token, listing)
    requested = set(ids)
    selected = [item for item in listing["items"] if item["id"] in requested]
    if len(selected) != len(ids) or {item["id"] for item in selected} != set(ids):
        raise Problem(_CHANGED, 409)

    if any(not i.get("selectable", i.get("dispatchable", True))
           or i.get("state", "ready") not in ("ready", "waiting")
           or (i.get("state") == "waiting" and not i.get("digest"))
           or i.get("owner", "ai") != "ai" for i in selected):
        raise Problem("请只勾选可安排的本机 AI 任务。", 409)

    # The browser supplies only ids. Use server order and re-check every project.
    from scripts.backlog import _key
    projects = {}
    for item in selected:
        uid, title, criteria = item["instance"], item["title"], item["criteria"]
        if uid not in projects:
            board, path, project = _project(db, uid, session)
            existing = {_key(t["title"]) for t in board.items()}
            busy = {_key(t) for t, in db.execute(
                f"SELECT title FROM development WHERE instance=? AND path=? AND state IN {_PENDING}", (uid, path))}
            projects[uid] = (path, project["project"], {t["id"]: t for t in project["tasks"]}, existing, busy)
        path, name, tasks, existing, busy = projects[uid]
        if (not _safe(title) or _DEVICE.search(title) or not _safe(criteria)
                or len(criteria) > 400 or _DEVICE.search(criteria)):
            raise Problem(_ACCESS)
        if (item["project"] != name or _key(title) in busy
                or db.execute(f"""SELECT 1 FROM development WHERE instance=? AND path=? AND source_id=?
                               AND (state IN {_PENDING} OR state='done')""", (uid, path, item["id"])).fetchone()):
            raise Problem(_CHANGED, 409)
        if item["source"] == "task":
            task = tasks.pop(item.get("task_id"), None)
            if (not task or task["title"] != title or type(item.get("version")) is not int
                    or task["version"] != item["version"]):
                raise Problem(_CHANGED, 409)
        else:
            if (item["source"] not in ("manager", "rule") or "task_id" in item or "version" in item
                    or len(title) > 160 or item["priority"] not in ("P0", "P1", "P2")
                    or _key(title) in existing):
                raise Problem(_CHANGED, 409)
            task = dict(id="U-" + str(uuid.uuid4()), title=title.strip(), version=0)
        # One registry transaction for the whole batch. Never write to project databases here.
        busy.add(_key(title))
        _enqueue(db, uid, path, name, task, criteria.strip(), source=item["id"],
                 create=item["source"] != "task", priority=item["priority"], score=item["score"],
                 digest=item.get("digest", ""), waiting=item.get("state") == "waiting")


def _backlog(hub, session, data, health):
    from scripts import backlog

    approve = data["action"] == "approve"
    if approve and (not health["online"] or health["paused"]):
        raise Problem(_OFFLINE, 409)
    milestone = data["action"] == "milestone"
    with hub.registry(write=approve or milestone) as db:
        listing = backlog.build(db)
        if milestone:
            _verify_token(db, session, data["token"], listing)
            backlog.check(db, listing, data)
            return dict(ok=True)
        if approve:
            _approve(db, session, data, listing)
            listing = backlog.build(db)
        token = _approval_token(db, session, listing, int(time.time()))
        return dict(items=listing["items"], held=listing["held"], token=token,
                    paused=health["paused"], online=health["online"], **status(db))


def route(hub, data, session):
    action = data.get("action")
    health = relay.status(hub)
    if ((action == "backlog" and set(data) == {"action"})
            or (action == "milestone" and set(data) == {"action", "token", "id", "evidence"})
            or (action == "approve" and set(data) == {"action", "ids", "token"})):
        return _backlog(hub, session, data, health)
    if action in ("start", "save") and set(data) == {"action", "instance", "token", "items"}:
        if not health["online"] or health["paused"]:
            raise Problem(_OFFLINE, 409)
        with hub.registry(write=True) as db:
            _submit(db, data, session)
    elif action == "cancel" and set(data) == {"action", "job"} and isinstance(data["job"], str):
        with hub.registry(write=True) as db:
            changed = db.execute(f"UPDATE development SET state='cancelled',note=?,updated=? WHERE job=? "
                                 f"AND (state IN {_PENDING} OR state='decision')",
                                 ("已停止，原待办保留。", dispatch._now(), data["job"])).rowcount
            if not changed:
                raise Problem("任务已结束，请刷新。", 409)
    elif action != "list" or set(data) != {"action"}:
        raise Problem("请核对本次开发请求。")
    with hub.registry() as db:
        projects = []
        for uid in relay._scope(db):
            try:
                from scripts import backlog
                project = _project(db, uid, session)[2]
                backlog.filter_single(db, project)
                projects.append(project)
            except _FAILURES:
                continue
        result = status(db)
    return dict(result, projects=projects, paused=health["paused"], online=health["online"])


def questions(hub):
    result = {}
    with hub.registry() as db:
        for job, uid, key, title, version, note in db.execute(
                "SELECT job,instance,task,title,version,note FROM development WHERE state='decision'"):
            try:
                board, _ = _scope(db, uid)
                task = board.show(key)
                if _eligible(task) and task["version"] == version:
                    result[job] = (uid, uid+":task:"+key, title, note)
            except _FAILURES:
                continue
    return result


def _materialize(db, row):
    """Only after approval and available quota; a retry must reuse exactly the same task."""
    board, path = _scope(db, row["instance"])
    if (path != row["path"] or not row["source_id"] or row["phase"] != "develop"
            or not _safe(row["title"]) or not _safe(row["criteria"])
            or _DEVICE.search(row["title"]) or _DEVICE.search(row["criteria"])):
        raise Problem(_CHANGED, 409)
    with closing(board.connect()) as local, local:
        local.execute("BEGIN IMMEDIATE")
        info = board._info(local)
        others = (t["title"] for t in board._items(local) if t["id"] != row["task"])
        if (info["demo"] or info["instance"] != row["instance"] or info["project"] != row["project"]
                or _same_title(row["title"], others)):
            raise Problem(_CHANGED, 409)
        board.insert(local, dict(id=row["task"], title=row["title"], owner="ai", module="core",
                                 priority=row["source_priority"], note=_CRITERIA + row["criteria"]))
    _set(db, row["job"], create_pending=0)


def _check(db, row):
    board, path = _scope(db, row["instance"])
    task = board.show(row["task"])
    if (path != row["path"] or not _eligible(task) or row["version"] != task["version"]
            or row["instance"]+":task:"+row["task"] in dispatch._held(db, str(date.today()))
            or task["title"] != row["title"] or board.info()["project"] != row["project"]):
        raise Problem(_CHANGED, 409)
    return board


def _folder(hub, job):
    home = hub.folder / "development"
    if home.resolve() != home or str(uuid.UUID(job)) != job:
        raise Problem(_CHANGED, 409)
    return home / job


def _text(value, limit=650):
    return agent._clean(value, limit)


def _wait(db, quota):
    _save_quota(db, quota)
    db.execute("UPDATE development SET state='quota',note=?,updated=? "
               "WHERE state IN ('quota','queued') AND phase!='apply' AND (state!='quota' OR note!=?)",
               (quota["note"], dispatch._now(), quota["note"]))


def _deliver(hub, db, row, board):
    from scripts import code_workspace as ws

    folder = _folder(hub, row["job"])
    diff = ws.changes(folder)
    if (dispatch._hash(diff) != row["digest"] or bool(diff) == bool(_TEST_ONLY.search(row["title"]))
            or not row["tests"] or not row["summary"]):
        raise Problem("验收内容已变更，未写回。", 409)
    files = []
    def install():
        files.extend(ws.apply(Path(row["path"]), folder, diff))

    note = "Codex 验收通过 · " + row["summary"] + " · " + row["tests"]
    # A task editor cannot change the accepted version between verification and file installation.
    board.update(row["task"], dict(version=row["version"], changes=dict(status="done")),
                 append_note=note, before_commit=install)
    _set(db, row["job"], state="done", note=row["summary"], files=json.dumps(files))


class _Interrupted:
    """The child polls this event. Cancellation also revokes acceptance in the database."""
    def __init__(self, hub, job, stop):
        self.hub, self.job, self.stop = hub, job, stop
        self.last = 0
        self.stopped = False

    def is_set(self):
        if self.stop.is_set() or self.stopped:
            return True
        if time.monotonic() - self.last > .5:
            self.last = time.monotonic()
            try:
                with self.hub.registry() as db:
                    self.stopped = _row(db, self.job)["state"] not in ("developing", "reviewing", "fixing")
            except _FAILURES:
                self.stopped = True
        return self.stopped


def _check_result(row, result, diff, db):
    """The model never gets file installation or completion authority."""
    job = row["job"]
    test_only = bool(_TEST_ONLY.search(row["title"]))
    verdict = result["verdict"]
    tests = _text(result["tests"])
    summary = _text(result["summary"], 450)
    feedback = _text(result["feedback"])
    if verdict == "decision":
        _set(db, job, state="decision", note=feedback or summary or "请核对本次开发范围。")
        return
    if test_only and diff:
        raise Problem("仅授权测试，发现代码改动，未写回。", 409)
    if verdict not in ("pass", "fix"):
        raise Problem("未获得有效验收结论。", 409)
    if not test_only and not diff:
        verdict, feedback = "fix", "没有可验收的源码改动，请实际实现要求并补跑测试。"
    if verdict == "pass" and (not tests or not summary):
        verdict, feedback = "fix", "缺少测试执行证据或交付结论，请补齐。"
    if verdict == "fix":
        feedback = feedback or summary or "验收未通过，请重新检查需求和测试。"
        if row["attempt"] >= MAX_ROUNDS:
            _set(db, job, state="decision", note="两次返工仍未通过，请核对验收意见和原待办。",
                 feedback=feedback, tests=tests)
        else:
            _set(db, job, state="queued", phase="develop", attempt=row["attempt"]+1,
                 digest=dispatch._hash(diff), note="未通过，已退回修改。", feedback=feedback,
                 tests=tests, summary="")
    elif row["phase"] == "develop":
        _set(db, job, state="queued", phase="review", digest=dispatch._hash(diff), summary=summary,
             tests=tests, note="已交付，等待独立验收。")
    else:
        if row["digest"] != dispatch._hash(diff):
            raise Problem("复核时副本已变更，未写回。", 409)
        _set(db, job, state="queued", phase="apply", summary=summary,
             tests="开发 · " + row["tests"] + " / 验收 · " + tests, note="已通过，等待核对原项目。")


def _schedule(db):
    """Re-evaluate only confirmed work. A blocked branch never owns the project queue."""
    from scripts import backlog

    cur = db.execute("""SELECT * FROM development WHERE state IN ('waiting','queued','quota')
                        AND plan_digest!='' ORDER BY instance, rowid""")
    columns = [d[0] for d in cur.description]
    projects = {}
    for record in cur.fetchall():
        row = dict(zip(columns, record))
        uid, job = row["instance"], row["job"]
        if uid not in projects:
            try:
                projects[uid] = backlog.schedule(db, uid)
            except _FAILURES:
                projects[uid] = {}
        try:
            step = backlog.approved_step(projects[uid], row)
        except Problem as exc:
            _set(db, job, state="blocked", note=str(exc))
            continue
        changes = {}
        if step["score"] != row["rank_score"]:
            changes["rank_score"] = step["score"]
        if step["unlocked"] and row["state"] == "waiting":
            changes.update(state="queued", note="前置已完成，按优先级排队。")
        elif not step["unlocked"] and row["state"] != "waiting":
            changes.update(state="waiting", note="前置尚未完成，已保留确认。")
        if changes:
            _set(db, job, **changes)


class Worker:
    """Serial Codex lane. Quota waits survive restarts without replaying accepted work."""
    def __init__(self, hub, stop, wake):
        self.hub, self.stop, self.wake = hub, stop, wake
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.recovered = False
        self.sweep_at = 0
        self.waiting_stamp = None
        self.retry_at = 0

    def _next(self):
        # No model, quota check or project write for a queue waiting solely on prerequisites.
        # A changed board, milestone, review or date invalidates this inexpensive shortcut.
        if (self.waiting_stamp is not None and (not self.retry_at or time.time() < self.retry_at)
                and self.waiting_stamp == relay._changes(self.hub)):
            return
        self.waiting_stamp = None
        self.retry_at = 0
        with self.hub.registry() as db:
            if not _connected(db):
                return
            scheduled = db.execute("SELECT 1 FROM development WHERE state IN ('waiting','queued','quota') "
                                   "AND plan_digest!='' LIMIT 1").fetchone()
        if scheduled:
            stamp = relay._changes(self.hub)
            with self.hub.registry(write=True) as db:
                if not _connected(db):
                    return
                _schedule(db)
                if not db.execute("SELECT 1 FROM development WHERE state IN ('queued','quota')").fetchone():
                    self.waiting_stamp = stamp
                    return
        with self.hub.registry() as db:
            if not _connected(db):
                return
            item = db.execute("""SELECT job FROM development WHERE state IN ('queued','quota')
                            ORDER BY phase='apply' DESC, (phase='review' OR attempt>1 OR digest!='') DESC,
                                     rank_score DESC,rowid LIMIT 1""").fetchone()
            if not item:
                return
            quota = _quota(db)
            now = time.time()
            row = _row(db, item[0])
            if row["phase"] != "apply" and row["state"] == "quota" and quota["state"] != "ready":
                # Never infer a reset from the clock. Explicitly check at reset or on wake.
                next_check = quota["checked"] + 300
                if quota["reset"] > quota["checked"]:
                    # A known multi-day weekly reset needs no five-minute polling.
                    next_check = min(quota["checked"] + 3600, quota["reset"] + 1)
                if quota["checked"] <= now < next_check:
                    if scheduled:
                        # A long quota wait should not rebuild every project on every tick.
                        # Changes to approvals, gates or the boards still wake the scheduler.
                        self.waiting_stamp = stamp
                        self.retry_at = next_check
                    return
            return row

    def _reserve(self, row):
        from scripts import codex_runner as runner

        job = row["job"]
        # Don't hold the hub write lock across any Codex process or network request.
        info = runner.quota() if row["phase"] != "apply" else None
        with self.hub.registry(write=True) as db:
            if _row(db, job) != row or not _connected(db) or self.stop.is_set():
                return
            from scripts import backlog
            if row["plan_digest"]:
                step = backlog.approved_step(backlog.schedule(db, row["instance"]), row)
                if not step["unlocked"]:
                    _set(db, job, state="waiting", note="前置尚未完成，已保留确认。")
                    return
            else:
                backlog.guard(db, row["instance"], row["task"], row["title"], row["source_id"])
            board = None if row["create_pending"] else _check(db, row)
            if info and info["state"] != "ready":
                _wait(db, info)
                return
            if info:
                _save_quota(db, info)
            if board is None:
                _materialize(db, row)
                board = _check(db, row)
            if row["phase"] == "apply":
                _deliver(self.hub, db, row, board)
                return
            if row["phase"] == "review":
                state, note = "reviewing", "项目经理正在独立检查代码和复测。"
            elif row["attempt"] > 1:
                state, note = "fixing", "项目 Agent 正在按退回意见修改。"
            else:
                state, note = "developing", "项目 Agent 正在隔离副本中执行。"
            _set(db, job, state=state, note=note)
            return state

    def _run(self, row, state):
        from scripts import code_workspace as ws, codex_runner as runner

        job, root = row["job"], Path(row["path"])
        folder = _folder(self.hub, job)
        event = _Interrupted(self.hub, job, self.stop)
        if row["digest"]:
            ws.verify(root, folder)
            diff = ws.changes(folder)
            if dispatch._hash(diff) != row["digest"]:
                raise Problem("等待期间副本有变化，请重新核对。", 409)
        else:
            ws.prepare(root, folder)
            diff = ""
        if event.is_set():
            return
        task = json.dumps(dict(title=row["title"], acceptance=row["criteria"],
                               test_only=bool(_TEST_ONLY.search(row["title"]))), ensure_ascii=False)
        previous = row["feedback"]
        if row["phase"] == "review":
            previous = json.dumps(dict(summary=row["summary"], tests=row["tests"], diff=diff), ensure_ascii=False)
        elif previous:
            previous = "上一轮未通过，按以下验收意见修复并重新测试。 " + previous
        else:
            previous = "仅运行测试，不改动源码。" if _TEST_ONLY.search(row["title"]) else "必须实际实现并执行相关测试。"
        context = ws.review_copy(folder, diff) if row["phase"] == "review" else nullcontext(folder / "src")
        with context as directory:
            result = runner.run(directory, row["phase"], task, previous=previous, cancel=event)
        if event.is_set():
            return
        diff = ws.changes(folder)
        with self.hub.registry(write=True) as db:
            if _row(db, job)["state"] == state:
                _check(db, row)
                _check_result(row, result, diff, db)

    def _fail(self, job, message):
        with self.hub.registry(write=True) as db:
            if _row(db, job)["state"] not in {"done", "cancelled", "decision"}:
                _set(db, job, state="blocked", note=_text(message))

    def _retire(self, job):
        from scripts import code_workspace as ws
        with self.hub.registry() as db:
            row = _row(db, job)
        if row["state"] in {"done", "cancelled", "decision"}:
            try:
                ws.cleanup(_folder(self.hub, job), json.loads(row["files"]))
            except ws.WorkspaceError:
                pass  # Preserve backups and incomplete transactions.

    def _sweep(self):
        home = self.hub.folder / "development"
        if not home.is_dir() or home.resolve() != home:
            return
        for child in home.iterdir():
            if (child / "src").is_dir() and not child.is_symlink():
                try:
                    self._retire(child.name)
                except Problem:
                    continue

    def tick(self):
        if not self.recovered:
            with self.hub.registry(write=True) as db:
                interrupted = db.execute("SELECT job FROM development WHERE state IN "
                                         "('developing','fixing','reviewing')").fetchall()
                for job, in interrupted:
                    _set(db, job, state="blocked", note="服务中断，结果待核对，未自动重复执行。")
            self.recovered = True
        if time.monotonic() >= self.sweep_at:
            self._sweep()
            self.sweep_at = time.monotonic() + 60
        row = self._next()
        if not row:
            return False
        from scripts import code_workspace as ws, codex_runner as runner

        job = row["job"]
        try:
            state = self._reserve(row)
            if state:
                try:
                    self._run(row, state)
                except runner.Unavailable as exc:
                    if exc.state not in ("quota", "auth") and exc.started:
                        self._fail(job, exc.note)
                    else:
                        digest = dispatch._hash(ws.changes(_folder(self.hub, job)))
                        with self.hub.registry(write=True) as db:
                            if _row(db, job)["state"] == state:
                                if row["phase"] == "review" and digest != row["digest"]:
                                    raise Problem("验收期间副本有变化。", 409)
                                _set(db, job, state="quota", digest=digest, note=exc.note)
                                _wait(db, dict(state=exc.state, reset=exc.reset, note=exc.note))
        except (Problem, ws.WorkspaceError) as exc:
            self._fail(job, str(exc))
        except _FAILURES:
            self._fail(job, "运行中断，请核对副本、原项目和测试结果。")
        finally:
            self._retire(job)
        self.wake.set()
        return True

    def _loop(self):
        while not self.stop.is_set():
            try:
                if self.tick():
                    continue
            except _FAILURES:
                self.recovered = False
            self.stop.wait(relay.INTERVAL)
