"""Isolated history tests. No real projects, providers or linked accounts."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from board import Problem
from scripts import operating_history as history, pulse
from scripts import history as registry
from scripts.hub import Hub


TODAY = date.today()


def day(ago):
    return str(TODAY - timedelta(days=ago))


def source(name, scope="one.example", state="synced", mode="browser"):
    return dict(provider=name, scope=scope, mode=mode, state=state)


def signal(name, ago, **values):
    return dict(provider=name, date=day(ago), metrics=values)


def project(sources, signals):
    return dict(instance="demo-test-id", path="/tmp/isolated", pulse=dict(sources=sources, signals=signals))


class OperatingHistory(unittest.TestCase):
    def read(self, item, previous=None, **options):
        return history.collect(item, day(366), day(0), previous, **options)

    def test_same_day_does_not_join_independent_audiences(self):
        sources = [source("github", "org/demo", mode="api"), source("a7s"),
                   source("usage", "desktop", mode="local")]
        data = [signal("github", 1, visitors=25, clones=5), signal("a7s", 1, visitors=14, views=25),
                signal("usage", 1, activations=2, buyers=0), signal("a7s", 2, visitors=0, views=0),
                signal("github", 3, visitors=18), signal("github", 4, clones=7)]
        result = self.read(project(sources, data))
        self.assertEqual(6, len(result["observations"]))
        desktop, web, repository = result["periods"]
        self.assertEqual(["", "2", "0", "", ""], [desktop[k] for k in
                         ("visitors", "activated", "buyers", "gross", "currency")])
        self.assertEqual(("a7s", "0", ""), (web["provider"], web["visitors"], web["buyers"]))
        self.assertEqual(("github", "18"), (repository["provider"], repository["visitors"]))

    def test_snapshots_events_and_unverified_candidates_are_not_people_or_revenue(self):
        sources = [source(k) for k in ("waitlist", "github_release", "cloudflare", "editorial",
                                       "search_console", "play")]
        sources.append(source("a7s", state="candidate", mode="detected"))
        data = [signal("waitlist", 0, waiting=50),
                dict(signal("github_release", 0, package_downloads=12), version="v1.0"),
                signal("cloudflare", 0, visits_7d=14, views_7d=26),
                signal("editorial", 1, sample_submitted=7, approved=3),
                signal("search_console", 2, clicks=8, impressions=45),
                signal("play", 2, start=2, finish=1, again=0),
                signal("a7s", 1, visitors=11, views=17)]
        report = self.read(project(sources, data))
        self.assertFalse(report["periods"] or report["alerts"])
        self.assertEqual(["day"]*3 + ["rolling7", "snapshot", "snapshot"],
                         sorted(r["kind"] for r in report["observations"]))
        self.assertEqual("v1.0", next(r["version"] for r in report["observations"]
                                     if r["provider"] == "github_release"))

    def test_replacement_catch_up_and_scope_isolation_on_auth_loss(self):
        item = project([source("a7s")], [signal("a7s", 35, visitors=4, views=5),
                                          signal("a7s", 367, visitors=7, views=10),
                                          signal("a7s", -1, visitors=6, views=12)])
        saved = self.read(item)
        self.assertEqual(1, len(saved["periods"]))
        item["pulse"]["signals"] = [signal("a7s", 1, visitors=3, views=8)]
        saved = self.read(item, saved)
        item["pulse"]["signals"] = [signal("a7s", 1, visitors=2, views=7)]
        saved = self.read(item, saved)
        self.assertEqual(["2", "4"], [r["visitors"] for r in saved["periods"]])
        self.assertEqual(saved, self.read(item, saved))
        item["pulse"] = dict(sources=[source("a7s", state="auth")], signals=[])
        saved = self.read(item, saved)
        self.assertTrue(all(p["stale"] for p in saved["periods"]))
        self.assertEqual([dict(provider="a7s", state="auth")], saved["alerts"])
        self.assertFalse(self.read(dict(item, instance="other"), saved)["observations"])
        self.assertFalse(self.read(dict(item, path="/tmp/other"), saved)["observations"])
        item["pulse"] = dict(sources=[source("a7s", scope="other.example")], signals=[])
        self.assertFalse(self.read(item, saved)["periods"])

    def test_local_export_uses_only_bound_scope_and_complete_days_when_collecting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            folder = root / ".handoffdeck"
            folder.mkdir()
            item = project([source("usage", "desktop", mode="local")], [])
            item["path"] = str(root)
            payload = dict(version=1, instance=item["instance"], kind="desktop", verified=True, origin="external",
                           rows=[dict(date=day(200), metrics={"buyers": 2, "returning": 4})])
            (folder / "metrics.json").write_text(json.dumps(payload))
            self.assertEqual([], self.read(item)["observations"])
            self.assertEqual([], self.read(dict(item, demo=True), remote=True)["observations"])
            self.assertEqual([], self.read(dict(item, instance="other"), remote=True)["observations"])
            saved = self.read(item, remote=True)
            self.assertEqual("2", saved["periods"][0]["buyers"])
            self.assertNotIn(directory, json.dumps(saved))
            (folder / "metrics.json").unlink()
            self.assertEqual(saved, self.read(item, saved, remote=True))

    def test_editorial_deep_scan_only_on_authorized_collection_and_not_every_day(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(history.local_usage, "report",
                return_value=[dict(date=day(120), metrics={"delivered": 2})]) as read:
            item = project([source("editorial", "editorial", mode="local")], [])
            item["path"] = str(Path(directory).resolve())
            self.read(item)
            self.read(dict(item, available=False), remote=True)
            read.assert_not_called()
            first = self.read(item, remote=True)
            self.assertEqual(first, self.read(item, first, remote=True))
            self.assertEqual(1, read.call_count)
            self.assertEqual(1, len(first["observations"]))
            self.assertEqual([], first["periods"])

    def test_web_window_only_for_enabled_daily_sources(self):
        old = [dict(date=day(366), metrics=dict(visitors=1, views=4))]
        with self.assertRaises(Problem):
            pulse._rows("a7s", old, TODAY)
        self.assertEqual(1, len(pulse._rows("a7s", old, TODAY, history_window=True)))
        with self.assertRaises(Problem):
            pulse._rows("a7s", [dict(old[0], date=day(367))], TODAY, history_window=True)
        with self.assertRaises(Problem):
            pulse._rows("cloudflare", [dict(date=day(8), metrics=dict(visits_7d=2, views_7d=4))],
                        TODAY, history_window=True)
        source_row = source("search_console")
        with patch("scripts.history.enabled", return_value=False) as enabled:
            self.assertFalse(pulse._web_window(None, source_row, TODAY))
            enabled.return_value = True
            self.assertEqual(dict(history_start=day(366), history_end=day(1)),
                             pulse._web_window(None, source_row, TODAY))
            self.assertFalse(pulse._web_window(None, source("waitlist"), TODAY))
            source_row.update(history_checked=True, last=day(1))
            self.assertFalse(pulse._web_window(None, source_row, TODAY))
            source_row.update(last=day(90))
            self.assertEqual(day(97), pulse._web_window(None, source_row, TODAY)["history_start"])

    def test_long_cli_backfill_is_isolated_from_current_reports_and_honors_pause(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,
                HANDOFFDECK_HOME=str(Path(folder) / "registry"), HANDOFFDECK_UPDATE_CHECK_DISABLED="1"):
            path = Path(folder).resolve() / "app"
            path.mkdir()
            hub = Hub()
            uid = hub.connect(dict(path=str(path), create=True))["instance"]
            pulse.bind(hub, uid, dict(provider="a7s", site="sample1", scope="one.example/myapp/"))
            job, = pulse.synchronize(hub)["browser_jobs"]
            self.assertNotIn("history_start", job)
            with patch.object(registry, "_scan", return_value=False):
                registry.refresh(hub, "enable")
            job, = pulse.synchronize(hub)["browser_jobs"]
            self.assertEqual(day(366), job["history_start"])
            payload = dict(provider="a7s", target=job["target"], scope=job["scope"], state="synced",
                           rows=[dict(date=day(i), metrics=dict(visitors=i, views=2*i)) for i in range(1, 367)])
            cli = str(Path(__file__).resolve().parent / "scripts/hub.py")
            result = subprocess.run([sys.executable, "-I", "-B", cli, "record-report", "--instance", uid],
                                    input=json.dumps(payload), text=True, capture_output=True, timeout=10)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(366, json.loads(result.stdout)["received"])
            item, = hub.projects()
            self.assertEqual(31, len(item["pulse"]["signals"]))
            with hub.registry() as db:
                data = registry.read(db, item, detail=True)
            self.assertEqual(366, len(data["periods"]))
            self.assertEqual("366", data["periods"][-1]["visitors"])
            next_job, = pulse.synchronize(hub)["browser_jobs"]
            self.assertNotIn("history_start", next_job)
            registry.refresh(hub, "pause")
            with self.assertRaises(Problem):
                pulse.record(hub, uid, payload)
            with hub.registry() as db:
                self.assertEqual({}, registry.read(db, item, detail=True))
