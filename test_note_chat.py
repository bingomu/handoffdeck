"""Exercise the note-to-chat bridge without opening a client or submitting text."""
import json
import subprocess
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from board import Board, Problem
from scripts.note_chat import open_draft
from test_board import BoardFixture


class NoteChatTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a = self.a / "同步 #1 + A&B"
        self.board = Board(self.a)
        self.board.expect_instance = self.board.init()["instance"]
        note = self.board.add_note({"body": "笔记原文"})
        self.data = dict(id=note["id"], version=note["version"],
                         text="请梳理两条方向 🧡\n保留 + &path=/other#? %20 '\"; $(echo demo)")
        process = patch("scripts.note_chat.subprocess.run")
        self.run_process = process.start()
        self.addCleanup(process.stop)

    def assert_draft(self, url, text):
        parts = urlsplit(url)
        self.assertEqual((parts.scheme, parts.netloc, parts.path, parts.fragment), ("codex", "new", "", ""))
        self.assertEqual(parse_qs(parts.query, strict_parsing=True),
                         {"path": [str(self.a.resolve())], "prompt": [text]})

    @patch("scripts.note_chat.sys.platform", "linux")
    def test_browser_link_preserves_the_project_and_decoded_prompt_only(self):
        before = self.board.path.read_bytes()
        result = open_draft(self.board, self.data)
        self.assertEqual(result.keys(), {"url"})
        self.assert_draft(result["url"], self.data["text"])
        self.run_process.assert_not_called()
        self.assertEqual(self.board.path.read_bytes(), before)

    @patch("scripts.note_chat.list_threads")
    def test_rechecks_the_local_project_before_opening_an_existing_chat(self, lookup):
        thread = "11111111-2222-3333-4444-555555555555"
        lookup.return_value = {"threads": [{"id": thread}]}
        for value in (False, None, "", [], thread + "?prompt=oops", "codex://new"):
            with self.assertRaises(Problem) as invalid:
                open_draft(self.board, dict(self.data, thread=value))
            self.assertEqual(invalid.exception.status, 400)
        lookup.assert_not_called()
        data = dict(self.data, thread=thread)
        with patch("scripts.note_chat.sys.platform", "linux"):
            self.assertEqual(open_draft(self.board, data), {"url": "codex://threads/" + thread})
        lookup.assert_called_once_with(self.board)
        lookup.return_value = {"threads": []}
        with self.assertRaises(Problem) as stale:
            open_draft(self.board, data)
        self.assertEqual(stale.exception.body["code"], "thread_unavailable")
        self.run_process.assert_not_called()

    @patch("scripts.note_chat.sys.platform", "darwin")
    @patch("scripts.note_chat.list_threads")
    def test_mac_returns_verified_or_manual_status_and_never_appends_text_to_thread_url(self, lookup):
        thread = "018c3311-f12a-4a88-8e34-090909090909"
        lookup.return_value = {"threads": [{"id": thread, "side": True}]}
        data = dict(self.data, thread=thread)
        for mode in ("copied", "filled", "check", "copy_required"):
            self.run_process.return_value.stdout = (mode + "\n").encode()
            self.assertEqual(open_draft(self.board, data), {"opened": True, "mode": mode})
            args, options = self.run_process.call_args
            self.assertNotIn(thread, repr(args))
            self.assertNotIn(data["text"][:8], repr(args))
            self.assertEqual(json.loads(options["input"]), dict(thread=thread, text=data["text"]))
        self.run_process.return_value.stdout = b""
        with self.assertRaises(Problem):
            open_draft(self.board, data)
        self.assertEqual(self.run_process.call_count, 5)

    @patch("scripts.note_chat.sys.platform", "darwin")
    def test_mac_uses_the_same_fixed_program_for_short_and_long_private_drafts(self):
        before = self.board.path.read_bytes()
        for text in (self.data["text"], "笔" * 15999 + "末"):
            self.assertEqual(open_draft(self.board, dict(self.data, text=text)), {"opened": True})
            args, options = self.run_process.call_args
            self.assert_draft(options["input"].decode("ascii"), text)
            self.assertNotIn(text[:8], repr(args))
            self.assertEqual(options["stderr"], subprocess.DEVNULL)
            self.assertFalse(options.get("shell"))
        calls = self.run_process.call_args_list
        self.assertEqual(calls[0].args, calls[1].args)
        self.assertEqual(self.board.path.read_bytes(), before)

    @patch("scripts.note_chat.sys.platform", "darwin")
    def test_invalid_foreign_and_stale_notes_never_launch(self):
        for change in (dict(path="/"), dict(url="codex://settings"), dict(version=False),
                       dict(id="profile"), dict(text=None), dict(text=" \t\n"),
                       dict(text="x\0y"), dict(text="\ud800"), dict(text="x" * 16001)):
            with self.subTest(field=next(iter(change))), self.assertRaises(Problem) as error:
                open_draft(self.board, dict(self.data, **change))
            self.assertEqual(error.exception.status, 400)
        other = Board(self.b)
        other.init()
        with self.assertRaises(Problem) as missing:
            open_draft(other, self.data)
        self.assertEqual(missing.exception.status, 404)
        other.add_note(dict(id=self.data["id"], body="同编号的另一条笔记"))
        with self.assertRaises(Problem) as mismatch:
            open_draft(Board(self.b, self.board.expect_instance), self.data)
        self.assertEqual(mismatch.exception.body["code"], "project_mismatch")
        self.board.update_note(self.data["id"], dict(version=0, changes={"body": "最新版本"}))
        with self.assertRaises(Problem) as stale:
            open_draft(self.board, self.data)
        self.assertEqual(stale.exception.status, 409)
        self.assertEqual(stale.exception.body["code"], "note_conflict")
        self.run_process.assert_not_called()

    @patch("scripts.note_chat.sys.platform", "darwin")
    def test_desktop_failure_is_not_retried_or_reported_as_success(self):
        for failure in (OSError("private"), subprocess.CalledProcessError(1, "private"),
                        subprocess.TimeoutExpired("private", 8)):
            self.run_process.reset_mock()
            self.run_process.side_effect = failure
            with self.assertRaises(Problem) as error:
                open_draft(self.board, self.data)
            self.run_process.assert_called_once()
            self.assertEqual(error.exception.status, 503)
            self.assertEqual(error.exception.body["code"], "chat_unavailable")
            self.assertNotIn("private", str(error.exception.body))
