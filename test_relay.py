"""Exercise the service on disposable boards without calling any real agent or notifying the OS."""
import os
import threading
import time
from unittest.mock import patch

from board import Board, Problem
from scripts import agent, dispatch, relay
from scripts.hub import Hub
from test_board import BoardFixture


class RelayTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.apply(patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "index"),
                              HANDOFFDECK_QWEN="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1"))
        self.notify = self.apply(patch("scripts.relay._notice"))
        self.apply(patch("scripts.relay.INTERVAL", .05))
        self.hub = Hub()
        self.board = Board(self.a)
        self.uid = self.board.init()["instance"]
        self.hub.connect(dict(path=str(self.a)))
        self.monitor = relay.Monitor(self.hub)

    def apply(self, mock):
        value = mock.start()
        self.addCleanup(mock.stop)
        return value

    def wait(self, predicate):
        limit = time.monotonic() + 6
        while time.monotonic() < limit:
            if predicate():
                return
            time.sleep(.025)
        self.fail("Timed out waiting for worker state")

    def start(self):
        self.monitor.start()
        self.addCleanup(self.monitor.stop)

    def add(self, title):
        return self.board.add(dict(title=title, owner="ai"))["id"]

    def test_commercial_analysis_is_not_an_account_or_file_operation(self):
        self.assertFalse(dispatch._approval("列出单次买断需覆盖的发行与售后成本"))
        self.assertFalse(dispatch._approval("列出单机永久授权需要长期承担的支持成本"))
        self.assertTrue(dispatch._approval("请覆盖正式文件"))
        self.assertTrue(dispatch._approval("请授权程序访问文稿"))

    def test_arrival_and_resume_only_update_questions(self):
        execute = self.apply(patch("scripts.agent.perform"))
        with self.assertRaises(Problem):
            relay.pause(self.hub, False)
        relay.enable(self.hub, [self.uid])
        self.start()
        self.wait(lambda: relay.status(self.hub)["online"])
        first = self.add("列出交付条件")
        self.add("授权访问正式账号")
        self.wait(lambda: self.notify.call_count == 1)
        relay.pause(self.hub, True)
        second = self.add("修复编辑器显示")
        relay.pause(self.hub, False)
        self.assertEqual(len(relay.status(self.hub)["decisions"]), 1)
        self.assertFalse(relay.status(self.hub)["drafts"])
        self.assertFalse(dispatch.work(self.hub)["tracked"])
        self.assertEqual(self.board.show(first)["status"], "todo")
        self.assertEqual(self.board.show(second)["status"], "todo")
        execute.assert_not_called()

    def test_observations_do_not_ask_for_an_owner_decision(self):
        relay.enable(self.hub, [self.uid])
        self.board.add(dict(title="试用后看清单是否清晰", owner="human"))
        approval = self.board.add(dict(title="是否同意追加预算", owner="human"))
        questions = relay._questions(self.hub, dispatch.work(self.hub))
        self.assertEqual([r[2] for r in questions.values()], [approval["title"]])

    def test_missing_local_model_and_restart_never_fake_success(self):
        task = self.add("列出发行资料")
        relay.enable(self.hub, [self.uid])
        self.monitor._tick()
        self.assertFalse(relay.status(self.hub)["issue"])
        self.assertFalse(dispatch.work(self.hub)["tracked"])
        proposal, = dispatch.work(self.hub)["jobs"]
        dispatch.work(self.hub, (self.uid, proposal["fingerprint"]))
        relay.Monitor(self.hub)._tick()
        self.assertEqual(dispatch.work(self.hub)["tracked"][0]["state"], "failed")
        self.assertFalse(dispatch.work(self.hub)["jobs"])
        self.assertEqual(self.board.show(task)["status"], "todo")
        self.notify.assert_not_called()

    def test_independent_review_and_checkable_evidence_required(self):
        cancel = threading.Event()
        group = dict(items=[dict(mode="review")])
        packet = {"交付范围":"整理", "任务": "交付条件", "项目记录": ["样例仅用于隔离验证"]}
        self.apply(patch("scripts.agent.context", return_value=packet))
        item = dict(result="列出发货范围，逐项检查每一个收件项目，记录成功或失败。", kind="work", quote="引用了别的项目")
        infer = self.apply(patch("scripts.agent.infer", return_value=item))
        with self.assertRaises(agent.Blocked):
            agent.perform(self.hub, group, cancel, lambda: None)
        item = dict(item, quote="仅用于隔离验证")
        infer.side_effect = [item, dict(reason="缺少证据", verdict="revise")]*2
        with self.assertRaises(agent.Blocked):
            agent.perform(self.hub, group, cancel, lambda: None)
        infer.side_effect = [item, dict(reason="满足要求", verdict="accept")]
        self.assertIn("仅用于隔离验证", agent.perform(self.hub, group, cancel, lambda: None))
