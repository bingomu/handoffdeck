"""Separate missing, zero, self-use and measured external outcomes."""
from datetime import date, timedelta
import unittest

from scripts.evidence import assess
from scripts.focus_analysis import analysis, context
from test_value import period, project


def signal(src, age, **metrics):
    return dict(provider=src, date=str(date.today() - timedelta(days=age)), metrics=metrics)


def observed(kind, *signals):
    sources = [dict(provider=k, scope=kind, state="synced", version="current")
               for k in {row["provider"] for row in signals}]
    return project(observations=dict(kind=kind), pulse=dict(sources=sources, signals=signals))


class ValidationTest(unittest.TestCase):
    def test_absence_is_not_zero_and_waitlist_is_a_snapshot(self):
        p = observed("desktop", signal("waitlist", 1, waiting=5), signal("waitlist", 0, waiting=0))
        day = date.today()
        r = assess(p, day)
        self.assertEqual((r["verification"], r["coverage"], r["parts"][3]["state"]), (0, 17, "zero"))
        self.assertIsNone(r["parts"][4]["score"])
        self.assertEqual(assess(p, day + timedelta(days=31))["coverage"], 0)
        p["pulse"]["sources"][0]["state"] = "auth"
        self.assertIsNone(assess(p, day)["verification"])

    def test_preview_runs_samples_and_overlapping_sources_are_not_adoption(self):
        p = observed("game", signal("play", 0, again=8, finish=4), signal("cloudflare", 0, views_7d=57),
                     signal("a7s", 1, views=57))
        r = assess(p, date.today())
        self.assertEqual((r["verification"], r["coverage"]), (6, 17))
        self.assertIn("demand", r["missing"])
        p = observed("internal", signal("editorial", 4, sample_submitted=7, sample_approved=15))
        self.assertIsNone(assess(p, date.today())["verification"])
        p = observed("open_source", dict(signal("github_release", 1, package_downloads=9), version="older"),
                     dict(signal("github_release", 0, package_downloads=2), version="current"))
        r = assess(p, date.today(), True)
        self.assertEqual(r["verification"], 4)
        self.assertIn("2 package downloads", r["parts"][2]["evidence"])

    def test_only_valid_real_periods_support_net_and_gross(self):
        p = project()
        p["journey"]["periods"] = [period(source="模拟"), period(1, visitors="1"), period(91)]
        self.assertIsNone(assess(p, date.today())["verification"])
        p["journey"]["periods"].append(period(2, costs=""))
        r = assess(p, date.today())
        self.assertEqual(r["parts"][4]["score"], 16)
        self.assertIn("economics", r["missing"])

    def test_game_intent_and_desktop_return_are_distinct(self):
        p = observed("game", signal("usage", 1, players=4, wishlists=1))
        r = assess(p, date.today())
        self.assertEqual([i["score"] for i in r["parts"]], [10, None, 20, 8, None, None])
        d = observed("desktop", signal("usage", 1, returning=1, buyers=0))
        r = assess(d, date.today())
        self.assertEqual([i["score"] for i in r["parts"]], [None, None, None, 14, 0, None])

    def test_only_comparable_and_attributable_data_reaches_focus(self):
        p = dict(signals=[signal("usage", 2, activations=6), signal("usage", 1, activations=1)])
        self.assertEqual(analysis(p, date.today(), False)[1]["metric"], "activations")
        p = dict(signals=[signal("waitlist", 0, waiting=0), signal("cloudflare", 1, visits_7d=5)])
        self.assertIsNone(context(p, date.today(), False))
        p["signals"].append(signal("cloudflare", 0, visits_7d=7))
        self.assertIn("待通知 0 人", context(p, date.today(), False)["reason"])
        p = dict(kind="internal", signals=[signal("editorial", 14, approved=3, delivered=0),
                                          signal("editorial", 3, sample_approved=100)])
        self.assertIn("3 non-demo", context(p, date.today(), True)["reason"])
