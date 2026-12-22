"""Private hub timers. Keep one live start and only per-day totals once stopped."""
from datetime import date, datetime, timedelta
import time

from board import Problem


def _bounds(day):
    try:
        local = date.fromisoformat(day)
        if local.isoformat() != day:
            raise ValueError
        # Resolve each local midnight separately. A civil day may be 23 or 25 hours.
        return _midnight(local), _midnight(local + timedelta(days=1))
    except (TypeError, ValueError, OverflowError, OSError):
        raise Problem("请核对计时日期。", code="invalid_time") from None


def _midnight(local):
    return int(datetime.combine(local, datetime.min.time()).timestamp())


def _init(db):
    db.execute("CREATE TABLE IF NOT EXISTS focus_clock (id INTEGER PRIMARY KEY CHECK (id=1), "
               "version INTEGER NOT NULL, running TEXT NOT NULL, started INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO focus_clock VALUES (1, 0, '', 0)")
    db.execute("CREATE TABLE IF NOT EXISTS focus_days (ref TEXT NOT NULL, day TEXT NOT NULL, "
               "seconds INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(ref, day))")


def _clock(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='focus_clock'").fetchone():
        return None
    return db.execute("SELECT version, running, started FROM focus_clock WHERE id=1").fetchone()


def _snapshot(db, day, bounds, now, clock):
    result = dict(version=0, day_seconds=0, running="", items={}, projects={})
    if clock is None:
        return result
    result["version"], running, started = clock
    result["running"] = running
    items = result["items"]
    for ref, seconds, today, done in db.execute(
            "SELECT ref, SUM(seconds), SUM(CASE WHEN day=? THEN seconds ELSE 0 END), "
            "MAX(CASE WHEN day=? THEN done ELSE 0 END) FROM focus_days GROUP BY ref", (day, day)):
        items[ref] = dict(seconds=seconds, today_seconds=today, done=bool(done))
    if running:
        row = items.setdefault(running, dict(seconds=0, today_seconds=0, done=False))
        row["seconds"] += max(0, now - started)
        row["today_seconds"] += max(0, min(now, bounds[1]) - max(started, bounds[0]))
    projects = result["projects"]
    for ref, item in items.items():
        instance = ref.partition(":")[0]
        projects[instance] = projects.get(instance, 0) + item["seconds"]
        result["day_seconds"] += item["today_seconds"]
    return result


def read_time(hub, day):
    """Observe the live clock without changing either the registry or a project."""
    bounds = _bounds(day)
    with hub.registry() as db:
        return _snapshot(db, day, bounds, int(time.time()), _clock(db))


def _settle(db, ref, started, now):
    while started < now:
        local = date.fromtimestamp(started)
        end = min(now, _midnight(local + timedelta(days=1)))
        db.execute("INSERT INTO focus_days (ref, day, seconds) VALUES (?, ?, ?) "
                   "ON CONFLICT(ref, day) DO UPDATE SET seconds=seconds+excluded.seconds",
                   (ref, local.isoformat(), end - started))
        started = end


def pause_project(db, instance):
    """Called inside the disconnect transaction, even when the board is unavailable."""
    clock = _clock(db)
    if clock and clock[1].startswith(instance + ":"):
        _settle(db, clock[1], clock[2], int(time.time()))
        db.execute("UPDATE focus_clock SET running='', started=0, version=version+1 WHERE id=1")


def apply_time(hub, day, ref, instance, action, version):
    """The caller validates the reference against the project's available actions."""
    bounds = _bounds(day)
    if (action not in ("start", "pause", "done", "undo") or type(version) is not int or version < 0
            or not isinstance(ref, str) or not isinstance(instance, str) or not instance
            or not ref.startswith(instance + ":")):
        raise Problem("请核对计时操作和版本。", code="invalid_time")
    with hub.registry(write=True) as db:
        if not db.execute("SELECT 1 FROM projects WHERE instance=?", (instance,)).fetchone():
            raise Problem("项目已移出总览。", 409, code="focus_changed")
        _init(db)
        now = int(time.time())
        clock = _clock(db)
        revision, running, started = clock
        if version != revision:
            raise Problem("计时或今日处理状态已更改，请刷新后重试。", status=409, code="time_conflict",
                          current=_snapshot(db, day, bounds, now, clock))
        next_ref = running
        if action == "start":
            next_ref = ref
        elif action in ("pause", "done") and running == ref:
            next_ref = ""
        switched = running != next_ref
        if running and switched:
            _settle(db, running, started, now)
        if action == "start" and switched:
            # A timer stopped within its first second should still have a zero entry.
            db.execute("INSERT OR IGNORE INTO focus_days (ref, day) VALUES (?, ?)", (ref, day))
        marked = 0
        if action == "done":
            marked = db.execute("INSERT INTO focus_days (ref, day, done) VALUES (?, ?, 1) "
                                "ON CONFLICT(ref, day) DO UPDATE SET done=1 WHERE done=0", (ref, day)).rowcount
        elif action in ("undo", "start"):
            marked = db.execute("UPDATE focus_days SET done=0 WHERE ref=? AND day=? AND done=1",
                                (ref, day)).rowcount
        if switched or marked:
            if switched:
                started = now if next_ref else 0
            db.execute("UPDATE focus_clock SET version=version+1, running=?, started=? WHERE id=1",
                       (next_ref, started))
        return _snapshot(db, day, bounds, now, _clock(db))
