"""Opt-in, machine-local daily collection. No model calls, task execution or approvals."""
import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
import sys
import time

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from board import Problem
from scripts import creation_review, creation_sources
from scripts.launch import project_board


def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS creation_watch (instance TEXT PRIMARY KEY, path TEXT NOT NULL,"
               " links TEXT NOT NULL, day TEXT NOT NULL, lease REAL NOT NULL DEFAULT 0,"
               " last_added INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'ready')")


def due_day(now):
    return str(now.date() - timedelta(days=int((now.hour, now.minute) < (9, 15))))


def enable(hub, board, links=()):
    """Local operator only. Register after the initial review. Never infer aliases from project files."""
    info = board.info()
    uid, path = board.expect_instance, str(board.folder.parent)
    if info["demo"] or not uid or info["instance"] != uid:
        raise Problem("请先核对项目实例。")
    with hub.registry(write=True) as db:
        if not db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (uid, path)).fetchone():
            raise Problem("请先接入这个项目。")
        db.execute("INSERT INTO creation_watch(instance,path,links,day) VALUES(?,?,?,?) "
                   "ON CONFLICT(instance) DO UPDATE SET links=excluded.links WHERE path=excluded.path",
                   (uid, path, json.dumps(links), due_day(datetime.now())))


def tick(hub, now=None):
    """Run at 09:15 local or catch up after sleep. A short lease also covers simultaneous launchers."""
    from scripts.hub import registered_path
    from scripts.daily_scope import selected
    now = now or datetime.now()
    day = due_day(now)
    with hub.registry() as db:
        allowed = selected(db)
        pending = db.execute("SELECT instance,path,links FROM creation_watch JOIN projects USING(instance,path)"
                             " WHERE demo=0 AND day<? AND lease<?", (day, time.time())).fetchall()
    report = dict(checked=0, added=0, failed=0, partial=0)
    for uid, path, links in pending:
        if allowed is not None and uid not in allowed:
            continue
        lease = time.time() + 1800
        with hub.registry(write=True) as db:
            if not db.execute("UPDATE creation_watch SET lease=? WHERE instance=? AND path=? AND links=? "
                              "AND day<? AND lease<?", (lease, uid, path, links, day, time.time())).rowcount:
                continue
        try:
            board = project_board(registered_path(path), uid)
            if board.info()["demo"]:
                raise ValueError
            data = creation_sources.collect(board, links=json.loads(links))
            partial = any(data["coverage"].get(k) for k in ("errors", "truncated"))
            # Read potentially large logs outside either write transaction. Recheck consent before appending.
            with hub.registry(write=True) as db:
                if not db.execute("SELECT 1 FROM creation_watch JOIN projects USING(instance,path) "
                                  "WHERE instance=? AND path=? AND demo=0 AND lease=? AND links=?",
                                  (uid, path, lease, links)).fetchone():
                    continue
                added = creation_review.organize(board, {"lang": "zh"}, automatic=True, sources=data)["added"]
                db.execute("UPDATE creation_watch SET lease=0,day=?,last_added=?,status=? WHERE instance=?",
                           (day, added, "partial" if partial else "ok", uid))
            report["checked"] += 1
            report["added"] += added
            report["partial"] += int(partial)
        except (Problem, ValueError, TypeError, RuntimeError, OSError, sqlite3.Error, KeyError, OverflowError):
            # A missing or replaced project must not block another. Retry later without logging content.
            with hub.registry(write=True) as db:
                db.execute("UPDATE creation_watch SET status='failed' WHERE instance=? AND lease=?", (uid, lease))
            report["failed"] += 1
    return report


def main():
    from scripts.hub import Hub, data_folder, registered_path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-instance", required=True, help="Local portfolio instance")
    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("--run", action="store_true")
    op.add_argument("--status", action="store_true")
    op.add_argument("--enable", metavar="PROJECT_INSTANCE")
    op.add_argument("--disable", metavar="PROJECT_INSTANCE")
    args = parser.parse_args()
    if not (data_folder() / "projects.sqlite3").is_file():
        parser.error("Missing portfolio")
    hub = Hub()
    if args.expect_instance != hub.instance:
        parser.error("Portfolio changed")
    if args.run:
        report = tick(hub)
        print(json.dumps(report))
        return int(bool(report["failed"]))
    if args.enable:
        with hub.registry() as db:
            row = db.execute("SELECT path FROM projects WHERE instance=? AND demo=0", (args.enable,)).fetchone()
        if not row:
            parser.error("Unknown project")
        enable(hub, project_board(registered_path(row[0]), args.enable))
    with hub.registry(write=bool(args.disable)) as db:
        if args.disable:
            db.execute("DELETE FROM creation_watch WHERE instance=?", (args.disable,))
        print(json.dumps([dict(instance=i, day=d, status=s, added=n) for i,d,s,n in db.execute(
            "SELECT instance,day,status,last_added FROM creation_watch")]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
