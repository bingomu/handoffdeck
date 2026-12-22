"""Read-only name lookup in isolated development roots."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from board import Board, Problem
from scripts.discovery import discover, parse_query, suggestions


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "Projects"
        self.root.mkdir()
        search = patch.dict(os.environ, HANDOFFDECK_SEARCH_ROOTS=str(self.root))
        search.start()
        self.addCleanup(search.stop)

    def project(self, folder, marker=".git", contents=""):
        path = (self.root / folder).resolve()
        path.mkdir(parents=True)
        (path / marker).write_text(contents, encoding="utf-8")
        return path

    def test_parse_names_and_reject_ambiguous_inputs(self):
        self.assertEqual(parse_query("帮我接入 山野、Paper Plane，ＷＡＬＫ，walk\n- 记事"),
                         ["山野", "Paper Plane", "ＷＡＬＫ", "记事"])
        self.assertEqual(parse_query("Please connect Red and Blue to HandoffDeck"), ["Red", "Blue"])
        self.assertEqual(parse_query("把 项目A和项目B 加入接力板"), ["项目A", "项目B"])
        self.assertEqual(parse_query("接力板"), ["接力板"])
        for query in (False, ["x"], "x\0y", "x" * 121, ",".join(str(n) for n in range(25))):
            with self.assertRaises(Problem) as raised:
                discover(query, [])
            self.assertEqual(raised.exception.body["code"], "invalid_query")

    def test_aliases_from_codex_and_manifests_are_bounded_and_read_only(self):
        code = self.project("2025-05-10/gen/outputs/build-one", "README.md", "# 山野手记\r\n秘密正文")
        self.project("2025-05-10/gen/work/山野手记")
        package = self.project("Projects/prototype", "package.json",
                               '{"title":"记词","name":"@local/short-word","private":"秘密字段"}')
        self.project("large", "README.md", " " * 4096 + "\n# 隐藏标题")
        self.project("malformed", "package.json", "{")
        result = discover("请接入 山野手记、记词、隐藏标题、秘密正文、未知", [])
        self.assertEqual([p["path"] for p in result["candidates"]], [str(code), str(package)])
        self.assertEqual(result["unmatched"], ["隐藏标题", "秘密正文", "未知"])
        self.assertFalse(any(p["connected"] or p["has_board"] for p in result["candidates"]))
        self.assertNotIn("秘密字段", json.dumps(result, ensure_ascii=False))
        self.assertEqual(list(package.iterdir()), [package / "package.json"])
        self.assertEqual(discover("short word", [])["candidates"][0]["path"], str(package))

    def test_registered_project_and_old_board_are_distinct_same_name_results(self):
        board = Board(self.root / "existing")
        board.init("同名")
        board.add_note(dict(body="笔记正文"))
        old = board.folder.rename(board.folder.with_name(".relayboard"))
        before = (old / "tasks.sqlite3").read_bytes()
        checkout = self.project("worktrees/id/同名")
        existing = self.project("active/同名")
        registry = [dict(project="同名", path=str(existing))]
        results = discover("同名", registry)["candidates"]
        self.assertEqual([p["path"] for p in results], [str(existing), str(old.parent), str(checkout)])
        self.assertTrue(results[0]["connected"])
        self.assertTrue(results[1]["has_board"])
        self.assertFalse(results[1]["connected"])
        self.assertFalse(results[2]["has_board"])
        self.assertEqual(before, (old / "tasks.sqlite3").read_bytes())
        self.assertEqual(discover("笔记正文", registry)["candidates"], [])
        self.assertFalse((old.parent / ".handoffdeck").exists())

    def test_no_implicit_scan_or_arbitrary_path_lookup(self):
        private = self.project("../Private", "README.md", "# 外部产品")
        for folder in ("node_modules", ".hidden", "build", "应用备份", "archive", "deep/a/b/c"):
            self.project(folder + "/外部产品")
        with patch("scripts.discovery.os.scandir", side_effect=AssertionError):
            self.assertEqual(discover("", [])["candidates"], [])
        self.assertEqual(discover(str(private), [])["candidates"], [])
        self.assertEqual(discover("外部产品", [])["candidates"], [])
        with patch.dict(os.environ, HANDOFFDECK_SEARCH_ROOTS="."):
            with self.assertRaises(Problem) as raised:
                discover("外部产品", [])
            self.assertEqual(raised.exception.body["code"], "invalid_search_roots")
        with patch.dict(os.environ, HANDOFFDECK_SEARCH_ROOTS=os.pathsep.join(map(str, [self.root, private]))):
            self.assertEqual(discover("外部产品", [])["candidates"][0]["path"], str(private))

    def test_symlinked_projects_and_manifests_are_ignored(self):
        private = self.project("../outside", "README.md", "# 外部资料")
        try:
            (self.root / "外部目录").symlink_to(private, target_is_directory=True)
            (self.project("repo") / "README.md").symlink_to(private / "README.md")
        except OSError:
            self.skipTest("No symlink support")
        self.assertEqual(discover("外部资料、外部目录", [])["candidates"], [])

    def test_suggestions_exclude_linked_boards_and_non_source_material(self):
        linked = self.project("source/Mountain Notes", "package.json")
        self.project("worktrees/ab12/mountain-notes", "package.json")
        self.project("other/山野手记", "Package.swift")
        self.project("2025-05-01/chat/outputs/report", "index.html")
        self.project("reference", "README.md", "# Private report")
        self.project("archive-documents", "README.md")
        (self.project("manual") / "README.md").write_text("# Notes")
        for path in ("third_party/Fork", "vendor/dependency", "sample-app", "截图交付", "Project-backup"):
            self.project(path, "package.json")
        Board(self.root / "sample-board").init(demo=True)
        copy = Board(self.root / "another")
        duplicate = copy.init("Renamed")
        registry = [dict(path=str(linked), project="山野手记", instance=duplicate["instance"])]
        source = self.project("2025-05-01/chat/outputs/engine")
        (source / "src").mkdir()
        legacy = Board(self.root / "Notebook")
        legacy.init("记事本")
        legacy.add_note(dict(body="PRIVATE"))
        folder = legacy.folder.rename(legacy.folder.with_name(".relayboard"))
        before = (folder / "tasks.sqlite3").read_bytes()
        result = suggestions(registry)
        by_name = {item["name"]: item for item in result["candidates"]}
        self.assertEqual(set(by_name), {"engine", "记事本"})
        self.assertFalse(by_name["engine"]["has_board"])
        self.assertTrue(by_name["记事本"]["has_board"])
        self.assertFalse(any(c["connected"] for c in result["candidates"]))
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertFalse(result["truncated"])
        self.assertEqual(result["unmatched"], [])
        self.assertEqual((folder / "tasks.sqlite3").read_bytes(), before)
        self.assertFalse((source / ".handoffdeck").exists())
        self.assertFalse((source / ".relayboard").exists())

    def test_suggestions_group_same_names_and_limit_by_recent_project_count(self):
        for i in range(23):
            path = self.project(f"App-{i:02d}", "Cargo.toml")
            os.utime(path, (1000 + i, 1000 + i))
        extra = self.project("worktrees/a1/app_22", "Package.swift")
        os.utime(extra, (900, 900))
        result = suggestions([])
        groups = {}
        for item in result["candidates"]:
            groups.setdefault(item["matched"], []).append(item["path"])
        self.assertTrue(result["truncated"])
        self.assertEqual(list(groups), [f"App-{i:02d}" for i in range(22, 2, -1)])
        self.assertEqual(groups["App-22"], [str(self.root / "App-22"), str(extra)])
