"""Local, opt-in historical overlay. Never mutate a connected project's ledger."""
from datetime import date, datetime, timedelta
import json
import threading
import time
import uuid

from board import Problem
from scripts import focus_time, pulse

WINDOW = 366
LEASE = 3600


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS history_settings (
        id INTEGER PRIMARY KEY CHECK (id=1), enabled INTEGER NOT NULL DEFAULT 0,
        token TEXT DEFAULT '', started INTEGER DEFAULT 0, checked TEXT DEFAULT '', failed INTEGER DEFAULT 0)""")
    db.execute("INSERT OR IGNORE INTO history_settings(id) VALUES(1)")
    db.execute("""CREATE TABLE IF NOT EXISTS history_links (
        instance TEXT, path TEXT, links TEXT NOT NULL, PRIMARY KEY(instance,path))""")
    db.execute("""CREATE TABLE IF NOT EXISTS project_history (
        instance TEXT, path TEXT, checked TEXT NOT NULL, activity TEXT NOT NULL, operations TEXT NOT NULL,
        PRIMARY KEY(instance,path))""")


def _state(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='history_settings'").fetchone():
        return dict(enabled=False)
    active, token, started, checked, failed = db.execute(
        "SELECT enabled,token,started,checked,failed FROM history_settings WHERE id=1").fetchone()
    busy = bool(token and 0 <= time.time() - started < LEASE)
    return dict(enabled=bool(active), busy=busy, checked=checked, failed=bool(failed or token and not busy))


def status(hub):
    with hub.registry() as db:
        return _state(db)


def enabled(hub):
    return status(hub)["enabled"]


def _range():
    today = date.today()
    return str(today - timedelta(days=WINDOW - 1)), str(today)


def _report_range():
    # Up to 366 completed reporting days, plus today's cumulative snapshots.
    return str(date.today() - timedelta(days=WINDOW)), str(date.today())


def _read(db, uid, path):
    row = db.execute("SELECT checked,activity,operations FROM project_history WHERE instance=? AND path=?",
                     (uid, str(path))).fetchone()
    return (row[0], json.loads(row[1]), json.loads(row[2])) if row else ("", {}, {})


def _timers(db, uid, since):
    clock = focus_time._clock(db)
    if not clock:
        return {}
    values = dict(db.execute("SELECT day,SUM(seconds) FROM focus_days WHERE substr(ref,1,?)=? "
                             "AND day>=? AND seconds>0 GROUP BY day", (len(uid)+1, uid+":", since)))
    if clock[1].startswith(uid+":"):
        now = int(time.time())
        start = max(clock[2], focus_time._bounds(since)[0])
        while start < now:
            day = date.fromtimestamp(start)
            end = min(now, focus_time._midnight(day + timedelta(days=1)))
            values[str(day)] = values.get(str(day), 0) + end - start
            start = end
    return values


def access(db, project, report):
    needed = {s["provider"] for s in report["sources"] if s.get("state") == "auth"}
    if _state(db)["enabled"]:
        _, activity, _ = _read(db, project["instance"], project["path"])
        needed.update(k for k in ("git", "codex") if activity.get(k) == "denied")
    return sorted(needed)


def read(db, project, *, detail=False):
    """Only return approved aggregates; the scanner cache never crosses the UI boundary."""
    if project.get("demo") or not _state(db)["enabled"]:
        return {}
    from scripts import operating_history
    uid = project["instance"]
    since, until = _range()
    checked, activity, ops = _read(db, uid, project["path"])
    all_timers = _timers(db, uid, "1970-01-02")
    timers = {k:v for k,v in all_timers.items() if since <= k <= until}
    days = {d["date"]: {k: d.get(k, 0) for k in ("seconds", "events", "commits", "codexSeconds", "gitSeconds")}
            for d in activity.get("days", []) if since <= d["date"] <= until}
    for day, seconds in timers.items():
        days.setdefault(day, {})["timed"] = seconds
    rows = [dict(date=day, **row, estimate=0 if row.get("timed") else row.get("seconds", 0))
            for day, row in sorted(days.items(), reverse=True)]
    ops = operating_history.collect(project, *_report_range(), ops, remote=False)
    observations = ops.get("observations", [])
    periods = ops.get("periods", [])
    sources = {k: activity.get(k, "missing") for k in ("git", "codex")}
    alerts = [a["provider"] for a in ops.get("alerts", []) if a.get("state") == "auth"]
    alerts.extend(k for k, state in sources.items() if state == "denied")
    report = dict(checked=checked, since=since, until=until, **sources, alerts=sorted(set(alerts)),
                  active=len(days), estimate=sum(d["estimate"] for d in rows), timed=sum(timers.values()),
                  commits=sum(d.get("commits", 0) for d in rows), events=sum(d.get("events", 0) for d in rows),
                  observed=len({d["date"] for d in observations}), count=len(periods),
                  first=min(days, default=""), last=max(days, default=""),
                  days=rows if detail else [r for r in rows if r["date"] >= str(date.today()-timedelta(days=27))])
    from scripts import usage
    totals = usage.report(activity, all_timers, until)
    if totals:
        totals["checked"] = activity.get("sampled", checked)
        report["usage"] = totals
    if detail:
        report.update(observations=observations, periods=periods)
    elif periods:
        report["latest"] = periods[0]
    return report


def _save(db, project, activity, operations):
    db.execute("INSERT OR REPLACE INTO project_history VALUES(?,?,?,?,?)",
               (project["instance"], project["path"], datetime.now().astimezone().isoformat(timespec="seconds"),
                json.dumps(activity, separators=(",", ":")), json.dumps(operations, separators=(",", ":"))))


def _linked(db, uid, path):
    return db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (uid, path)).fetchone()


def report_changed(hub, uid, extra=(), rev=None):
    """Archive revised browser rows immediately, even when the scanner has already finished."""
    from scripts import operating_history
    with hub.registry(write=True) as db:
        if not _state(db)["enabled"]:
            return
        row = db.execute("SELECT path FROM projects WHERE instance=? AND demo=0", (uid,)).fetchone()
        if not row:
            return
        path = row[0]
        current, report, _, _ = pulse.read(db, uid, path)
        if rev == current:
            report["signals"].extend(extra)
        project = dict(instance=uid, path=path, pulse=report)
        _, activity, old = _read(db, uid, path)
        _save(db, project, activity, operating_history.collect(project, *_report_range(), old, remote=False))


def bindings(db, project):
    # Only machine-local operator bindings. Never follow path hints from the board or browser.
    result = []
    for table in ("creation_watch", "history_links"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            row = db.execute(f"SELECT links FROM {table} WHERE instance=? AND path=?",
                             (project["instance"], project["path"])).fetchone()
            if row:
                result.extend(json.loads(row[0]))
    return result


def bind_history(hub, board, links):
    uid, path = board.expect_instance, str(board.folder.parent)
    if not uid or board.info()["demo"]:
        raise Problem("请核对项目实例。")
    with hub.registry(write=True) as db:
        if not _linked(db, uid, path):
            raise Problem("未接入的项目不能绑定历史。")
        db.execute("INSERT OR REPLACE INTO history_links VALUES(?,?,?)", (uid, path, json.dumps(links)))


def sources(db, projects):
    return [dict(instance=p["instance"], path=p["path"], links=bindings(db, p)) for p in projects]


def _scan(hub, token):
    from scripts import activity_history, daily_scope, operating_history
    since, until = _range()
    projects = [p for p in hub.projects(daily_only=True) if not p["demo"] and p["available"]]
    with hub.registry() as db:
        scoped = daily_scope.selected(db) is not None
        inputs = sources(db, projects)
        previous = {p["instance"]: _read(db, p["instance"], p["path"])[1:] for p in projects}
    prior = {uid: pair[0] for uid, pair in previous.items()}
    failed = False
    try:
        results = activity_history.collect(inputs, since, until, prior, scoped) if projects else {}
    except Exception:
        results, failed = {}, True
    for project in projects:
        uid, path = project["instance"], project["path"]
        if not hub.real_project(uid, path):
            continue
        try:
            activity = results.get(uid) or dict(prior[uid], codex="error", git="error")
            if uid in results:
                activity["sampled"] = datetime.now().astimezone().isoformat(timespec="seconds")
            if "error" in (activity.get("codex"), activity.get("git")):
                failed = True
            ops = operating_history.collect(project, *_report_range(), previous[uid][1], remote=True)
            with hub.registry(write=True) as db:
                if db.execute("SELECT token FROM history_settings WHERE id=1").fetchone() != (token,):
                    return True
                if not _linked(db, uid, path):
                    continue
                # A browser job can finish or change scope while disk scanning is in progress.
                project["pulse"] = pulse.read(db, uid, path)[1]
                _, _, latest = _read(db, uid, path)
                for row in latest.get("observations", []):
                    key = row["provider"]
                    if key in pulse.DAILY_WEB and latest["scopes"].get(key) == ops["scopes"].get(key):
                        ops["observations"].append(row)
                ops = operating_history.collect(project, *_report_range(), ops, remote=False)
                _save(db, project, activity, ops)
        except Exception:
            # A broken source must neither clear prior records nor prevent other projects from updating.
            failed = True
    return failed


def _run(hub, token):
    failed = True
    try:
        failed = _scan(hub, token)
    finally:
        with hub.registry(write=True) as db:
            db.execute("UPDATE history_settings SET token='',failed=?,checked=? WHERE token=?",
                       (int(failed), datetime.now().astimezone().isoformat(timespec="seconds"), token))


def refresh(hub, action="refresh", *, daily=False, background=False):
    if action not in ("enable", "pause", "refresh"):
        raise Problem("请核对历史同步设置。")
    with hub.registry(write=True) as db:
        if action == "pause":
            db.execute("UPDATE history_settings SET enabled=0,token='' WHERE id=1")
            return _state(db)
        if action == "enable":
            db.execute("UPDATE history_settings SET enabled=1 WHERE id=1")
        state = _state(db)
        if not state["enabled"] or state["busy"]:
            return state
        if daily and not state["failed"] and state["checked"][:10] == str(date.today()):
            # An early manual preview should not suppress the morning bot.
            if datetime.now().hour < 9 or int(state["checked"][11:13]) >= 9:
                return state
        token = uuid.uuid4().hex
        db.execute("UPDATE history_settings SET token=?,started=? WHERE id=1", (token, int(time.time())))
    if background:
        threading.Thread(target=_run, args=(hub, token), daemon=True).start()
    else:
        _run(hub, token)
    return status(hub)
