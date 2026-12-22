"""Use throwaway project databases only. Exercise editor, agent, unchanged legacy records and rollback."""
from contextlib import closing
import json
import os
import sqlite3
import subprocess
from unittest.mock import patch
from board import Board, Problem
from scripts import creation
from test_board import BoardFixture


class CreationHistoryTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a.mkdir()
        self.board = Board(self.a)
        self.uid = self.board.init()["instance"]
        self.board.expect_instance = self.uid

    def test_input_is_not_assignee_and_failed_edit_does_not_enter_log(self):
        with self.server() as port, patch.dict(os.environ, CODEX_THREAD_ID="test"):
            def request(method, path, data, status=200):
                return self.api(port, method, path, data, status, **{"X-HandoffDeck-Entry": "typed"})
            note = request("POST","/api/notes",dict(body="先提出两处桥头。"),201)
            key = note["id"]
            self.run_cli("update-note",key,"--version","0","--body","将桥头分为南北两路")
            request("PATCH","/api/notes/"+key,dict(version=0, changes=dict(body="冲突")),409)
            task = request("POST","/api/notes/"+key+"/convert",dict(version=1,task=dict(owner="human")))["item"]
            self.run_cli("update",task["id"],"--version","0","--append-note","v1.2.3 已验证")
            item = request("POST","/api/creation",dict(id=key))
            self.assertEqual([e["source"] for e in item["entries"]],["typed","codex","typed"])
            self.assertEqual(item["entries"][-1]["data"]["body"],note["body"])
            self.assertEqual(item["mentions"],["v1.2.3"])
            self.assertIn(task["id"],item["tasks"])
            self.assertEqual(item["entries"][0]["fields"],["task_id","updated_at","version"])
            self.api(port,"POST","/api/creation",dict(id=key),409,session=None)
            events = creation.view(self.board,task["id"])["entries"]
            self.assertEqual(events[0]["source"],"codex")
            self.assertEqual(events[1]["from_note"],key)
            self.assertEqual(events[1]["source"],"conversion")
            self.assertEqual(events[0]["data"]["owner"],"human")

    def test_import_no_guessed_history_and_repeat(self):
        note=self.board.add_note(dict(body="保留初版"))
        self.board.update_note(note["id"],dict(version=0,changes=dict(body="仅余新版")))
        task=self.board.add(dict(title="v0.12.3 试用",owner="ai"))
        with closing(self.board.connect()) as db, db:
            db.execute("DROP TABLE creation_log")
        original=self.board.board()
        snap=creation.checkpoint(self.board)
        self.assertEqual(snap,creation.checkpoint(self.board))
        self.assertEqual(original,self.board.board())
        self.assertEqual(snap["counts"],dict(note=1,task=1))
        history=creation.view(self.board,note["id"])["entries"]
        self.assertEqual(history[0]["source"],"legacy")
        self.assertEqual(history[0]["revision"],1)
        self.assertEqual(history[0]["head"],"")
        with self.assertRaises(Problem):
            creation.checkpoint(Board(self.a,"wrong"))
        with closing(self.board.connect()) as db,db:
            db.execute("UPDATE creation_log SET entry=entry||' ' WHERE seq=1")
        with self.assertRaises(sqlite3.DatabaseError):
            creation.view(self.board,task["id"])

    def test_git_and_sensitive_content_and_rollback(self):
        def git(*args):
            return subprocess.check_output(["git","-C",str(self.a),*args],text=True).strip()
        git("init","-q")
        git("-c","user.name=Test","-c","user.email=test@example.invalid","-c","core.hooksPath=/dev/null",
            "commit","--allow-empty","-qm","for testing")
        note=self.board.add_note(dict(body="password="+"a"*20))
        git("tag","v9.4")
        entry=creation.view(self.board,note["id"])["entries"][0]
        self.assertEqual(entry["tags"],["v9.4"])
        self.assertEqual(entry["head"],git("rev-parse","HEAD"))
        self.assertNotIn("a"*20,json.dumps(entry))
        git("-c","user.name=Test","-c","user.email=test@example.invalid","-c","core.hooksPath=/dev/null",
            "commit","--allow-empty","-qm","Implement the note","-m","Handoff-Note: "+note["id"])
        git("tag","v9.5")
        view=creation.view(self.board,note["id"])
        self.assertEqual(view["references"],[dict(commit=git("rev-parse","HEAD"),tags=["v9.5"])])
        self.assertEqual(view["entries"][0]["tags"],["v9.4"])
        oid=git("rev-parse","HEAD")
        t=self.board.add(dict(title="结果 "+oid[:7],note="缺失 123456789ab"))
        linked=creation.view(self.board,t["id"])["mentioned_commits"]
        self.assertEqual(linked,[dict(commit=oid,tags=["v9.5"])])
        git("tag","-d","v9.5")
        git("-c","user.name=Test","-c","user.email=test@example.invalid","-c","core.hooksPath=/dev/null",
            "commit","--allow-empty","-qm","Later")
        git("tag","v9.6")
        self.assertEqual(creation.view(self.board,t["id"])["mentioned_commits"][0]["contains"],"v9.6")
        with patch.object(creation,"record",side_effect=sqlite3.DatabaseError), self.assertRaises(sqlite3.DatabaseError):
            self.board.update_note(note["id"],dict(version=0,changes=dict(body="不应保存")))
        self.assertEqual(self.board.notes(),[note])

    def test_polish_does_not_overwrite_or_attribute_ai_to_original(self):
        note=self.board.add_note(dict(body="我要让主将选择两路"))
        ref=dict(id=note["id"],version=0)
        draft=dict(prompt="改变路线以后，发生什么？",source="model")
        creation.draft(self.board,ref,note,draft)
        creation.draft(self.board,ref,note,draft)
        self.assertEqual(self.board.notes(),[note])
        self.board.update_note(note["id"],dict(version=0,changes=dict(body=draft["prompt"])))
        creation.draft(self.board,ref,note,dict(draft,prompt="过期的回复"))
        events=creation.view(self.board,note["id"])["entries"]
        self.assertEqual([e["source"] for e in events],["draft_model","model","automation"])
        self.assertEqual(events[2]["data"]["body"],note["body"])

    def test_previous_client_gap_and_workspace_history(self):
        task=self.board.add(dict(title="最早的题目"))
        with closing(self.board.connect()) as db,db:
            db.execute("UPDATE items SET task=? WHERE id=?",
                       (json.dumps(dict(task,title="旧客户端",version=1)),task["id"]))
        self.board.update(task["id"],dict(version=1,changes=dict(title="回到新客户端")))
        rows=creation.view(self.board,task["id"])["entries"]
        self.assertEqual([r["data"]["title"] for r in rows],["回到新客户端","旧客户端","最早的题目"])
        self.assertEqual(rows[1]["source"],"legacy")
        self.assertEqual(creation.checkpoint(self.board)["counts"],{"task":3})

    def test_offline_draft_via_http_bound_to_original(self):
        with self.server() as port:
            n=self.api(port,"POST","/api/notes",dict(body="试用笔记"),201,**{"X-HandoffDeck-Entry":"paste"})
            data=dict(body=n["body"],kind=n["kind"],lang="zh",saved_note=dict(id=n["id"],version=0))
            result=self.api(port,"POST","/api/notes/polish",data)
            rows=self.api(port,"POST","/api/creation",dict(id=n["id"]))["entries"]
            self.assertEqual([r["source"] for r in rows],[result["source"],"paste"])
            self.assertEqual(self.board.notes(),[n])

    def test_statements_are_append_only_bound_to_source_and_do_not_export_note_bodies(self):
        with self.server() as port:
            def append(body, status):
                return self.api(port, "POST", "/api/creation/statement", body, status)
            def archive(status=200):
                return self.api(port, "POST", "/api/creation/archive", {}, status)
            self.assertEqual(archive()["counts"], {})
            note = self.board.add_note(dict(body="PRIVATE TEXT"))
            info = dict(title="我的设计", human="选择两列", ai="排版草案", review="未验收",
                        artifact="首页", corrects=0, ref=dict(id=note["id"], version=0), confirmed=True)
            append(dict(info, confirmed=False), 400)
            append(dict(info, ai="token: xyz"), 400)
            append(dict(info, ref=dict(id=note["id"], version=5)), 409)
            append(info, 201)
            first = archive()["statements"][0]
            self.assertEqual(first["ref"]["seq"], 1)
            append(dict(info, corrects=first["seq"], review="保留两列"), 201)
            append(dict(info, corrects=first["seq"]), 409)
            result = archive()
            self.assertEqual(result["statements"][1], first)
            self.assertEqual(result["statements"][0]["corrects"], first["seq"])
            self.assertNotIn("PRIVATE TEXT", json.dumps(result))
            with closing(self.board.connect()) as db, db:
                db.execute("UPDATE creation_log SET checksum='broken' WHERE seq=1")
            archive(503)
            append(info, 503)
