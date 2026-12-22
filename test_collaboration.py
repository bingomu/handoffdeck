"""Private diagnostic evidence, unrelated projects and source roles."""
from contextlib import closing
from datetime import datetime, timedelta
import json
import os
from unittest.mock import patch

from board import Board, Problem
from scripts import collaboration, creation_review
from scripts.hub import Hub
from test_board import BoardFixture


class CollaborationTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "hub"), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)
        self.h = Hub()
        self.b = Board(self.a)
        self.uid = self.b.init()["instance"]
        self.h.remember(self.b, self.b.info())
        self.now = datetime.now().astimezone() - timedelta(hours=1)

    def record(self, key, role, text, *, thread="same", age=0, status="pending"):
        at = (self.now - timedelta(days=age) + timedelta(seconds=key)).isoformat()
        return dict(status=status, evidence=[dict(id=str(key), thread=thread, at=at, text=text, type=role)])

    def save(self, entries):
        with closing(self.b.connect()) as db, db:
            creation_review.save(self.b, db, dict(drafts=entries))

    def test_attribution_deduplication_coverage_and_privacy(self):
        request = self.record(2, "user", "先别开发，给我看一张效果图")
        self.save([self.record(1, "assistant", "再加一个自动化工具"), request,
                   dict(request, status="confirmed"), self.record(3, "assistant", "这是示意图"),
                   self.record(4, "user", "请一键操作", status="excluded"),
                   self.record(5, "user", "联系 example@example.org"),
                   self.record(6, "user", "我需要一键打开", age=35),
                   self.record(7, "git", "顺便再增加一键打开"),
                   self.record(8, "user", "我来修改", thread="different"),
                   self.record(9, "user", "请打开 /Users/example/Documents/private")])
        snap = self.b.path.read_bytes()
        data = collaboration.analyze(self.h, {"days": 30})
        self.assertEqual(snap, self.b.path.read_bytes())
        self.assertEqual((data["messages"], data["paired"], data["confirmed"]), (2, 1, 1))
        self.assertEqual({r["signal"] for r in data["findings"]}, {"visual", "boundary"})
        self.assertNotIn("example.org", json.dumps(data))
        self.assertNotIn("Documents", json.dumps(data))
        self.assertEqual(collaboration.analyze(self.h, {})["messages"], 3)
        self.assertEqual(collaboration.analyze(self.h, {"instance": self.uid})["covered"], 1)
        for body in ({"days": True}, {"path": str(self.b.path)}, {"instance": "other"}):
            with self.assertRaises(Problem):
                collaboration.analyze(self.h, body)
        self.h.stage(self.uid, dict(stage="paused", stage_version=0), partial=True)
        self.assertEqual(collaboration.analyze(self.h, {})["messages"], 0)

    def test_only_user_words_after_an_answer_can_signal_realignment(self):
        self.save([self.record(1, "assistant", "先确认，再增加一个功能"),
                   self.record(2, "user", "我的意思是先做短版"),
                   self.record(3, "user", "请再增加一个页面，以后再做", thread="different")])
        report = collaboration.analyze(self.h, {})
        risk = next(r for r in report["findings"] if r["category"] == "risk")
        self.assertEqual((risk["count"], risk["signal"]), (1, "reframe"))
        self.assertTrue(risk["examples"][0]["before"])
        self.assertEqual(report["paired"], 0)
