"""No network access or local GitHub account required."""
import json
import os
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from scripts import github_data

REPO = "example/project"
DAY = date(2026, 12, 16)
META = dict(full_name="Example/Project", fork=False, permissions={"push": True}, created_at="2026-12-14T10:00:00Z")


class GitHubOriginTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = self.root / ".git/config"
        self.config.parent.mkdir()

    def origin(self, url):
        self.config.write_text('[remote "upstream"]\n url = git@github.com:other/work\n'
                               '[remote "origin"]\n url = ' + url + '\n', encoding="utf-8")
        return github_data.detect(self.root)

    def test_only_literal_github_origin(self):
        with patch("subprocess.run", side_effect=AssertionError("must not execute git")):
            for version in ("https://github.com/example/project.git", '"git@github.com:example/project"',
                            "ssh://git@github.com:22/example/project.git", "https://github.com/example/project/"):
                self.assertEqual(self.origin(version), REPO)
            for value in ("https://github.com.example.org/example/project", "https://user@github.com/example/project",
                          "https://github.com/example/..", "https://github.com/example/project?foo",
                          "https://github.com/example/project.git\nurl=git@github.com:other/project",
                          "file:///a", "ext::command", "git@github.com:example/project/other"):
                self.assertEqual(self.origin(value), "")

    def test_never_follow_config_symlinks_or_worktree_pointers(self):
        self.origin("git@github.com:example/project")
        elsewhere = self.config.rename(self.root / "external")
        self.config.symlink_to(elsewhere)
        self.assertEqual(github_data.detect(self.root), "")
        self.config.unlink()
        self.config.parent.rmdir()
        self.config.parent.write_text("gitdir: external", encoding="utf-8")
        self.assertEqual(github_data.detect(self.root), "")


class GitHubTrafficTests(unittest.TestCase):
    def test_scope_and_authorization_precede_traffic_access(self):
        with patch.object(github_data, "_api") as get:
            for scope in ("", "owner/..", "owner/wrong?x", "--hostname/x", "path/to/other", "owner/%2e%2e"):
                with self.assertRaises(PermissionError):
                    github_data.report(scope, DAY)
            get.assert_not_called()
            for change in ({"fork": True}, {"full_name": "other/project"}, {"permissions": {"pull": True}},
                           {"permissions": None}, {"permissions": {"push": 1}}):
                get.reset_mock()
                get.return_value = dict(META, **change)
                with self.assertRaises(OSError) as caught:
                    github_data.report(REPO, DAY)
                self.assertIs(type(caught.exception), PermissionError if change.get("permissions") else OSError)
                get.assert_called_once_with("repos/" + REPO, metadata=True)

    def test_creation_and_end_dates_no_totals_or_assumed_zeros(self):
        views = dict(count=999, uniques=800, views=[
            dict(timestamp="2026-12-13T00:00:00Z", count=0, uniques=0),
            dict(timestamp="2026-12-14T00:00:00Z", count=10, uniques=6),
            dict(timestamp="2026-12-16T00:00:00Z", count=0, uniques=0),
            dict(timestamp="2026-12-17T00:00:00Z", count=21, uniques=18),
        ])
        clones = dict(clones=[
            dict(timestamp="2026-12-14T00:00:00Z", count=7, uniques=4),
            dict(timestamp="2026-12-15T00:00:00Z", count=1),
        ])
        responses = [subprocess.CompletedProcess([], 0, json.dumps(obj).encode(), b"") for obj in (META, views, clones)]
        with patch.object(github_data, "_binary", return_value="/usr/bin/gh"), \
                patch("subprocess.run", side_effect=responses) as run, \
                patch.dict(os.environ, GH_HOST="somewhere.invalid", GH_DEBUG="api", GIT_DIR="."):
            self.assertEqual(github_data.report(REPO, DAY), [
                dict(date="2026-12-14", metrics=dict(views=10, visitors=6, clones=7, cloners=4)),
                dict(date="2026-12-15", metrics=dict(clones=1)),
                dict(date="2026-12-16", metrics=dict(views=0, visitors=0)),
            ])
        for call, suffix in zip(run.call_args_list, ("", "/traffic/views?per=day", "/traffic/clones?per=day")):
            command = call.args[0]
            self.assertIn("repos/example/project" + suffix, command)
            self.assertEqual(command[command.index("--hostname")+1], "github.com")
            self.assertEqual(command[command.index("--method")+1], "GET")
            self.assertEqual(call.kwargs["cwd"], "/")
            self.assertFalse({"GH_HOST", "GIT_DIR", "GH_DEBUG"} & call.kwargs["env"].keys())

    def test_empty_ambiguous_or_malformed_daily_rows(self):
        with patch.object(github_data, "_api", side_effect=[META, {"views": []}, {"clones": []}]):
            self.assertEqual(github_data.report(REPO, DAY), [])
        entry = dict(timestamp="2026-12-14T00:00:00Z", count=1)
        for rows in ([entry, entry], [dict(entry, timestamp="2026-12-14T01:00:00Z")],
                     [dict(entry, count=-1)], [dict(entry, count=True)], [dict(entry, count=1.5)]):
            with patch.object(github_data, "_api", side_effect=[META, {"views": rows}]):
                with self.assertRaises(OSError):
                    github_data.report(REPO, DAY)

    def test_access_errors_separate_from_transient_errors_without_leaking_stderr(self):
        with patch.object(github_data, "_binary", return_value="/usr/bin/gh"), patch("subprocess.run") as run:
            for message, kind in ((b"HTTP 403", PermissionError), (b"HTTP 404", OSError),
                                  (b"gh auth login", PermissionError), (b"rate limit (HTTP 403)", OSError),
                                  (b"network error", OSError)):
                run.return_value = subprocess.CompletedProcess([], 1, b"", message + b" private details")
                with self.assertRaises(kind) as caught:
                    github_data.report(REPO, DAY)
                self.assertIs(type(caught.exception), kind)
                self.assertNotIn("private details", str(caught.exception))


