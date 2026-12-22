"""Exercise today's hub plan against independent, temporary project databases."""
from datetime import datetime
import json
import os
from unittest.mock import patch

from board import Board, Problem
from scripts import daily
from scripts.hub import Hub
from test_board import BoardFixture


class DailyPlanTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "hub"), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        self.board = Board(self.a)
        self.instance = self.board.init()["instance"]
        self.hub.connect(dict(path=str(self.a)))
        calendar = patch("scripts.daily.date")
        self.calendar = calendar.start()
        self.addCleanup(calendar.stop)
        clock = patch("scripts.focus_time.time")
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.at("2026-12-17 11:00:00")

    def at(self, value):
        when = datetime.fromisoformat(value)
        self.calendar.today.return_value = when.date()
        self.clock.time.return_value = when.timestamp()

    def add(self, title, priority="", **fields):
        task = self.board.add(dict(title=title, priority=priority, owner="ai", **fields))
        return self.instance + ":task:" + task["id"]

    def change(self, ref, **changes):
        self.board.update(ref.split(":")[2], dict(version=0, changes=changes))

    def plan(self, **data):
        return daily.route(self.hub, "/api/today", data)

    def act(self, state, ref, action):
        return daily.route(self.hub, "/api/today/time", dict(
            lang="zh", ref=ref, action=action, day=state["day"],
            revision=state["revision"], version=state["version"]))

    def conflict(self, state, ref, action, code="focus_changed"):
        with self.assertRaises(Problem) as error:
            self.act(state, ref, action)
        self.assertEqual((error.exception.status, error.exception.body["code"]), (409, code))

    @patch("scripts.assist._settings", return_value=("local", "test-model"))
    @patch("scripts.focus._model_order", side_effect=lambda pool, size, settings: pool[:size][::-1])
    def test_preview_does_not_rank_or_allow_changes_and_cache_is_shared(self, model, settings):
        # Six points apart, inside the model's allowed range.
        first = self.add("Check changelog", "P2", note="private-note-marker")
        second = self.add("Test chapter export")
        preview = self.plan(preview=True)
        self.assertTrue(preview["pending"])
        self.conflict(preview, first, "start")
        model.assert_not_called()
        ready = self.plan()
        self.assertFalse(ready["pending"])
        self.assertEqual(ready["engine"], "qwen")
        self.assertEqual([i["ref"] for i in ready["items"]], [second, first])
        self.assertEqual(self.plan(preview=True), ready)
        localized = daily.today(Hub(), "en")
        self.assertEqual(localized["revision"], ready["revision"])
        self.assertNotEqual(localized["items"][0]["reason"], ready["items"][0]["reason"])
        model.assert_called_once()
        self.assertNotIn("private-note-marker", json.dumps(ready))
        with self.hub.registry() as db:
            data = db.execute("SELECT refs FROM daily_focus").fetchone()[0]
        self.assertEqual(json.loads(data), [second, first])

    def test_untimed_source_completions_cannot_hide_all_new_work(self):
        refs = [self.add("Setup " + str(i)) for i in range(3)]
        self.assertEqual({c["ref"] for c in self.plan()["items"]}, set(refs))
        for ref in refs:
            self.change(ref, status="done")
        new = [self.add("Check " + str(i)) for i in range(3)]
        self.assertEqual({c["ref"] for c in self.plan()["items"]}, set(new))

    def test_three_deadlines_share_a_slot_and_all_projects_keep_separate_progress(self):
        due = {self.add("核对清单 " + str(i), starts="2026-12-15", ends="2026-12-17") for i in range(3)}
        old = self.plan()
        for path in [self.b, self.a.parent / "项目 C"]:
            board = Board(path)
            board.init()
            board.add(dict(title="核对摘要", owner="ai"))
            self.hub.connect(dict(path=str(path)))
        state = self.plan()
        self.assertEqual([len(group["refs"]) for group in state["groups"]], [3, 1, 1])
        self.assertEqual(set(state["groups"][0]["refs"]), due)
        refs = [ref for group in state["groups"] for ref in group["refs"]]
        self.assertEqual([item["ref"] for item in state["items"]], refs)
        self.assertEqual((state["done"], state["hours"]), (0, 5))
        self.assertEqual(self.plan(preview=True), state)
        self.conflict(old, refs[0], "done")
        for ref in refs[:4]:
            state = self.act(state, ref, "done")
        self.act(state, refs[-1], "start")
        self.at("2026-12-17 11:00:15")
        self.add("整理附录", "P0")
        fresh = self.plan(lang="en")
        self.assertEqual({i["ref"] for i in fresh["items"] if i["done"]}, set(refs[:4]))
        self.assertEqual((fresh["done"], fresh["percent"], fresh["hours"]), (4, 80, 1))
        self.assertEqual((fresh["running"], fresh["running_seconds"]), (refs[-1], 15))
        self.assertEqual(self.plan()["groups"], fresh["groups"])

    def test_paused_or_resolved_action_retires_clock_and_frees_slot(self):
        ref = self.add("检查活动", "P0")
        self.act(self.plan(), ref, "start")
        self.at("2026-12-17 11:00:18")
        rows = self.hub.projects(for_today=True)
        rows[0]["stage"] = "paused"
        with patch.object(self.hub, "projects", return_value=rows):
            paused = self.plan()
            self.assertEqual((paused["items"], paused["groups"], paused["running"]), ([], [], ""))
        resumed = self.plan()
        self.assertEqual(resumed["items"][0]["seconds"], 18)
        self.act(resumed, ref, "start")
        rows = self.hub.projects(for_today=True)
        rows[0]["resolved_refs"] = [ref]
        with patch.object(self.hub, "projects", return_value=rows):
            self.assertEqual(self.plan()["running"], "")
            self.assertEqual(self.plan()["items"], [])

    def test_canvas_decision_follows_original_timer_check_and_source_completion(self):
        task = self.board.add(dict(title="确认渠道", owner="human"))
        ref = self.instance + ":task:" + task["id"]
        review = dict(summary="渠道尚未核实", focus="试投放", confirm="是否保留原渠道？",
                      confirm_task=task["id"], verified=3, total=13, delta=2,
                      reviewed="2026-12-17", entries={"hidden": "never-copy-private-details"})
        projects = self.hub.projects(for_today=True)
        with patch.object(self.hub, "projects", return_value=projects):
            before = self.act(self.plan(), ref, "start")
            projects[0]["canvas_review"] = review
            state = self.plan()
            self.assertNotEqual(before["revision"], state["revision"])
            self.assertEqual(state["running"], ref)
            self.assertEqual(state["canvas"][0]["confirm"], review["confirm"])
            self.assertNotIn("never-copy-private-details", json.dumps(state))
            checked = self.act(state, ref, "done")
            self.assertFalse(checked["canvas"][0]["confirm"])
            self.assertEqual(self.act(checked, ref, "undo")["canvas"], state["canvas"])
        self.change(ref, status="done")
        projects = self.hub.projects(for_today=True)
        projects[0]["canvas_review"] = review
        with patch.object(self.hub, "projects", return_value=projects):
            self.assertFalse(self.plan()["canvas"][0]["confirm"])

    def test_canvas_decisions_without_action_slots_never_create_tasks(self):
        projects = self.hub.projects(for_today=True)
        p, = projects
        p["canvas_review"] = dict(summary="有试用", confirm="新增渠道？", focus="核对", verified=1, total=13)
        with patch.object(self.hub, "projects", return_value=projects):
            state = self.plan()
            self.assertEqual(state["items"], [])
            self.assertEqual([r["instance"] for r in state["canvas"]], [self.instance])
            for changes in (dict(stage="paused"), dict(demo=True), dict(available=False), dict(canvas_review=None)):
                projects[0] = dict(p, **changes)
                self.assertFalse(self.plan()["canvas"])

    def test_investment_only_change_reorders_and_invalidates_cached_plan(self):
        self.add("Keep this version")
        other = Board(self.b)
        other.init()
        other.add(dict(title="Check sample", owner="ai"))
        self.hub.connect(dict(path=str(self.b)))
        projects = self.hub.projects(for_today=True)
        for p in projects:
            p["investment"] = {"score": 90 if p["instance"] == self.instance else 55}
        with patch.object(self.hub, "projects", return_value=projects):
            old = self.plan()
            self.assertEqual(old["items"][0]["instance"], self.instance)
            next(p for p in projects if p["instance"] == self.instance)["investment"]["score"] = 12
            new = self.plan(preview=True)
            self.assertNotEqual(old["revision"], new["revision"])
            self.assertEqual([c["investment_score"] for c in new["items"]], [55, 12])
            self.conflict(old, old["items"][0]["ref"], "start")

    def test_rules_without_a_model_or_when_ranking_fails(self):
        self.add("补充示例")
        urgent = self.add("检查导出", "P0")
        with patch("scripts.focus._model_order", return_value=None) as rank:
            preview = self.plan(preview=True)
            self.assertEqual((preview["pending"], preview["engine"]), (False, "rules"))
            self.assertEqual(preview["items"][0]["ref"], urgent)
            self.assertEqual(self.plan(), preview)
            rank.assert_not_called()
            with patch("scripts.assist._settings", return_value=("local", "test-model")):
                fallback = self.plan()
                self.assertEqual(fallback["items"], preview["items"])
                self.assertEqual((fallback["pending"], fallback["engine"]), (False, "rules"))
                self.assertEqual(self.plan(), fallback)
                rank.assert_called_once()

    def test_day_rollover_clears_checkmarks_and_keeps_a_live_timer(self):
        self.at("2026-12-17 23:59:55")
        first = self.add("复查访谈整理")
        second = self.add("整理试用数据")
        done = self.act(self.plan(), first, "done")
        old = self.act(done, second, "start")
        self.assertEqual((old["done"], old["percent"]), (1, 50))
        self.at("2026-12-18 00:00:02")
        self.conflict(old, second, "done")
        state = self.plan()
        self.assertNotEqual(state["revision"], old["revision"])
        self.assertEqual((state["done"], state["day_seconds"]), (0, 2))
        self.assertEqual((state["running"], state["running_seconds"]), (second, 7))
        self.assertEqual(state["items"][0]["ref"], second)

    def test_replanning_preserves_checked_timed_and_running_work_without_project_writes(self):
        done = self.add("写整理提纲")
        paused = self.add("核对链接")
        running = self.add("归档")
        before = self.board.path.read_bytes()
        state = self.act(self.plan(), done, "done")
        state = self.act(state, paused, "start")
        self.at("2026-12-17 11:00:18")
        self.act(state, running, "start")
        self.assertEqual(self.board.path.read_bytes(), before)
        other = Board(self.b)
        instance = other.init()["instance"]
        task = other.add(dict(title="核对交互", priority="P0", owner="human"))
        self.hub.connect(dict(path=str(self.b)))
        self.at("2026-12-17 11:00:25")
        state = self.plan()
        cards = {item["ref"]: item for item in state["items"]}
        self.assertEqual(set(cards), {done, paused, running, instance + ":task:" + task["id"]})
        self.assertEqual((cards[paused]["today_seconds"], cards[running]["seconds"]), (18, 7))
        self.assertTrue(cards[done]["done"])
        self.assertEqual((state["day_seconds"], cards[done]["project_seconds"]), (25, 25))
        self.assertEqual(self.act(state, done, "undo")["done"], 0)
        self.assertEqual(self.board.path.read_bytes(), before)

    def test_completion_in_source_stops_timer_and_cannot_be_undone_from_hub(self):
        self.add("早已结束的任务", status="done")
        ref = self.add("检查文档")
        self.act(self.plan(), ref, "start")
        self.at("2026-12-17 11:00:42")
        self.change(ref, status="done")
        state = self.plan()
        card, = state["items"]
        self.assertEqual((card["ref"], card["source_done"], card["progress"]), (ref, True, 100))
        self.assertEqual((state["done"], state["percent"], state["hours"]), (1, 100, 0))
        self.assertEqual(state["running"], "")
        self.conflict(state, ref, "undo")
        self.at("2026-12-17 11:01:00")
        self.assertEqual(self.plan()["day_seconds"], 42)
        self.at("2026-12-18 00:00:00")
        self.assertEqual(self.plan()["items"], [])

    def test_analysis_clock_is_shared_across_languages_and_retires_on_correction(self):
        journey = self.board.journey()
        journey["periods"] = [dict(start="2026-12-16", end="2026-12-16", currency="USD",
                                   visitors="10", activated="20", buyers="", returning="",
                                   costs="", marketing="", refunds="", gross="", source="private source marker")]
        self.board.update_journey(journey)
        state = self.plan()
        card, = state["items"]
        self.assertEqual(card["kind"], "analysis")
        self.assertNotIn("private source marker", str(card))
        ref = card["ref"]
        self.assertEqual(self.act(state, ref, "done")["percent"], 100)
        selected = self.plan(lang="en")
        self.assertEqual(selected["items"][0]["ref"], ref)
        self.assertEqual(selected["done"], 1)
        running = self.act(selected, ref, "start")
        self.at("2026-12-17 11:00:42")
        corrected = self.board.journey()
        corrected["periods"][0]["activated"] = "5"
        self.board.update_journey(corrected)
        updated = self.plan()
        self.assertEqual((updated["running"], updated["items"], updated["day_seconds"]), ("", [], 42))
        self.conflict(running, ref, "done")

    def test_reject_unselected_ref_outdated_plan_and_stale_timer_version(self):
        selected = self.add("检查报告", "P0")
        self.add("整理结果", "P1")
        self.add("核对目录", "P2")
        extra = self.add("补充摘要")
        old = self.plan()
        self.conflict(old, extra, "done")
        self.change(selected, title="复核报告数字")
        self.conflict(old, selected, "start")
        fresh = self.plan()
        self.assertEqual(fresh["version"], 0)
        live = self.act(fresh, selected, "start")
        self.conflict(fresh, selected, "done", "time_conflict")
        self.assertEqual(self.plan(), live)

    @patch("scripts.assist._settings", return_value=("local", "test-model"))
    def test_project_change_during_ranking_cannot_publish_a_stale_result(self, settings):
        old = self.add("旧说明", "P0")
        self.add("确认范围")

        def change_project(pool, size, settings):
            self.change(old, status="later")
            self.add("更正后的说明", "P0")
            return pool[:size]

        with patch("scripts.focus._model_order", side_effect=change_project) as rank:
            pending = self.plan()
            self.assertTrue(pending["pending"])
            self.assertNotIn(old, [i["ref"] for i in pending["items"]])
            self.conflict(pending, old, "start")
            rank.assert_called_once()
        with patch("scripts.focus._model_order", side_effect=lambda pool, size, settings: pool[:size]) as retry:
            fresh = self.plan()
            retry.assert_called_once()
        self.assertFalse(fresh["pending"])
        self.assertEqual(fresh["items"][0]["title"], "更正后的说明")
        self.assertEqual(fresh["version"], 0)

    def test_replacing_a_step_action_does_not_transfer_check_or_time(self):
        journey = self.board.journey()
        journey["steps"]["pay"].update(state="active", action="整理测试回执", owner="ai")
        self.board.update_journey(journey)
        old = self.plan()
        ref = old["items"][0]["ref"]
        state = self.act(old, ref, "start")
        self.at("2026-12-17 11:00:08")
        state = self.act(state, ref, "done")
        journey = self.board.journey()
        journey["steps"]["pay"].update(action="核对退款模拟结果")
        self.board.update_journey(journey)
        new, = self.plan()["items"]
        self.assertNotEqual(ref, new["ref"])
        self.assertEqual((new["seconds"], new["project_seconds"], new["done"]), (0, 8, False))
        self.conflict(state, ref, "undo")
