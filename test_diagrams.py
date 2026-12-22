"""Exercise diagram privacy, grouping and process boundaries without installing Archify."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from board import Board, Problem
from scripts import architecture, diagrams


class DiagramTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.root = root.resolve() / "project"
        self.cache = root / "cache"
        self.engine = root / "engine"
        self.cli = self.engine / "bin/archify.mjs"
        self.cli.parent.mkdir(parents=True)
        self.cli.touch()
        # Use a tiny Python stand-in for failure paths, even on machines without Node.
        node = patch.object(diagrams.shutil, "which", return_value=sys.executable)
        node.start()
        self.addCleanup(node.stop)
        board = Board(root / "project")
        board.init("Example")
        board.add(dict(title="Prepare", stage="build", track="main", module="core", status="done"))
        board.add(dict(title="Review </script> /Users/foo/bar", stage="build", track="branch",
                       module="ui", status="active", note="Private details"))
        board.add(dict(title="Task-12 foo@example.org", human_step="Private step"))
        self.snapshot = board.board()

    def render(self, kind="workflow", lang="zh"):
        return diagrams.render(self.snapshot, kind, lang, self.engine, self.cache)

    def test_groups_progress_and_only_redacted_title_samples(self):
        workflow = diagrams._candidate(self.snapshot, "workflow", "zh")
        self.assertEqual(workflow["mainPath"], ["board", "define", "build", "verify", "ship"])
        nodes = {n["id"]: n for n in workflow["nodes"]}
        self.assertIn("1/2", nodes["build"]["sublabel"])
        self.assertEqual(nodes["build"]["tag"], "主干 1")
        self.assertIn("Review", nodes["extra-build"]["explanation"])
        self.assertIn("Task-12", nodes["unsorted"]["explanation"])
        for excluded in ("Private", "</script>", "/Users", "@example", self.snapshot["instance"]):
            self.assertNotIn(excluded, json.dumps(workflow))

    def test_architecture_uses_local_source_only_and_respects_boundaries(self):
        root = self.root
        (root / "index.html").write_text('<script src="./app.js"></script>')
        (root / "app.js").write_text('import "./store.js"')
        (root / "store.js").write_text('localStorage.getItem("private-storage-key")')
        (root / "config.js").write_text('fetch("private")')
        (root / "node_modules").mkdir()
        (root / "node_modules/foo.js").write_text('import stripe from "stripe"')
        (root / "lib").symlink_to(root.parent)
        (root / "private.js").symlink_to(root / "store.js")
        graph = architecture.inspect(root, True)
        self.assertEqual(graph["files"], 3)
        self.assertEqual({(l["src"], l["dst"], l["kind"]) for l in graph["links"]}, {
            ("web", "app", "script"), ("app", "base", "import"), ("base", "browser", "signal")})
        with patch.object(diagrams.shutil, "which", return_value=None):
            def render():
                return diagrams.render(self.snapshot, "architecture", "en", None, None, root=root).decode()

            page = render()
            self.assertIn("HandoffDeck Architecture", page)
            self.assertIn("1/3 done · 1 active", page)
            for excluded in ("Private", "Prepare", "@example", self.snapshot["instance"],
                             "private-storage-key", str(root), "private.js"):
                self.assertNotIn(excluded, page)
            self.snapshot["items"].clear()
            self.assertIn('"files":3', render())
            (root / "store.js").write_text('fetch("/api")')
            self.assertIn('"id":"network"', render())
            self.assertNotIn('"id":"browser"', render())
        self.assertFalse(self.cache.exists())

    def test_cache_isolation_revision_integrity_and_concurrent_misses(self):
        def fake(node, engine, directory, kind, candidate):
            time.sleep(.02)
            return b"result-" + candidate

        with patch.object(diagrams, "_finalize", side_effect=fake) as finalize:
            with ThreadPoolExecutor(4) as pool:
                answers = list(pool.map(lambda _: self.render(), range(4)))
            self.assertEqual(len(set(answers)), 1)
            self.assertEqual(finalize.call_count, 1)
            slot, = self.cache.rglob("*.cache")
            slot.write_bytes(slot.read_bytes() + b"tamper")
            self.assertEqual(self.render(), answers[0])
            self.assertEqual(finalize.call_count, 2)
            self.snapshot["items"][0]["version"] += 1
            self.render()
            self.assertEqual(finalize.call_count, 3)
            asset = self.engine / "assets/text-editor.js"
            asset.parent.mkdir()
            asset.write_text("changed")
            self.render()
            self.assertEqual(finalize.call_count, 4)
            self.render("workflow", "en")
            self.render("architecture")
            self.snapshot["instance"] = "different-instance"
            self.render()
            self.assertEqual(finalize.call_count, 6)
            self.assertEqual(len(list(self.cache.iterdir())), 2)
            self.assertEqual(len(list(self.cache.rglob("*.cache"))), 3)

    def test_unavailable_invalid_empty(self):
        with self.assertRaises(Problem) as error:
            self.render("../foo")
        self.assertEqual(error.exception.body["code"], "diagram_invalid")
        with patch.object(diagrams.shutil, "which", return_value=None), self.assertRaises(Problem) as error:
            self.render()
        self.assertEqual(error.exception.body["code"], "diagram_unavailable")
        self.snapshot["items"].clear()
        with self.assertRaises(Problem) as error:
            self.render()
        self.assertEqual(error.exception.body["code"], "diagram_empty")
        self.assertFalse(self.cache.exists())

    def test_timeout_and_invalid_receipt_do_not_cache_output(self):
        self.cli.write_text("import time\ntime.sleep(60)")
        with patch.object(diagrams, "_TIMEOUT", 0.2), self.assertRaises(Problem) as error:
            self.render()
        self.assertEqual(error.exception.body["code"], "diagram_timeout")
        self.cli.write_text("print('{}')")
        with self.assertRaises(Problem) as error:
            self.render()
        self.assertEqual(error.exception.body["code"], "diagram_failed")
        self.assertFalse(list(self.cache.glob("*/*")))
