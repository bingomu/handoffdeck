"""Synthetic business records only. No local model, account or network required."""
from copy import deepcopy
import unittest

from scripts.focus import analysis_links, candidates, focus
from scripts.journey import AMOUNTS, COUNTS
from test_focus import DAY, project, task


def period(start="2026-12-10", end="2026-12-16", **values):
    return dict(dict.fromkeys(COUNTS + AMOUNTS, ""), start=start, end=end,
                currency=values.pop("currency", "USD"), source="private source details", **values)


def report(*periods, **fields):
    p = project("business", **fields)
    p["journey"]["periods"] = list(periods)
    return p


def signal(provider, day, **metrics):
    return dict(provider=provider, date=f"2026-12-{day:02d}", metrics=metrics)


class AnalysisTest(unittest.TestCase):
    def test_anomaly_precedes_high_investment_work_even_after_conversion(self):
        p = report(period(visitors="12", buyers="14"), investment={"score": 0})
        high = project("high", task("a", "Review pricing", status="active", priority="P1"),
                       investment={"score": 100})
        alert, _ = candidates([p, high], DAY, "en")
        self.assertEqual((alert["trigger"], alert["investment_score"]), ("alert", 0))
        p["mine"] = [task("B", alert["title"], owner="human")]
        converted, _ = candidates([p, high], DAY, "en")
        self.assertEqual((converted["trigger"], converted["owner"], converted["kind"]), ("alert", "human", "task"))
        urgent = [project(k, task("P", "List errors", priority="P0", owner="human")) for k in "ab"]
        plan = focus([high, p, *urgent], DAY, "en", None, use_model=False)
        self.assertEqual({i["instance"] for i in plan["items"]}, {"business", "a", "b"})
        p["mine"][0]["ends"] = DAY
        due, _ = candidates([p, high], DAY, "en")
        self.assertEqual((due["trigger"], due["reason"]), ("due", "Due today"))

    def test_verified_loss_has_real_weight_but_keeps_explicit_deadlines(self):
        p = report(period(gross="19.99", refunds="0", costs="20", marketing="0"))
        urgent = task("A", "Review evidence", "human", ends=DAY)
        ordinary = project("tasks", urgent, task("B", "Update text"), task("C", "Format text"))
        old = deepcopy(p)
        plan = focus([p, ordinary], DAY, "zh", None, use_model=False)["items"]
        first, item, _ = plan
        self.assertEqual(first["key"], "A")
        self.assertEqual(item["kind"], "analysis")
        self.assertIn("USD 0.01", item["reason"])
        self.assertIn("USD 20.00", item["evidence"])
        self.assertIn("2026-12-10", item["evidence"])
        self.assertEqual(item["key"], candidates([p], DAY, "en")[0]["key"])
        self.assertNotIn("private", str(plan))
        self.assertEqual(p, old)
        three_due = project("due", *(dict(urgent, id=k, title=k) for k in "ABC"))
        plan = focus([p, three_due], DAY, "zh", None, use_model=False)["items"]
        self.assertTrue(all(item["kind"] == "task" for item in plan))

    def test_missing_stale_future_or_incomparable_values_are_not_evidence(self):
        current = period(gross="25", marketing="40", buyers="0", visitors="100")
        old = period("2026-12-03", "2026-12-09", gross="50", visitors="100", buyers="4")
        for p in (report(current), report(dict(current, end="2026-12-18"), old),
                  report(dict(current, start="2026-11-01", end="2026-11-02", refunds="0", costs="0")),
                  report(current, dict(old, start="2026-12-04")),
                  report(current, dict(old, start="2026-12-02", end="2026-12-08")),
                  report(dict(current, buyers="", currency="JPY"), old),
                  report(current, old, stage="paused"), report(current, old, demo=True)):
            self.assertEqual(candidates([p], DAY, "zh"), [])
        row, = candidates([report(current, old)], DAY, "zh")
        self.assertIn("4.0% → 0.0%", row["reason"])
        self.assertIn("2026-12-03", row["evidence"])
        opportunity, = candidates([report(dict(current, gross="60", buyers="4"), old)], DAY, "en")
        self.assertIn("+20.0%", opportunity["reason"])

    def test_conversion_to_task_preserves_ownership_and_prevents_duplicate_work(self):
        item = task("A", "Updated analysis title", owner="human", module="data",
                    note="2026-12-10 – 2026-12-16\nprivate source details")
        p = report(period(visitors="50", activated="100"), analysis_links=analysis_links([item]))
        self.assertEqual(candidates([p], DAY, "zh"), [])  # deferred, done or unassigned
        p["mine"] = [item]
        card, = candidates([p], DAY, "zh")
        self.assertEqual((card["kind"], card["owner"], card["title"]), ("task", "human", item["title"]))
        self.assertEqual(card["analysis"]["period"], "2026-12-10 – 2026-12-16")
        self.assertNotIn("private", str(card))
        p["analysis_links"] = {}
        p["mine"] = [task("M", "核对人数统计范围", owner="human")]
        manual, = candidates([p], DAY, "en")
        self.assertEqual((manual["key"], manual["owner"]), ("M", "human"))

    def test_platform_drops_are_daily_not_cumulative_and_never_mix_sources(self):
        samples = [signal("github", 15, downloads=1000), signal("github", 16, downloads=100),
                   signal("unknown", 15, views=100), signal("unknown", 16, views=5),
                   signal("cloudflare", 15, views=500), signal("search_console", 16, clicks=0),
                   signal("cloudflare", 17, views=0), signal("editorial", 14, delivered=9),
                   signal("editorial", 16, delivered=2)]
        self.assertEqual(candidates([report(signals=samples)], DAY, "zh"), [])
        for provider, field in (("cloudflare", "visits"), ("search_console", "clicks"), ("a7s", "visitors"),
                                ("github", "clones"), ("github", "visitors"), ("editorial", "delivered")):
            pair = [signal(provider, 16, **{field: 35}), signal(provider, 15, **{field: 50})]
            p = report(signals=pair)
            item, = candidates([p], DAY, "zh")
            self.assertEqual((item["provider"], item["metric"]), (provider, field))
            self.assertIn("50 → 35", item["reason"])
            self.assertIn("2026-12-15", item["evidence"])
            self.assertEqual(candidates([p], "2026-12-26", "zh"), [])
            pair[0]["metrics"][field] = 36
            self.assertEqual(candidates([p], DAY, "zh"), [])

    def test_cloudflare_rolling_snapshots_require_two_distinct_seven_day_windows(self):
        for field in ("visits_7d", "views_7d"):
            def snapshot(day, count):
                return signal("cloudflare", day, **{field: count})

            latest = snapshot(17, 7)
            pair = [latest, snapshot(10, 10), snapshot(16, 500)]
            item, = candidates([report(signals=pair)], DAY, "zh")
            self.assertEqual((item["provider"], item["metric"]), ("cloudflare", field))
            self.assertIn("10 → 7", item["reason"])
            self.assertIn("7 天", item["evidence"])
            self.assertIn("2026-12-10 → 2026-12-17", item["evidence"])
            english, = candidates([report(signals=pair)], "2026-12-18", "en")
            self.assertIn("7-day", english["evidence"])
            self.assertEqual(english["key"], item["key"])
            for rows in ([snapshot(11, 50), latest], [snapshot(9, 50), latest],
                         [snapshot(10, 9), snapshot(17, 0)], [snapshot(10, 10), snapshot(17, 8)],
                         [signal("cloudflare", 10, views=100), latest],
                         [snapshot(9, 100), snapshot(16, 1), latest]):
                self.assertEqual(candidates([report(signals=rows)], DAY, "zh"), [])
            self.assertEqual(candidates([report(signals=pair)], "2026-12-25", "zh"), [])

    def test_observed_click_drop_with_traffic_wins_over_a_smaller_change(self):
        p = report(pulse=dict(signals=[signal("search_console", 16, clicks=0, impressions=200),
                                       signal("search_console", 15, clicks=12, impressions=202),
                                       signal("cloudflare", 16, visits=35), signal("cloudflare", 15, visits=50)]))
        item, = candidates([p], DAY, "zh")
        self.assertIn("有曝光无点击", item["title"])
        self.assertIn("200", item["evidence"])
        p["pulse"]["signals"][0]["metrics"]["clicks"] = None
        item, = candidates([p], DAY, "zh")
        self.assertEqual(item["provider"], "cloudflare")
