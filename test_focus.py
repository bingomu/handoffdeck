"""Daily focus uses only existing project work. No model or user data in tests."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import assist
from scripts.focus import action_ref, candidates, focus, group_projects
from scripts.journey import empty_journey

DAY = "2026-12-17"


def task(key, title, owner="ai", **extra):
    return dict(dict(id=key, title=title, owner=owner, status="todo", ends="", priority="", human_step=""), **extra)


def project(name, *tasks, **extra):
    return dict(dict(instance=name, project=name, counts={}, available=True, demo=False,
                     stage="development", profile={}, journey=empty_journey(),
                     mine=[t for t in tasks if t["owner"] != "ai"], ai=[t for t in tasks if t["owner"] == "ai"]), **extra)


def ref(item):
    return ":".join(item[k] for k in ("instance", "kind", "key"))


def answer(value):
    return subprocess.CompletedProcess([], 0, stdout=(json.dumps(value) + " [end of text]").encode())


class FocusTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        settings = patch.object(assist, "_settings", return_value=("fake-llama", "fake-model"))
        self.settings = settings.start()
        self.addCleanup(settings.stop)
        runner = patch("scripts.focus.subprocess.run")
        self.run = runner.start()
        self.addCleanup(runner.stop)

    def test_canvas_review_promotes_existing_work_only_within_todays_urgency_tier(self):
        p = project("a", task("A", "Check layout", "human", priority="P2"),
                    task("B", "Select icon", "human"), task("C", "Check count", "human", ends=DAY),
                    canvas_review=dict(confirm="Keep the icon?", confirm_task="B", focus="Check layout"))
        self.assertEqual([item["key"] for item in candidates([p], DAY, "en")], ["C", "A", "B"])
        plan = focus([p], DAY, "en", self.home, use_model=False)["items"]
        self.assertEqual([(i["key"], i.get("canvas_match")) for i in plan],
                         [("C", None), ("B", "confirm"), ("A", "focus")])
        self.assertEqual([action_ref(i) for i in plan], ["a:task:C", "a:task:B", "a:task:A"])
        p["mine"] = []
        self.assertFalse(focus([p], DAY, "en", self.home, use_model=False)["items"])

    def test_group_deadlines_and_urgent_siblings_without_filling_from_every_backlog(self):
        a = project("a", *(task(k, k, ends=DAY) for k in "ABCD"))
        b = project("b", task("E", "Check one", priority="P0"), task("F", "Check two", priority="P0"),
                    task("G", "Low priority"))
        c = project("c", task("H", "Next"), task("I", "Later"), investment={"score": 90})
        d = project("d", task("J", "Spare"), investment={"score": 5})
        rows = [d, b, c, a, dict(a, instance="paused", stage="paused")]
        best = focus(rows, DAY, "en", self.home, use_model=False)["items"]
        plan = group_projects(best, candidates(rows, DAY, "en"))
        self.assertEqual([card["instance"] for card in plan], list("aaabbc"))
        self.assertEqual(plan[:3], best)
        self.assertEqual({card["key"] for card in plan[3:5]}, {"E", "F"})
        self.assertEqual(len({action_ref(card) for card in plan}), len(plan))

    def test_agent_resolutions_filter_only_exact_references_before_deduplication(self):
        p = project("a", task("A", "Check results", ends=DAY), task("B", "Check results"))
        step = p["journey"]["steps"]["pay"]
        step.update(state="active", action="Review sample", owner="ai")
        closed = candidates([p], DAY, "en")
        self.assertEqual({card["kind"] for card in closed}, {"task", "step"})
        p["resolved_refs"] = [action_ref(card) for card in closed]
        self.assertEqual([card["key"] for card in candidates([p], DAY, "en")], ["B"])
        step["action"] = "Check another sample"
        fresh = candidates([p], DAY, "en")
        self.assertEqual({card["key"] for card in fresh}, {"B", "pay"})
        self.assertTrue(all(action_ref(card) not in p["resolved_refs"] for card in fresh))

    def test_linked_steps_closed_boards_and_days(self):
        p = project("one", task("A", "检查账单", "joint", human_step="挑出需要复核的订单"),
                    task("B", "不再继续", status="later"), task("C", "已完成", status="done"))
        steps = p["journey"]["steps"]
        steps["pay"].update(task_id="A", state="blocked", action="联动行动", evidence="未收到回执", due="2026-12-15")
        steps["idea"].update(task_id="C", action="已关联完成项", due="2026-12-01")
        steps["profit"].update(state="proven", action="已有结论")
        steps["launch"].update(state="skip", action="不适用")
        other = project("two", task("A", "整理验收清单", ends=DAY))
        rows = [p, other, dict(p, instance="hidden", available=False), dict(p, instance="demo", demo=True),
                dict(p, instance="paused", stage="paused")]
        old = deepcopy(rows)
        first, second = candidates(rows, DAY, "zh")
        self.assertEqual(ref(first), "one:task:A")
        self.assertEqual(first["title"], "挑出需要复核的订单")
        self.assertEqual(first["owner"], "human")
        self.assertEqual(first["hours"], 0.5)
        self.assertIn("复查已逾期 2 天", first["reason"])
        self.assertEqual(first["evidence"], "未收到回执")
        self.assertIn("今天", second["reason"])
        self.assertEqual(focus(rows, DAY, "zh", self.home, exclude={ref(first)})["items"], [second])
        self.assertEqual(rows, old)
        self.settings.assert_not_called()

    def test_no_unapproved_execution_or_commands_to_click_allow(self):
        p = project("one", task("001", "要用户判断", "joint", human_step="用户在 macOS 的「文稿」访问提示点「允许」后，AI 复核。"),
                    task("002", "购买正式套餐", "human"), task("003", "提交应用审核", "human"),
                    task("004", "审核通过后再试", "human"))
        for text in ("请直接发布网站", "登录账号并购买", "替我拍板定价", "调用付费模型生成图片", "请先付款",
                     "批准预算", "Deploy this build", "Spend 5 dollars", "Sign in and submit"):
            p["ai"].append(task("unsafe", text))
        data = candidates([p], DAY, "zh")
        self.assertEqual([c["key"] for c in data], ["001", "002", "003"])
        self.assertTrue(all(c["owner"] == "human" and "是否" in c["title"] and c["hours"] == .25 for c in data))
        self.assertNotIn("点「允许」", str(data))
        self.assertIn("文稿", data[0]["title"])

    def test_balance_stable_selection_and_exclude_repeated_shared_actions(self):
        p = project("a", *(task(str(i), f"Task {i}", priority="P0", status="active") for i in range(20)))
        handoff = task("A", "Task A", "joint", human_step="Review one sample")
        rows = [p, project("b", handoff, dict(handoff, id="B")), project("c", task("A", "Third project"))]
        cards = candidates(rows, DAY, "en")
        self.assertEqual(len(cards), 22)
        result = focus(rows, DAY, "en", self.home, use_model=False)
        self.assertEqual(result, focus(rows[::-1], DAY, "en", self.home, use_model=False))
        self.assertEqual(result["engine"], "rules")
        self.assertEqual(len(result["items"]), 3)
        self.assertEqual({i["owner"] for i in result["items"]}, {"ai", "human"})
        self.assertGreaterEqual(len({i["instance"] for i in result["items"]}), 2)
        self.assertTrue(all(c in cards for c in result["items"]))
        ignored = {ref(i) for i in cards}
        self.assertEqual(focus(rows, DAY, "en", self.home, exclude=ignored), dict(engine="rules", items=[]))
        self.run.assert_not_called()

    def test_unknown_is_not_zero_or_overdue_and_finished_drafts_yield(self):
        p = project("sales", profile=dict(draft=True, business=dict(target="500", current="", currency="USD")))
        p["journey"]["steps"]["pay"].update(action="核对首单回执")
        done = project("finished", counts=dict(done=26))
        done["journey"]["draft"] = True
        done["journey"]["steps"]["launch"].update(action="起草发布说明", state="active")
        card, = candidates([p, done], DAY, "zh")
        self.assertNotIn("逾期", card["reason"])
        self.assertIn("草案目标 USD 500", card["evidence"])
        self.assertIn("未记录", card["evidence"])
        p["profile"]["business"]["current"] = "0"
        self.assertIn("实际 0", candidates([p], DAY, "zh")[0]["evidence"])

    def test_model_reorders_only_valid_existing_candidates_and_keeps_data_local(self):
        rows = [project(n, task(n, "Review task " + n, "human" if n == "a" else "ai")) for n in "abcd"]
        rows[0]["path"] = "do-not-disclose"
        observed = []

        def complete(args, **options):
            self.assertIn("--offline", args)
            self.assertNotIn("Review task", str(args))
            prompt = Path(args[args.index("-f") + 1])
            self.assertNotIn("do-not-disclose", prompt.read_text())
            observed.append(prompt)
            return answer(["D", "A", "C"])

        self.run.side_effect = complete
        result = focus(rows, DAY, "en", self.home)
        self.assertEqual(result["engine"], "qwen")
        self.assertEqual([c["project"] for c in result["items"]], ["d", "a", "c"])
        self.assertTrue(all(c in candidates(rows, DAY, "en") for c in result["items"]))
        self.assertFalse(observed[0].exists())

    def test_weak_replacement_cannot_displace_sales_blocker_and_review_is_first(self):
        blocked = project("merchant")
        payment = blocked["journey"]["steps"]["pay"]
        payment.update(state="blocked", evidence="没有测试回执", action="整理验收清单")
        rows = [blocked] + [project(k, task("a", "Check " + k)) for k in "abc"]
        self.run.return_value = answer(["B", "C", "D"])
        expected = focus(rows, DAY, "zh", self.home, use_model=False)
        self.assertEqual(expected["items"][0]["key"], "pay")
        self.assertEqual(focus(rows, DAY, "zh", self.home), expected)
        payment["due"] = "2026-12-16"
        self.run.return_value = answer(["C", "B", "A"])
        plan = focus(rows, DAY, "zh", self.home)
        self.assertEqual(plan["engine"], "qwen")
        self.assertEqual(plan["items"][0]["key"], "pay")
        self.assertIn("逾期", plan["items"][0]["reason"])

    def test_bad_model_output_timeout_and_busy_model_fall_back(self):
        rows = [project(n, task(n, "Test " + n, "human" if n == "a" else "ai")) for n in "abcd"]
        expected = focus(rows, DAY, "zh", self.home, use_model=False)
        with assist._running:
            self.assertEqual(focus(rows, DAY, "zh", self.home), expected)
        self.run.assert_not_called()
        for malformed in (["A", "A", "A"], ["B", "C", "D"], ["A", "Z", "C"], ["A", "B"],
                          [{"title": "Pay"}], [1, 2, 3], "ABC"):
            self.run.return_value = answer(malformed)
            self.assertEqual(focus(rows, DAY, "zh", self.home), expected)
        self.run.side_effect = subprocess.TimeoutExpired("fake-llama", 12)
        self.assertEqual(focus(rows, DAY, "zh", self.home), expected)
        self.assertFalse(assist._running.locked())

    def test_investment_is_neutral_when_missing_and_model_cannot_reverse_large_gaps(self):
        rows = [project(name, task("T", "Compare files"), investment={"score": score})
                for name, score in (("a", 0), ("b", None), ("c", 100), ("d", 80))]
        other = project("skip", task("x", "Publish the build"), task("y", "Done", status="done"),
                        investment={"score": 100})
        rows.extend([other, project("later", task("T", "Check plan"), stage="paused", investment={"score": 100})])
        cards = candidates(rows, DAY, "en")
        self.assertEqual([c["investment_score"] for c in cards], [100, 80, None, 0])
        self.run.return_value = answer(["C", "B", "A"])
        plan = focus(rows, DAY, "en", self.home)
        self.assertEqual(plan["engine"], "rules")
        self.assertEqual(plan["items"], cards[:3])

    def test_deadlines_and_urgent_work_beat_investment_even_with_model(self):
        ordinary = task("regular", "Prepare pricing notes", status="active", priority="P1")
        rows = [project("high", ordinary, investment={"score": 100}),
                project("low", task("urgent", "List checks", priority="P0"),
                        task("overdue", "List changes", ends="2026-12-16"),
                        task("today", "Compare options", ends=DAY), investment={"score": 0})]
        self.run.return_value = answer(["C", "B", "A"])
        cards = focus(rows, DAY, "zh", self.home)["items"]
        self.assertEqual([c["trigger"] for c in cards], ["overdue", "due", "urgent"])
