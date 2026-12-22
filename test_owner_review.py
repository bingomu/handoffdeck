"""Automatic preparation is local, bounded and separate from any execution."""
import json
import os
from unittest.mock import patch

from board import Board, Problem
from scripts import choices, decisions, owner_review
from scripts.hub import Hub
from test_board import BoardFixture


class ReviewTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "manager"), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)
        self.h = Hub()
        self.board = Board(self.a)
        self.uid = self.board.init()["instance"]
        self.h.remember(self.board, self.board.info())

    def actions(self):
        return decisions.attention(self.h)["actions"]

    def vote(self, row):
        b = row["brief"]
        return choices.confirm(self.h, dict(instance=self.uid, task=row["key"], token=b["token"],
                                           version=b["version"], index=1))

    def test_watch_respects_opt_in_pause_and_board_state(self):
        self.assertIsNone(owner_review._stamp(self.h))
        owner_review.configure(self.h, "enable")
        stamp = owner_review._stamp(self.h)
        self.board.add(dict(title="请决定选甲还是乙？", owner="human", note="暂缓"))
        self.board.add(dict(title="试玩一次，判断是否有趣", owner="human"))
        self.board.add(dict(title="选左还是右？", owner="ai"))
        self.assertNotEqual(stamp, owner_review._stamp(self.h))
        self.assertEqual(owner_review.scan(self.h, watch=True), {})
        source = self.board.add(dict(owner="joint", title="体验范围", human_step="首轮选甲还是乙？",
                                     note="建议乙，能复用第一轮的反馈。"))
        owner_review.configure(self.h, "pause")
        self.assertEqual(owner_review.scan(self.h, watch=True), {})
        owner_review.configure(self.h, "enable")
        self.assertEqual(owner_review.scan(self.h, watch=True), {"rules": 1})
        self.assertEqual(owner_review.scan(self.h), {"cached": 1})
        self.assertEqual(source, self.board.show(source["id"]))
        row = next(a for a in self.actions() if a["key"] == source["id"])
        self.assertEqual(row["brief"]["recommended"], 1)
        self.assertEqual(self.vote(row)["status"], "active")
        self.assertEqual(owner_review.scan(self.h), {})
        with self.assertRaises(Problem):
            self.vote(row)
        self.h.stage(self.uid, dict(stage="paused", stage_version=0), partial=True)
        self.assertFalse(self.actions())

    def test_stale_model_result_and_speculative_data_do_not_become_recommendations(self):
        t = self.board.add(dict(owner="human", title="配色选红还是黄？", note="先看样本"))
        answer = dict(verdict="choice", question="先用哪种颜色？", a="红", b="黄", why_a="清楚",
                      why_b="明亮", best="b", delay="版式待定", follow="核对样本")

        def replace(*_):
            self.board.update(t["id"], dict(version=0, changes=dict(note="又有新样本")))
            return answer

        with patch.object(owner_review.assist, "_settings", return_value=("binary", "model")):
            with patch.object(owner_review.agent, "infer", side_effect=replace):
                self.assertEqual(owner_review.scan(self.h), {"retry": 1})
            with patch.object(owner_review.agent, "infer", return_value=dict(answer, why_a="可省 500 元")):
                self.assertEqual(owner_review.scan(self.h), {"review": 1})
            self.assertTrue(self.actions()[0]["unverified"])
            self.board.update(t["id"], dict(version=1, changes=dict(note="以第二版样本为准")))
            with patch.object(owner_review.agent, "infer", return_value=answer):
                self.assertEqual(owner_review.scan(self.h), {"qwen": 1})
            ready = self.actions()[0]
            self.board.update_profile(dict(self.board.profile(), summary="方向已变"))
            with self.assertRaises(Problem):
                self.vote(ready)
        self.assertEqual(self.board.show(t["id"])["version"], 2)

    def test_manual_research_and_combined_question_survive_background_scans(self):
        first, second = [self.board.add(dict(title=title, owner="human", note="建议甲")) for title in
                         ("方向选甲还是乙？", "界面选甲还是乙？")]
        owner_review.scan(self.h)
        action = next(a for a in self.actions() if a["key"] == first["id"])
        b = dict(action["brief"], shared=True, refs=[dict(id=second["id"], version=0, name="共同选择")])
        for k in ("token", "version"):
            b.pop(k)
        choices.prepare(self.h, self.uid, first["id"], 0, json.dumps(b))
        self.assertIn("protected", owner_review.scan(self.h))
        # An independent prepared offer must not be discarded in favor of a merge.
        self.assertEqual(len(self.actions()), 2)

    def test_journey_records_only_the_preference_and_rejects_a_replaced_step(self):
        data = self.board.journey()
        data["steps"]["validate"].update(action="方向选甲还是乙？", evidence="建议甲，方便", owner="human")
        saved = self.board.update_journey(data)
        self.assertEqual(owner_review.scan(self.h), {"rules": 1})
        old = self.actions()[0]
        saved["steps"]["validate"]["action"] = "范围选甲还是乙？"
        saved = self.board.update_journey(saved)
        with self.assertRaises(Problem):
            self.vote(old)
        self.assertEqual(owner_review.scan(self.h), {"rules": 1})
        self.assertEqual(self.vote(self.actions()[0])["status"], "recorded")
        self.assertEqual(saved, self.board.journey())
        self.assertEqual(len(self.board.notes()), 1)
        self.assertFalse(self.actions())

    def test_no_basis_or_sensitive_approval(self):
        self.board.add(dict(owner="human", title="请决定是否开通收款", note="尚未核实"))
        with patch.object(owner_review.agent, "infer") as model:
            self.assertEqual(owner_review.scan(self.h), {"review": 1})
        model.assert_not_called()
        self.assertTrue(self.actions()[0]["unverified"])
        self.assertFalse(self.board.notes())
