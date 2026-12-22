"""Hub-only time records, using a private registry and a controllable server clock."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import time
import unittest
from unittest.mock import patch

from board import Problem
from scripts.focus_time import apply_time, pause_project, read_time
from scripts.hub import Hub


A = "a:step:validate"
B = "b:task:U-1"
C = "a:task:U-1"


class FocusTimeTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, HANDOFFDECK_HOME=folder.name)
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        with self.hub.registry(write=True) as db:
            db.executemany("INSERT INTO projects VALUES (?, ?, ?, 0)", [(i, i, i) for i in "ab"])
        clock = patch("scripts.focus_time.time")
        self.now = clock.start().time
        self.addCleanup(clock.stop)
        self.at("2026-12-17 11:20:00")

    def at(self, stamp):
        self.day = stamp[:10]
        self.now.return_value = datetime.fromisoformat(stamp).timestamp()

    def act(self, ref, action, version):
        return apply_time(self.hub, self.day, ref, ref.split(":")[0], action, version)

    def test_legacy_registry_read_and_unrelated_disconnect_do_not_write(self):
        before = self.hub.path.read_bytes()
        self.assertEqual(read_time(self.hub, self.day), dict(version=0, running="", day_seconds=0,
                                                             projects={}, items={}))
        with self.hub.registry(write=True) as db:
            pause_project(db, "a")
        for args in (("a", "pause", True), ("b", "done", 0), ("a", "toggle", 0)):
            with self.assertRaises(Problem):
                apply_time(self.hub, self.day, A, *args)
        with self.assertRaises(Problem) as stale:
            self.act(A, "start", 7)
        self.assertEqual(stale.exception.status, 409)
        self.assertEqual(self.hub.path.read_bytes(), before)

    def test_one_live_timer_survives_reopen_and_switches_projects(self):
        self.act(A, "start", 0)
        self.at("2026-12-17 11:20:15")
        snapshot = self.act(A, "start", 1)
        self.assertEqual(snapshot["version"], 1)
        self.assertEqual(snapshot["running"], A)
        self.assertEqual(snapshot["items"][A]["seconds"], 15)
        self.assertEqual(read_time(Hub(), self.day), snapshot)
        self.at("2026-12-17 11:20:20")
        self.act(B, "start", 1)
        self.at("2026-12-17 11:20:55")
        self.assertEqual(self.act(A, "pause", 2)["running"], B)
        self.assertEqual(self.act(A, "done", 2)["running"], B)
        self.at("2026-12-17 11:21:00")
        self.act(C, "start", 3)
        self.at("2026-12-17 11:21:11")
        snapshot = self.act(C, "pause", 4)
        self.assertEqual(snapshot["projects"], {"a": 31, "b": 40})
        self.assertEqual(snapshot["day_seconds"], 71)
        self.assertEqual(snapshot["running"], "")
        self.assertTrue(snapshot["items"][A]["done"])
        self.assertEqual(snapshot["items"][B], dict(seconds=40, today_seconds=40, done=False))
        self.at("2026-12-17 12:00:00")
        self.assertEqual(read_time(Hub(), self.day), snapshot)

    def test_midnight_done_undo_and_restart_keep_elapsed_time(self):
        self.at("2026-12-17 23:59:40")
        self.act(A, "start", 0)
        self.at("2026-12-18 00:00:06")
        active = read_time(self.hub, self.day)
        self.assertEqual(active["running"], A)
        self.assertEqual(active["items"][A], dict(seconds=26, today_seconds=6, done=False))
        done = self.act(A, "done", 1)
        self.assertEqual(done["running"], "")
        self.assertEqual(done["items"][A], dict(seconds=26, today_seconds=6, done=True))
        self.at("2026-12-18 00:35:00")
        self.assertEqual(self.act(A, "done", 2), done)
        self.assertEqual(self.act(A, "undo", 2)["items"], active["items"])
        self.act(A, "done", 3)
        self.assertFalse(self.act(A, "start", 4)["items"][A]["done"])
        self.at("2026-12-18 00:35:10")
        self.act(A, "done", 5)
        self.at("2026-12-19 00:00:00")
        next_day = read_time(self.hub, self.day)
        self.assertEqual(next_day["items"][A], dict(seconds=36, today_seconds=0, done=False))
        self.assertEqual(next_day["day_seconds"], 0)
        self.assertEqual(read_time(self.hub, "2026-12-17")["day_seconds"], 20)
        self.assertEqual(read_time(self.hub, "2026-12-18")["items"][A],
                         dict(seconds=36, today_seconds=16, done=True))

    def test_concurrent_first_writes_only_one_wins(self):
        other = Hub()
        gate = Barrier(2)

        def start(hub, ref):
            gate.wait(timeout=5)
            try:
                return apply_time(hub, self.day, ref, ref[0], "start", 0)
            except Problem as exc:
                return exc

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(start, (self.hub, other), (A, B)))
        conflict, = (r for r in results if isinstance(r, Problem))
        saved, = (r for r in results if isinstance(r, dict))
        self.assertEqual((conflict.status, conflict.body["code"]), (409, "time_conflict"))
        self.assertEqual(conflict.body["current"], saved)
        self.assertEqual(read_time(other, self.day), saved)
        self.assertEqual(set(saved["items"]), {saved["running"]})
        self.assertEqual(saved["version"], 1)

    def test_immediate_pause_and_done_without_timer_survive_another_process(self):
        self.act(A, "start", 0)
        self.assertEqual(self.act(A, "pause", 1)["items"][A]["seconds"], 0)
        saved = self.act(B, "done", 2)
        script = ("import json, sys; from scripts.hub import Hub; from scripts.focus_time import read_time; "
                  "print(json.dumps(read_time(Hub(), sys.argv[1])))")
        output = subprocess.check_output([sys.executable, "-B", "-c", script, self.day],
                                         cwd=Path(__file__).resolve().parent, timeout=10)
        self.assertEqual(json.loads(output), saved)
        self.assertEqual(read_time(self.hub, "2026-12-18")["items"][B],
                         dict(seconds=0, today_seconds=0, done=False))

    def test_disconnect_stops_only_its_own_timer_and_rolls_back_on_failure(self):
        self.act(A, "start", 0)
        self.at("2026-12-17 11:20:02")
        with self.hub.registry(write=True) as db:
            pause_project(db, "b")
        self.assertEqual(read_time(self.hub, self.day)["running"], A)
        with self.assertRaises(RuntimeError):
            with self.hub.registry(write=True) as db:
                pause_project(db, "a")
                raise RuntimeError("disconnect aborted")
        self.at("2026-12-17 11:20:04")
        with self.hub.registry(write=True) as db:
            pause_project(db, "a")
        self.at("2026-12-17 11:21:00")
        result = read_time(self.hub, self.day)
        self.assertEqual((result["version"], result["day_seconds"], result["running"]), (2, 4, ""))

    @unittest.skipUnless(hasattr(time, "tzset"), "requires process-local timezone selection")
    def test_pause_across_dst_midnights(self):
        try:
            with patch.dict(os.environ, TZ="America/Los_Angeles"):
                time.tzset()
                for ref, start, middle, stop, hours, version in (
                        (A, "2026-03-07", "2026-03-08", "2026-03-09", 23, 0),
                        (B, "2026-10-31", "2026-11-01", "2026-11-02", 25, 2)):
                    with self.subTest(day=middle):
                        self.at(start + " 23:59:55")
                        self.act(ref, "start", version)
                        self.at(stop + " 00:00:03")
                        self.assertEqual(read_time(self.hub, middle)["day_seconds"], hours * 3600)
                        result = self.act(ref, "pause", version + 1)
                        self.assertEqual(result["items"][ref]["seconds"], hours * 3600 + 8)
                        self.assertEqual(result["day_seconds"], 3)
                        self.assertEqual(read_time(self.hub, middle)["day_seconds"], hours * 3600)
                        self.assertEqual(read_time(self.hub, start)["day_seconds"], 5)
        finally:
            time.tzset()
