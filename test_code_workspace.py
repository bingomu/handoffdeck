"""Only throwaway projects; no Codex, working repos, credentials or network."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import code_workspace as workspace


@unittest.skipUnless(hasattr(os, "fwalk"), "POSIX source sandbox")
class CodeWorkspaceTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.root = self.home / "应用 test"
        self.folder = self.home / "job"
        self.root.mkdir()
        self.main = self.root / "main.py"
        self.main.write_bytes(b"def answer():\r\n    return 0\r\n")

    def git(self, *args):
        env = dict(PATH=os.environ["PATH"], HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args],
                                       cwd=self.root, env=env)

    def test_native_tree_is_private_and_only_reviewed_changes_are_written(self):
        self.main.chmod(0o750)
        original = self.main.read_bytes()
        source = workspace.prepare(self.root, self.folder)
        self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(workspace.changes(self.folder), "")
        self.assertEqual(workspace.apply(self.root, self.folder, ""), [])
        (source / "main.py").write_text("def answer():\n    return 42")
        (source / "tests").mkdir()
        (source / "tests/test_结果.py").write_text("from main import answer\nassert answer() == 42\n")
        (source / "__pycache__").mkdir()
        (source / "__pycache__/tmp.pyc").write_bytes(b"\x00")
        reviewed = workspace.changes(self.folder)
        self.assertIn("+    return 42", reviewed)
        self.assertIn("-    return 0", reviewed)
        self.assertIn("+++ b/tests/test_结果.py", reviewed)
        self.assertEqual(self.main.read_bytes(), original)
        self.assertFalse((self.root / "tests").exists())
        self.assertEqual(workspace.apply(self.root, self.folder, reviewed), ["main.py", "tests/test_结果.py"])
        self.assertEqual((self.folder / "backup/main.py").read_bytes(), original)
        self.assertEqual(self.main.stat().st_mode & 0o777, 0o750)
        self.assertEqual(self.main.read_bytes(), (source / "main.py").read_bytes())
        self.assertFalse((self.root / "__pycache__").exists())
        with self.assertRaises(workspace.WorkspaceError):
            workspace.apply(self.root, self.folder, reviewed)

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_tracked_source_uses_current_bytes_without_changing_index_or_untracked_files(self):
        self.git("init", "-q")
        (self.root / "ignored.txt").write_text("not source")
        self.git("add", "main.py", "ignored.txt")
        index = self.git("ls-files", "-s")
        self.main.write_text("# local edit\nprint(1)\n")
        private = self.root / "extra.py"
        private.write_text("untracked\n")
        source = workspace.prepare(self.root, self.folder)
        self.assertEqual(list(source.iterdir()), [source / "main.py"])
        self.assertEqual((source / "main.py").read_bytes(), self.main.read_bytes())
        (source / "main.py").write_text("# local edit\nprint(2)\n")
        (source / "extra.py").write_text("candidate\n")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.apply(self.root, self.folder, workspace.changes(self.folder))
        self.assertEqual(private.read_text(), "untracked\n")
        self.assertEqual(self.main.read_text(), "# local edit\nprint(1)\n")
        (source / "extra.py").unlink()
        workspace.apply(self.root, self.folder, workspace.changes(self.folder))
        self.assertEqual(self.main.read_text(), "# local edit\nprint(2)\n")
        self.assertEqual(self.git("ls-files", "-s"), index)

    def test_scoped_snapshot_omits_private_files_caches_links_and_embedded_keys(self):
        for name in ("keys.env", ".codex/hooks.py", ".github/workflows/test.py", ".gitignore",
                     ".handoffdeck/a.js", ".agents/launch.py", "raw_notes.py.bak", "credentials.ts",
                     "work/local/test.ts", "src/vendor/hidden.js", "notes/private.json", "dist/index.js",
                     "src/data/history.js", "sources/.relayboard/test.js", "private.js", "AGENTS.md",
                     "app/token.ts", "src/uploads/resume.html", "package-lock.json"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("excluded")
        (self.root / "src/helper.py").write_text("API_KEY = 'sample-not-a-key'\n")
        (self.root / "src/hero.py").write_bytes(b"do not parse \x00")
        outside = self.home / "outside.py"
        outside.write_text("print(0)")
        (self.root / "soft.py").symlink_to(outside)
        os.link(outside, self.root / "hard.py")
        (self.root / "js").symlink_to(self.home, target_is_directory=True)
        (self.root / "src/helper.ts").write_text("export const test = 1;")
        source = workspace.prepare(self.root, self.folder)
        for folder in (source, self.folder / "backup"):
            self.assertEqual({str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()},
                             {"main.py", "src/helper.ts"})

    def test_changed_test_invalidates_project_even_for_read_only_acceptance(self):
        test = self.root / "tests" / "test.py"
        test.parent.mkdir()
        test.write_text("assert True")
        workspace.prepare(self.root, self.folder)
        test.write_text("assert False")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.verify(self.root, self.folder)
        with self.assertRaises(workspace.WorkspaceError):
            workspace.apply(self.root, self.folder, "")

    def test_source_and_destination_links_are_not_followed(self):
        source = workspace.prepare(self.root, self.folder)
        outside = self.home / "elsewhere"
        outside.mkdir()
        (source / "external.py").symlink_to(self.main)
        with self.assertRaises(workspace.WorkspaceError):
            workspace.changes(self.folder)
        (source / "external.py").unlink()
        (source / "tests").mkdir()
        (source / "tests/random.py").write_text("assert True")
        (self.root / "tests").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(workspace.WorkspaceError):
            workspace.apply(self.root, self.folder, workspace.changes(self.folder))
        self.assertFalse(list(outside.iterdir()))

    def test_reject_changed_draft_wrong_project_and_tampered_backup(self):
        source = workspace.prepare(self.root, self.folder)
        path = source / "main.py"
        path.write_text("print(1)")
        reviewed = workspace.changes(self.folder)
        other = self.home / "other"
        shutil.copytree(self.root, other)
        with self.assertRaises(workspace.WorkspaceError):
            workspace.apply(other, self.folder, reviewed)
        path.write_text("print(2)")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.apply(self.root, self.folder, reviewed)
        (self.folder / "backup/main.py").write_text("replaced")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.changes(self.folder)
        self.assertEqual(self.main.read_bytes(), (other / "main.py").read_bytes())

    def test_reject_delete_truncation_unreviewable_or_sensitive_writes(self):
        source = workspace.prepare(self.root, self.folder)
        path = source / "main.py"
        path.unlink()
        with self.assertRaises(workspace.WorkspaceError):
            workspace.changes(self.folder)
        for text in ("", "x" * 60000, "secret = 'not-real'", "a\x00b"):
            path.write_text(text)
            with self.assertRaises(workspace.WorkspaceError):
                workspace.changes(self.folder)
        path.write_text("print(0)")
        (source / ".codex").mkdir()
        with self.assertRaises(workspace.WorkspaceError):
            workspace.changes(self.folder)

    def test_late_collision_preserves_outside_edits_and_restores_prior_files(self):
        other = self.root / "other.py"
        other.write_text("previous")
        original = self.main.read_bytes()
        source = workspace.prepare(self.root, self.folder)
        for name in ("main.py", "other.py", "added.py"):
            (source / name).write_text("print(2)")
        put = workspace._put

        def collide(fd, name, expected, replacement):
            if name == "other.py":
                other.write_text("user edit")
            put(fd, name, expected, replacement)

        with patch.object(workspace, "_put", collide), self.assertRaises(workspace.WorkspaceError):
            workspace.apply(self.root, self.folder, workspace.changes(self.folder))
        self.assertEqual(self.main.read_bytes(), original)
        self.assertEqual(other.read_text(), "user edit")
        self.assertFalse((self.root / "added.py").exists())

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_cleanup_retains_recovery_and_next_job_can_test_previously_added_sources(self):
        self.git("init", "-q")
        (self.root / "library.py").write_text("x = 1")
        self.git("add", "main.py", "library.py")
        source = workspace.prepare(self.root, self.folder)
        original = self.main.read_bytes()
        (source / "main.py").write_text("print(42)")
        (source / "test_new.py").write_text("assert True\n")
        changed = workspace.apply(self.root, self.folder, workspace.changes(self.folder))
        with self.assertRaises(workspace.WorkspaceError):
            workspace.cleanup(self.folder, [])
        self.assertEqual((self.folder / "backup/main.py").read_bytes(), original)
        workspace.cleanup(self.folder, changed)
        self.assertFalse(source.exists())
        self.assertEqual(list((self.folder / "backup").iterdir()), [self.folder / "backup/main.py"])
        (self.root / "unrelated.py").write_text("other = 1")
        second = workspace.prepare(self.root, self.home / "job2")
        self.assertTrue((second / "test_new.py").exists())
        self.assertFalse((second / "unrelated.py").exists())
        (self.root / "test_new.py").write_text("untracked = True")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.verify(self.root, self.home / "job2")
        third = workspace.prepare(self.root, self.home / "job3")
        self.assertFalse((third / "test_new.py").exists())
        self.assertNotIn(b"test_new.py", self.git("ls-files"))

    def test_cancel_retains_project_and_unrelated_directories_and_never_traverses_links(self):
        source = workspace.prepare(self.root, self.folder)
        (source / "malicious").symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(workspace.WorkspaceError):
            workspace.cleanup(self.root, [])
        workspace.cleanup(self.folder, [])
        self.assertTrue(self.main.is_file())
        self.assertFalse(self.folder.exists())
        workspace.cleanup(self.folder, [])
        with patch("os.fchmod", side_effect=OSError), self.assertRaises(workspace.WorkspaceError):
            workspace.prepare(self.root, self.folder)
        workspace.cleanup(self.folder, [])
        self.assertFalse(self.folder.exists())

    def test_cannot_write_or_follow_a_nested_project(self):
        source = workspace.prepare(self.root, self.folder)
        nested = self.root / "src"
        (nested / ".git").mkdir(parents=True)
        (source / "src").mkdir()
        (source / "src/module.py").write_text("pass")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.apply(self.root, self.folder, workspace.changes(self.folder))
        self.assertFalse((nested / "module.py").exists())

    def test_interrupted_write_preserves_original_for_recovery(self):
        source = workspace.prepare(self.root, self.folder)
        original = self.main.read_bytes()
        (source / "main.py").write_text("print(42)")
        with patch.object(workspace, "_put", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            workspace.apply(self.root, self.folder, workspace.changes(self.folder))
        with self.assertRaises(workspace.WorkspaceError):
            workspace.cleanup(self.folder, [])
        self.assertEqual((self.folder / "backup/main.py").read_bytes(), original)

    def test_fresh_review_omits_cached_code_and_disposes_copy_even_on_interruption(self):
        source = workspace.prepare(self.root, self.folder)
        (source / "main.py").write_text("print(42)")
        (source / "__pycache__").mkdir()
        (source / "__pycache__/cached.pyc").write_bytes(b"cached")
        (source / "node_modules").mkdir()
        (source / "node_modules/helper.js").write_text("fake")
        diff = workspace.changes(self.folder)
        with workspace.review_copy(self.folder, diff) as copy:
            self.assertEqual(list(copy.iterdir()), [copy / "main.py"])
            self.assertEqual((copy / "main.py").read_text(), "print(42)")
        self.assertFalse(copy.exists())
        with self.assertRaises(KeyboardInterrupt):
            with workspace.review_copy(self.folder) as copy:
                raise KeyboardInterrupt
        self.assertFalse(copy.exists())
        with self.assertRaises(workspace.WorkspaceError):
            with workspace.review_copy(self.folder) as copy:
                (copy / "main.py").write_text("print(99)")
        self.assertFalse(copy.exists())
        self.assertEqual((source / "main.py").read_text(), "print(42)")
        (source / "main.py").write_text("print(2)")
        with self.assertRaises(workspace.WorkspaceError):
            with workspace.review_copy(self.folder, diff):
                self.fail("must not begin review of new bytes")
