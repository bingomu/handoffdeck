"""Isolated version backfills, file identity decisions and incremental collection."""
from datetime import datetime, timedelta
import json
import os
from unittest.mock import patch

from board import Board, Problem
from scripts import project_library as library, version_history as journal
from scripts.hub import Hub
from test_board import BoardFixture


class VersionHistoryTests(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a = self.a.resolve()
        self.a.mkdir()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent/"hub"),
                         HANDOFFDECK_QWEN="", CODEX_HOME=str(self.a.parent/"codex"))
        env.start()
        self.addCleanup(env.stop)
        chats = patch("scripts.version_chats.collect",return_value=([],{},False))
        self.chats = chats.start()
        self.addCleanup(chats.stop)
        self.uid = Board(self.a).init()["instance"]
        self.board = Board(self.a,self.uid)
        self.hub = Hub()
        self.hub.remember(self.board,self.board.info())
        (self.a/"CHANGELOG.md").write_text("## v1.2.0\n- 新增双人对局\n## v1.1.0\n- 修复退出时卡住的问题\n")

    def sync(self):
        job = journal.reserve(self.hub,self.board)
        self.assertTrue(job)
        self.assertTrue(journal.run(self.hub,self.board,job))
        return library.request(self.board,{})["auto"]

    def test_only_changes_are_rescanned_and_a_paused_scan_cannot_apply(self):
        self.assertFalse(library.request(self.board,{})["auto"]["enabled"])
        first = self.sync()
        self.assertEqual(len(first["versions"]),2)
        self.assertEqual(first["versions"][1]["changes"][0]["kind"],"fixed")
        self.assertNotIn("cache",first)
        with patch("scripts.version_sources.collect",side_effect=AssertionError):
            second = self.sync()
        self.assertEqual(first["revision"],second["revision"])
        future = datetime.now()+timedelta(days=1)
        (self.a/"CHANGELOG.md").write_text("## v1.3.0\n- 优化存档\n"+(self.a/"CHANGELOG.md").read_text())
        self.assertEqual(journal.tick(self.hub,future),1)
        self.assertEqual(journal.tick(self.hub,future),0)
        self.assertEqual(library.request(self.board,{})["auto"]["versions"][0]["name"],"v1.3.0")
        job = journal.reserve(self.hub,self.board)
        self.assertIsNone(journal.reserve(self.hub,self.board))
        library.request(self.board,dict(action="pause"))
        self.assertFalse(journal.run(self.hub,self.board,job))
        self.assertFalse(journal.tick(self.hub,future+timedelta(days=1)))

    def test_ambiguous_file_review_persists_and_replaced_build_requires_review(self):
        folder = self.a/"dist"/"v1.1.0"
        folder.mkdir(parents=True)
        installer = folder/"Game-1.2.0.zip"
        installer.write_bytes(b"local artifact")
        a = self.sync()
        self.assertEqual(a["pending"],2)
        self.assertEqual(self.hub.projects(with_logos=True)[0]["version_pending"],2)
        version = a["versions"][0]
        choice = dict(action="review",id=version["id"],revision=a["revision"],accept=True,
                      file=version["suggestions"][0]["id"])
        updated = library.request(self.board,choice)["auto"]
        self.assertFalse(updated["pending"])
        with self.assertRaises(Problem):
            library.request(self.board,choice)
        self.assertEqual(self.sync()["pending"],0)
        installer.write_bytes(b"different")
        changed = self.sync()
        self.assertGreater(changed["pending"],0)
        self.assertNotEqual(changed["versions"][0]["suggestions"][0]["id"],choice["file"])
        reject = dict(choice,accept=False,revision=changed["revision"],
                      file=changed["versions"][0]["suggestions"][0]["id"])
        library.request(self.board,reject)
        self.assertFalse(self.sync()["versions"][0]["suggestions"])
        self.assertFalse(library.request(self.board,{})["milestones"])

    def test_failure_retains_journal_and_disconnect_invalidates_inflight_job(self):
        initial = self.sync()
        job = journal.reserve(self.hub,self.board)
        with patch("scripts.version_history.build",side_effect=RuntimeError):
            self.assertFalse(journal.run(self.hub,self.board,job))
        stale = library.request(self.board,{})["auto"]
        self.assertTrue(stale["error"])
        self.assertEqual(stale["versions"],initial["versions"])
        job = journal.reserve(self.hub,self.board)
        self.hub.disconnect(self.uid)
        self.assertFalse(journal.run(self.hub,self.board,job))
        self.assertFalse(library.request(self.board,{})["auto"]["versions"])
        with self.assertRaises(Problem):
            library.request(self.board,dict(action="sync"))

    def test_no_foreign_release_or_approval_from_embedded_sample(self):
        (self.a/"CHANGELOG.md").unlink()
        (self.a/"README.md").write_text("[Trial](./sample-8.0.1.html) [other](../other.pdf)")
        (self.a/"sample-8.0.1.html").write_text("<title>Sample v8.0.1</title>")
        row = self.sync()["versions"][0]
        self.assertEqual(row["name"],"未编号交付")
        self.assertEqual([f["path"] for f in row["files"]],["sample-8.0.1.html"])
        self.assertNotIn("other.pdf",json.dumps(row))

    def test_chat_links_require_unique_names_and_cannot_supply_paths(self):
        (self.a/"demo.html").write_text("Demo")
        (self.a/"docs").mkdir()
        (self.a/"docs"/"demo.html").write_text("Doc")
        (self.a/"app.zip").write_bytes(b"tested")
        self.chats.return_value=([dict(name="v1.2.0",date=str(datetime.now().date()),sources=["Codex"],
            changes=[dict(kind="fixed",text="修复崩溃",source="Codex")],
            files=["app.zip","../other.zip","demo.html"])],{"private_cache":[]},False)
        state = self.sync()
        first = state["versions"][0]
        self.assertTrue(any(f["path"]=="app.zip" and f["reason"]=="chat" for f in first["files"]))
        self.assertNotIn("demo.html",json.dumps(first))
        self.assertNotIn("private_cache",json.dumps(state))
        self.assertNotIn("other.zip",json.dumps(state))

    def test_missing_previous_version_is_retained_as_a_snapshot(self):
        first = self.sync()
        (self.a/"CHANGELOG.md").write_text("## v1.3.0\n- 新增棋盘存档\n")
        latest = self.sync()
        self.assertEqual(latest["versions"][0]["name"], "v1.3.0")
        old = latest["versions"][1]
        self.assertTrue(old["archived"])
        self.assertEqual(old["files"], first["versions"][0]["files"])
        self.assertEqual(self.sync()["revision"], latest["revision"])

    def test_model_cannot_invent_a_fix_or_relabel_a_verification(self):
        def version():
            return dict(name="v1.0.0",changes=[
                dict(kind="other",source="Git",text=text)
                for text in ("按文件名归类安装包", "核对两次导入的结果", "防止多次导入导致的崩溃")])
        with patch("scripts.assist._settings",return_value=("local","model")), \
                patch("scripts.assist._infer_json",return_value=[2,0,2]) as infer:
            labels = {}
            for _ in range(2):
                row = version()
                labels = journal._classify([row],labels)
                self.assertEqual([c["kind"] for c in row["changes"]],["other","other","fixed"])
        infer.assert_called_once()

    def test_ai_labels_cannot_supply_text_or_trigger_actions(self):
        version = dict(name="v1.0.0",changes=[dict(text="窗体不再错位",kind="other",source="README.md")])
        with patch("scripts.assist._settings",return_value=("local","model")), \
                patch("scripts.assist._infer_json",return_value=["ship"]) as infer:
            labels = journal._classify([version],{})
            journal._classify([version],labels)
        infer.assert_called_once()
        self.assertEqual(version["changes"][0]["kind"],"other")
        self.assertNotIn("ship",json.dumps(version))