class GitHubReleaseTests(unittest.TestCase):
    release = dict(tag_name="v1.0.0", html_url="https://github.com/Example/project/releases/tag/v1.0.0",
                   draft=False, prerelease=False, valid=True, packages=1, downloads=0)

    def test_distinguishes_zero_downloads_from_absent_or_unverified_releases(self):
        with patch.object(github_data, "_api") as get:
            with self.assertRaises(PermissionError):
                github_data.latest_package("owner/..")
            get.assert_not_called()
            get.return_value = self.release
            self.assertEqual(github_data.latest_package(REPO), ("v1.0.0", 0))
            get.assert_called_once_with(f"repos/{REPO}/releases/latest", release=True)
            for value in ({}, dict(self.release, packages=0, downloads=None)):
                get.return_value = value
                self.assertIsNone(github_data.latest_package(REPO))
            for change in (dict(draft=True), dict(prerelease=True), dict(valid=False), dict(packages=True),
                           dict(downloads=True), dict(downloads=-1), dict(downloads=1.5), dict(tag_name="../x"),
                           dict(html_url="https://github.com/other/project/releases/tag/v1.0.0")):
                get.return_value = dict(self.release, **change)
                with self.assertRaises(OSError):
                    github_data.latest_package(REPO)

    @unittest.skipUnless(Path("/usr/bin/jq").is_file(), "optional offline jq for the gh reducer")
    def test_only_uploaded_packages_no_source_or_untyped_archives(self):
        release = dict(self.release, zipball_url="https://example.invalid/source.zip", assets=[
            dict(name="project-skill-v1.0.0.zip", state="uploaded", download_count=4),
            dict(name="project.dmg", state="uploaded", download_count=2),
            dict(name="project-windows.zip", state="starter", download_count=100),
            dict(name="project-1.0.0.zip", state="uploaded", download_count=100),
            dict(name="project-src-linux.zip", state="uploaded", download_count=100),
            dict(name="project.sha256", state="uploaded", download_count=100),
        ])

        def reduce_release():
            data = subprocess.check_output(["/usr/bin/jq", github_data._RELEASE], input=json.dumps(release).encode())
            self.assertNotIn(b"project-skill", data)
            return json.loads(data)

        self.assertEqual(reduce_release(), dict(self.release, packages=2, downloads=6))
        release["assets"][0].pop("download_count")
        self.assertFalse(reduce_release()["valid"])

    def test_no_visible_release_is_not_an_auth_prompt(self):
        with patch.object(github_data, "_binary", return_value="/usr/bin/gh"), patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 1, b"", b"HTTP 404")
            self.assertIsNone(github_data.latest_package(REPO))
            cmd = run.call_args.args[0]
            self.assertIn(github_data._RELEASE, cmd)
            self.assertEqual(cmd[cmd.index("--method")+1], "GET")
            self.assertEqual(cmd[cmd.index("--hostname")+1], "github.com")
