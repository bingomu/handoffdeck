"""All databases, workspaces and Codex records in this test are throwaway fixtures."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

from board import Board, Problem
from scripts.continuity import run
from scripts.install_skill import install


class Continuity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.hub = self.home/"hub"
        self.codex = self.home/".codex"
        self.anchor = str(uuid.uuid4())
        env = patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                         CODEX_HOME=str(self.codex), CODEX_THREAD_ID=self.anchor,
                         HANDOFFDECK_HOME=str(self.hub))
        env.start()
        self.addCleanup(env.stop)
        self.root = self.home/"项目 甲"
        self.root.mkdir()
        self.board = Board(self.root)
        self.uid = self.board.init("测试项目")["instance"]

    def save(self, **fields):
        return run(self.root, self.uid, update={"revision": run(self.root)["revision"], **fields})

    def bind(self):
        self.hub.mkdir()
        with sqlite3.connect(self.hub/"projects.sqlite3") as db:
            db.execute("CREATE TABLE projects(instance TEXT, path TEXT)")
            db.execute("INSERT INTO projects VALUES(?,?)", (self.uid, str(self.root)))

    def test_two_clean_processes_and_blank_chat(self):
        self.bind()
        cli = [sys.executable, "-I", "-B", str(install(self.root)/"board.py")]
        def call(*args, cwd=self.root, update=None):
            return json.loads(subprocess.check_output([*cli,*args], cwd=cwd,
                              input=json.dumps(update).encode() if update is not None else None))
        first = call("resume")
        data = dict(progress="本机已验收", decisions=["保留原图"], paused=["旧记录回查"], next="检查入口",
                    revision=first["revision"])
        result = call("--expect-instance", self.uid, "checkpoint", update=data)
        self.assertTrue(result["remembered"])
        pointer = self.hub/"last-handoff.json"
        self.assertNotIn("本机已验收", pointer.read_text())
        blank = self.home/"Documents/Codex/2026-12-20/new-chat"
        blank.mkdir(parents=True)
        before = {f:f.read_bytes() for f in self.home.rglob("*") if f.is_file()}
        second = call("resume", cwd=blank)
        self.assertEqual(second["match"], "last_checkpoint")
        self.assertEqual(second["instance"], self.uid)
        for field in ("progress","decisions","paused","next"):
            self.assertEqual(data[field], second[field])
        self.assertEqual(call("resume")["revision"],second["revision"])
        self.assertEqual(call("resume","--last",cwd=self.home), second)
        with self.assertRaises(Problem):
            run(self.root,last=True)
        self.assertEqual(before, {f:f.read_bytes() for f in self.home.rglob("*") if f.is_file()})
        (blank/"README.md").write_text("另一个项目")
        with self.assertRaises(Problem):
            run(blank)
        (blank/"README.md").unlink()
        self.board.folder.rename(self.root/"old")
        Board(self.root).init("测试项目")
        with self.assertRaises(Problem):
            run(blank)

    def test_priorities_prohibitions_and_real_update_order(self):
        first = self.board.add(dict(title="最早创建", owner="ai"))
        self.board.add(dict(title="后来创建",status="done"))
        self.board.update(first["id"],dict(version=0,changes={"status":"done"}))
        for extra in [dict(priority="暂缓"),dict(status="later"),dict(note="仅记录，等本人确认"),
                      dict(note="用户决定：先不做"),dict(note="Wait for approval")]:
            self.board.add(dict(title="先不动",priority="P0",owner="ai") | extra)
        self.board.add(dict(owner="joint",human_step="核对样张",title="需要拍板"))
        self.board.add(dict(owner="ai",title="未开始",priority="P0"))
        active = self.board.add(dict(owner="ai",title="接续",status="active",note="保护已搁置事项"))
        brief = run(self.root)
        self.assertEqual(brief["counts"],dict(done=2,open=3,held=5))
        self.assertEqual(brief["last_done"]["id"], first["id"])
        self.assertEqual(brief["suggested_task"],active["id"])
        self.assertEqual(brief["human"][0]["action"],"核对样张")
        self.assertLess(len(json.dumps(brief,ensure_ascii=False)),1800)
        self.assertFalse(self.hub.exists())

    def test_concurrent_edit_and_newer_tasks(self):
        old = run(self.root)
        self.save(progress="阶段一", decisions=["只在本机"], paused=["搁置导出"], next="修复标题")
        with self.assertRaises(Problem):
            run(self.root,self.uid,update=dict(revision=old["revision"],progress="覆盖"))
        self.save(progress="阶段二")
        self.assertEqual(run(self.root)["next"],"修复标题")
        self.assertFalse(self.save(progress="阶段二")["saved"])
        stale = run(self.root)
        self.board.add(dict(title="修复标题",status="done"))
        now = run(self.root)
        self.assertTrue(now["changed"])
        self.assertNotIn("next",now)
        self.assertEqual(now["decisions"],["只在本机"])
        self.assertEqual(now["paused"],["搁置导出"])
        with self.assertRaises(Problem):
            run(self.root,self.uid,update=dict(revision=stale["revision"],next="修复标题"))
        self.save(progress="标题修复",paused=[])
        self.assertNotIn("next",run(self.root))
        with sqlite3.connect(self.board.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM workspace WHERE id LIKE 'handoff:%'").fetchone(),(3,))

    def test_identity_never_searches_ancestors_or_creates_a_board(self):
        self.bind()
        self.save(progress="不能串库")
        child = self.root/"sub"
        child.mkdir()
        with self.assertRaises(Problem):
            run(child)
        self.assertFalse((child/".handoffdeck").exists())
        with self.assertRaises(Problem):
            run(self.root,str(uuid.uuid4()))
        with self.assertRaises(Problem):
            run(self.root,update={"revision":run(self.root)["revision"], "progress":"覆盖"})
        other = Board(child)
        other.init("测试项目")
        self.assertNotIn("不能串库",str(run(child)))
        (child/".handoffdeck/tasks.sqlite3").unlink()
        (child/".handoffdeck/tasks.sqlite3").symlink_to(self.board.path)
        with self.assertRaises(Problem):
            run(child)
        self.board.folder.rename(self.root/"archive")
        Board(self.root).init("测试项目")
        with self.assertRaises(Problem):
            run(self.root)

    def test_excludes_secrets_and_notes_and_demo(self):
        self.board.add_note(dict(body="不应读取私人笔记"))
        self.board.add(dict(title="已处理",status="done",note="token="+"x"*25))
        brief=str(run(self.root))
        self.assertNotIn("不应读取",brief)
        self.assertNotIn("x"*20,brief)
        for bad in [dict(progress="token="+"x"*25),dict(paused=["secret: fixture"]),
                    dict(decisions=["a"]*9),dict(next="多\n行"),dict(decisions="文本"),dict(approved=True)]:
            with self.assertRaises(Problem):
                self.save(**bad)
        self.assertEqual(run(self.root)["version"],0)
        demo = self.home/"示例"
        demo.mkdir()
        Board(demo).init(demo=True)
        with self.assertRaises(Problem):
            run(demo)

    def test_recent_user_turn_is_optional_scoped_and_not_a_decision(self):
        sessions = self.codex/"sessions"
        sessions.mkdir(parents=True)
        dbfile = self.codex/"state_3.sqlite"
        def message(role, text):
            return dict(type="message", role=role, phase="final_answer",
                        content=[dict(type="input_text" if role=="user" else "output_text",text=text)])
        def create(db, path, who, t, title, parent=None):
            tid=self.anchor if t==9 else str(uuid.uuid4())
            file=sessions/("rollout-"+tid+".jsonl")
            rows=[("session_meta", dict(id=tid,source="cli",cwd=str(path))),
                  ("turn_context",dict(cwd=str(path))), ("response_item",message("user",title)),
                  ("response_item",message("assistant","只是一项建议")),
                  ("response_item",message("user","token="+"x"*30)),
                  ("response_item",message("assistant","这是对敏感消息的回复")),
                  ("event_msg",dict(type="task_started",turn_trigger="automation")),
                  ("response_item",message("user","禁止当成用户决定"))]
            file.write_text("".join(json.dumps(dict(timestamp="2026-01-01T12:00:00Z",type=k,payload=d))+"\n"
                                    for k,d in rows))
            db.execute("INSERT INTO threads VALUES(?,?,'cli',0,'test',?,?,?,?)",
                       (tid,str(path),t,who,str(file),parent))
            return file
        with sqlite3.connect(dbfile) as db:
            db.execute("CREATE TABLE threads(id,cwd,source,archived,title,updated_at,creator_user_id,"
                       "rollout_path,attached_thread_parent_id)")
            here=create(db,self.root,"a",1,"先别发布")
            create(db,self.root,"a",5,"侧边会话",parent="main")
            create(db,self.home,"a",6,"别处任务")
            create(db,self.root,"b",7,"不同账号")
            create(db,self.root,"a",9,"当前任务")
        self.assertNotIn("unverified_chat",run(self.root))
        out=run(self.root,include_recent=True)
        self.assertEqual(out["unverified_chat"],dict(request="先别发布",reply="只是一项建议"))
        self.assertNotIn("decisions",out)
        self.assertNotIn("suggested_task",out)
        with sqlite3.connect(dbfile) as db:
            db.execute("DELETE FROM threads WHERE creator_user_id='b'")
        with patch.dict(os.environ, CODEX_THREAD_ID=str(uuid.uuid4())):
            self.assertNotIn("unverified_chat",run(self.root,include_recent=True))
        here.write_text(here.read_text().replace(str(self.root).encode("unicode_escape").decode(),"/other"))
        self.assertNotIn("unverified_chat",run(self.root,include_recent=True))
