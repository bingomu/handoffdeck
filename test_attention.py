"""The default overview checks the portfolio without touching scheduling or the work plan."""
from datetime import date, timedelta
import os
from unittest.mock import patch

from board import Board
from scripts import decisions
from scripts.hub import Hub
from test_board import BoardFixture


class AttentionTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "index"), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        self.day = str(date.today())
        self.tomorrow = str(date.today() + timedelta(days=1))
        self.yesterday = str(date.today() - timedelta(days=1))

    def connect(self, path, **opts):
        board = Board(path)
        info = board.init("同名", **opts)
        self.hub.remember(board, info)
        return board, info["instance"]

    def test_fiftieth_project_and_completion_without_creating_a_plan(self):
        for i in range(50):
            board, uid = self.connect(self.a / str(i))
            board.add(dict(title="完成界面", owner="ai", priority="P0", starts=self.yesterday, ends=self.yesterday))
            board.add(dict(title="整理旧文件", owner="human"))
        task = board.add(dict(title="确定定价", owner="joint", human_step="选择定价", starts=self.day, ends=self.day))
        with patch("scripts.daily.today", side_effect=AssertionError), patch("scripts.focus.focus", side_effect=AssertionError):
            result = decisions.attention(self.hub)
        self.assertEqual(result["checked"], 50)
        lead, = result["actions"]
        self.assertEqual((lead["instance"], lead["key"], lead["title"], lead["late"]),
                         (uid, task["id"], "选择定价", 0))
        self.assertEqual(board.show(task["id"]), task)
        board.update(task["id"], {"version": 0, "changes": {"status": "done"}})
        self.assertEqual(decisions.attention(self.hub)["actions"], [])
        with self.hub.registry() as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('daily_focus','focus_clock')").fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM development").fetchone())

    def test_ignored_work_and_unreadable_board_are_different(self):
        b, uid = self.connect(self.a)
        for extra in [dict(priority="暂缓"), dict(status="later"), dict(status="done"),
                      dict(note="继续搁置"), dict(starts=self.tomorrow, ends=self.tomorrow),
                      dict(owner="joint", human_step="交付后请决定"), dict(owner="ai")]:
            b.add(dict({"owner": "human", "title": "请决定方案"}, **extra))
        paused, pid = self.connect(self.b)
        paused.add(dict(owner="human", title="请决定方案"))
        self.hub.stage(pid, dict(stage="paused", stage_version=0), partial=True)
        self.assertEqual(decisions.attention(self.hub),
                         dict(checked=1, actions=[], missing=[], paused=1, day=self.day, timing=False))
        self.a.rename(self.a.parent / "moved")
        replacement = Board(self.a)
        replacement.init("其他项目")
        replacement.add(dict(owner="human", title="请决定无关事项"))
        scan = decisions.attention(self.hub)
        self.assertEqual(scan["checked"], 0)
        self.assertEqual(scan["missing"], [dict(instance=uid, project="同名")])
        self.assertFalse(scan["actions"])

    def test_deadlines_beat_undated_calls_and_group_shared_actions_per_instance(self):
        b, uid = self.connect(self.a)
        other, second = self.connect(self.b)
        for board in [b, other, other]:
            board.add(dict(title="检查计划", owner="joint", human_step="请决定方案", priority="P0"))
        b.add(dict(title="确认上周计划", owner="human", starts=self.yesterday, ends=self.yesterday))
        last = other.add(dict(title="复核方案", owner="human", starts=self.day, ends=self.day))
        actions = decisions.attention(self.hub)["actions"]
        self.assertEqual([a["late"] for a in actions], [0, 1, None, None])
        self.assertEqual(actions[0]["key"], last["id"])
        self.assertEqual({a["instance"] for a in actions[2:]}, {uid, second})

    def test_request_for_approval_is_visible_but_an_explicit_hold_wins(self):
        board, uid = self.connect(self.a)
        item = board.add(dict(title="应用首发方案", owner="ai", note="等我确认"))
        board.add(dict(title="送审", owner="ai", note="继续搁置，等我确认"))
        review, = decisions.attention(self.hub)["actions"]
        self.assertEqual((review["key"], review["reason"]), (item["id"], "review"))

    def test_step_authorization_and_handled_today(self):
        board, uid = self.connect(self.a)
        p, = self.hub.projects(for_today=True)
        p["access_needed"] = ["github"]
        step = p["journey"]["steps"]["launch"]
        step.update(owner="human", action="审核发布资料", state="blocked")
        def read():
            return list(decisions._owner_actions(p, self.day, [], set(), {}, set()))
        self.assertEqual([a["reason"] for a in read()], ["blocked", "access"])
        p["journey"]["draft"] = True
        self.assertEqual([a["reason"] for a in read()], ["access"])
        p["journey"]["draft"] = False
        from scripts.focus import step_action_id
        key = uid + ":step:launch@" + step_action_id("human", step["action"])
        self.assertEqual([a["reason"] for a in decisions._owner_actions(p, self.day, [], set(), {}, {key})],
                         ["access"])
