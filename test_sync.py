"""Loopback integration tests for version checks, diagrams and workspace upgrades."""
from contextlib import closing, contextmanager
import http.client
from http.server import HTTPServer
import json
import os
import subprocess
import sys
from threading import Event, Thread
from unittest.mock import patch
from urllib.parse import urlsplit

from board import Board, handler
from scripts.hub import Hub
from scripts.launch import HOST, SCRIPT, fingerprint
from test_board import BoardFixture


class SyncTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.home = self.a.parent / "private"
        self.board = Board(self.a)
        self.info = self.board.init()
        for guard in (patch.dict(os.environ, HANDOFFDECK_HOME=str(self.home), HANDOFFDECK_ARCHIFY="",
                                 HANDOFFDECK_UPDATE_CHECK_DISABLED="1"),
                      patch("http.client.HTTPSConnection", side_effect=AssertionError("No external requests"))):
            guard.start()
            self.addCleanup(guard.stop)

    @contextmanager
    def service(self, *, hub=False, lease=None):
        endpoint = handler(Hub() if hub else self.board, hub=hub)
        endpoint.log_request = lambda *args: None
        server = HTTPServer((HOST, 0), endpoint)
        server.timeout = 0.05
        done = Event()

        def work():
            with server:
                # Model the old launcher's cooperative exit on lease withdrawal.
                while not done.is_set() and (lease is None or lease.exists()):
                    server.handle_request()

        thread = Thread(target=work, daemon=True)
        thread.start()
        try:
            port = server.server_port
            self.sessions[port] = self.api(port, path="/health")["session"]
            yield port
        finally:
            done.set()
            thread.join(2)
            self.assertFalse(thread.is_alive())

    def test_versions_is_session_bound_and_shares_cache_across_hub_and_board(self):
        os.environ["HANDOFFDECK_UPDATE_CHECK_DISABLED"] = "0"
        path = "/api/versions"
        with self.service() as board, self.service(hub=True) as hub, \
                patch("scripts.versions._latest", side_effect=["1.0.0", "1.1.0"]) as check:
            self.api(board, path=path, status=404)
            self.api(board, "POST", path, {}, 409, session=self.sessions[hub])
            self.api(hub, "POST", path, {"refresh": 1}, 400)
            self.api(board, "POST", path, {"url": "https://example.org"}, 400)
            check.assert_not_called()
            first = self.api(board, "POST", path, {})
            self.assertEqual(first["archify"]["status"], "missing")
            self.assertEqual(first["handoffdeck"]["latest"], "1.0.0")
            self.assertTrue(self.api(hub, "POST", path, {})["handoffdeck"]["cached"])
            self.assertEqual(self.api(hub, "POST", path, {"refresh": True})["handoffdeck"]["latest"], "1.1.0")
            self.assertEqual(check.call_count, 2)

    def test_diagram_is_local_sandboxed_and_project_only(self):
        path = "/api/diagram"
        data = {"kind": "workflow", "lang": "zh"}
        self.board.add({"title": "一个待办"})
        with self.service() as board, self.service(hub=True) as hub, \
                patch("scripts.diagrams.shutil.which", return_value="fake-node"), \
                patch("scripts.diagrams._finalize", return_value=b"<html>fixture</html>") as finalize:
            self.api(hub, "POST", path, data, 404)
            self.api(board, "POST", path, data, 409, session=None)
            self.api(board, "POST", path, dict(data, engine=str(self.b)), 400)
            self.api(board, "POST", path, dict(data, kind="../other"), 400)
            self.assertEqual(self.api(board, "POST", path, data, 503)["code"], "diagram_unavailable")
            finalize.assert_not_called()
            (self.b / "bin").mkdir(parents=True)
            (self.b / "bin" / "archify.mjs").write_text("// test")
            (self.b / "package.json").write_text('{"name":"archify","version":"3.4.0"}')
            for file in (self.b, self.b / "bin", self.b / "bin/archify.mjs", self.b / "package.json"):
                file.chmod(0o755 if file.is_dir() else 0o644)
            os.environ["HANDOFFDECK_ARCHIFY"] = str(self.b)
            self.assertEqual(self.api(board)["archify"], "3.4.0")
            with closing(http.client.HTTPConnection(HOST, board, timeout=3)) as conn:
                conn.request("POST", path, json.dumps(data), {"Content-Type": "application/json",
                             "X-HandoffDeck-Session": self.sessions[board]})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), finalize.return_value)
                self.assertTrue(response.getheader("Content-Type").startswith("text/html"))
                self.assertEqual(response.getheader("Content-Security-Policy"), "sandbox allow-scripts allow-downloads")
            finalize.assert_called_once()
            self.assertEqual(finalize.call_args.args[1], self.b.resolve())

    def test_only_the_bound_board_can_list_its_own_conversations(self):
        result = {"available": True, "threads": []}
        with patch("scripts.note_threads.list_threads", return_value=result) as get, self.service() as port:
            path = "/api/notes/threads"
            self.api(port, "POST", path, {}, 409, session=None)
            self.api(port, "POST", path, {}, 403, Origin="https://foreign.invalid")
            self.api(port, "GET", path, status=404)
            self.api(port, "POST", path, {"project": str(self.b)}, 400)
            get.assert_not_called()
            self.assertEqual(self.api(port, "POST", path, {}), dict(result, project=self.board.info()["project"]))
            get.assert_called_once()
            self.assertEqual(get.call_args.args[0].path, self.board.path)

    def test_only_the_active_local_board_can_request_a_chat_draft(self):
        board = self.board
        note = board.add_note({"body": "一段原文"})
        with patch("scripts.note_chat.open_draft", return_value={"opened": True}) as show, self.service() as port:
            route = "/api/notes/chat"
            data = dict(id=note["id"], version=note["version"], text="可修改的草稿")
            self.api(port, "POST", route, data, 409, session=None)
            self.api(port, "POST", route, data, 403, Origin="https://foreign.invalid")
            self.api(port, "GET", route, status=404)
            show.assert_not_called()
            self.assertEqual(self.api(port, "POST", route, data), {"opened": True})
            show.assert_called_once()
            self.assertEqual(show.call_args.args[0].path, board.path)
            self.assertEqual(show.call_args.args[1], data)

    def test_served_ui_stays_with_api_version_until_relaunch(self):
        web = self.a / "web"
        web.mkdir()
        def get(port, name, expected):
            with closing(http.client.HTTPConnection(HOST, port, timeout=3)) as conn:
                conn.request("GET", name)
                result = conn.getresponse()
                self.assertEqual((result.status, result.read()), (200, expected))
        with patch("board.WEB", web.resolve()):
            for hub in (False, True):
                page = web / ("hub.html" if hub else "index.html")
                module = web / ("hub.js" if hub else "workspace.js")
                page.write_bytes(b"original")
                module.write_bytes(b"old")
                with self.service(hub=hub) as port:
                    page.write_bytes(b"replacement")
                    module.write_bytes(b"new")
                    get(port, "/", b"original")
                    get(port, "/" + module.name, b"old")
                with self.service(hub=hub) as port:
                    get(port, "/", b"replacement")
                    get(port, "/" + module.name, b"new")

    def test_old_verified_server_is_replaced_in_place_and_old_session_cannot_write(self):
        def launch(*args):
            proc = subprocess.run([sys.executable, "-B", str(SCRIPT), "--project", str(self.a),
                                   "--expect-instance", self.info["instance"], *args],
                                  check=True, capture_output=True, timeout=15)
            return json.loads(proc.stdout)

        task = self.board.add({"title": "保留已有记录"})
        lease = self.board.folder / "launcher.json"
        lease.touch()
        with self.service(lease=lease) as port:
            key = fingerprint(self.board, self.info, port, os.getpid())
            lease.write_text(json.dumps(dict(workspace=63, port=port, pid=os.getpid(), fingerprint=key)))
            self.addCleanup(launch, "--stop")
            result = launch()
            self.assertFalse(result["reused"])
            self.assertEqual(urlsplit(result["url"]).port, port)
            self.assertEqual(json.loads(lease.read_text())["workspace"], 64)
            self.assertEqual(self.api(port, "POST", "/api/items", {"title": "旧页面"}, 409)["code"],
                             "session_changed")
            self.assertEqual(self.api(port)["items"], [task])
            self.assertTrue(launch()["reused"])
