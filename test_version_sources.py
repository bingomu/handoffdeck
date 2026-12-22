"""Only synthetic, private checkouts exercise version attribution."""
import json
import os
import shutil
import subprocess
from unittest import skipUnless

from board import Board
from scripts import project_library as library, version_sources as source
from test_board import BoardFixture


class SourceTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a = self.a.resolve()
        self.a.mkdir()
        self.board = Board(self.a)

    def versions(self):
        snap = library._git(self.board)
        children = [p.name for p in self.a.iterdir() if p.is_dir() and library._allowed(p.name)]
        snap.update(changelog=library._changelog(self.a, children), manifests=library._manifests(self.a, children))
        rows = source.collect(self.board, snap)
        self.assertEqual(len(rows), len({x["name"] for x in rows}))
        return {r["name"]: r for r in rows}

    def file(self, name, body):
        path = self.a / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(body)
        return path

    def git(self, *args):
        env = dict(PATH=os.environ["PATH"], GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        return subprocess.check_output(["git", "-C", str(self.a), "-c", "core.hooksPath="+os.devnull,
                                        "-c", "user.name=fixture", "-c", "user.email=test@example.com",
                                        "-c", "commit.gpgSign=false", *args], env=env, text=True).strip()

    def commit(self, text, tag=None):
        self.git("commit", "-q", "--allow-empty", "-m", text)
        if tag:
            self.git("tag", tag)
        return self.git("rev-parse", "HEAD")

    def test_only_local_numbered_sections_and_visible_change_text(self):
        self.file("CHANGELOG.md",
                  "# Release notes\n## [1.2.0] - 2024-04-07\n"
                  "### Added\n- Keyboard support\n### Fixed\n- Context menu crash\n"
                  "### Changed\n- Compact toolbar\n- 密钥 abc\n- 打开 /Users/unknown/info\n"
                  "- 新增 alice@example.test\n- 优化 token=fixture\n"
                  "- 02:50 正式域名 707 项检查全部通过\n- 计划添加外部入口\n"
                  "## 未发布\n- 新增未来功能\n```\n## v4.0.0\n```\n"
                  "## v1.1.0\n- 修复取消弹窗无效\n")
        self.file("Packaging/Info.plist",
                  '<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleShortVersionString</key>'
                  '<string>1.2.0</string></dict></plist>')
        found = self.versions()
        self.assertEqual(set(found), {"v1.2.0", "v1.1.0"})
        row = found["v1.2.0"]
        self.assertEqual(row["date"], "2024-04-07")
        self.assertEqual([c["kind"] for c in row["changes"]], ["added", "fixed", "improved"])
        self.assertIn("Packaging/Info.plist", row["sources"])
        self.assertNotIn("未来", str(found))
        self.assertEqual(found["v1.1.0"]["changes"][0]["source"], "CHANGELOG.md:21")
        self.assertFalse(found["v1.1.0"]["date"])

    def test_separate_prerelease_components_and_refuse_symlinked_sources(self):
        self.file("desktop/package.json", json.dumps({"version":"1.2.3-demo.1"}))
        self.file("desktop/CHANGELOG.md", "## 1.2.3-demo.1\n- 调整窗口布局\n")
        self.file("web/package.json", json.dumps({"version":"1.2.3-demo.1"}))
        self.file("web/CHANGELOG.md", "## 1.2.3-demo.1\n- 增加二维码入口\n")
        self.file("README.md", "## v1.2.3\n修复页面返回。\n## 旧模块\n- 新增另一个功能\n")
        self.b.write_text("## v9.0.0\n- 新增外部记录\n")
        (self.a / "RELEASE.md").symlink_to(self.b)
        found = self.versions()
        self.assertEqual(set(found), {"v1.2.3", "web-v1.2.3-demo.1", "desktop-v1.2.3-demo.1"})
        self.assertNotIn("二维码", str(found["desktop-v1.2.3-demo.1"]))
        self.assertNotIn("另一个功能", str(found))

    @skipUnless(shutil.which("git"), "git unavailable")
    def test_tag_ancestry_includes_side_releases_without_crossing_histories(self):
        self.git("init", "-q")
        baseline = self.commit("feat: import artwork", "v0.1.0")
        self.commit("优化声音效果")
        self.commit("feat: 教程入口", "v0.2.0")
        self.git("checkout", "-q", "--detach", baseline)
        self.commit("fix: 修复地图偏移")
        release = self.commit("feat: 增加地标", "v0.1.1")
        self.commit("同步接力板 0.16.0", "backup/pre-change-v0.16.0")
        found = self.versions()
        self.assertEqual(set(found), {"v0.1.0","v0.1.1","v0.2.0"})
        self.assertEqual(found["v0.1.1"]["commit"], release)
        self.assertEqual([c["text"] for c in found["v0.1.1"]["changes"]], ["增加地标", "修复地图偏移"])
        self.assertEqual([c["text"] for c in found["v0.2.0"]["changes"]], ["教程入口", "优化声音效果"])

    @skipUnless(shutil.which("git"), "git unavailable")
    def test_history_imports_are_not_mistaken_for_release_commits(self):
        self.git("init", "-q")
        text = "# v1.2.0\n- 新增卡片面板\n# v1.1.0\n- 修复按钮闪烁\n"
        self.file("CHANGELOG.md", text)
        self.git("add", "CHANGELOG.md")
        self.commit("Document old versions")
        self.file("CHANGELOG.md", "# v1.3.0\n- 优化加载速度\n" + text)
        self.git("add", "CHANGELOG.md")
        single = self.commit("Improve initial load speed")
        self.commit("增加尚未归档的新项目")
        found = self.versions()
        self.assertFalse(found["v1.1.0"]["commit"])
        self.assertFalse(found["v1.2.0"]["commit"])
        self.assertEqual(found["v1.3.0"]["commit"], single)
        self.assertNotIn("尚未归档", str(found))
