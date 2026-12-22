"""Local picker regressions using only synthetic project and Codex metadata."""
import os
import sqlite3
import uuid
from contextlib import closing
from unittest.mock import patch

from board import Board
from scripts.note_threads import list_threads
from test_board import BoardFixture


class NoteThreadsTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.board = Board(self.a)
        self.project = str(self.board.folder.parent)
        self.home = self.a.parent / "私有 #1 & 本地"
        self.home.mkdir()
        self.index = self.home / "state_5.sqlite"
        env = patch.dict(os.environ, CODEX_HOME=str(self.home), CODEX_THREAD_ID="")
        env.start()
        self.addCleanup(env.stop)

    def create_index(self):
        self.db = sqlite3.connect(self.index)
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE threads (
            id TEXT PRIMARY KEY, cwd TEXT COLLATE NOCASE, name TEXT, updated_at INT, recency_at_ms INT,
            title TEXT DEFAULT 'private opening question', first_user_message TEXT DEFAULT 'private content',
            source TEXT DEFAULT 'vscode', thread_source TEXT DEFAULT 'user', archived INT DEFAULT 0,
            agent_path TEXT, agent_role TEXT, attached_thread_parent_id TEXT,
            creator_account_id TEXT DEFAULT 'a', creator_user_id TEXT DEFAULT 'u',
            has_user_event INT DEFAULT 0, tokens_used INT DEFAULT 0)""")

    def add(self, **changes):
        row = dict(id=str(uuid.uuid4()), cwd=self.project, name="山野手记", updated_at=1700000000)
        row.update(changes)
        self.db.execute(f"INSERT INTO threads ({','.join(row)}) VALUES ({','.join('?' for k in row)})",
                        list(row.values()))
        return row["id"]

    def test_collection_includes_only_exact_whole_thread_bindings(self):
        self.create_index()
        other = str(self.b)
        thread = self.add(cwd=other, attached_thread_parent_id=str(uuid.uuid4()))
        self.add(cwd=other)
        mixed = self.add(cwd=other)
        wrong = self.add(cwd=self.project + "/sub")
        archived = self.add(cwd=other, archived=1)
        self.db.commit()
        links = [[other, thread, ""], [other, mixed, "part"], [other, wrong, ""], [other, archived, ""]]
        self.assertEqual(list_threads(self.board)["threads"], [])
        rows = list_threads(self.board, links=links)["threads"]
        self.assertEqual([item["id"] for item in rows], [thread])

    def test_only_current_project_user_threads_and_visible_side_conversations(self):
        self.create_index()
        older = self.add(updated_at=1700000002)
        newer = self.add(recency_at_ms=1700000003123, name="  新对话  ")
        side = self.add(attached_thread_parent_id=older, updated_at=1700000005)
        for changes in (dict(cwd=self.project.lower()), dict(cwd=self.project + "/child"),
                        dict(cwd=str(self.b / self.a.name)), dict(archived=1), dict(source="exec"),
                        dict(source='{"subagent":{}}'), dict(thread_source="automation"),
                        dict(thread_source="subagent"), dict(agent_role="worker"), dict(agent_path="/root/b"),
                        dict(name=None, title=""), dict(id="../../other"), dict(id=str(uuid.uuid4()) + "?x")):
            hidden = self.add(**changes)
            self.add(attached_thread_parent_id=hidden)
        self.db.commit()
        self.assertEqual(list_threads(self.board), dict(available=True, threads=[
            dict(id=newer, title="新对话", updated_at="2023-11-14T22:13:23.123Z"),
            dict(id=older, title="山野手记", updated_at="2023-11-14T22:13:22Z"),
            dict(id=side, title="山野手记", updated_at="2023-11-14T22:13:25Z", side=True)]))
        self.db.execute("UPDATE threads SET archived=1 WHERE id=?", (older,))
        self.db.commit()
        self.assertEqual([item["id"] for item in list_threads(self.board)["threads"]], [newer])

    def test_mixed_accounts_require_a_matching_owner(self):
        self.create_index()
        anchor = self.add(cwd=str(self.b))
        current = self.add()
        self.add(creator_account_id="other")
        self.add(creator_user_id="other")
        self.db.commit()
        self.assertEqual(list_threads(self.board), dict(available=False, threads=[]))
        os.environ["CODEX_THREAD_ID"] = anchor
        self.assertEqual([item["id"] for item in list_threads(self.board)["threads"]], [current])

    def test_no_private_fallback_content_and_no_list_limit(self):
        self.create_index()
        for name in (None, "private\ncontent", "password: private", "a" * 110):
            self.add(name=name)
        for i in range(120):
            self.add(name=f"开发计划 {i}")
        self.db.commit()
        rows = list_threads(self.board)["threads"]
        self.assertEqual(len(rows), 124)
        self.assertNotIn("private", str(rows))
        self.assertEqual(sum(item["title"].startswith("#") for item in rows), 4)

    def test_legacy_schema_read_only_and_numeric_versions(self):
        self.index.touch()
        index = self.home / "state_10.sqlite"
        with closing(sqlite3.connect(index)) as db, db:
            db.execute("PRAGMA journal_mode=WAL").fetchall()
            db.execute("CREATE TABLE threads(id, cwd, source, archived, title, updated_at)")
            db.execute("INSERT INTO threads VALUES (?, ?, 'cli', 0, '新手流程', 1700000000)",
                       (str(uuid.uuid4()), self.project))
            db.commit()
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        # Simulate a fully closed, checkpointed Codex index on all platforms.
        for suffix in ("-shm", "-wal"):
            index.with_name(index.name + suffix).unlink(missing_ok=True)
        before = index.read_bytes()
        self.assertEqual(list_threads(self.board)["threads"][0]["title"], "新手流程")
        self.assertEqual(list_threads(Board(self.b)), dict(available=True, threads=[]))
        self.assertEqual(index.read_bytes(), before)
        self.assertEqual(set(self.home.iterdir()), {self.index, index})

    def test_no_database_created_and_no_fallback_to_stale_index(self):
        missing = dict(available=False, threads=[])
        self.assertEqual(list_threads(self.board), missing)
        self.assertFalse(list(self.home.iterdir()))
        self.create_index()
        self.add()
        self.db.commit()
        newer = self.home / "state_6.sqlite"
        newer.symlink_to(self.index)
        self.assertEqual(list_threads(self.board), missing)
        newer.unlink()
        newer.write_bytes(b"bad database")
        self.assertEqual(list_threads(self.board), missing)
