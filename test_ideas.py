"""Hub-owned idea projects, using temporary local state and no model process."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import os
from threading import Thread
from unittest.mock import patch
import uuid

from board import Board, Problem, empty_profile, handler
from scripts import proposals
from scripts.hub import Hub
from test_board import BoardFixture


class IdeaTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a), HANDOFFDECK_QWEN="",
                              HANDOFFDECK_ARCHIFY="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.hub = Hub()
        self.data = dict(id=str(uuid.uuid4()), name="山野手记", idea="断网也能写旅行手记。\n回家后导出相册。", lang="zh")
        self.parent = self.hub.folder / "ideas"
        self.project = self.parent / self.data["id"]

    @contextmanager
    def service(self):
        endpoint = handler(self.hub, hub=True)
        endpoint.log_request = lambda *args: None
        with ThreadingHTTPServer(("127.0.0.1", 0), endpoint) as server:
            thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            try:
                port = server.server_port
                self.sessions[port] = self.api(port, path="/health")["session"]
                yield port
            finally:
                server.shutdown()
                thread.join(2)

    def test_session_validation_and_concurrent_retry_preserve_independent_records(self):
        with self.service() as port, patch.object(proposals, "enqueue") as enqueue:
            def create():
                return self.api(port, "POST", "/api/ideas", self.data, 201)

            self.api(port, "POST", "/api/ideas", self.data, 409, session=None)
            self.api(port, "POST", "/api/ideas", self.data, 403, Origin="https://other.invalid")
            for fields in (dict(id="../outside"), dict(id="00000000-0000-1000-8000-000000000000"), dict(id="A"*36), dict(name=" "),
                           dict(name="a"*81), dict(idea=""), dict(idea=None), dict(idea="a"*801),
                           dict(path=str(self.b)), dict(lang="fr")):
                with self.subTest(fields=fields):
                    error = self.api(port, "POST", "/api/ideas", dict(self.data, **fields), 400)
                    self.assertEqual(error["code"], "invalid_idea")
            self.assertFalse(self.parent.exists())
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(lambda _: create(), range(4)))
            saved = results[0]
            self.assertEqual(results, [saved] * 4)
            self.assertEqual(self.hub.projects(), [saved])
            self.assertEqual(saved["path"], str(self.project))
            self.assertEqual((saved["project"], saved["stage"], saved["revenue"]), ("山野手记", "planning", "unknown"))
            self.assertEqual((self.project / "README.md").read_text(encoding="utf-8"), self.data["idea"])
            board = Board(self.project, saved["instance"])
            self.assertEqual((board.items(), board.profile()), ([], empty_profile()))
            note, = board.notes()
            self.assertEqual((note["kind"], note["body"]), ("idea", self.data["idea"]))
            journey = board.journey()
            self.assertTrue(journey["draft"])
            idea = journey["steps"]["idea"]
            self.assertEqual((idea["state"], idea["evidence"]), ("active", self.data["idea"]))
            self.assertIn("首批用户", idea["action"])
            self.assertIn("需求验证", journey["steps"]["validate"]["action"])
            board.update_profile(dict(board.profile(), summary="人工编辑"))
            self.hub.stage(saved["instance"], dict(stage="development", stage_version=1), partial=True)
            retry = create()
            self.assertEqual((retry["profile"]["summary"], retry["stage"]), ("人工编辑", "development"))
            self.assertEqual(board.notes(), [note])
            error = self.api(port, "POST", "/api/ideas", dict(self.data, idea="不同内容"), 409)
            self.assertEqual(error["code"], "idea_conflict")
            self.hub.disconnect(saved["instance"])
            self.api(port, "POST", "/api/ideas", self.data, 409)
            self.assertEqual(self.hub.projects(), [])
            enqueue.assert_not_called()

    def test_draft_uses_selected_language_and_existing_readme_path_once(self):
        data = dict(self.data, name="../not-a-path", lang="en", idea="Travel journal for offline hikers.")
        result = dict(engine="qwen", profile=dict(empty_profile(), summary="Offline travel notes."))
        with patch("scripts.hub.available", return_value=True), patch.object(proposals, "available", return_value=True), \
                patch.object(proposals, "enqueue", side_effect=proposals._prefill) as enqueue, \
                patch.object(proposals, "suggest", return_value=result) as suggest:
            created = self.hub.create_idea(data)
            current = Hub().create_idea(data)
        enqueue.assert_called_once_with(self.hub, created["instance"], "en")
        self.assertIn("demand", created["journey"]["steps"]["validate"]["action"])
        self.assertEqual(created["path"], str(self.project))
        self.assertEqual(suggest.call_args.args[2], "en")
        if hasattr(os, "O_NOFOLLOW"):
            self.assertEqual(suggest.call_args.kwargs["context"], data["idea"])
        self.assertTrue(current["profile"]["draft"])
        self.assertEqual(current["profile"]["summary"], "Offline travel notes.")

    def test_reject_existing_or_linked_directory_and_replaced_board(self):
        self.b.mkdir()
        self.parent.symlink_to(self.b, target_is_directory=True)
        with self.assertRaises(Problem):
            self.hub.create_idea(self.data)
        self.parent.unlink()
        self.parent.mkdir()
        self.project.symlink_to(self.b, target_is_directory=True)
        with self.assertRaises(Problem):
            self.hub.create_idea(self.data)
        self.assertEqual(list(self.b.iterdir()), [])
        self.project.unlink()
        self.project.mkdir()
        readme = self.project / "README.md"
        readme.write_text("kept")
        with self.assertRaises(Problem):
            self.hub.create_idea(self.data)
        self.assertEqual([readme], list(self.project.iterdir()))
        self.assertEqual(readme.read_text(), "kept")
        self.project.rename(self.b / "original")
        self.hub.create_idea(self.data)
        self.project.rename(self.b / "moved")
        Board(self.project).init("Replacement")
        with self.assertRaises(Problem) as caught:
            self.hub.create_idea(self.data)
        self.assertEqual(caught.exception.body["code"], "unavailable")
        self.assertEqual(Board(self.project).notes(), [])

    def test_interrupted_initialization_rolls_back_and_can_retry(self):
        with patch.object(Board, "update_journey", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.hub.create_idea(self.data)
        self.assertEqual(self.hub.projects(), [])
        self.assertEqual(list(self.parent.iterdir()), [])
        self.assertEqual(self.hub.create_idea(self.data)["path"], str(self.project))
