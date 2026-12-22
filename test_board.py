"""Isolated integration checks. Run with python3 -B -m unittest."""
import http.client
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

SCRIPT = str(Path(__file__).with_name("board.py").resolve())


class BoardFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a = Path(tmp.name) / "项目 A"
        self.b = Path(tmp.name) / "项目 B"
        self.sessions = {}

    def command(self, *args, project=None):
        return [sys.executable, "-B", SCRIPT, "--project", str(project or self.a), *args]

    def run_cli(self, *args, project=None, expect=0):
        proc = subprocess.run(self.command(*args, project=project), capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, expect, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    @contextmanager
    def server(self, project=None, port=0):
        with subprocess.Popen(self.command("serve", "--port", str(port), project=project), stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as process:
            try:
                url = json.loads(process.stdout.readline())["url"]
                port = urlsplit(url).port
                self.sessions[port] = self.api(port, path="/health")["session"]
                yield port
            finally:
                process.terminate()
                process.wait(timeout=5)

    def api(self, port, method="GET", path="/api/board", data=None, status=200, session="current", **headers):
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as conn:
            body = None if data is None else json.dumps(data)
            if method in ("POST", "PATCH") and session is not None:
                headers["X-HandoffDeck-Session"] = self.sessions[port] if session == "current" else session
            conn.request(method, path, body, {"Content-Type": "application/json", **headers})
            response = conn.getresponse()
            content = response.read()
            self.assertEqual(response.status, status, content)
            return json.loads(content)


class HandoffDeckTest(BoardFixture):
    def test_browser_cli_handoff_and_restart(self):
        info = self.run_cli("init")
        self.run_cli("init", "--demo", expect=1)
        other = self.run_cli("init", "--name", "另一个", project=self.b)
        self.assertNotEqual(info["instance"], other["instance"])
        with self.server() as first, self.server(self.b) as second:
            task = self.run_cli("add", "导出行程", "--owner", "ai")
            self.assertEqual(self.api(first)["items"], [task])
            self.assertEqual(self.api(second)["items"], [])
            path = "/api/items/" + task["id"]
            change = {"changes": {"note": "补测空行程"}, "previous": {"note": ""}}
            saved = self.api(first, "PATCH", path, change)
            self.assertEqual(self.run_cli("show", task["id"]), saved)
            newer = self.run_cli("update", task["id"], "--version", "1", "--note", "复查通过", "--status", "done")
            stale = self.run_cli("update", task["id"], "--version", "1", "--status", "active", expect=1)
            self.assertEqual(stale["item"], newer)
            conflict = self.api(first, "PATCH", path, change, 409)
            self.assertEqual(conflict["item"], newer)
            self.assertEqual(self.api(second)["items"], [])
        with self.server() as restarted:
            self.assertEqual(self.api(restarted)["items"], [newer])
        self.assertEqual(self.run_cli("list", project=self.b), [])

    def test_guarded_handoff_keeps_feedback_and_checks_the_project(self):
        info = self.run_cli("init")
        guard = ("--expect-instance", info["instance"])
        self.run_cli(*guard, "init", project=self.b, expect=1)
        self.assertFalse(self.b.exists())
        task = self.run_cli("add", "对照封面", "--note", "保留原图")
        self.run_cli("init", project=self.b)
        with self.server(project=self.b) as port:
            other = self.api(port, "POST", "/api/items", {"id": task["id"], "title": "其他任务"}, 201)
            for cmd in [("show", task["id"]), ("update", task["id"], "--version", "0", "--status", "done")]:
                failed = self.run_cli(*guard, *cmd, project=self.b, expect=1)
                self.assertEqual(failed["code"], "project_mismatch")
                self.assertNotIn("item", failed)
            self.assertEqual(self.api(port)["items"], [other])
        self.assertEqual(self.run_cli(*guard, "show", task["id"]), task)
        update = (*guard, "update", task["id"])
        first = self.run_cli(*update, "--version", "0", "--append-note", "比例已核对", "--status", "active")
        self.assertEqual(first["note"], "保留原图\n比例已核对")
        stale = self.run_cli(*update, "--version", "0", "--append-note", "旧结论", expect=1)
        self.assertEqual(stale["item"], first)
        for invalid in ("  ", "x" * 12000):
            self.run_cli(*update, "--version", "1", "--append-note", invalid, "--status", "done", expect=1)
        self.assertEqual(self.run_cli("show", task["id"]), first)

    def test_old_tab_cannot_write_after_port_reuse(self):
        info = self.run_cli("init")
        self.run_cli("init", project=self.b)
        task = self.run_cli("add", "保留原始内容", project=self.b)
        with self.server() as port:
            session_a = self.api(port)["session"]
            self.assertEqual(session_a, self.sessions[port])
        with self.server(port=port):
            restarted = self.api(port)
            self.assertEqual(restarted["instance"], info["instance"])
            self.assertNotEqual(restarted["session"], session_a)
        with self.server(self.b, port=port):
            current = self.api(port)
            self.assertEqual(current["session"], self.sessions[port])
            for stale in (None, session_a, restarted["session"], current["instance"]):
                error = self.api(port, "POST", "/api/items", {"title": "不应创建"}, 409, session=stale)
                self.assertEqual(error["code"], "session_changed")
                patch = {"version": 0, "changes": {"note": "不应写入"}}
                self.assertEqual(self.api(port, "PATCH", "/api/items/" + task["id"], patch,
                                          409, session=stale), error)
            self.assertEqual(self.api(port)["items"], [task])
            self.api(port, "POST", "/api/items", {"title": "新页面可以创建"}, 201)

    def test_preview_board_reopens_in_place_without_forking_tasks(self):
        info = self.run_cli("init")
        task = self.run_cli("add", "接手待办", "--note", "保留我的意见")
        current = self.a / ".handoffdeck"
        legacy = self.a / ".relayboard"
        current.rename(legacy)
        self.run_cli("init", expect=1)
        guard = ("--expect-instance", info["instance"])
        self.assertEqual(self.run_cli(*guard, "show", task["id"]), task)
        updated = self.run_cli(*guard, "update", task["id"], "--version", "0", "--append-note", "已核实")
        self.assertEqual(updated["note"], "保留我的意见\n已核实")
        self.assertFalse(current.exists())
        self.run_cli("init", project=self.b)
        (self.b / ".handoffdeck").rename(current)
        conflict = self.run_cli("add", "不得写入", expect=1)
        self.assertEqual(conflict["code"], "ambiguous_store")
        current.rename(self.b / ".handoffdeck")
        self.assertEqual(self.run_cli("list", project=self.b), [])
        self.assertEqual(self.run_cli("list"), [updated])

    def test_replaced_project_rejects_an_open_tab(self):
        self.run_cli("init")
        self.run_cli("init", project=self.b)
        with self.server() as port:
            (self.a / ".handoffdeck").rename(self.a / "backup")
            (self.b / ".handoffdeck").rename(self.a / ".handoffdeck")
            error = self.api(port, "POST", "/api/items", {"title": "不能写入其他库"}, 409)
            self.assertEqual(error["code"], "project_mismatch")
            self.assertEqual(self.run_cli("list"), [])

    def test_concurrent_writers(self):
        self.run_cli("init")
        task = self.run_cli("add", "测试并发")
        with self.server() as port:
            def write(value):
                with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as conn:
                    body = json.dumps({"version": 0, "changes": {"note": value}})
                    headers = {"Content-Type": "application/json", "X-HandoffDeck-Session": self.sessions[port]}
                    conn.request("PATCH", "/api/items/" + task["id"], body, headers)
                    return conn.getresponse().status
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(write, ["甲", "乙"])), [200, 409])
            self.assertEqual(self.run_cli("show", task["id"])["version"], 1)

    def test_owner_filters_validation_and_local_access(self):
        self.run_cli("init", "--demo")
        before = self.run_cli("list")
        for flag, owners in (("--ready", {"ai"}), ("--mine", {"human", "joint"})):
            items = self.run_cli("list", flag)
            self.assertTrue(items)
            self.assertEqual(items, [t for t in before if t["owner"] in owners and t["status"] in {"todo", "active"}])
        with self.server() as port:
            self.api(port, status=403, Host="foreign.invalid")
            self.api(port, path="/.handoffdeck/tasks.sqlite3", status=404)
            self.api(port, "POST", "/api/items", {"title": "跨站写入"}, 403, Origin="https://foreign.invalid")
            for invalid in ({"starts": "2026-02-29", "ends": "2026-03-01"}, {"starts": "2026-03-01"},
                            {"track": "main"}, {"owner": "joint"}, {"status": []}, {"unknown": 42}):
                self.api(port, "POST", "/api/items", {"title": "不应保存", **invalid}, 400)
            self.assertEqual(self.api(port)["items"], before)
            data = {"title": "验收导出文件", "owner": "joint", "human_step": "确认目标格式"}
            task = self.api(port, "POST", "/api/items", data, 201)
            self.api(port, "POST", "/api/items", dict(data, id=task["id"]), 201)
            self.assertEqual(self.run_cli("list"), before + [task])


if __name__ == "__main__":
    unittest.main()
