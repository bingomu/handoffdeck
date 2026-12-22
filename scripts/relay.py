"""Local work coordinator. Only a verified hub server starts the monitor."""
from datetime import date
import json
import re
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time

from board import Problem
from scripts import dispatch
from scripts.launch import project_board

INTERVAL = 2
_ACTIVE = ("reserved", "assigned", "running", "reviewing")


def setup(db):
    # A 0.16 launcher may still exist on an individual board. Never leave its draft
    # worker a set of eligible directories when resuming confirmed development.
    db.execute("CREATE TABLE IF NOT EXISTS relay_projects(instance TEXT PRIMARY KEY,path TEXT NOT NULL)")
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='relay_scope'").fetchone():
        if db.execute("SELECT 1 FROM relay_scope LIMIT 1").fetchone():
            db.execute("INSERT OR IGNORE INTO relay_projects SELECT instance,path FROM relay_scope")
            db.execute("DELETE FROM relay_scope")
    db.execute("""CREATE TABLE IF NOT EXISTS relay_control(id INTEGER PRIMARY KEY CHECK(id=1),
                  paused INTEGER NOT NULL, last_seen REAL DEFAULT 0, issue TEXT DEFAULT '')""")
    db.execute("""CREATE TABLE IF NOT EXISTS relay_questions(
        id TEXT PRIMARY KEY,instance TEXT NOT NULL, ref TEXT NOT NULL, title TEXT NOT NULL, note TEXT NOT NULL)""")
    db.execute("CREATE TABLE IF NOT EXISTS relay_notified(id TEXT PRIMARY KEY)")


def _scope(db):
    return dict(db.execute("""SELECT instance,path FROM relay_projects JOIN projects USING(instance,path)
                              WHERE demo=0"""))


def enable(hub, instances):
    if not instances:
        raise Problem("请先核对项目库标识。")
    with hub.registry(write=True) as db:
        for uid in instances:
            row = db.execute("SELECT path FROM projects WHERE instance=? AND demo=0", (uid,)).fetchone()
            if not row or not hub.real_project(uid, row[0]):
                raise Problem("项目库不匹配。")
            db.execute("INSERT OR REPLACE INTO relay_projects VALUES(?,?)", (uid, row[0]))
        db.execute("INSERT OR IGNORE INTO relay_control(id,paused) VALUES(1,0)")
        db.execute("INSERT OR REPLACE INTO dispatch_config VALUES(1,1)")


def pause(hub, paused):
    with hub.registry(write=True) as db:
        if type(paused) is not bool or not dispatch._enabled(db) or not _scope(db):
            raise Problem("请在本机项目经理中启用连续派工。", 409)
        db.execute("UPDATE relay_control SET paused=? WHERE id=1", (int(paused),))


def status(hub):
    with hub.registry() as db:
        state = db.execute("SELECT paused,last_seen,issue FROM relay_control WHERE id=1").fetchone()
        enabled = dispatch._enabled(db)
        count = db.execute("""SELECT COUNT(*) FROM development JOIN projects USING(instance,path)
            WHERE state IN ('developing','fixing','reviewing')""").fetchone()[0]
        decisions = [dict(zip(("id", "instance", "ref", "title", "note", "project"), row))
                     for row in db.execute("""SELECT q.id,q.instance,q.ref,q.title,q.note,p.name FROM
                     relay_questions q JOIN relay_projects USING(instance) JOIN projects p USING(instance,path)
                     LEFT JOIN project_stage USING(instance) WHERE COALESCE(stage,'')!='paused' ORDER BY q.rowid DESC""")]
    return dict(continuous=bool(state), online=bool(state and 0 <= time.time()-state[1] < 55 and enabled),
                paused=bool(state and (state[0] or not enabled)), issue=state[2] if state else "",
                running=count, drafts=False, decisions=decisions)


def commands(parser):
    parser.add_parser("relay-enable").add_argument("--instance", required=True, action="append")
    for action in ("status", "off", "pause", "resume"):
        parser.add_parser("relay-" + action)


def run(hub, args):
    if args.command == "relay-enable":
        enable(hub, args.instance)
    elif args.command == "relay-off":
        with hub.registry(write=True) as db:
            from scripts import development
            development.revoke(db)
            for table in ("relay_projects", "relay_control", "relay_questions"):
                db.execute("DELETE FROM " + table)
            db.execute("UPDATE dispatch_config SET enabled=0")
    elif args.command != "relay-status":
        pause(hub, args.command == "relay-pause")
    with hub.registry() as db:
        scope = _scope(db)
    return dict(status(hub), instances=list(scope))


