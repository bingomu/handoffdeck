"""Exercise project home and standalone notes using isolated CLI and HTTP clients."""
import json
import os
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from board import Board, NOTE_COLORS
from scripts import assist
from test_board import BoardFixture


class WorkspaceTest(BoardFixture):
    def test_existing_board_read_is_passive_and_first_write_preserves_tasks(self):
        info = self.run_cli("init")
        task = self.run_cli("add", "不能丢掉这条旧待办", "--note", "已有的反馈")
        (self.a / ".handoffdeck").rename(self.a / ".relayboard")
        path = self.a / ".relayboard" / "tasks.sqlite3"
        before = path.read_bytes()
        with self.server() as port:
            snapshot = self.api(port)
            self.assertEqual(snapshot["notes"], [])
            self.assertEqual(snapshot["profile"], self.run_cli("profile"))
            self.assertEqual(path.read_bytes(), before)
            profile = dict(snapshot["profile"], summary="旅行手记", mission="记录", vision="回忆",
                           metric=dict(name="每周保存量", current="0", target="25", unit="篇"),
                           okrs=[dict(objective="用户愿意回看",
                                      results=[dict(title="回访率", current="0.5", target="10", unit="%")])])
            saved = self.api(port, "PATCH", "/api/profile", profile)
            self.assertEqual(saved, dict(profile, version=1))
            updated = self.run_cli("profile", "--set", json.dumps(dict(saved, mission="留下沿途所见")))
            conflict = self.api(port, "PATCH", "/api/profile", dict(saved, vision="过期修改"), 409)
            self.assertEqual(conflict["profile"], updated)
            self.assertEqual(conflict["code"], "profile_conflict")
            self.run_cli("add-note", "第一条想法")
        with self.server() as port:
            snapshot = self.api(port)
            self.assertEqual(snapshot["instance"], info["instance"])
            self.assertEqual(snapshot["profile"], updated)
            self.assertEqual(snapshot["items"], [task])
            self.assertEqual(snapshot["notes"][0]["body"], "第一条想法")
            self.assertFalse((self.a / ".handoffdeck").exists())

    def test_invalid_fields_and_untrusted_requests_leave_project_untouched(self):
        self.run_cli("init")
        with self.server() as port:
            blank = self.api(port)
            profile = blank["profile"]
            self.api(port, "PATCH", "/api/profile", dict(profile, mission="旧窗口"), 409, session=None)
            self.api(port, "POST", "/api/notes", dict(body="旧窗口"), 409, session="stale")
            self.api(port, "POST", "/api/notes", dict(body="跨站"), 403, Origin="https://foreign.invalid")
            for change in [dict(version=False), dict(summary="a" * 2001), dict(mission=[]),
                           dict(metric=dict(profile["metric"], name="周活", target="NaN")),
                           dict(okrs=[dict(objective="", results=[])]),
                           dict(okrs=[dict(objective="目标", results=[dict(title="名称")])])]:
                self.api(port, "PATCH", "/api/profile", dict(profile, **change), 400)
            for data in [dict(body=" "), dict(body="a" * 12001), dict(body="正文", kind="other"),
                         dict(body="正文", id="profile"), dict(body="正文", task_id="伪造")]:
                self.api(port, "POST", "/api/notes", data, 400)
            self.assertEqual(self.api(port), blank)

    def test_note_versioning_archive_and_independent_task_updates(self):
        info = self.run_cli("init")
        self.run_cli("init", project=self.b)
        with self.server() as port:
            data = dict(id="N-" + str(uuid.uuid4()), body="增加导出\n保留原图", kind="idea")
            note = self.api(port, "POST", "/api/notes", data, 201)
            self.assertEqual(self.api(port, "POST", "/api/notes", data, 201), note)
            path = "/api/notes/" + note["id"]
            self.api(port, "PATCH", path, dict(version=0, changes=dict(task_id="伪造")), 400)
            change = dict(version=0, changes=dict(body="改为离线导出\n保留原图", pinned=True))
            edited = self.api(port, "PATCH", path, change)
            self.assertTrue(edited["pinned"])
            self.assertEqual(self.api(port, "PATCH", path, change, 409)["note"], edited)
            stale = self.api(port, "POST", path + "/convert", dict(version=0, task={}), 409)
            self.assertEqual(stale["note"], edited)
            self.assertEqual(self.api(port)["items"], [])
            args = ("--expect-instance", info["instance"], "convert-note", note["id"], "--version", "1")
            wrong = self.run_cli(*args, project=self.b, expect=1)
            self.assertEqual(wrong["code"], "project_mismatch")
            converted = self.run_cli(*args, "--owner", "joint", "--human-step", "检查原图")
            task = converted["item"]
            self.assertEqual(task["title"], "改为离线导出")
            self.assertEqual(task["note"], edited["body"])
            self.assertEqual(converted["note"]["task_id"], task["id"])
            archived = self.api(port, "PATCH", path, dict(version=2, changes=dict(archived=True, body="后续想法")))
            self.assertEqual(self.run_cli("notes"), [archived])
            self.assertEqual(self.run_cli("show", task["id"]), task)
            restored = self.run_cli("update-note", note["id"], "--version", "3", "--no-archived",
                                    "--no-pinned", "--kind", "thought")
            self.assertEqual(restored["task_id"], task["id"])
            self.assertFalse(restored["archived"])
            self.assertFalse(restored["pinned"])
            self.assertEqual(restored["kind"], "thought")
            self.assertEqual(restored["body"], "后续想法")
            self.assertEqual(self.api(port)["notes"], [restored])
            self.assertEqual(self.run_cli("notes", project=self.b), [])

    def test_conversion_is_atomic_and_idempotent_under_concurrent_requests(self):
        self.run_cli("init")
        note = self.run_cli("add-note", "同一条建议", "--kind", "improvement", "--pinned")
        data = dict(version=0, task=dict(title="修改布局", owner="ai"))
        board = Board(self.a)
        # Simulate a storage failure after task insertion but before recording its link.
        with patch.object(board, "_store", side_effect=OSError), self.assertRaises(OSError):
            board.convert_note(note["id"], data)
        self.assertEqual(board.items(), [])
        self.assertEqual(board.notes(), [note])
        with self.server() as port:
            path = "/api/notes/" + note["id"] + "/convert"
            self.api(port, "POST", path, dict(version=0, task=dict(owner="joint")), 400)
            with ThreadPoolExecutor(max_workers=2) as pool:
                first, retry = pool.map(lambda _: self.api(port, "POST", path, data), range(2))
            self.assertEqual(first, retry)
            self.assertEqual(first["note"]["version"], 1)
            other = self.run_cli("add-note", note["body"])
            collision = dict(version=0, task=dict(data["task"], id=first["item"]["id"]))
            self.api(port, "POST", "/api/notes/" + other["id"] + "/convert", collision, 409)
            self.assertEqual(self.api(port)["items"], [first["item"]])
            self.assertEqual(self.api(port)["notes"], [first["note"], other])

    def test_legacy_paper_is_stable_and_old_clients_can_still_read_and_edit(self):
        board = Board(self.a)
        board.init()
        legacy = dict(id="N-" + str(uuid.uuid4()), body="旧笔记", version=2, kind="thought",
                      archived=False, pinned=True, task_id="", updated_at="2026-12-01T01:00:00+00:00")
        key = legacy["id"]
        with closing(board.connect()) as db, db:
            board._store(db, key, legacy)
        read_only = board.path.read_bytes()
        note = self.run_cli("notes")[0]
        self.assertIn(note["color"], NOTE_COLORS)
        self.assertEqual(note["tags"], [])
        self.assertEqual(board.notes(), [note])
        self.assertEqual(board.path.read_bytes(), read_only)
        saved = self.run_cli("update-note", key, "--version", "2", "--color", "#FA520A",
                             "--tag", " #UX ", "--tag", "ux", "--tag", "试用")
        self.assertEqual((saved["color"], saved["tags"]), ("#fa520a", ["UX", "试用"]))
        with closing(board.connect()) as db, db:
            raw = json.loads(db.execute("SELECT data FROM workspace WHERE id=?", (key,)).fetchone()[0])
            self.assertEqual(raw.keys(), legacy.keys())
            board._store(db, key, dict(raw, version=4, body="旧版修改"))
        self.assertEqual(board.notes()[0], dict(saved, version=4, body="旧版修改"))
        cleared = self.run_cli("update-note", key, "--version", "4", "--clear-tags")
        self.assertEqual((cleared["tags"], cleared["color"]), ([], saved["color"]))

    def test_existing_notes_have_distinct_stable_papers_until_customized(self):
        board = Board(self.a)
        board.init()
        keys = ["N-" + str(uuid.uuid4()) for _ in NOTE_COLORS]
        with closing(board.connect()) as db, db:
            for key in keys:
                board._store(db, key, dict(id=key, body="旧笔记", version=3, kind="idea",
                                            archived=False, pinned=False, task_id="",
                                            updated_at="2026-12-01T01:00:00+00:00"))
        original = board.path.read_bytes()
        colors = lambda: {n["id"]: n["color"] for n in board.notes()}
        expected = dict(zip(keys, NOTE_COLORS))
        self.assertEqual(colors(), expected)
        self.assertEqual(board.path.read_bytes(), original)
        for i, change in enumerate([dict(color="#ba0a38"), dict(pinned=True), dict(archived=True)]):
            saved = board.update_note(keys[i], dict(version=3, changes=change))
            self.assertEqual(saved["version"], 4)
            expected[keys[i]] = change.get("color", expected[keys[i]])
            self.assertEqual(colors(), expected)

    def test_retry_without_color_preserves_the_original_paper_across_palette_changes(self):
        board = Board(self.a)
        board.init()
        data = dict(id="N-" + str(uuid.uuid4()), body="保存后重试")
        with patch("board.NOTE_COLORS", ("#eeccaa",)):
            saved = board.add_note(data)
        self.assertEqual(board.add_note(data), saved)
        self.assertEqual(board.notes(), [saved])

    def test_note_metadata_is_versioned_and_atomic(self):
        board = Board(self.a)
        board.init()
        note = self.run_cli("add-note", "提交建议", "--color", "#fead39", "--tag", "试用")
        key = note["id"]
        with self.server() as port:
            for bad in (dict(color="#abc"), dict(color="url(/)"), dict(color=None),
                        dict(tags="word"), dict(tags=[7]), dict(tags=["\n"]), dict(tags=["aa\nbb"]),
                        dict(tags=["a" * 25]), dict(tags=[str(i) for i in range(13)])):
                self.api(port, "POST", "/api/notes", dict(body="内容", **bad), 400)
                self.api(port, "PATCH", "/api/notes/" + key, dict(version=0, changes=bad), 400)
            self.assertEqual(self.api(port)["notes"], [note])
            patch_note = dict(version=0, changes=dict(tags=["回访"], color="#ffec55", pinned=True))
            updated = self.api(port, "PATCH", "/api/notes/" + key, patch_note)
            self.assertEqual(updated["version"], 1)
            conflict = self.api(port, "PATCH", "/api/notes/" + key, patch_note, 409)
            self.assertEqual(conflict["note"], updated)
        # Failure of the second write must roll back the original note and its linked task.
        original = board._store
        def fail_extra(db, name, record):
            if name != key:
                raise OSError()
            original(db, name, record)
        with patch.object(board, "_store", side_effect=fail_extra), self.assertRaises(OSError):
            board.convert_note(key, dict(version=1, task={}))
        self.assertEqual(board.items(), [])
        self.assertEqual(board.notes(), [updated])
        board.convert_note(key, dict(version=1, task={}))
        final = self.run_cli("update-note", key, "--version", "2", "--archived")
        self.assertEqual((final["tags"], final["color"]), (["回访"], "#ffec55"))
        self.assertEqual(board.show(final["task_id"])["note"], note["body"])

    def test_tag_suggestion_route_is_session_bound_and_read_only(self):
        board = Board(self.a)
        board.init()
        before = board.path.read_bytes()
        with patch.dict(os.environ, HANDOFFDECK_QWEN=""), self.server() as port:
            route = "/api/notes/suggest-tags"
            data = dict(body="用户反馈希望优化导出按钮", lang="zh")
            self.api(port, "POST", route, data, 409, session=None)
            self.api(port, "POST", route, data, 403, Origin="https://foreign.invalid")
            for invalid in (dict(lang="fr"), dict(body=""), dict(body="x" * 12001), dict(command="write")):
                self.api(port, "POST", route, dict(data, **invalid), 400)
            result = self.api(port, "POST", route, data)
            self.assertEqual(result["source"], "local")
            self.assertIn("导出", result["tags"])
            self.assertEqual(board.path.read_bytes(), before)

    def test_polish_is_a_session_bound_draft_preserving_every_line(self):
        board = Board(self.a)
        board.init()
        note = board.add_note(dict(kind="improvement", body="手机上切回标签就跳到顶部。\r\n请保留位置。"))
        before = board.path.read_bytes()
        route = "/api/notes/polish"
        data = dict(body=note["body"], kind=note["kind"], lang="zh")
        with patch.dict(os.environ, HANDOFFDECK_QWEN=""), self.server() as port:
            self.api(port, "POST", route, data, 409, session=None)
            self.api(port, "POST", route, data, 403, Origin="https://foreign.invalid")
            for change in (dict(kind=[]), dict(lang="fr"), dict(body=" "), dict(body="x" * 12001), dict(send=True)):
                self.api(port, "POST", route, dict(data, **change), 400)
            draft = self.api(port, "POST", route, data)
            self.assertEqual((draft["source"], draft["reason"]), ("template", "unavailable"))
            self.assertIn(note["body"], draft["prompt"])
            self.assertIn("验收条件", draft["prompt"])
            self.assertIn("仅供讨论", draft["prompt"])
            self.assertEqual(board.path.read_bytes(), before)

    def test_polish_only_uses_offline_inference_and_keeps_notes_on_fallback(self):
        data = dict(body="Offline pinning with one tap.", kind="idea", lang="en")
        with patch.object(assist, "_settings", return_value=("llama", "model")), \
                patch("scripts.assist.subprocess.run") as run:
            for body, reason in [("someone@example.invalid", "sensitive"), ("首" * 11999 + "尾", "long")]:
                draft = assist.polish_note(dict(data, body=body), None)
                self.assertEqual((draft["source"], draft["reason"]), ("template", reason))
                self.assertIn(body, draft["prompt"])
            with assist._running:
                self.assertEqual(assist.polish_note(data, None)["reason"], "busy")
            run.assert_not_called()
            question = "How can I pin a note offline with one tap?"
            run.return_value.stdout = json.dumps(dict(question=question)).encode()
            draft = assist.polish_note(data, None)
            self.assertEqual(draft["source"], "model")
            self.assertTrue(draft["prompt"].startswith(question))
            self.assertIn(data["body"], draft["prompt"])
            self.assertIn("For discussion only", draft["prompt"])
            args = run.call_args.args[0]
            self.assertIn("--offline", args)
            self.assertNotIn(data["body"], str(args))
            self.assertFalse(Path(args[args.index("-f") + 1]).exists())
            for output in (b'{}', b'{"question":"<script>"}', b'{"question":"How do we reach 500 users?"}',
                           b'{"question":"How to pin?","send":true}', b'not JSON'):
                run.return_value.stdout = output
                draft = assist.polish_note(data, None)
                self.assertEqual((draft["source"], draft["reason"]), ("template", "failed"))
                self.assertIn(data["body"], draft["prompt"])
            run.side_effect = subprocess.TimeoutExpired("llama", 20)
            self.assertEqual(assist.polish_note(data, None), draft)
            self.assertFalse(assist._running.locked())
