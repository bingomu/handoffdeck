"""Check the shared registry without opening a real session index or Git checkout."""
import json
import os
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import focus_time, history, pulse
from scripts.hub import Hub


class LocalHistory(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        path = Path(root.name).resolve()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(path/"hub"), CODEX_HOME=str(path/"codex"),
                         HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        app = path/"app"
        app.mkdir()
        self.uid = self.hub.connect(dict(path=str(app), create=True))["instance"]
        self.day = str(date.today())
        self.earlier = str(date.today()-timedelta(days=3))
        self.data = {self.uid:dict(codex="ok", git="missing", _cache={"private":[]},
                                   days=[dict(date=self.earlier, seconds=500, events=4),
                                         dict(date=self.day, seconds=120, events=3)])}

    def test_opt_in_daily_idempotence_pause_and_timer_override(self):
        with patch("scripts.activity_history.collect", return_value=self.data) as scan:
            history.refresh(self.hub)
            scan.assert_not_called()
            self.assertFalse(history.refresh(self.hub,"enable")["failed"])
            pulse.synchronize(self.hub, daily=True, background=True)
            scan.assert_called_once()
            with self.hub.registry(write=True) as db:
                focus_time._init(db)
                db.execute("INSERT INTO focus_days VALUES(?,?,?,?)",(self.uid+":a",self.earlier,300,0))
                db.execute("UPDATE history_settings SET checked=''")
            pulse.synchronize(self.hub, daily=True, background=True)
            self.assertEqual(scan.call_count, 2)
            p, = self.hub.projects(with_logos=True)
            h = p["history"]
            self.assertEqual((300,120,7), (h["timed"],h["estimate"],h["events"]))
            self.assertNotIn("private", json.dumps(h))
            self.assertEqual([], p["journey"]["periods"])
            history.refresh(self.hub, "pause")
            self.assertNotIn("history", self.hub.projects(with_logos=True)[0])
            history.refresh(self.hub, daily=True)
            self.assertEqual(scan.call_count, 2)

    def test_pausing_during_disk_read_discards_late_results(self):
        def pause(*args):
            history.refresh(self.hub, "pause")
            return self.data
        with patch("scripts.activity_history.collect", side_effect=pause):
            self.assertFalse(history.refresh(self.hub,"enable")["enabled"])
        with self.hub.registry() as db:
            self.assertFalse(db.execute("SELECT 1 FROM project_history").fetchall())

    def test_browser_access_survives_daily_redaction_and_clears_when_restored(self):
        from scripts import daily
        pulse.bind(self.hub, self.uid, dict(provider="search_console", scope="www.example.org"))
        job, = pulse.synchronize(self.hub)["browser_jobs"]
        data = dict(provider=job["provider"], scope=job["scope"], target=job["target"], rows=[])
        pulse.record(self.hub, self.uid, dict(data, state="auth"))
        request, = daily.today(self.hub, preview=True)["access"]
        self.assertEqual(["search_console"], request["sources"])
        self.assertNotIn("www.example.org", json.dumps(request))
        pulse.record(self.hub, self.uid, dict(data, state="empty"))
        self.assertEqual([], daily.today(self.hub, preview=True)["access"])

    def test_only_explicit_denial_enters_daily_access_requests(self):
        self.data[self.uid].update(codex="denied",git="partial")
        with patch("scripts.activity_history.collect", return_value=self.data):
            history.refresh(self.hub,"enable")
        p, = self.hub.projects(for_today=True)
        self.assertEqual(["codex"], p["access_needed"])
        self.assertNotIn("history", p)
