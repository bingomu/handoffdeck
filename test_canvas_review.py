"""On-demand commercial reviews over isolated local boards and synthetic evidence."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
import os
from threading import Barrier
from unittest.mock import patch
import uuid

from board import Board, CANVAS_KEYS, Problem
from scripts import assist, backlog, canvas_review, daily, decisions, investment, relay, research, value
from scripts.hub import Hub
from test_board import BoardFixture
from test_investment import REVIEW
from test_research import report
from test_value import period


def document():
    entries = {k: dict(status="unknown", text="尚待核实", evidence="缺少行为记录", next="检查使用情况")
               for k in CANVAS_KEYS}
    entries["resources"] = dict(status="verified", text="可导出", evidence="交付记录 1", next="观察使用")
    return dict(entries=entries, summary="已有导出能力", focus="观察导出完成率", reason="可试用",
                confirm="是否开放试用？", test="记录首批导出", stop="无人使用则暂停", delta=2)


class CanvasReviewTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.resolve()), HANDOFFDECK_QWEN="",
                         HANDOFFDECK_ARCHIFY="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        local = patch.object(assist, "_settings", return_value=None)
        self.settings = local.start()
        self.addCleanup(local.stop)
        self.hub = Hub()
        self.board = self.create()
        self.uid = self.board.info()["instance"]

    def create(self):
        p = self.hub.create_idea(dict(id=str(uuid.uuid4()), name="足迹", idea="离线旅行手账", lang="zh"))
        return Board(p["path"], p["instance"])

    def read(self, board=None):
        board = board or self.board
        return decisions.project_insights(self.hub.folder, board, board.board(), {})

    def request(self, action="analyze"):
        return dict(token=self.read()["canvasToken"], action=action, lang="zh")

    def click(self, action="analyze"):
        return canvas_review.execute(self.hub, self.board, self.request(action))["canvasReview"]

    def study(self):
        job, = research.inbox(self.hub, self.uid)["jobs"]
        research.save(self.hub, self.uid, job["fingerprint"], json.dumps(report()))

    def test_http_requires_explicit_click_and_preserves_manual_canvas(self):
        saved = self.board.update_canvas(dict(version=0, entries=dict(
            channels=dict(status="verified", text="线下俱乐部", evidence="报名表"))))
        with self.server(project=self.board.folder.parent) as port:
            route = "/api/canvas/review"
            before = self.api(port)
            self.assertIsNone(before["canvasReview"])
            data = dict(token=before["canvasToken"], action="analyze", lang="zh")
            self.api(port, "POST", route, data, status=409, session="stale")
            for extra in (dict(delta=5), dict(prepared=document()), dict(path=str(self.b))):
                error = self.api(port, "POST", route, dict(data, **extra), status=400)
                self.assertEqual(error["code"], "canvas_review_invalid")
            self.assertIsNone(self.api(port)["canvasReview"])
            result = self.api(port, "POST", route, data)
            self.assertEqual(set(result["canvasReview"]["entries"]), CANVAS_KEYS)
            self.assertEqual(self.api(port, "POST", route, data, status=409)["code"], "canvas_review_conflict")
            after = self.api(port)
            self.assertEqual(after["canvas"], saved)
            self.assertEqual(after["items"], before["items"])
            self.assertEqual(after["canvasReview"], result["canvasReview"])

    def test_passive_reads_and_repeat_click_never_trigger_extra_inference(self):
        self.study()
        self.board.add(dict(title="导出行程", status="done", owner="ai"))
        self.settings.return_value = object()
        with patch.object(assist, "_infer_json", return_value={"delivery": 1, "focus": 1}) as infer:
            self.assertIsNone(self.read()["canvasReview"])
            self.assertNotIn("canvas_review", self.hub.projects()[0])
            self.assertEqual(daily.today(self.hub, preview=True)["canvas"], [])
            infer.assert_not_called()
            first = self.click()
            self.assertEqual(first["engine"], "local_ai")
            self.assertEqual(first["entries"]["activities"]["related"], "导出行程")
            self.assertEqual(first["entries"]["opportunities"]["status"], "partial")
            self.assertIn("#1", first["entries"]["opportunities"]["evidence"])
            self.assertNotEqual(first["entries"]["revenue"]["status"], "verified")
            self.assertEqual(first["delta"], 0)
            second = canvas_review.execute(self.hub, self.board, self.request())
            self.assertTrue(second["reused"])
            self.assertEqual(second["canvasReview"], first)
            infer.assert_called_once()

    def test_record_validates_data_and_isolates_same_name_projects(self):
        other = self.create()
        token = self.request()["token"]
        raw = json.dumps(document())
        with self.assertRaises(Problem) as conflict:
            canvas_review.record(self.hub, other.info()["instance"], token, raw)
        self.assertEqual(conflict.exception.body["code"], "canvas_review_conflict")
        for fields in (dict(delta=True), dict(delta=8), dict(entries={}), dict(focus_task="absent")):
            with self.assertRaises(Problem):
                canvas_review.record(self.hub, self.uid, token, json.dumps(dict(document(), **fields)))
        saved = canvas_review.record(self.hub, self.uid, token, raw)
        self.assertEqual(saved["verified"], 1)
        self.assertNotIn("expert", self.read()["canvasReview"])
        self.assertIsNone(self.read(other)["canvasReview"])
        self.assertEqual(self.click("dismiss")["confirm"], "")
        self.assertEqual(self.click()["confirm"], "")
        self.assertEqual(self.board.board()["items"], [])

    def test_concurrent_analyzers_only_one_can_save_the_same_snapshot(self):
        barrier = Barrier(2, timeout=5)
        original = canvas_review.analyze
        data = self.request()

        def analyze(*args):
            barrier.wait()
            return original(*args)

        with patch.object(canvas_review, "analyze", analyze), ThreadPoolExecutor(2) as pool:
            writes = [pool.submit(canvas_review.execute, self.hub, self.board, data) for _ in range(2)]
        error, = [w.exception() for w in writes if w.exception()]
        self.assertIsInstance(error, Problem)
        self.assertEqual((error.status, error.body["code"]), (409, "canvas_review_conflict"))
        with self.hub.registry() as db:
            count, = db.execute("SELECT count(*) FROM canvas_reviews").fetchone()
        self.assertEqual(count, 1)

    def test_priority_and_daily_use_fresh_brief_once_and_drop_it_after_change(self):
        self.study()
        job, = investment.inbox(self.hub)["jobs"]
        investment.save(self.hub, self.uid, job["fingerprint"], raw=json.dumps(REVIEW))
        base = value.evaluate(self.hub)["items"][0]["investment"]["score"]
        doc = document()
        canvas_review.record(self.hub, self.uid, self.request()["token"], json.dumps(doc))
        for _ in range(2):
            result = value.evaluate(self.hub)["items"][0]["investment"]
            self.assertEqual((result["base_score"], result["score"]), (base, base + doc["delta"]))
            self.assertNotIn("entries", result["canvas"])
        relay.enable(self.hub, [self.uid])
        with self.hub.registry() as db:
            task_plan = backlog._project(db, self.uid)
            self.assertEqual((task_plan['investment'], task_plan['reviewed_priority']), (base, base+2))
        row, = daily.today(self.hub, preview=True)["canvas"]
        self.assertEqual((row["score"], row["focus"], row["confirm"]), (base+2, doc["focus"], doc["confirm"]))
        old = self.request()
        self.board.add(dict(title="核实导出情况", owner="human", status="todo"))
        self.assertTrue(self.read()["canvasReview"]["stale"])
        self.assertEqual(daily.today(self.hub, preview=True)["canvas"], [])
        self.assertNotIn("canvas_review", self.hub.projects()[0])
        with self.assertRaises(Problem):
            canvas_review.execute(self.hub, self.board, old)
        self.assertFalse(self.click()["stale"])

    def test_explain_changed_inputs_without_exposing_internal_documents(self):
        doc = document()
        doc["briefing"] = dict(description="摘要", metric=["订单", "1", "试算"], chapters=[
            dict(title="阶段", headline="行动", chart=dict(title="对比", items=[["甲", 1], ["乙", 2], ["丙", 0]]),
            stats=[["复玩", "待测", "目标"]] * 3, rows=[["建议", "比较"]] * 3, source="已有资料")])
        token = self.request()["token"]
        canvas_review.record(self.hub, self.uid, token, json.dumps(doc))
        first = self.read()["canvasReview"]
        self.assertNotIn("_basis", first)
        self.assertEqual(first["briefing"], doc["briefing"])
        self.board.add(dict(title="更新验收任务", status="done", owner="ai"))
        self.assertEqual(self.read()["canvasReview"]["staleReasons"], ["tasks"])
        data = doc["briefing"]["chapters"][0]["chart"]["items"]
        data[0][1] = -1
        with self.assertRaises(Problem):
            canvas_review.record(self.hub, self.uid, self.request()["token"], json.dumps(doc))
        data[0][1] = 1
        doc["briefing"]["chapters"][0]["stats"][0].pop()
        with self.assertRaises(Problem):
            canvas_review.record(self.hub, self.uid, self.request()["token"], json.dumps(doc))

    def test_expired_review_is_visible_but_not_applied(self):
        self.click()
        with patch.object(canvas_review, "date", wraps=date) as clock:
            clock.today.return_value = date.today() + timedelta(days=canvas_review.TTL)
            self.assertEqual(self.read()["canvasReview"]["staleReasons"], ["age"])
            self.assertTrue(self.read()["canvasReview"]["stale"])
            self.assertNotIn("canvas_review", self.hub.projects()[0])
        for before, delta, paused, after in ((99, 5, False, 100), (3, -5, False, 0),
                                             (None, 5, False, None), (0, 5, True, 0)):
            info = canvas_review.adjust(dict(score=before, paused=paused), dict(delta=delta))
            self.assertEqual(info["score"], after)

    def test_missing_simulated_incomplete_and_real_periods_have_distinct_effects(self):
        empty = self.click()
        self.assertEqual((empty["delta"], empty["entries"]["revenue"]["status"]), (0, "unknown"))
        for record, delta, revenue, costs in (
                (period(3, source="模拟订单"), 0, "unknown", "unknown"),
                (period(2, costs=""), 3, "verified", "unknown"),
                (period(1), 5, "verified", "verified"),
                (period(gross="0", buyers="0", returning="0"), -5, "partial", "verified")):
            self.board.append_periods(dict(instance=self.uid, version=self.board.journey()["version"],
                                           periods=[record], commit=True))
            self.assertTrue(self.read()["canvasReview"]["stale"])
            review = self.click()
            self.assertEqual(review["delta"], delta)
            self.assertEqual(review["entries"]["revenue"]["status"], revenue)
            self.assertEqual(review["entries"]["costs"]["status"], costs)