def _notice():
    # No project names or task text on a lock screen, and no dynamic script input.
    if sys.platform == "darwin":
        try:
            subprocess.run(["/usr/bin/osascript", "-e", 'display notification "有新的事项需要你决定，请查看今日重点。" '
                            'with title "接力板 · 待你拍板"'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           stdin=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass


def _stamp(path):
    try:
        st = path.lstat()
        return st.st_ino, st.st_size, st.st_mtime_ns
    except OSError:
        return None


def _changes(hub):
    # Stat both the data file and its write-ahead log. A CLI or desktop edit can happen
    # while all browser tabs are closed. Avoid triggering rankings or inference here.
    result = [date.today(), _stamp(hub.path), _stamp(Path(str(hub.path) + "-wal"))]
    with hub.registry() as db:
        if not db.execute("SELECT 1 FROM relay_control WHERE id=1").fetchone():
            return None
        paths = list(_scope(db).values())
    for root in paths:
        for folder in (".handoffdeck", ".relayboard"):
            path = Path(root) / folder / "tasks.sqlite3"
            result.extend((_stamp(path), _stamp(Path(str(path) + "-wal"))))
    return result


def _questions(hub, jobs):
    from scripts.focus import action_ref, candidates

    with hub.registry() as db:
        allowed = _scope(db)
    today = str(date.today())
    projects = {p["instance"]: p for p in hub.projects(for_today=True) if p["available"]
                and p["stage"] != "paused" and allowed.get(p["instance"]) == p["path"]}
    cards = {action_ref(c): c for c in candidates(projects.values(), today, "zh")}
    from scripts import development
    pending = development.questions(hub)
    for q in jobs["decisions"]:
        uid, title = q["instance"], q["title"]
        if uid not in projects:
            continue
        # A missing test receipt, device or supplier reply is not a personal decision.
        if re.search(r"^(?:核验|核对|复核|检查|等待|跟进).{0,46}(?:失败回执|样本|供应商回复)", title):
            continue
        msg = "请确认是否允许这一步。未确认前不会执行。"
        if re.search(r"开放|发售|上线|发布到|送审|上架", title):
            launch = projects[uid]["journey"]["steps"].get("launch", {})
            if launch.get("state") == "blocked" and re.search(r"未达到|仍需.{0,20}(?:公证|安装复验)|缺少.{0,20}实测", launch.get("evidence", "")):
                continue
            msg = "是否允许对外开放？未批准前保持现状。"
        elif re.search(r"预算|下单|购买|付费|付款|转账|扣费", title):
            msg = "需要确认费用、范围和限额，尚未付款。"
        pending[q["signature"]] = (uid, q["ref"], title, msg)
    for row in jobs["tracked"]:
        if row["state"] != "decision" or row["ref"] not in cards:
            continue
        card = cards[row["ref"]]
        pending[row["job"]] = (row["instance"], row["ref"], card["title"], row["note"])
    for uid, project in projects.items():
        for item in project["mine"]:
            title = item["human_step"] if item["owner"] == "joint" else item["title"]
            if (item["priority"] == "暂缓" or item.get("starts", "") > today or not re.search(
                    r"是否(?:同意|授权|允许|发布|开放|批准|购买|继续|追加|接受)|拍板|请决定|请选择|决定是否|待你授权|你来决定|choose between|decide whether", title, re.I)):
                continue
            ref = uid + ":task:" + item["id"]
            key = dispatch._hash([uid, title])
            pending[key] = (uid, ref, title, "")
    from scripts import backlog
    with hub.registry() as db:
        already_shown = {item[1] for item in pending.values()}
        for key, item in backlog.decisions(db).items():
            if item[1] not in already_shown:
                pending[key] = item
    return pending


def _publish(hub, pending):
    with hub.registry(write=True) as db:
        existing = {row[0]: row[1:] for row in db.execute("SELECT * FROM relay_questions")}
        if existing == pending or not db.execute("SELECT 1 FROM relay_control").fetchone():
            return
        db.execute("DELETE FROM relay_questions")
        db.executemany("INSERT INTO relay_questions VALUES(?,?,?,?,?)",
                       [(key, *fields) for key, fields in pending.items()])
        new = [key for key in pending if db.execute(
            "INSERT OR IGNORE INTO relay_notified VALUES(?)", (key,)).rowcount]
    if new:
        _notice()


def _report(hub, uid, job, receipt, state, note):
    dispatch.report(hub, uid, job, json.dumps(dict(receipt=receipt, state=state, note=note), ensure_ascii=False))


class Monitor:
    """Only the confirmed development queue starts agents. The monitor refreshes decisions."""
    def __init__(self, hub):
        self.hub = hub
        self.cancel = threading.Event()
        self.wake = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        from scripts import development
        self.developer = development.Worker(hub, self.cancel, self.wake)
        self.recovered = False
        self.heartbeat = 0
        self.issue = None

    def start(self):
        self.thread.start()
        self.developer.thread.start()

    def stop(self):
        self.cancel.set()
        self.wake.set()
        self.thread.join(1.2)
        self.developer.thread.join(1.2)

    def _health(self, issue="", closing=False):
        now = time.time()
        if not closing and self.issue == issue and 0 <= now - self.heartbeat < 25:
            return
        with self.hub.registry(write=True) as db:
            db.execute("UPDATE relay_control SET last_seen=?,issue=?", (0 if closing else now, issue))
        self.heartbeat, self.issue = now, issue

    def _recover(self, queue):
        for row in queue["tracked"]:
            if row["continuous"] and row["state"] in _ACTIVE:
                _report(self.hub, row["instance"], row["job"], row["receipt"] or "local/" + row["job"],
                        "failed", "上次执行中断，结果待核对。不会重复派发。")

    def _tick(self):
        queue = dispatch.work(self.hub)
        if not queue["enabled"]:
            return
        if not self.recovered:
            self._recover(queue)
            self.recovered = True
            queue = dispatch.work(self.hub)
        _publish(self.hub, _questions(self.hub, queue))
        self._health()

    def _loop(self):
        previous = None
        try:
            while not self.cancel.is_set():
                try:
                    stamp = _changes(self.hub)
                    if stamp is None:
                        self.recovered = False
                        self.heartbeat = 0
                    elif (previous != stamp or self.wake.is_set() or time.time() - self.heartbeat >= 25):
                        self.wake.clear()
                        self._tick()
                    previous = stamp
                except (Problem, OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                    previous = None
                    try:
                        self._health("总览或项目资料暂时不可读，正在重新核对。")
                    except (Problem, OSError, sqlite3.Error):
                        pass
                self.wake.wait(INTERVAL)
        finally:
            if self.heartbeat:
                self._health(closing=True)
