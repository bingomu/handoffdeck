"""Isolated checks for discovery, daily refresh, scope and report integrity."""
from datetime import date, timedelta
import json
import os
from unittest.mock import patch

from board import Board, Problem
from scripts import pulse
from scripts.hub import Hub
from test_board import BoardFixture


class PulseTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a), HANDOFFDECK_QWEN="",
                         HANDOFFDECK_ARCHIFY="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        self.b.mkdir()
        self.root = self.b.resolve()
        self.uid = self.hub.connect(dict(path=str(self.root), create=True))["instance"]
        self.source = dict(provider="search_console", scope="one.example")
        self.day = str(date.today() - timedelta(days=1))
        self.row = dict(date=self.day, metrics=dict(clicks=0, impressions=43))

    def check(self):
        return self.hub.projects()[0]["pulse"]

    def setup_report(self):
        pulse.bind(self.hub, self.uid, self.source)
        job, = pulse.synchronize(self.hub)["browser_jobs"]
        return dict(provider=job["provider"], target=job["target"], state="synced", rows=[self.row])

    def test_discovery_never_executes_scripts_or_infers_live_usage(self):
        (self.root / "index.html").write_text('<script src="https://a7s.ai/js/a7s.js">throw 1</script>')
        for file in ("credentials.js", "token.js", ".env.js", "dist/code.js", "tests/code.js"):
            (self.root / file).parent.mkdir(exist_ok=True)
            (self.root / file).write_text("posthog.init('hidden')")
        target = self.a.resolve() / "test.js"
        target.write_text("umami.track('hidden')")
        (self.root / "linked.js").symlink_to(target)
        self.assertEqual([], pulse.synchronize(self.hub, background=True)["projects"])
        result = pulse.run_http(self.hub, dict(instances=[self.uid]), Board(self.root, self.uid))
        self.assertEqual({"checked": 1}, result)
        summary = self.check()
        self.assertEqual([("a7s", "candidate")], [(s["provider"], s["state"]) for s in summary["sources"]])
        self.assertNotIn("hidden", json.dumps(summary))
        self.assertEqual([], summary["signals"])
        self.assertTrue(pulse.synchronize(self.hub, background=True)["projects"])

    def test_reject_untrusted_targets_dates_and_counts(self):
        for bad in (dict(self.source, scope="one.example@evil.example"),
                    dict(self.source, links=["https://evil.example"]),
                    dict(provider="a7s", scope="one.example/foo/", site=123456),
                    dict(provider="a7s", scope="one.example/../", site="www123")):
            with self.assertRaises(Problem):
                pulse.bind(self.hub, self.uid, bad)
        data = self.setup_report()
        with self.assertRaises(Problem):
            pulse.bind(self.hub, self.uid, dict(self.source, scope="two.example"))
        for bad in (dict(target="other"), dict(state="auth"), dict(rows=[]), dict(rows=[self.row] * 2),
                    dict(rows=[dict(self.row, date=str(date.today()))]),
                    dict(rows=[dict(self.row, metrics=dict(visits=1, views=4))]),
                    dict(rows=[dict(self.row, metrics=dict(clicks=False, impressions=2))]),
                    dict(rows=[dict(self.row, metrics=dict(clicks=-1, impressions=2))])):
            with self.assertRaises(Problem):
                pulse.record(self.hub, self.uid, dict(data, **bad))
        self.assertEqual([], self.check()["signals"])

    def test_failed_auth_preserves_history_without_stale_priorities(self):
        data = self.setup_report()
        for _ in range(2):
            pulse.record(self.hub, self.uid, data)
        stored = [dict(self.row, provider="search_console")]
        self.assertEqual(stored, self.hub.projects(for_today=True)[0]["signals"])
        for state in ("auth", "error", "empty"):
            pulse.record(self.hub, self.uid, dict(data, rows=[], state=state))
            self.assertEqual(stored, self.check()["signals"])
            self.assertEqual([], self.hub.projects(for_today=True)[0]["signals"])
            self.assertEqual(state, self.check()["sources"][0]["state"])
        pulse.record(self.hub, self.uid, dict(data, rows=[dict(self.row, metrics=dict(clicks=1, impressions=45))]))
        self.assertEqual(1, len(self.check()["signals"]))
        self.assertEqual(1, self.check()["signals"][0]["metrics"]["clicks"])
        self.assertEqual(self.check(), pulse.on_board(self.hub.folder, Board(self.root), Board(self.root).info()))

    def test_projects_cannot_claim_each_others_reports(self):
        data = self.setup_report()
        second = self.root / "second"
        second.mkdir()
        other = self.hub.connect(dict(path=str(second), create=True))["instance"]
        pulse.bind(self.hub, other, self.source)
        pulse.synchronize(self.hub)
        with self.assertRaises(Problem):
            pulse.record(self.hub, other, data)
        with self.assertRaises(Problem):
            pulse.run_http(self.hub, dict(instances=[other]), Board(self.root, self.uid))
        with self.assertRaises(Problem):
            pulse.run_http(self.hub, dict(instances=None))
        second.rename(self.root / "moved")
        result = pulse.synchronize(self.hub)
        self.assertEqual(["check_failed"], [p["error"] for p in result["projects"] if "error" in p])
        self.assertEqual([self.uid], [b["instance"] for b in result["browser_jobs"]])

    def test_waitlist_records_only_the_observed_number_today(self):
        source = dict(provider="waitlist", account="b" * 32, scope="app.one.example",
                      database="a1234567-89ab-cdef-0123-456789abcdef")
        for bad in (dict(account="other"), dict(database="../bad"), dict(scope="app.one.example/path/"),
                    dict(query="SELECT * FROM recipients")):
            with self.assertRaises(Problem):
                pulse.bind(self.hub, self.uid, dict(source, **bad))
        pulse.bind(self.hub, self.uid, source)
        job, = pulse.synchronize(self.hub)["browser_jobs"]
        self.assertEqual(job["query"], "SELECT COUNT(*) AS waiting FROM recipients WHERE state='waiting'")
        self.assertTrue(job["links"][0].endswith("/workers/d1/databases/" + source["database"]))
        row = dict(date=str(date.today()), metrics={"waiting": 0})
        data = dict(state="synced", provider="waitlist", scope=source["scope"], target=job["target"], rows=[row])
        for bad in (dict(date=self.day), dict(metrics=dict(waiting=1, personal_data="hidden")),
                    dict(metrics=dict(waiting=-1)), dict(metrics=dict(waiting=True))):
            with self.assertRaises(Problem):
                pulse.record(self.hub, self.uid, dict(data, rows=[dict(row, **bad)]))
        pulse.record(self.hub, self.uid, data)
        self.assertEqual(self.check()["signals"], [dict(row, provider="waitlist")])
        self.assertNotIn(source["database"], json.dumps(self.check()))
        # A second snapshot of today's queue replaces the first. The total
        # counts currently waiting recipients, not daily new registrations.
        row["metrics"]["waiting"] = 2
        pulse.record(self.hub, self.uid, data)
        self.assertEqual(self.check()["signals"], [dict(row, provider="waitlist")])

    def test_shared_sites_require_verified_scope_and_do_not_cross_attribute(self):
        parent = "one.example"
        site = dict(provider="cloudflare", account="a" * 32, site="1" * 32, parent=parent)
        for bad in (parent, "otherone.example", "app.one.example.bad", "one.example/../", "one.example//abc/",
                    "one.example/?other/", "one.example/#in/", "one.example/alpha%2Fbeta/"):
            with self.assertRaises(Problem):
                pulse.bind(self.hub, self.uid, dict(site, scope=bad))
        second = self.root / "second"
        second.mkdir()
        other = self.hub.connect(dict(path=str(second), create=True))["instance"]
        pulse.bind(self.hub, self.uid, dict(site, scope="app.one.example"))
        pulse.bind(self.hub, other, dict(site, scope="one.example/tool/en/"))
        jobs = {j["instance"]: j for j in pulse.synchronize(self.hub)["browser_jobs"]}
        first, second = jobs[self.uid], jobs[other]
        self.assertTrue(first["require_scope"] and second["require_scope"])
        self.assertEqual((first["host"], first["exact_path"]), ("app.one.example", ""))
        self.assertEqual((second["host"], second["exact_path"]), ("one.example", "/tool/en/"))
        for url in first["links"]:
            self.assertTrue(url.endswith("&excludeBots=Yes&host=app.one.example&time=7d"))
        for url in second["links"]:
            self.assertTrue(url.endswith("&excludeBots=Yes&host=one.example&path=%2Ftool%2Fen%2F&time=7d"))
        row = dict(date=str(date.today()), metrics=dict(visits_7d=3, views_7d=5))
        report = dict(provider="cloudflare", target=first["target"], state="synced", rows=[row])
        for extra in ({}, dict(scope=parent), dict(scope=second["scope"]),
                      dict(target=second["target"], scope=first["scope"])):
            with self.assertRaises(Problem):
                pulse.record(self.hub, self.uid, dict(report, **extra))
        pulse.record(self.hub, self.uid, dict(report, scope=first["scope"]))
        summaries = {p["instance"]: p["pulse"]["signals"] for p in self.hub.projects()}
        self.assertEqual(summaries[self.uid], [dict(row, provider="cloudflare")])
        self.assertEqual(summaries[other], [])

    def test_new_browser_source_runs_after_already_completed_daily_check(self):
        from datetime import datetime
        with patch.object(pulse, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.now().astimezone().replace(hour=11)
            pulse.record(self.hub, self.uid, self.setup_report())
            pulse.bind(self.hub, self.uid, dict(provider="a7s", site="123abc", parent="one.example",
                                                scope="shop.one.example/preview/en/"))
            job, = pulse.synchronize(self.hub, daily=True)["browser_jobs"]
            self.assertEqual((job["provider"], job["host"], job["exact_path"]),
                             ("a7s", "shop.one.example", "/preview/en/"))
            self.assertTrue(job["links"][0].endswith("?f=page_url%3Ashop.one.example%2Fpreview%2Fen%2F"))
            self.assertTrue(job["require_scope"])
            pulse.record(self.hub, self.uid, dict(provider="a7s", state="auth", scope=job["scope"],
                                                 rows=[], target=job["target"]))
            retry, = pulse.synchronize(self.hub, daily=True)["browser_jobs"]
            self.assertEqual(retry["target"], job["target"])

    def test_narrow_legacy_path_binding_keeps_history_and_invalidates_old_target(self):
        base = "https://a7s.ai/zh/dashboard/sites/abc123?f=page%3A%2Ftool%2F"
        legacy = dict(provider="a7s", scope="one.example/tool/", links=[base, base + "&metric=pageviews"])
        path, rev, summary, _, _ = pulse._get(self.hub, self.uid)
        pulse._write(self.hub, self.uid, path, rev, summary, {"a7s": legacy})
        job, = pulse.synchronize(self.hub)["browser_jobs"]
        data = dict(provider="a7s", target=job["target"], state="synced",
                    rows=[dict(date=self.day, metrics=dict(views=2, visitors=1))])
        pulse.record(self.hub, self.uid, data)
        saved = self.check()["signals"]
        request = dict(provider="a7s", scope="one.example/tool/", site="abc123")
        for change in (dict(site="abc999"), dict(scope="other.example/tool/"), dict(scope="one.example/shop/")):
            with self.assertRaises(Problem):
                pulse.bind(self.hub, self.uid, dict(request, **change))
        pulse.bind(self.hub, self.uid, request)
        exact, = pulse.synchronize(self.hub, daily=True)["browser_jobs"]
        self.assertNotEqual(exact["target"], data["target"])
        self.assertEqual(self.check()["signals"], saved)
        self.assertEqual(self.check()["sources"][0]["state"], "pending")
        with self.assertRaises(Problem):
            pulse.record(self.hub, self.uid, dict(data, scope=request["scope"]))
        pulse.record(self.hub, self.uid, dict(data, scope=request["scope"], target=exact["target"]))
        self.assertEqual(self.check()["signals"], saved)

    def test_ninety_editorial_days_not_clipped_to_browser_retention(self):
        rows = [dict(date=str(date.today() - timedelta(days=i)), metrics=dict(submitted=1, approved=2))
                for i in range(1, 91)]
        report = dict(version=1, kind="editorial", origin="internal", instance=self.uid, verified=True, rows=rows)
        (self.root / ".handoffdeck" / "editorial.json").write_text(json.dumps(report), encoding="utf-8")
        pulse.synchronize(self.hub)
        pulse.synchronize(self.hub)
        expected = [dict(row, provider="editorial") for row in reversed(rows)]
        self.assertEqual(expected, self.check()["signals"])
        with self.assertRaises(Problem):
            pulse._rows("editorial", [dict(rows[0], date=str(date.today()-timedelta(days=91)))], date.today())

    def test_github_release_snapshot_retains_version_without_overwriting_traffic(self):
        traffic = dict(provider="github", date=self.day, metrics={"views": 4})
        with patch.object(pulse.github_data, "detect", return_value="example/one") as detect, \
                patch.object(pulse.github_data, "report", return_value=[dict(date=self.day, metrics={"views": 4})]) as read, \
                patch.object(pulse.github_data, "latest_package",
                             side_effect=[None, ("v1", 7), ("v1", 8), OSError(), ("v2", 0)]) as package:
            pulse.synchronize(self.hub)
            self.assertEqual(self.check()["signals"], [traffic])
            for version, count in (("v1", 7), ("v1", 8), ("v2", 0)):
                result = pulse.synchronize(self.hub)
                source = next(s for s in result["projects"][0]["sources"] if s["provider"] == "github_release")
                self.assertEqual((source["version"], source["state"]), (version, "synced"))
                snap = dict(provider="github_release", version=version, date=str(date.today()),
                            metrics={"package_downloads": count})
                self.assertCountEqual(self.check()["signals"], [traffic, snap])
                if count == 8:
                    pulse.synchronize(self.hub)
                    self.assertEqual(self.hub.projects(for_today=True)[0]["signals"], [traffic])
                    self.assertCountEqual(self.check()["signals"], [traffic, snap])
            detect.return_value = "other/owner"
            pulse.synchronize(self.hub)
            self.assertFalse(self.hub.projects(for_today=True)[0]["signals"])
            self.assertEqual(read.call_count, 5)
            self.assertEqual(package.call_count, 5)

    def test_daily_dedup_and_changed_remote_retain_the_original_scope(self):
        from datetime import datetime
        now = datetime.now().astimezone().replace(hour=11)
        with patch.object(pulse, "datetime", wraps=datetime) as clock, \
                patch.object(pulse.github_data, "detect", return_value="example/one") as detect, \
                patch.object(pulse.github_data, "latest_package", return_value=None), \
                patch.object(pulse.github_data, "report", return_value=[dict(date=self.day, metrics={"views": 4})]) as read:
            clock.now.return_value = now
            report = self.setup_report()
            pulse.record(self.hub, self.uid, report)
            self.assertEqual([], pulse.synchronize(self.hub, daily=True)["browser_jobs"])
            read.assert_called_once()
            detect.return_value = "example/two"
            pulse.synchronize(self.hub)
            read.assert_called_once()
            old = next(s for s in self.check()["sources"] if s["provider"] == "github")
            self.assertEqual(("error", "example/one"), (old["state"], old["scope"]))
            self.assertTrue(any(s["provider"] == "github" for s in self.check()["signals"]))
