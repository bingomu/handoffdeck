"""Check profile compatibility and draft handling with private boards and a fake model."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from http.server import HTTPServer
import json
import os
from threading import Event, Thread
from unittest.mock import patch

from board import Board, handler
from scripts import proposals
from scripts.hub import Hub
from test_board import BoardFixture


class ProposalTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.board = Board(self.a)
        root = self.a.parent
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(root / "registry"), HANDOFFDECK_SEARCH_ROOTS=str(root),
                         HANDOFFDECK_QWEN="", HANDOFFDECK_ARCHIFY="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        model = patch.object(proposals, "suggest")
        self.suggest = model.start()
        self.addCleanup(model.stop)

    @contextmanager
    def service(self, *, hub=False):
        # Serve in-process so even the background worker sees the fake model.
        endpoint = handler(Hub() if hub else self.board, hub=hub)
        endpoint.log_request = lambda *args: None
        with HTTPServer(("127.0.0.1", 0), endpoint) as server:
            thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            try:
                port = server.server_port
                self.sessions[port] = self.api(port, path="/health")["session"]
                yield port
            finally:
                server.shutdown()
                thread.join(2)
                self.assertFalse(thread.is_alive())

    def test_legacy_read_and_write_preserve_business_fields_and_notes(self):
        self.board.init(demo=True)
        before = self.board.path.read_bytes()
        original = self.board.board()
        profile = original["profile"]
        self.assertEqual(self.board.path.read_bytes(), before)
        self.assertFalse(profile["draft"])
        self.assertEqual(profile["business"]["current"], "")
        plan = dict(profile["business"], price="9.90", current="0", target="999999999999.99", cost="125",
                    currency="CNY", channels="官网", milestones=[dict(when="首月", goal="试用回访")])
        saved = self.run_cli("profile", "--set", json.dumps(dict(profile, business=plan, draft=True)))
        # A pre-0.5 client sees only the original fields, including the shared version.
        with closing(self.board.connect()) as db:
            legacy = json.loads(db.execute("SELECT data FROM workspace WHERE id='profile'").fetchone()[0])
        self.assertEqual(legacy.keys(), {"version", "summary", "mission", "vision", "metric", "okrs"})
        self.assertEqual(legacy["version"], saved["version"])
        with self.service() as port:
            updated = self.api(port, "PATCH", "/api/profile", dict(legacy, vision="新的愿景"))
            self.assertEqual(updated, dict(saved, vision="新的愿景", version=saved["version"] + 1))
            self.assertEqual(updated["business"], plan)
            self.assertTrue(updated["draft"])
            self.assertEqual(self.api(port, "PATCH", "/api/profile", legacy, 409)["profile"], updated)
        self.assertEqual(self.board.board(), dict(original, profile=updated))

    @patch("scripts.proposals.available", return_value=True)
    def test_readme_fallback_skips_links_code_and_private_lines(self, available):
        self.board.init()
        snapshot = self.board.board()
        zh = self.a / "README.zh-CN.md"
        en = self.a / "README.md"
        secret = self.a / "outside"
        secret.write_text("linked file", encoding="utf-8")
        zh.symlink_to(secret)
        en.write_text("# Travel diary\n```sh\nprivate command\n```\nAPI_KEY=private\n"
                      "https://example.org/\n" + "Day trip " * 100, encoding="utf-8")
        excerpt = proposals._readme(self.board, snapshot, self.a, "zh")
        self.assertEqual(len(excerpt), 500)
        self.assertTrue(excerpt.startswith("Travel diary Day trip"))
        zh.unlink()
        zh.write_text("旅行日记", encoding="utf-8")
        self.assertEqual(proposals._readme(self.board, snapshot, self.a, "zh"), "旅行日记")
        for change in (dict(demo=True), dict(items=[{}]), dict(profile={"summary": "Already described"})):
            self.assertEqual(proposals._readme(self.board, dict(snapshot, **change), self.a, "zh"), "")
        available.return_value = False
        self.assertEqual(proposals._readme(self.board, snapshot, self.a, "zh"), "")

    def test_bad_business_fields_never_replace_recorded_amounts(self):
        self.board.init()
        profile = self.board.profile()
        plan = dict(profile["business"], currency="USD", current="0.00", target="20.50")
        saved = self.board.update_profile(dict(profile, business=plan))
        with self.service() as port:
            for change in [dict(current=0), dict(current="NaN"), dict(current="-1"), dict(target="1e5"),
                           dict(target="1000000000000"), dict(price="3.005"), dict(cost="1,200"),
                           dict(currency=""), dict(currency="usd"), dict(channels=[]),
                           dict(milestones=[dict(when=" ", goal="验证")])]:
                with self.subTest(change=change):
                    self.api(port, "PATCH", "/api/profile", dict(saved, business=dict(plan, **change)), 400)
            self.api(port, "PATCH", "/api/profile", dict(saved, draft=1), 400)
            self.assertEqual(self.api(port)["profile"], saved)

    def test_preview_is_read_only_and_respects_session_and_version(self):
        self.board.init()
        current = self.board.update_profile(dict(self.board.profile(), summary="手写简介"))
        options = dict(lang="zh", version=current["version"], context="面向新用户")
        draft = dict(current, mission="帮助新用户")
        self.suggest.return_value = dict(engine="qwen", profile=draft)
        path = "/api/profile/draft"
        with self.service() as port:
            self.api(port, "POST", path, options, 409, session=None)
            self.api(port, "POST", path, dict(options, context="过" * 801), 400)
            conflict = self.api(port, "POST", path, dict(options, version=0), 409)
            self.assertEqual(conflict["code"], "profile_conflict")
            self.assertEqual(conflict["profile"], current)
            self.suggest.assert_not_called()
            before = self.board.path.read_bytes()
            preview = self.api(port, "POST", path, options)
            self.assertEqual(preview["profile"], dict(current, mission="帮助新用户", draft=True))
            self.assertEqual(self.board.path.read_bytes(), before)
            self.suggest.assert_called_once()
            self.assertEqual(self.suggest.call_args.kwargs["context"], options["context"])
            manual = self.board.update_profile(dict(current, vision="人工补充"))
            self.assertEqual(self.api(port, "PATCH", "/api/profile", preview["profile"], 409)["profile"], manual)
            self.assertEqual(self.api(port)["profile"], manual)

    def test_position_preview_changes_only_the_project_description(self):
        self.board.init()
        profile = self.board.profile()
        plan = dict(profile["business"], currency="CNY", current="29.90", channels="已确定的渠道")
        saved = self.board.update_profile(dict(profile, summary="原定位", business=plan))
        self.suggest.return_value = dict(engine="qwen", profile=dict(profile, summary="建议定位"))
        with self.service() as port:
            preview = self.api(port, "POST", "/api/profile/draft",
                               dict(lang="zh", mode="position", version=saved["version"]))
            self.assertEqual(preview["profile"], dict(saved, summary="建议定位", draft=True))
            self.assertEqual(self.api(port)["profile"], saved)

    def test_connect_prefills_blank_board_but_never_overwrites_a_concurrent_edit(self):
        self.a.mkdir()
        self.b.mkdir()
        started, resume = Event(), Event()

        def generate(snapshot, home, lang, **kwargs):
            if snapshot["project"] == self.b.name:
                started.set()
                if not resume.wait(5):
                    raise RuntimeError("Timed out waiting for the manual edit")
            return dict(engine="qwen", profile=dict(snapshot["profile"], mission="生成的建议"))

        self.suggest.side_effect = generate
        with ThreadPoolExecutor(max_workers=1) as jobs, patch.object(proposals, "_jobs", jobs), \
                patch("scripts.hub.available", return_value=True), self.service(hub=True) as port:
            def connect(path):
                return self.api(port, "POST", "/api/projects", dict(path=str(path), create=True, lang="en"), 201)

            first = connect(self.a)
            # A barrier on the same serial queue waits for the actual prefill to finish.
            jobs.submit(lambda: None).result(timeout=5)
            saved = dict(first["profile"], version=1, draft=True, mission="生成的建议")
            self.assertEqual(self.board.profile(), saved)
            self.assertEqual(self.api(port, path="/api/projects")["projects"][0]["profile"], saved)
            try:
                second = connect(self.b)
                self.assertTrue(started.wait(3))
                other = Board(self.b)
                manual = other.update_profile(dict(second["profile"], mission="保留我的决定"))
            finally:
                resume.set()
            jobs.submit(lambda: None).result(timeout=5)
            self.assertEqual(other.profile(), manual)
            self.assertEqual(self.suggest.call_count, 2)
            self.assertEqual(self.suggest.call_args.args[2], "en")
