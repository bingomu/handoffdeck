"""Project-local overrides for the business model canvas and SWOT."""
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

from board import Board, CANVAS_KEYS, LEAN_KEYS, Problem
from test_board import BoardFixture


class CanvasTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "registry"),
                         HANDOFFDECK_QWEN="", HANDOFFDECK_ARCHIFY="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.board = Board(self.a)
        self.guard = ("--expect-instance", self.board.init()["instance"])
        self.entry = dict(text="按月订阅", status="hypothesis", evidence="")
        self.data = dict(version=0, entries={"revenue": self.entry})

    def test_passive_read_guarded_write_and_reset(self):
        before = self.board.path.read_bytes()
        empty = dict(version=0, entries={})
        self.assertEqual(self.board.board()["canvas"], empty)
        self.assertEqual(self.run_cli("canvas"), empty)
        self.assertEqual(before, self.board.path.read_bytes())
        args = ("canvas", "--set", json.dumps(self.data))
        self.assertEqual(self.run_cli(*args, expect=1)["code"], "project_mismatch")
        self.run_cli("init", project=self.b)
        error = self.run_cli(*self.guard, *args, project=self.b, expect=1)
        self.assertEqual(error["code"], "project_mismatch")
        self.assertEqual(Board(self.b).canvas(), empty)
        note = self.board.add_note(dict(body="访谈记录"))
        proc = subprocess.run(self.command(*self.guard, "canvas", "--set", "-"), input=json.dumps(self.data),
                              text=True, capture_output=True, timeout=5, check=True)
        saved = dict(self.data, version=1)
        self.assertEqual(json.loads(proc.stdout), saved)
        self.assertEqual(self.board.update_canvas(saved), saved)
        self.assertEqual(self.board.update_canvas(dict(saved, entries={})), dict(empty, version=2))
        self.assertEqual(self.board.board()["notes"], [note])

    def test_reject_invalid_fields_before_storage(self):
        before = self.board.path.read_bytes()
        for data in (dict(self.data, version=False), dict(self.data, entries={"other": self.entry}),
                     dict(self.data, entries=[]), dict(self.data, extra=1)):
            with self.assertRaises(Problem):
                self.board.update_canvas(data)
        for fields in (dict(text=" "), dict(text="x" * 1201), dict(status="verified", evidence=" "),
                       dict(evidence="x" * 501), dict(status=[]), dict(extra="value")):
            with self.assertRaises(Problem):
                self.board.update_canvas(dict(version=0, entries={"value": dict(self.entry, **fields)}))
        self.assertEqual(before, self.board.path.read_bytes())

    def test_session_concurrency_and_full_escaped_payload(self):
        with self.server() as port:
            stale = self.api(port, "PATCH", "/api/canvas", self.data, status=409, session="stale")
            self.assertEqual(stale["code"], "session_changed")
            with ThreadPoolExecutor(2) as pool:
                writes = [pool.submit(self.board.update_canvas, dict(version=0, entries={key: self.entry}))
                          for key in ("value", "revenue")]
            self.assertEqual(sum(w.exception() is None for w in writes), 1)
            current = self.api(port)["canvas"]
            conflict = self.api(port, "PATCH", "/api/canvas", self.data, status=409)
            self.assertEqual((conflict["code"], conflict["canvas"]), ("canvas_conflict", current))
            full = dict(text="📈" * 1200, status="verified", evidence="📊" * 500)
            data = dict(version=1, entries=dict.fromkeys(CANVAS_KEYS | LEAN_KEYS, full))
            self.assertEqual(self.api(port, "PATCH", "/api/canvas", data), dict(data, version=2))
            self.assertEqual(self.api(port)["canvas"], dict(data, version=2))

    def test_lean_override_is_independent_of_model_and_can_follow_it_again(self):
        saved = self.board.update_canvas(self.data)
        trial = dict(text="按册收费", status="verified", evidence="一笔样册订单")
        edited = self.board.update_canvas(dict(version=saved["version"], entries=dict(saved["entries"], leanRevenue=trial)))
        self.assertEqual(self.board.canvas()["entries"], dict(revenue=self.entry, leanRevenue=trial))
        with closing(self.board.connect()) as db:
            legacy = json.loads(db.execute("SELECT data FROM workspace WHERE id='canvas'").fetchone()[0])
            self.assertEqual(legacy, dict(saved, version=edited["version"]))
        self.assertEqual(self.board.update_canvas(dict(self.data, version=edited["version"]))["entries"],
                         saved["entries"])
