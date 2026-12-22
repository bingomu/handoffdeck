"""Launcher integration tests use only ephemeral projects and loopback ports."""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
LAUNCH = [sys.executable, "-B", str(ROOT / "scripts" / "launch.py")]


class LauncherTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.a, self.b = self.cwd / "项目 A", self.cwd / "项目 B"
        self.a.mkdir()
        self.b.mkdir()

    def run_cli(self, project, *args, expect=0):
        proc = subprocess.run([*LAUNCH, "--project", str(project), *args], cwd=self.cwd,
                              capture_output=True, timeout=12,
                              env=dict(os.environ, HANDOFFDECK_HOME=str(self.cwd / "index")))
        self.assertEqual(proc.returncode, expect, proc.stdout + proc.stderr)
        self.assertNotIn(b"session", proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def start(self, project):
        result = self.run_cli(project, "--init")
        self.addCleanup(self.run_cli, project, "--stop")
        return result

    def health(self, result):
        url = urlsplit(result["url"])
        self.assertEqual(url.hostname, "127.0.0.1")
        with closing(http.client.HTTPConnection(url.hostname, url.port, timeout=2)) as conn:
            conn.request("GET", "/health")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            return json.loads(response.read())

    def test_reuse_isolation_stop_and_restart(self):
        first = self.start(self.a.name)
        self.assertFalse(first["reused"])
        self.assertEqual(first["project"], self.a.name)
        self.assertEqual(self.run_cli(self.a, "--init"), dict(first, reused=True))
        second = self.start(self.b)
        self.assertNotEqual(first["url"], second["url"])
        self.assertNotEqual(first["instance"], second["instance"])
        self.run_cli(self.b, "--expect-instance", first["instance"], "--stop", expect=1)
        self.assertEqual(self.run_cli(self.b, "--expect-instance", second["instance"]), dict(second, reused=True))
        health = self.health(first)
        self.assertEqual((health["app"], health["instance"]), ("handoffdeck", first["instance"]))
        self.assertNotIn(health["session"], (self.a / ".handoffdeck/launcher.json").read_text())
        self.assertTrue(self.run_cli(self.a, "--stop")["stopped"])
        self.assertFalse(self.run_cli(self.a, "--stop")["stopped"])
        with self.assertRaises(OSError):
            self.health(first)
        next_run = self.run_cli(self.a)
        self.assertEqual(next_run["instance"], first["instance"])
        self.assertNotEqual(self.health(next_run)["session"], health["session"])
        self.assertEqual(self.run_cli(self.b), dict(second, reused=True))
        self.assertFalse((self.cwd / ".handoffdeck").exists())

    def test_concurrent_first_launch(self):
        self.addCleanup(self.run_cli, self.a, "--stop")
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.run_cli(self.a, "--init"), range(4)))
        self.assertEqual(len({(r["url"], r["pid"], r["instance"]) for r in results}), 1)
        self.assertEqual(sum(not r["reused"] for r in results), 1)

    def test_stale_port_now_belongs_to_manual_server_for_same_project(self):
        first = self.start(self.a)
        state = self.a / ".handoffdeck/launcher.json"
        stale = state.read_bytes()
        self.assertTrue(self.run_cli(self.a, "--stop")["stopped"])
        port = str(urlsplit(first["url"]).port)
        command = [sys.executable, "-B", str(ROOT / "board.py"), "--project", str(self.a), "serve", "--port", port]
        with subprocess.Popen(command, cwd=self.cwd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as other:
            try:
                self.assertEqual(json.loads(other.stdout.readline())["url"], first["url"])
                manual = self.health(first)
                state.write_bytes(stale)
                self.assertFalse(self.run_cli(self.a, "--stop")["stopped"])
                new = self.run_cli(self.a)
                self.assertFalse(new["reused"])
                self.assertNotEqual(new["url"], first["url"])
                self.assertTrue(self.run_cli(self.a, "--stop")["stopped"])
                self.assertEqual(self.health(first), manual)
            finally:
                other.terminate()
                other.wait(timeout=5)

    def test_refuse_missing_corrupt_or_linked_store(self):
        self.run_cli("", "--init", expect=1)
        self.assertFalse((self.cwd / ".handoffdeck").exists())
        self.run_cli("missing", "--init", expect=1)
        self.assertFalse((self.cwd / "missing").exists())
        self.run_cli(self.a, expect=1)
        self.assertFalse((self.a / ".handoffdeck").exists())
        folder = self.a / ".handoffdeck"
        folder.mkdir()
        db = folder / "tasks.sqlite3"
        db.write_bytes(b"corrupt")
        self.run_cli(self.a, "--init", expect=1)
        self.assertEqual(db.read_bytes(), b"corrupt")
        self.assertEqual(list(folder.iterdir()), [db])

    def test_refuse_links_even_to_a_healthy_store(self):
        target = self.start(self.b)
        folder = self.a / ".handoffdeck"
        try:
            folder.symlink_to(self.b / ".handoffdeck", target_is_directory=True)
        except OSError:
            self.skipTest("Creating symbolic links is not permitted")
        self.run_cli(self.a, "--init", expect=1)
        folder.unlink()
        folder.mkdir()
        (folder / "tasks.sqlite3").symlink_to(self.b / ".handoffdeck/tasks.sqlite3")
        self.run_cli(self.a, "--init", expect=1)
        self.assertEqual(self.run_cli(self.b), dict(target, reused=True))


if __name__ == "__main__":
    unittest.main()
