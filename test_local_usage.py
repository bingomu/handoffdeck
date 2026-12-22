"""Only synthetic usage summaries in temporary, local-only projects."""
from datetime import date, timedelta
import json
import os
from unittest.mock import patch

from scripts import local_usage, pulse
from scripts.hub import Hub
from test_board import BoardFixture


class UsageTest(BoardFixture):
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
        self.path = self.root / ".handoffdeck" / "metrics.json"
        self.day = date.today() - timedelta(days=1)

    def write(self, **changes):
        doc = dict(version=1, origin="external", verified=True, kind="game", instance=self.uid,
                   rows=[self.row(0, players=4, completions=3, replays=0)])
        self.path.write_text(json.dumps({**doc, **changes}), encoding="utf-8")

    def row(self, offset=0, **metrics):
        return dict(date=str(self.day + timedelta(days=offset)), metrics=metrics)

    def sync(self):
        pulse.synchronize(self.hub)
        summary = self.hub.projects()[0]["pulse"]
        state = next((s["state"] for s in summary["sources"] if s["provider"] == "usage"), None)
        return state, [s["metrics"] for s in summary["signals"] if s["provider"] == "usage"]

    def test_repeat_sync_uses_same_instance_and_kind_preserving_last_known_values(self):
        self.assertEqual((None, []), self.sync())
        self.write(instance="other-registry")
        self.assertEqual(("error", []), self.sync())
        self.write()
        good = [dict(players=4, completions=3, replays=0)]
        self.assertEqual(("synced", good), self.sync())
        self.assertEqual(("synced", good), self.sync())
        self.write(kind="desktop", rows=[self.row(activations=14)])
        self.assertEqual(("error", good), self.sync())
        self.path.unlink()
        self.assertEqual(("error", good), self.sync())
        self.write(rows=[self.row(players=5, replays=1)])
        self.assertEqual(("synced", [dict(players=5, replays=1)]), self.sync())

    def test_complete_calendar_days_only_missing_metrics_and_counts_of_zero_remain_distinct(self):
        yesterday = self.row(downloads=23, returning=0)
        oldest = self.row(-30, buyers=1)
        self.write(kind="desktop", rows=[yesterday, self.row(-31, downloads=99), oldest])
        before = self.path.stat()
        self.assertEqual([oldest, yesterday], local_usage.report(self.root, self.day, self.uid, "desktop"))
        self.assertEqual(before.st_mtime_ns, self.path.stat().st_mtime_ns)
        self.write(kind="ai", rows=[self.row(generations=8, exports=2, returning=1)])
        self.assertEqual(("synced", [dict(generations=8, exports=2, returning=1)]), self.sync())

    def test_legacy_projects_use_their_current_store_and_never_create_a_second_folder(self):
        self.write()
        self.path.parent.rename(self.root / ".relayboard")
        self.assertEqual("game", local_usage.detect(self.root, self.uid))
        self.assertFalse(self.path.parent.exists())

    def test_bad_row_rejects_whole_report(self):
        valid = self.row(-1, players=1)
        for bad in [self.row(1, players=1), valid, self.row(), self.row(buyers=True), self.row(players=-1),
                    self.row(players=2.0), self.row(players=1, completions=2), self.row(players=1, replays=3),
                    self.row(activations=2), self.row(players=2, note="omitted"), self.row(buyers=10**13),
                    dict(date="n/a", metrics=dict(players=7))]:
            with self.subTest(bad=bad):
                self.write(rows=[valid, bad])
                with self.assertRaises(ValueError):
                    local_usage.report(self.root, self.day, self.uid)

    def test_unverified_synthetic_or_ambiguous_reports_are_rejected(self):
        for fields in [dict(version=True), dict(verified=1), dict(verified=False), dict(origin="test"),
                       dict(kind="unknown"), dict(source="extra"), dict(rows=None)]:
            self.write(**fields)
            self.assertEqual("invalid", local_usage.detect(self.root, self.uid))
        self.write()
        self.path.write_text('{"verified":false,' + self.path.read_text()[1:])
        self.assertEqual("invalid", local_usage.detect(self.root, self.uid))
        self.write()
        with self.assertRaises(ValueError):
            local_usage.report(self.root, self.day, self.uid, "desktop")

    def test_ignores_oversize_files_and_never_follows_links(self):
        self.write()
        outside = self.root / "outside.json"
        self.path.rename(outside)
        self.path.symlink_to(outside)
        self.assertEqual("invalid", local_usage.detect(self.root, self.uid))
        self.path.unlink()
        os.link(outside, self.path)
        self.assertEqual("invalid", local_usage.detect(self.root, self.uid))
        self.path.unlink()
        self.path.write_bytes(outside.read_bytes() + b" " * 131072)
        self.assertEqual("invalid", local_usage.detect(self.root, self.uid))
        alternate = self.root / "copy"
        alternate.mkdir()
        (alternate / ".handoffdeck").symlink_to(self.path.parent)
        self.assertEqual("invalid", local_usage.detect(alternate, self.uid))

    def write_editorial(self, **overrides):
        values = dict(version=1, origin="internal", verified=True, kind="editorial", instance=self.uid,
                      rows=[self.row(-1, delivered=1), self.row(sample_submitted=5, submitted=0)])
        path = self.path.with_name("editorial.json")
        path.write_text(json.dumps({**values, **overrides}), encoding="utf-8")
        return path

    def test_editorial_is_opt_in_and_separate_from_external_activity(self):
        self.assertEqual("", local_usage.detect(self.root, self.uid, editorial=True))
        self.write()
        report = self.write_editorial()
        before = report.read_bytes()
        self.assertEqual(("synced", [dict(players=4, completions=3, replays=0)]), self.sync())
        values = self.hub.projects()[0]["pulse"]["signals"]
        self.assertEqual([s["metrics"] for s in values if s["provider"] == "editorial"],
                         [dict(delivered=1), dict(sample_submitted=5, submitted=0)])
        self.assertEqual(report.read_bytes(), before)

    def test_editorial_rejects_foreign_or_unverified_totals(self):
        for invalid in (dict(instance="other"), dict(verified=False), dict(origin="external"),
                        dict(kind="game"), dict(rows=[self.row(submitted=3, buyers=2)])):
            self.write_editorial(**invalid)
            self.assertEqual("invalid", local_usage.detect(self.root, self.uid, editorial=True))

    def test_editorial_forbids_duplicate_dates_negative_numbers_and_free_text(self):
        for rows in ([self.row(submitted=5), self.row(approved=3)], [self.row(approved=-1)],
                     [self.row(approved=True)], [dict(self.row(delivered=1), body="raw text")]):
            self.write_editorial(rows=rows)
            with self.assertRaises(ValueError):
                local_usage.report(self.root, self.day, self.uid, editorial=True)

    def test_editorial_retains_only_completed_days_inside_the_window(self):
        self.write_editorial(rows=[self.row(-90, approved=4), self.row(-89, delivered=0)])
        self.assertEqual(local_usage.report(self.root, self.day, self.uid, editorial=True, days=90),
                         [self.row(-89, delivered=0)])
        self.write_editorial(rows=[self.row(1, approved=4)])
        with self.assertRaises(ValueError):
            local_usage.report(self.root, self.day, self.uid, editorial=True)

    def test_editorial_rejects_links_without_reading_other_projects(self):
        path = self.write_editorial()
        destination = self.root / "other.json"
        path.rename(destination)
        path.symlink_to(destination)
        self.assertEqual("invalid", local_usage.detect(self.root, self.uid, editorial=True))
        path.unlink()
        os.link(destination, path)
        self.assertEqual("invalid", local_usage.detect(self.root, self.uid, editorial=True))

    def test_editorial_invalid_refresh_preserves_previous_observations(self):
        self.write_editorial()
        self.sync()
        saved = self.hub.projects()[0]["pulse"]["signals"]
        self.assertTrue(saved)
        self.write_editorial(instance="wrong")
        self.sync()
        self.assertEqual(saved, self.hub.projects()[0]["pulse"]["signals"])
