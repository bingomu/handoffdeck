"""Local installations and public metadata fixtures only. Never contact the network."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts.versions import VERSION, archify_root, archify_version, versions


def release(repo, version):
    return dict(tag_name="v" + version, draft=False, prerelease=False,
                html_url=f"https://github.com/{repo}/releases/tag/v{version}")


def manifest(version):
    return dict(schemaVersion=1, skillId="archify", channel="stable", version=version,
                source=dict(repository="https://github.com/tt-a1i/archify", ref="v" + version))


class VersionsTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.home = self.base / "private"
        self.agents = self.base / ".agents" / "skills" / "archify"
        self.codex = self.base / ".codex" / "skills" / "archify"
        self.requests = []
        self.fixtures = {
            ("api.github.com", "/repos/bingomu/handoffdeck/releases/latest"): release("bingomu/handoffdeck", "0.1.0"),
            ("archify.si", "/skill-updates/archify/stable.json"): manifest("3.10.0"),
        }
        self.now = 1700000000
        for p in (patch.dict(os.environ, clear=True), patch.object(Path, "home", return_value=self.base),
                  patch("socket.getaddrinfo", side_effect=AssertionError("Network disabled")),
                  patch("http.client.HTTPSConnection", side_effect=self.https),
                  patch("scripts.versions.time.time", side_effect=lambda: self.now)):
            p.start()
            self.addCleanup(p.stop)

    def https(self, host, timeout):
        self.assertLessEqual(timeout, 5)
        connection = Mock()

        def request(method, path, headers):
            self.assertEqual(method, "GET")
            self.assertEqual(headers, {"User-Agent": "HandoffDeck-Update-Check"})
            key = (host, path)
            self.requests.append(key)
            if key not in self.fixtures:
                raise OSError("offline")
            data = self.fixtures[key]
            response = connection.getresponse.return_value
            if isinstance(data, str):
                response.status = 302
                response.getheader.return_value = data
            else:
                response.status = 200
                response.read.return_value = json.dumps(data).encode()

        connection.request.side_effect = request
        return connection

    def install(self, root, version):
        (root / "bin").mkdir(parents=True, exist_ok=True)
        (root / "bin" / "archify.mjs").write_text("throw new Error('never execute');")
        (root / "package.json").write_text(json.dumps(dict(name="archify", version=version)))
        for file in (root, root / "bin", root / "bin" / "archify.mjs", root / "package.json"):
            file.chmod(0o755 if file.is_dir() else 0o644)

    def test_highest_available_local_version_and_explicit_override(self):
        self.assertIsNone(archify_root())
        self.install(self.agents, "3.9.9")
        self.install(self.codex, "3.10.0")
        self.assertEqual(archify_root(), self.codex)
        self.assertEqual(archify_version(), "3.10.0")
        os.environ["HANDOFFDECK_ARCHIFY"] = str(self.agents)
        self.assertEqual(archify_version(), "3.9.9")
        for path in ("", ".agents/skills/archify", "https://example.org/", str(self.base / "missing")):
            os.environ["HANDOFFDECK_ARCHIFY"] = path
            self.assertIsNone(archify_root())
        del os.environ["HANDOFFDECK_ARCHIFY"]
        self.install(self.codex, "4.0.0-beta")
        self.assertEqual(archify_root(), self.agents)
        self.install(self.codex, "4.0.0")
        cli = self.codex / "bin" / "archify.mjs"
        cli.unlink()
        self.assertEqual(archify_root(), self.agents)
        cli.symlink_to(self.agents / "bin" / "archify.mjs")
        self.assertEqual(archify_root(), self.agents)
        (self.agents / "package.json").write_text("malformed")
        self.assertIsNone(archify_version())
        self.assertEqual(self.requests, [])

    def test_compares_numerically_caches_and_rechecks_local_version_without_network(self):
        self.install(self.agents, "3.9.9")
        first = versions(self.home)
        self.assertEqual(first["handoffdeck"]["installed"], VERSION)
        self.assertEqual(first["handoffdeck"]["status"], "ahead")
        self.assertEqual(first["archify"], dict(installed="3.9.9", latest="3.10.0", status="update",
                                                checked_at=self.now, cached=False, stale=False))
        self.assertCountEqual(self.requests, self.fixtures)
        self.now += 86399
        self.install(self.codex, "3.10.0")
        second = versions(self.home)
        self.assertTrue(second["archify"]["cached"])
        self.assertEqual(second["archify"]["status"], "current")
        self.assertEqual(len(self.requests), 2)
        self.now += 1
        self.assertFalse(versions(self.home)["archify"]["cached"])
        self.assertEqual(len(self.requests), 4)

    def test_multiple_servers_share_one_check_per_source(self):
        self.install(self.agents, "3.9.9")
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(versions, [self.home] * 4))
        after = versions(self.home)
        self.assertCountEqual(self.requests, self.fixtures)
        self.assertEqual(after["handoffdeck"]["status"], "ahead")
        self.assertEqual(after["archify"]["status"], "update")

    def test_offline_retains_last_success_throttles_failed_attempts_and_manual_refresh_recovers(self):
        self.install(self.agents, "3.3.5")
        first = versions(self.home)
        self.now += 1
        with patch.dict(self.fixtures, clear=True):
            offline = versions(self.home, refresh=True)
            for product, result in offline.items():
                self.assertEqual(result, dict(first[product], stale=True, cached=True, status="unknown"))
            count = len(self.requests)
            self.assertEqual(versions(self.home), offline)
            self.assertEqual(len(self.requests), count)
            self.assertIsNone(versions(self.base / "empty")["archify"]["latest"])
        self.assertEqual(versions(self.home, refresh=True)["archify"]["status"], "update")

    def test_release_fallback_rejects_untrusted_metadata_and_never_follows_redirects(self):
        self.install(self.agents, "3.3.5")
        self.fixtures = {
            ("archify.si", "/skill-updates/archify/stable.json"): dict(manifest("9.0.0"), channel="dev"),
            ("api.github.com", "/repos/tt-a1i/archify/releases/latest"): release("tt-a1i/archify", "3.3.6"),
            ("github.com", "/bingomu/handoffdeck/releases/latest"): "https://example.org/tag/v9.0.0",
        }
        status = versions(self.home)
        self.assertEqual(status["handoffdeck"]["status"], "unknown")
        self.assertEqual(status["archify"]["latest"], "3.3.6")
        self.assertNotIn("example.org", [host for host, _ in self.requests])
        self.fixtures["github.com", "/bingomu/handoffdeck/releases/latest"] = (
            f"https://github.com/bingomu/handoffdeck/releases/tag/v{int(VERSION.split('.')[0]) + 1}.0.0")
        for overrides in ({"draft": True}, {"prerelease": True}, {"tag_name": "v4.0.0; touch /tmp/untrusted"},
                          {"html_url": "https://example.org/"}):
            self.fixtures["api.github.com", "/repos/tt-a1i/archify/releases/latest"] = dict(
                release("tt-a1i/archify", "4.0.0"), **overrides)
            status = versions(self.home, refresh=True)
            self.assertEqual(status["handoffdeck"]["status"], "update")
            self.assertEqual(status["archify"]["status"], "unknown")
            self.assertEqual(status["archify"]["latest"], "3.3.6")

    def test_disabled_checks_missing_installation_and_unsafe_cache(self):
        self.install(self.agents, "3.3.5")
        os.environ["HANDOFFDECK_UPDATE_CHECK_DISABLED"] = "1"
        self.assertEqual(versions(self.home, refresh=True)["archify"]["installed"], "3.3.5")
        self.assertFalse(self.home.exists())
        self.assertFalse(self.requests)
        del os.environ["HANDOFFDECK_UPDATE_CHECK_DISABLED"]
        self.home.mkdir()
        link = self.home / "versions.sqlite3"
        link.symlink_to(self.base / "victim")
        self.assertEqual(versions(self.home)["handoffdeck"]["status"], "unknown")
        self.assertFalse(link.exists())
        self.assertFalse(self.requests)
        link.unlink()
        os.environ["ARCHIFY_UPDATE_CHECK_DISABLED"] = "1"
        self.assertEqual(versions(self.home)["archify"]["status"], "unknown")
        self.assertEqual(len(self.requests), 1)
        del os.environ["ARCHIFY_UPDATE_CHECK_DISABLED"]
        os.environ["HANDOFFDECK_ARCHIFY"] = ""
        self.assertEqual(versions(self.home)["archify"]["status"], "missing")
        self.assertEqual(len(self.requests), 1)
