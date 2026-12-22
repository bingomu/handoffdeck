"""Only isolated local boards. No agent, network, timer automation or host credentials."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
import os
from unittest.mock import patch
import uuid

from board import Board, Problem
from scripts import dispatch
from scripts.hub import Hub
from test_board import BoardFixture


class DispatchTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "hub"), HANDOFFDECK_QWEN="",
                         HANDOFFDECK_UPDATE_CHECK_DISABLED="1", HANDOFFDECK_ARCHIFY="")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        self.board = Board(self.a)
        self.uid = self.board.init()["instance"]
        self.hub.connect(dict(path=str(self.a)))
        self.thread = str(uuid.uuid4())

    def add(self, name="整理核对清单", **kw):
        return self.board.add(dict({"owner": "ai", "priority": "P0"}, title=name, **kw))

    def job(self):
        dispatch.configure(self.hub, True)
        job, = dispatch.inbox(self.hub)["jobs"]
        return job

    def claim(self, group):
        return dispatch.inbox(self.hub, (self.uid, group["fingerprint"]))["items"][0]["job"]

    def ack(self, job, state, receipt="local-receipt"):
        raw = json.dumps(dict(state=state, note="Reviewed example", receipt=receipt))
        return dispatch.report(self.hub, self.uid, job, raw)

    def today(self):
        return dispatch.route(self.hub, "/api/today", {})

    def test_disabled_replaced_worker_and_changed_task_are_rechecked(self):
        t = self.add()
        self.assertFalse(dispatch.inbox(self.hub)["jobs"])
        before = self.job()
        with self.assertRaises(Problem):
            dispatch.bind(self.hub, self.uid, str(self.b), self.thread)
        dispatch.bind(self.hub, self.uid, str(self.a.resolve()), self.thread)
        with self.assertRaises(Problem):
            self.claim(before)
        after = self.job()
        self.assertEqual(after["thread"], self.thread)
        self.assertNotIn(self.thread, json.dumps(self.today()))
        self.board.update(t["id"], dict(version=0, changes=dict(note="暂缓")))
        with self.assertRaises(Problem):
            self.claim(after)
        job = self.job()
        dispatch.configure(self.hub, False)
        with self.assertRaises(Problem):
            self.claim(job)

    def test_only_safe_unclaimed_work_can_enter_a_project_batch(self):
        self.add("选择试用期限", owner="human")
        self.add("检查清单", status="active")
        self.add("清空本地库")
        self.add("上线正式版本")
        dispatch.configure(self.hub, True)
        self.assertFalse(dispatch.inbox(self.hub)["jobs"])

    def test_race_reserves_the_group_once_and_rejects_false_completion(self):
        one = self.add()
        self.add("核对表格")
        group = self.job()
        self.assertEqual(len(group["items"]), 2)
        def run(_):
            try:
                return self.claim(group)
            except Problem:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            wins = list(filter(None, pool.map(run, [1, 2])))
        self.assertEqual(len(wins), 1)
        jobs = dispatch.inbox(self.hub)
        self.assertEqual(len(jobs["tracked"]), 2)
        self.assertFalse(jobs["jobs"])
        job = next(t["job"] for t in jobs["tracked"] if t["ref"].endswith(one["id"]))
        with self.assertRaises(Problem):
            self.ack(job, "done")
        self.ack(job, "assigned")
        self.ack(job, "running")
        self.ack(job, "running")
        with self.assertRaises(Problem):
            self.ack(job, "done")
        self.board.update(one["id"], dict(version=0, changes=dict(status="done")))
        with self.assertRaises(Problem):
            self.ack(job, "done", "unrelated")
        self.ack(job, "done")
        plan = self.today()
        self.assertEqual(plan["done"], 1)
        self.assertNotIn("local-receipt", json.dumps(plan))

    def test_retry_must_be_explicit_and_never_reuses_a_released_fingerprint(self):
        from scripts.decisions import attention
        self.add()
        group = self.job()
        job = self.claim(group)
        with self.assertRaises(Problem):
            dispatch.retry(self.hub, self.uid, job)
        self.ack(job, "decision")
        self.assertEqual([a["reason"] for a in attention(self.hub)["actions"]], ["review"])
        self.assertFalse(dispatch.inbox(self.hub)["jobs"])
        dispatch.retry(self.hub, self.uid, job)
        self.assertEqual(attention(self.hub)["actions"], [])
        with self.assertRaises(Problem):
            self.claim(group)
        self.assertNotEqual(job, self.claim(self.job()))

    def test_done_suggestion_is_handled_without_confirming_the_business_step(self):
        journey = self.board.journey()
        journey["steps"]["pay"].update(state="blocked", evidence="等待核对", action="列出待核对的字段", owner="ai")
        self.board.update_journey(journey)
        original = self.board.journey()
        job = self.claim(self.job())
        self.ack(job, "assigned")
        plan = self.today()
        data = {key: plan[key] for key in ("day", "revision", "version")}
        data.update(lang="zh", ref=plan["items"][0]["ref"], action="start")
        self.assertTrue(dispatch.route(self.hub, "/api/today/time", data)["running"])
        self.ack(job, "done")
        plan = self.today()
        self.assertFalse(plan["running"])
        with self.assertRaises(Problem):
            dispatch.route(self.hub, "/api/today/time", dict(data, version=plan["version"]))
        self.assertEqual((plan["percent"], plan["hours"]), (100, 0))
        self.assertEqual(self.board.journey(), original)
        self.assertEqual(dispatch.inbox(self.hub)["jobs"], [])
        with patch("scripts.dispatch.date") as clock:
            clock.today.return_value = date.today() + timedelta(days=1)
            self.assertFalse(self.today()["items"])
        original["steps"]["pay"]["action"] = "整理新版参考资料"
        self.board.update_journey(original)
        self.assertNotIn("dispatch", self.today()["items"][0])
        self.assertNotEqual(job, self.claim(self.job()))
        self.hub.disconnect(self.uid)
        self.assertEqual(self.today()["dispatch"]["history"], [])

    def take(self):
        group, = dispatch.work(self.hub)["jobs"]
        item, = dispatch.work(self.hub, (self.uid, group["fingerprint"]))["items"]
        return item

    def review(self, item):
        for state in ("assigned", "running", "reviewing"):
            self.ack(item["job"], state)

    def finish(self, item, note="核对完成"):
        return dispatch.finish(self.hub, self.uid, item["job"], "local-receipt", item["version"], note)

    @patch("scripts.daily.today", side_effect=AssertionError("Continuous work must not rank Today"))
    def test_automatic_queue_bypasses_today_and_keeps_decisions_out_of_the_way(self, _):
        self.assertFalse(dispatch.work(self.hub)["enabled"])
        dispatch.configure(self.hub, True)
        approvals = {self.add(s)["id"] for s in (
            "核验绑定订单的渠道退款失败回执及站外退款入口", "核对发布项目，开放现有入口，从公网下载安装包", "批准费用")}
        for item in [dict(status="active"), dict(status="later"), dict(status="done"),
                     dict(owner="human"), dict(owner="joint", human_step="授权"),
                     dict(priority="暂缓"), dict(starts="2099-01-01", ends="2099-01-01")]:
            self.add("分析未处理的反馈", **item)
        tasks = {self.add(f"第{i}组反馈")["id"] for i in range(5)}
        for n in range(len(tasks)):
            jobs = dispatch.work(self.hub)
            self.assertEqual({x["key"] for x in jobs["decisions"]}, approvals)
            item = self.take()
            tasks.remove(item["key"])
            self.assertTrue(dispatch.check_current(self.hub, self.uid, item["job"], 0))
            self.assertFalse(dispatch.work(self.hub)["jobs"])
            if n < 2:
                self.ack(item["job"], ("decision", "failed")[n])
            else:
                self.review(item)
                self.assertFalse(dispatch.work(self.hub)["jobs"])
                self.finish(item)
                self.finish(item)
                self.assertEqual(self.board.show(item["key"])["note"].count("核对完成"), 1)
        self.assertFalse(dispatch.work(self.hub)["jobs"])
        self.assertEqual(len(dispatch.work(self.hub)["tracked"]), 2)

    def test_automatic_claim_excludes_other_workers_but_not_other_projects(self):
        first = self.add()
        dispatch.configure(self.hub, True)
        group, = dispatch.work(self.hub)["jobs"]
        def race(_):
            try:
                return dispatch.work(self.hub, (self.uid, group["fingerprint"]))
            except Problem:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            result, = filter(None, pool.map(race, [1, 2]))
        self.assertEqual(result["items"][0]["key"], first["id"])
        self.assertFalse(dispatch.inbox(self.hub)["jobs"])
        second = Board(self.b)
        uid = second.init()["instance"]
        second.add(dict(title=first["title"], owner="ai"))
        self.hub.connect(dict(path=str(self.b)))
        other, = dispatch.work(self.hub)["jobs"]
        self.assertEqual(other["instance"], uid)

    def test_no_unreviewed_completion_or_stale_write_or_blind_retry(self):
        task = self.add(note="保留原文")
        dispatch.configure(self.hub, True)
        item = self.take()
        job = item["job"]
        self.ack(job, "assigned")
        self.ack(job, "running")
        with self.assertRaises(Problem):
            self.finish(item)
        self.ack(job, "reviewing")
        self.assertFalse(dispatch.work(self.hub)["jobs"])
        with self.assertRaises(Problem):
            self.ack(job, "done")
        with self.assertRaises(Problem):
            dispatch.finish(self.hub, self.uid, job, "wrong", 0, "交付")
        self.board.update(task["id"], dict(version=0, changes=dict(note="新要求")))
        self.assertFalse(dispatch.check_current(self.hub, self.uid, job, 0))
        for version in (0, 1):
            with self.assertRaises(Problem):
                self.finish(dict(item, version=version))
        self.ack(job, "failed")
        self.assertFalse(dispatch.work(self.hub)["jobs"])
        self.assertFalse(dispatch.inbox(self.hub)["jobs"])
        dispatch.retry(self.hub, self.uid, job)
        item = self.take()
        self.review(item)
        self.finish(item)
        final = self.board.show(task["id"])
        self.assertEqual((final["status"], final["version"]), ("done", 2))
        self.assertTrue(final["note"].startswith("新要求\n"))

    def test_pause_disable_or_retarget_revokes_live_permission(self):
        self.add()
        dispatch.configure(self.hub, True)
        item = self.take()
        self.review(item)
        def stopped():
            self.assertFalse(dispatch.check_current(self.hub, self.uid, item["job"], 0))
            with self.assertRaises(Problem):
                self.finish(item)
        dispatch.configure(self.hub, False)
        stopped()
        dispatch.configure(self.hub, True)
        dispatch.bind(self.hub, self.uid, str(self.a.resolve()), self.thread)
        stopped()
        self.ack(item["job"], "decision")
        dispatch.retry(self.hub, self.uid, item["job"])
        item = self.take()
        self.review(item)
        self.hub.stage(self.uid, dict(stage="paused", stage_version=0), partial=True)
        stopped()
        self.assertEqual(self.board.show(item["key"])["status"], "todo")

    def test_recover_exact_result_after_interrupted_commit(self):
        self.add()
        dispatch.configure(self.hub, True)
        item = self.take()
        self.review(item)
        with patch("scripts.dispatch._save", side_effect=RuntimeError("hub commit interrupted")):
            with self.assertRaises(RuntimeError):
                self.finish(item)
        self.assertFalse(dispatch.work(self.hub)["jobs"])
        with self.assertRaises(Problem):
            self.finish(item, "另一份验收")
        self.finish(item)
        self.assertEqual(self.board.show(item["key"])["note"].count("核对完成"), 1)
        self.assertFalse(dispatch.work(self.hub)["tracked"])

    def test_step_and_analysis_require_current_evidence_and_never_change_the_journey(self):
        dispatch.configure(self.hub, True)
        start = str(date.today())
        journey = self.board.journey()
        journey["steps"]["pay"].update(state="blocked", action="列出原因", evidence="第一份记录")
        journey["periods"] = [dict(start=start, end=start, currency="USD", source="", visitors="3",
                                   activated="4", buyers="", returning="", gross="", refunds="", marketing="", costs="")]
        self.board.update_journey(journey)
        kinds = set()
        for _ in range(2):
            item = self.take()
            self.review(item)
            self.assertIsNone(item["version"])
            kinds.add(item["kind"])
            self.assertTrue(dispatch.check_current(self.hub, self.uid, item["job"], None))
            updated = self.board.journey()
            if item["kind"] == "step":
                updated["steps"]["pay"]["evidence"] = "第二份记录"
            else:
                updated["periods"][0]["activated"] = "7"
            self.board.update_journey(updated)
            self.assertFalse(dispatch.check_current(self.hub, self.uid, item["job"], None))
            with self.assertRaises(Problem):
                self.finish(item)
            self.ack(item["job"], "failed")
        self.assertEqual(kinds, {"step", "analysis"})
        original = self.board.journey()
        for row in dispatch.work(self.hub)["tracked"]:
            dispatch.retry(self.hub, self.uid, row["job"])
            item = self.take()
            self.review(item)
            self.finish(item)
        self.assertEqual(self.board.journey(), original)
        self.assertFalse(dispatch.work(self.hub)["jobs"])

    def test_continuous_scope_and_pause_block_new_claims(self):
        from scripts import relay

        self.add("核对文稿")
        second = Board(self.b)
        second.init()
        second.add(dict(title="第二项目的核对工作", owner="ai"))
        second.add(dict(title="支付费用", owner="ai"))
        self.hub.connect(dict(path=str(self.b)))
        relay.enable(self.hub, [self.uid])
        manual = next(g for g in dispatch.inbox(self.hub)["jobs"] if g["instance"] == self.uid)
        with self.assertRaises(Problem):
            self.claim(manual)
        jobs = dispatch.work(self.hub)
        self.assertFalse(jobs["decisions"])
        group, = jobs["jobs"]
        self.assertEqual(group["instance"], self.uid)
        relay.pause(self.hub, True)
        self.assertFalse(dispatch.work(self.hub)["jobs"])
        self.assertTrue(self.today()["dispatch"]["paused"])
        with self.assertRaises(Problem):
            dispatch.work(self.hub, (self.uid, group["fingerprint"]))
        relay.pause(self.hub, False)
        self.assertEqual(self.take()["title"], "核对文稿")
