"""Isolated version handoffs; tests never inspect the user's Codex installation."""
from contextlib import closing
import json
import os
import sqlite3
from unittest.mock import patch
import uuid

from board import Board
from scripts import version_chats as chats
from test_board import BoardFixture
import test_creation_sources as fixtures


def final(text):
    return fixtures.message(text, role="assistant", phase="final_answer")


class VersionHandoffs(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a.mkdir()
        self.board = Board(self.a)
        self.board.init()
        self.root = str(self.board.folder.parent)
        self.home = self.board.folder.parent.parent / "codex"
        self.logs = self.home / "sessions/2026/12/01"
        self.logs.mkdir(parents=True)
        env = patch.dict(os.environ, CODEX_HOME=str(self.home), CODEX_THREAD_ID="")
        env.start()
        self.addCleanup(env.stop)
        self.index = self.home / "state_5.sqlite"
        with closing(sqlite3.connect(self.index)) as db:
            db.execute("CREATE TABLE threads (id, rollout_path, cwd, source, thread_source, creator_user_id)")

    fixture = fixtures.SourceTest.fixture

    def test_only_completed_work_leaves_the_transcript_and_no_path_or_secret_survives(self):
        self.fixture([
            fixtures.message("v1.0.1 已完成，新增用户愿望"),
            fixtures.message("v1.0.2 已交付，新增直播", "assistant", phase="commentary"),
            final("建议更新到 v1.0.3。新增课程。"),
            final("v1.0.4 尚未完成。新增课程。"),
            final("已安装组件 Skill v1.0.5。新增课程。"),
            final("v1.0.6 已完成，尚未验证。新增课程。"),
            final("v1.0.7 已完成。新增课程。password: do-not-copy"),
            final("v1.0.8 已完成。v1.0.9 已更新。新增课程。"),
            final("更新至 **v1.1.0**，新增导出。\n优化搜索速度，关闭时保存进度。\n"
                  "修复打开文档后崩溃。\n[/tmp/head](</private/abc/Guide%20A.pdf>)\n"
                  "[key](/private/token.txt) [web](https://example.invalid/demo.zip)\n"
                  "## 下一步建议\n- 新增转场\n优化分类\n"),
            fixtures.record("event_msg", type="task_started", turn_trigger="heartbeat"),
            final("已更新到 v1.1.1，新增定时内容。")])
        result, cache, partial = chats.collect(self.board, [], [])
        self.assertFalse(partial)
        self.assertEqual([r["name"] for r in result], ["v1.1.0"])
        self.assertEqual(result[0]["files"], ["Guide A.pdf"])
        self.assertEqual([c["kind"] for c in result[0]["changes"]], ["added", "improved", "fixed"])
        public = json.dumps([result, cache], ensure_ascii=False)
        for value in ("password", "do-not-copy", "token", "转场", "分类", "example.invalid", "/private",
                      "定时内容", "用户愿望", "课程", self.root, "直播", "head"):
            self.assertNotIn(value, public)

    def test_unrelated_installations_current_ui_and_checkout_claims_are_excluded(self):
        self.fixture([
            final("已安装示例应用 v2.2.2。新增图库。"),
            final("已更新到 v0.7.0。优化菜单。你当前画布的添加节点菜单已经打开。"
                  "支付方式随买家地区提供。我的下一版安排是新增配音。")])
        rows, cache, _ = chats.collect(self.board, [], [])
        self.assertEqual([r["name"] for r in rows], ["v0.7.0"])
        self.assertEqual([c["text"] for c in rows[0]["changes"]], ["优化菜单"])
        self.assertNotIn("2.2.2", json.dumps(cache))

    def test_report_statistics_do_not_become_release_changes(self):
        changes = chats._changes("新增复盘功能。已有的 44 组自动对照中，12 组表现正常。不再提供提示。")
        self.assertEqual([(c["kind"],c["text"]) for c in changes],
                         [("added","新增复盘功能"),("improved","不再提供提示")])

    def test_bound_segment_and_cached_classification_are_scoped(self):
        thread, old = self.fixture([final("已更新到 v3.0.0。新增图库。")])
        segment = str(uuid.uuid4())
        _, part = self.fixture([final("客户端升级至 3.1.0。改进预览。")], thread=thread, segment=segment)
        links = [(self.root, thread, segment)]
        versions = [dict(name="app-v3.1.0")]
        first, cache, partial = chats.collect(self.board, links, versions)
        self.assertFalse(partial)
        self.assertEqual([r["name"] for r in first], ["app-v3.1.0"])
        with patch.object(chats.cs, "_scan", side_effect=AssertionError("unchanged source reopened")):
            self.assertEqual(chats.collect(self.board, links, versions, json.loads(json.dumps(cache)))[0], first)
            self.assertEqual(chats.collect(self.board, links, versions+[dict(name="site-v3.1.0")], cache)[0], [])
        with part.open("a") as file:
            file.write(final("本地项目更新至 v3.2.0-rc.2。修正按钮。")+"\n")
        next_rows, cache, _ = chats.collect(self.board, links, versions, cache)
        self.assertEqual([r["name"] for r in next_rows], ["app-v3.1.0", "v3.2.0-rc.2"])
        old_items = chats.collect(self.board, [(self.root, thread, thread)], versions, cache)[0]
        self.assertEqual([r["name"] for r in old_items], ["v3.0.0"])
        part.unlink()
        self.assertTrue(chats.collect(self.board, links, versions, cache)[2])

    def test_fork_and_directory_boundaries_cannot_inherit_parent_handoffs(self):
        self.fixture([final("v2.0.0 已交付。新增绘图。"),
                      fixtures.message("Side conversation boundary"),
                      fixtures.record("event_msg", type="task_started"),
                      fixtures.record("turn_context", cwd=self.root),
                      final("v2.0.1 已交付。新增图库。"),
                      fixtures.record("turn_context", cwd=self.root + "-other"),
                      final("v2.0.2 已交付。新增跨目录。")],
                     meta={"forked_from_id": str(uuid.uuid4())})
        self.assertEqual([r["name"] for r in chats.collect(self.board, [], [])[0]], ["v2.0.1"])
