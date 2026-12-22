"""Regression checks for portfolio decisions and the distinction between missing and zero."""
import unittest
from scripts import decisions, focus
from test_focus import DAY, project, task
from test_focus_analysis import period, report


class DecisionTest(unittest.TestCase):
    def test_distinct_descendants_and_other_gates(self):
        rows = []

        def node(key, state, *parents):
            rows.append(dict(id=key, state=state, requires=list(parents)))
            return rows[-1]

        ready = node("0", "done")
        main = node("1", "manual", ready)
        other = node("2", "manual")
        left = node("3", "scheduled", main, ready)
        right = node("4", "waiting", main, other)
        node("5", "waiting", left, right)
        decisions.impacts(rows)
        self.assertEqual(main["impact"], {"total": 3, "unlocks": 1})
        self.assertEqual(ready["impact"], {"total": 4, "unlocks": 0})
        self.assertEqual(other["impact"], {"total": 2, "unlocks": 0})
        self.assertEqual(left["impact"]["unlocks"], 0)

    def test_attached_decision_boosts_original_without_duplicating_or_changing_ownership(self):
        link = dict(title="Approve terms", id="plan", criteria="Confirm the offer",
                    impact=dict(total=5, unlocks=2))
        original = task("T", "Review payment terms", "human", ends=DAY)
        p = project("a", original, decision_link=dict(link, task_id="T"))
        card, = focus.candidates([p], DAY, "en")
        self.assertEqual((card["key"], card["roadmap"], card["trigger"]), ("T", "plan", "due"))
        free, = focus.candidates([project("b", decision_link=link)], DAY, "en")
        self.assertEqual((free["kind"], free["owner"]), ("roadmap", "human"))

    def test_activation_requires_counts_comparable_dates_and_sample_size(self):
        def plan(*periods):
            return focus.candidates([report(*periods)], DAY, "en")

        self.assertFalse(plan(period(visitors="30")))
        self.assertFalse(plan(period(visitors="19", activated="0")))
        self.assertFalse(plan(period(visitors="30", activated="0", buyers="1")))
        self.assertEqual(plan(period(visitors="20", activated="0"))[0]["trigger"], "alert")
        recent = period(visitors="100", activated="10")
        prior = period("2026-12-03", "2026-12-09", visitors="40", activated="8")
        self.assertIn("activation-down", plan(recent, prior)[0]["key"])
        self.assertFalse(plan(recent, dict(prior, end="2026-12-08")))
        self.assertFalse(plan(recent, dict(prior, activated="7")))
