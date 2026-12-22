"""Only synthetic, isolated transcripts, project notes and commits."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from unittest.mock import patch
import uuid

from board import Board
from scripts.creation import digest
from scripts.creation_sources import collect
from test_board import BoardFixture


def record(kind, **payload):
    return json.dumps(dict(timestamp="2026-12-01T00:00:00+08:00", type=kind, payload=payload))


def message(text, role="user", **extra):
    kind = "input_text" if role == "user" else "output_text"
    return record("response_item", type="message", role=role, content=[dict(type=kind, text=text)], **extra)


class SourceTest(BoardFixture):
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

    def fixture(self, records, *, owner="u", cwd=None, meta=None, kind="user", thread=None, segment=None):
        thread = thread or str(uuid.uuid4())
        suffix = "_" + segment if segment else ""
        path = self.logs / f"rollout-{thread}{suffix}.jsonl"
        head = record("session_meta", id=thread, cwd=self.root, **(meta or {}))
        path.write_text("\n".join([head] + records) + "\n")
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute("DELETE FROM threads WHERE id=?", (thread,))
            db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?)",
                       (thread, str(path), cwd or self.root, "vscode", kind, owner))
        return thread, path

    def test_external_binding_needs_exact_segment_and_human_turn(self):
        other = self.root + "-alias"
        meta = dict(thread_source="agent_created_thread", source="cli")
        thread, old = self.fixture([message("old")], cwd=other, kind="agent_created_thread", meta=meta)
        segment = str(uuid.uuid4())
        _, selected = self.fixture([
            message("delegated"), record("event_msg", type="task_started",
                turn_attribution=dict(turn_trigger="heartbeat")), message("scheduled"),
            record("event_msg", type="task_started", turn_attribution=dict(turn_trigger="composer")),
            message("my suggestion")], thread=thread, segment=segment, cwd=other,
            kind="agent_created_thread", meta=meta)
        for path in (old, selected):
            path.write_text(path.read_text().replace(json.dumps(self.root), json.dumps(other)))
        self.assertEqual(collect(self.board)["messages"], [])
        records = collect(self.board, links=[(other, thread, segment)])["messages"]
        self.assertEqual([r["text"] for r in records], ["my suggestion"])

    def test_rotated_user_and_answer_only(self):
        req = "将材质改为木纹"
        thread, _ = self.fixture([
            message("# AGENTS.md instructions"), message("<environment_context>"),
            message("# Selected text:\n抄来的\n## My request:\n" + req),
            message("开发进度", "assistant", phase="commentary"),
            message("完成", "assistant", phase="final_answer"),
            record("event_msg", type="task_started", turn_trigger="heartbeat"), message("系统指令"),
            message("定时回答", "assistant", phase="final_answer")])
        segment = str(uuid.uuid4())
        self.fixture([message("<send_user_message_question_reply>"),
                      message("# Files mentioned by the user:\n" + "a"*300000 + "\n## My request:\n补充留白"),
                      record("turn_context", cwd=self.root + "-other"), message("跨目录")],
                     thread=thread, segment=segment, meta={"history_base": {"thread_id": thread}})
        result = collect(self.board)
        self.assertEqual(result, collect(self.board))
        self.assertEqual(result["coverage"]["segments"], 2)
        messages = result["messages"]
        self.assertEqual([m["text"] for m in messages], [req, "完成", "补充留白"])
        self.assertEqual(messages[0]["hash"], digest(req))
        self.assertEqual(messages[0]["id"], thread + ":4")
        self.assertEqual(messages[-1]["id"], segment + ":3")
        self.assertEqual(messages[0]["at"], "2026-11-30T16:00:00.000Z")

    def test_isolation_fork_and_damaged_rollout(self):
        self.fixture([message("其他目录")], cwd=self.root + "/more")
        self.fixture([message("其他代理")], kind="subagent")
        self.fixture([message("秘密")], meta=dict(source="subagent"))
        self.fixture([message("旧内容"), message("Side conversation boundary"),
                      record("event_msg", type="task_started"), record("turn_context", cwd=self.root),
                      message("新内容")], meta=dict(forked_from_id=str(uuid.uuid4())))
        _, gone = self.fixture([])
        gone.unlink()
        thread, _ = self.fixture([message("用户乙")], owner="u2")
        self.assertFalse(collect(self.board)["messages"])
        with patch.dict(os.environ, CODEX_THREAD_ID=thread):
            self.assertEqual([m["text"] for m in collect(self.board)["messages"]], ["用户乙"])
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute("DELETE FROM threads WHERE id=?", (thread,))
        result = collect(self.board)
        self.assertEqual([m["text"] for m in result["messages"]], ["新内容"])
        self.assertEqual(result["coverage"]["errors"], 2)

    def test_no_credentials_and_unmodified_sources(self):
        self.fixture([message("token: test-only"), message("邮箱 test@example.invalid"),
                      message("查看 [样例](/Users/test/secret.md)")])
        self.board.add_note(dict(body="密码：test-only"))
        kept = self.board.add_note(dict(body="再试一次。"))
        for cmd in (["init", "-q"], ["-c", "user.name=Test", "-c", "user.email=t@example.invalid",
                                    "commit", "-q", "--allow-empty", "-m", "交付初版"]):
            subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, *cmd], cwd=self.a, check=True,
                           env={"PATH": os.defpath, "GIT_CONFIG_GLOBAL": os.devnull})
        snapshot = (self.index.read_bytes(), self.board.path.read_bytes())
        result = collect(self.board)
        self.assertEqual(result["coverage"]["skipped"], 3)
        self.assertEqual(result["messages"][0]["text"], "查看 样例")
        self.assertEqual(result["notes"][0]["id"], kept["id"])
        self.assertEqual(result["commits"][0]["text"], "交付初版")
        self.assertEqual(snapshot, (self.index.read_bytes(), self.board.path.read_bytes()))
