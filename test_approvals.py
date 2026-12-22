"""Global dispatch tests. Two disposable boards, stubbed recommendations, no Codex or networks."""
from concurrent.futures import ThreadPoolExecutor
import os
import time
from unittest.mock import patch

from board import Board, Problem
from scripts import backlog, codex_runner, development, relay
from scripts.hub import Hub
from test_board import BoardFixture


class ApprovalTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.mock(patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "index"),
                             HANDOFFDECK_QWEN="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1"))
        self.mock(patch.object(relay, "_notice"))
        self.run_task = self.mock(patch.object(codex_runner, "run", return_value=dict(
            verdict="pass", feedback="", summary="已核对", tests="1 OK")))
        self.quota = self.mock(patch.object(codex_runner, "quota", return_value=dict(state="ready", reset=0, note="")))
        self.hub = Hub()
        self.first, self.second = Board(self.a), Board(self.b)
        self.proposals = []
        for index, board in enumerate((self.first, self.second)):
            info = board.init()
            (board.folder.parent / "example.py").write_text("x = 0\n")
            self.hub.connect(dict(path=str(board.folder.parent)))
            relay.enable(self.hub, [info["instance"]])
            self.proposals.append(dict(id=str(index), instance=info["instance"], project=info["project"],
                                       title=f"仅测试搜索结果 {index}", criteria="输入为空时保留焦点",
                                       source="manager", priority=f"P{index}", score=95-index, kind="fix",
                                       reason="搜索中断", evidence=["焦点丢失"]))
        self.original = self.second.add(dict(owner="ai", title=self.proposals[1]["title"]))
        self.proposals[1].update(source="task", task_id=self.original["id"], version=self.original["version"])
        self.proposals.append(dict(self.proposals[0], id="2", title="仅测试未选项", source="rule"))
        monitor = relay.Monitor(self.hub)
        monitor._health()
        self.worker = monitor.developer
        self.mock(patch.object(backlog, "build", side_effect=self.build))

    def mock(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def build(self, db):
        busy = {i for i, in db.execute("SELECT source_id FROM development WHERE state!='cancelled'")}
        return dict(items=[p for p in self.proposals if p["id"] not in busy], held=[], revision="test")

    def api(self, action="backlog", session="local", **params):
        return development.route(self.hub, dict(action=action, **params), session)

    def test_atomic_confirmation_rejects_changed_or_unsafe_batch(self):
        token = self.api()["token"]
        for ids in ([], ["0", "0"], ["1", "missing"], [str(i) for i in range(11)], [{"id": "0"}]):
            with self.assertRaises(Problem):
                self.api("approve", ids=ids, token=token)
        for bad in (dict(title="篡改标题"), dict(session="other"), dict(token="fake")):
            with self.assertRaises(Problem):
                self.api("approve", **dict(dict(ids=["0"], token=token), **bad))
        with patch.object(development, "_APPROVAL_TTL", -1), self.assertRaises(Problem):
            self.api("approve", ids=["0"], token=token)
        for field in ("criteria", "title"):
            with patch.dict(self.proposals[1], {field: "部署到云端"}):
                with self.assertRaises(Problem):
                    self.api("approve", ids=["0", "1"], token=self.api()["token"])
        self.proposals[1]["criteria"] = "验收标准已改"
        with self.assertRaises(Problem):
            self.api("approve", ids=["0", "1"], token=token)
        self.second.update(self.original["id"], dict(version=0, changes=dict(note="内容更新")))
        with self.assertRaises(Problem):
            self.api("approve", ids=["0", "1"], token=self.api()["token"])
        self.assertEqual(self.api()["jobs"], [])
        self.assertFalse(self.worker.tick())
        self.assertEqual(self.first.items(), [])
        self.quota.assert_not_called()
        self.run_task.assert_not_called()

    def test_server_order_selected_only_quota_restore_and_review(self):
        token = self.api()["token"]
        response = self.api("approve", ids=["1", "0"], token=token)
        self.assertEqual([i["id"] for i in response["items"]], ["2"])
        self.assertEqual([j["title"] for j in response["jobs"]], [i["title"] for i in self.proposals[:2]])
        self.assertEqual(self.first.items(), [])
        self.assertEqual(self.second.items(), [self.original])
        old = next(p for p in self.api("list")["projects"] if p["instance"] == self.proposals[0]["instance"])
        with self.assertRaises(Problem):
            self.api("start", instance=old["instance"], token=old["token"],
                     items=[dict(title=self.proposals[0]["title"], criteria="输入为空时保留焦点")])
        now = int(time.time())
        self.quota.return_value = dict(state="quota", note="等待额度", reset=now+15)
        self.assertTrue(self.worker.tick())
        self.assertEqual(self.first.items(), [])
        self.run_task.assert_not_called()
        self.quota.return_value = dict(state="ready", note="", reset=0)
        with patch("scripts.development.time.time", return_value=now+20):
            for _ in range(6):
                self.assertTrue(self.worker.tick())
            self.assertFalse(self.worker.tick())
        self.assertEqual([c.args[1] for c in self.run_task.call_args_list], ["develop", "review"]*2)
        task, = self.first.items()
        self.assertEqual((task["title"], task["priority"], task["status"]),
                         (self.proposals[0]["title"], "P0", "done"))
        self.assertEqual(self.second.show(self.original["id"])["status"], "done")

    def test_duplicate_concurrent_confirmation_then_cancel(self):
        token = self.api()["token"]

        def confirm(_):
            try:
                self.api("approve", ids=["0"], token=token)
                return True
            except Problem:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(list(pool.map(confirm, range(2))), [True, False])
        job, = self.api()["jobs"]
        self.api("cancel", job=job["job"])
        self.assertFalse(confirm(None))
        self.assertFalse(self.worker.tick())
        self.assertEqual(self.first.items(), [])
        self.assertEqual(len(self.api()["items"]), 3)
        self.quota.assert_not_called()
        self.run_task.assert_not_called()

    def test_duplicate_title_before_first_run_blocks_only_that_task(self):
        self.api("approve", ids=["0", "1", "2"], token=self.api()["token"])
        manual = self.first.add(dict(title=self.proposals[0]["title"] + "！", owner="human"))
        self.assertTrue(self.worker.tick())
        self.run_task.assert_not_called()
        self.assertEqual(self.first.items(), [manual])
        self.assertEqual({j["title"]: j["state"] for j in self.api()["jobs"]},
                         {p["title"]: state for p, state in zip(self.proposals, ["blocked", "queued", "queued"])})

    def test_scope_change_blocks_old_and_new_confirmation(self):
        token = self.api()["token"]
        relay.pause(self.hub, True)
        with self.assertRaises(Problem):
            self.api("approve", ids=["0"], token=token)
        relay.pause(self.hub, False)
        self.hub.disconnect(self.proposals[1]["instance"])
        for supplied in (token, self.api()["token"]):
            with self.assertRaises(Problem):
                self.api("approve", ids=["0", "1"], token=supplied)
        self.assertFalse(self.api()["jobs"])
        self.assertEqual(self.first.items(), [])

    def test_retry_after_materialization_reuses_original_id(self):
        self.api("approve", ids=["0"], token=self.api()["token"])
        row = self.worker._next()
        # Simulate interruption after Board.insert committed but before the registry commit.
        with self.assertRaises(RuntimeError), self.hub.registry(write=True) as db:
            development._materialize(db, row)
            raise RuntimeError("interrupted")
        self.assertEqual(self.worker._next(), row)
        self.worker.tick()
        self.run_task.assert_called_once()
        self.assertEqual([t["id"] for t in self.first.items()], [row["task"]])
