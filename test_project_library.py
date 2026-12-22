"""Version and output access is local, scoped by board and rechecked per action."""
from contextlib import closing
import json
import os
import shutil
import subprocess
from unittest import skipUnless
from unittest.mock import patch

from board import Board, Problem
from scripts.hub import Hub
from scripts import project_library as library
from test_board import BoardFixture


class LibraryTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a = self.a.resolve()
        self.b = self.b.resolve()
        self.a.mkdir()
        self.b.mkdir()
        patcher = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "hub"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.uid = Board(self.a).init()["instance"]
        self.board = Board(self.a, self.uid)

    def file(self, relative, contents=""):
        file = self.a / relative
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(contents, encoding="utf-8")
        return file

    def request(self, **data):
        return library.request(self.board, data)

    def test_metadata_only_no_git_or_database_migration(self):
        self.file("package.json", '{"version":"1.2.3-rc.1","private":true}')
        self.file("pyproject.toml", '[tool.other]\nversion = "1.0"\n[project]\nname = "x"\nversion = "4.1.0"')
        self.file("ios/Info.plist", "<broken")
        self.file("dist/app.js")
        self.file("outputs/test.pdf", "do not return this text")
        self.file("outputs/logo.jpg")
        self.file("docs/notes/index.html")
        self.file("演示.mp4")
        self.file("build/Launch.app/Contents/info.txt")
        for path in ("src/home.jpg", "dist/.env.md", "outputs/.hidden/test.html", "build/link.command",
                     "dist/node_modules/docs/dependency.png", "dist/cache/screenshot.png", "docs/密码.txt",
                     "docs/other/.git/config", "docs/other/confidential.pdf", "docs/other/other.txt",
                     "outputs/customer-data.txt", "outputs/创作档案.pdf", "outputs/商业分析.pdf",
                     "docs/private/notes.md", "outputs/file.token.txt", "docs/README.md.bak"):
            self.file(path)
        other = self.file("../项目 B/other.pdf")
        (self.a / "outputs/file.pdf").symlink_to(other)
        (self.a / "outputs/links").symlink_to(self.b, target_is_directory=True)
        os.link(other, self.a / "outputs/hard.pdf")
        (self.a / "VERSION").symlink_to(self.file("../项目 B/VERSION", "3.0.0"))
        result = self.request()
        self.assertEqual(result["manifests"], [dict(name="1.2.3-rc.1", path="package.json"),
                                               dict(name="4.1.0", path="pyproject.toml")])
        self.assertEqual(result["head"], "")
        self.assertEqual(result["firstCommit"], "")
        self.assertEqual(result["tags"], [])
        self.assertCountEqual([f["kind"] for f in result["files"]], ("media", "package", "design", "web", "document"))
        self.assertNotIn("do not return", json.dumps(result))
        self.assertNotIn(str(self.a.parent), json.dumps(result))
        with closing(self.board.connect()) as db:
            self.assertFalse(self.board._has_workspace(db))
        with patch.object(library, "MAX_FILES", 1):
            self.assertTrue(self.request()["partial"])

    def test_version_headings_preserve_order_without_body_text_or_implicit_release(self):
        self.file("desktop/package.json", '{"version":"0.25.0-demo.1"}')
        readme = self.file("README.md", "# Game\n\n## Local v0.35.0\nBody 0.26.0 and private text\n"
                          "```\n## v9.9.9\n```\n## v0.35.0\n## v0.33.0\n## v0.34.0\n"
                          "### 127.0.0.1\n## v1.5.0 to v1.6.0\n## token: v5.6.7\n")
        result = self.request()
        self.assertEqual(result["manifests"], [dict(name="0.25.0-demo.1", path="desktop/package.json")])
        self.assertEqual(result["changelog"], [
            dict(name="v0.35.0", path="README.md", line=3),
            dict(name="v0.33.0", path="README.md", line=9),
            dict(name="v0.34.0", path="README.md", line=10)])
        self.assertNotIn("private text", json.dumps(result))
        self.assertFalse(result["milestones"])
        self.assertFalse(result["tags"])
        self.file("CHANGELOG.md", "# Notebook 0.26.19 · heading\n## [0.26.17] - date\n")
        self.assertEqual(self.request()["changelog"][0], dict(name="0.26.19", path="CHANGELOG.md", line=1))
        (self.a / "CHANGELOG.md").unlink()
        readme.write_text("A game uses 0.2.0\n")
        self.file("review-site/RELEASE.md", "## 1.5.1 · website only")
        self.assertEqual(self.request()["changelog"], [dict(name="1.5.1", path="review-site/RELEASE.md", line=1)])

    def test_milestone_is_a_snapshot_and_cross_instance_or_stale_writes_fail(self):
        output = self.file("releases/test.zip")
        fid = self.request()["files"][0]["id"]
        data = dict(action="add", name="RC1", stage="candidate", summary="可供复核", date="2024-04-20",
                    version=0, files=[fid])
        for invalid in (dict(date="2024-02-30"), dict(date="2999-04-20"), dict(version=False),
                        dict(stage="dev"), dict(files=[fid, fid]), dict(name="    "), dict(files=["root"]),
                        dict(summary="x"*801), dict(path="notes.md"), dict(summary="token: test")):
            with self.assertRaises(Problem):
                library.request(self.board, {**data, **invalid})
        saved = self.request(**data)
        with self.assertRaises(Problem) as conflict:
            self.request(**data)
        self.assertEqual(conflict.exception.status, 409)
        self.assertEqual(saved["version"], 1)
        with self.assertRaises(Problem):
            library.request(Board(self.a, "wrong-instance"), data)
        output.write_text("new")
        with self.assertRaises(Problem):
            self.request(**{**data, "version": 1})
        self.request(**{**data, "name": "Baseline", "date": "2024-04-10", "version": 1, "files": []})
        after = self.request()
        self.assertEqual([m["name"] for m in after["milestones"]], ["RC1", "Baseline"])
        self.assertEqual(after["milestones"][0]["files"], [dict(id=fid, path="releases/test.zip")])
        self.assertNotEqual(after["files"][0]["id"], fid)
        self.assertEqual(after["milestones"][0]["commit"], "")

    def test_reveal_chooses_an_indexed_file_never_opens_a_document_or_launches_an_app(self):
        app = self.file("build/NotSafe.app/Contents/note.md").parents[1]
        with patch.object(library.sys, "platform", "darwin"), patch.object(library.subprocess, "run") as run:
            fid = self.request()["files"][0]["id"]
            self.request(action="reveal", id=fid)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "-R", str(app)])
            self.request(action="reveal", id="root")
            self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "-R", str(self.a)])
            app.rename(self.b / "moved")
            app.symlink_to(self.b / "moved", target_is_directory=True)
            for selected in (fid, str(self.b), "../项目 B", [], "-a"):
                with self.assertRaises(Problem):
                    self.request(action="reveal", id=selected)
            self.assertEqual(run.call_count, 2)

    def test_output_registry_is_scoped_prefix_only_and_revoked_on_disconnect(self):
        self.file("../项目 B/outputs/MyApp-1.0.dmg")
        self.file("../项目 B/outputs/MyApp-1.0-private.zip")
        self.file("../项目 B/outputs/OtherApp-1.0.dmg")
        self.file("../项目 B/outputs/MyApp-data/sample.pdf")
        hub = Hub()
        dirs = [dict(path=str(self.b / "outputs"), prefixes=["MyApp-"])]
        with self.assertRaises(Problem):
            library.bind_outputs(hub, self.board, dirs)
        hub.remember(self.board, self.board.info())
        with self.assertRaises(Problem):
            library.bind_outputs(hub, self.board, [dict(path=str(self.b), prefixes=["MyApp-"])])
        with self.assertRaises(Problem):
            self.request(action="bind", dirs=dirs)
        library.bind_outputs(hub, self.board, dirs)
        self.assertEqual([f["path"] for f in self.request()["files"]], ["@outputs-1/MyApp-1.0.dmg"])
        self.file("../项目 B/outputs/MyApp-项目商业分析报告.pdf")
        self.file("../项目 B/outputs/MyApp-项目商业分析报告-财务.pdf")
        self.file("../项目 B/outputs/OtherApp-项目商业分析报告.pdf")
        self.assertEqual({f["name"] for f in self.request()["files"]},
                         {"MyApp-1.0.dmg", "MyApp-项目商业分析报告.pdf"})
        hub.disconnect(self.uid)
        hub.remember(self.board, self.board.info())
        self.assertFalse(self.request()["files"])

    @skipUnless(shutil.which("git"), "git unavailable")
    def test_git_history_distinguishes_commits_tags_and_human_milestones(self):
        def git(*args):
            command = ["git", "-C", str(self.a), "-c", "user.name=Test", "-c", "user.email=test@example.org",
                       "-c", "core.hooksPath="+os.devnull, "-c", "commit.gpgSign=false", *args]
            env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
            return subprocess.check_output(command, env=env, stderr=subprocess.PIPE, text=True).strip()
        git("init", "-q")
        git("commit", "--allow-empty", "-m", "first")
        git("tag", "v1")
        git("tag", "-a", "v1-annotated", "-m", "signed off locally")
        first = git("rev-parse", "HEAD")
        git("commit", "--allow-empty", "-m", "next")
        result = self.request()
        self.assertEqual(result["tagCount"], 2)
        self.assertEqual(result["head"], git("rev-parse", "HEAD"))
        self.assertEqual(result["firstCommit"], result["tags"][0]["date"])
        self.assertEqual([t["commit"] for t in result["tags"]], [first, first])
        self.assertEqual(result["milestones"], [])
        saved = self.request(action="add", name="v1-annotated", stage="local", date=result["firstCommit"], version=0)
        self.assertEqual(saved["milestones"][0]["commit"], first)
        self.assertEqual(result["head"], git("rev-parse", "HEAD"))

    def test_library_route_requires_same_origin(self):
        self.file("dist/app.apk")
        with self.server() as port:
            self.api(port, "POST", "/api/library", {}, status=403)
            origin = f"http://127.0.0.1:{port}"
            result = self.api(port, "POST", "/api/library", {}, Origin=origin)
            self.assertEqual(result["instance"], self.uid)
            self.assertEqual(result["files"][0]["name"], "app.apk")
