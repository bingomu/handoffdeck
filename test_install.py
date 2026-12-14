"""Check the contents and boundaries of a project-scoped Skill install."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from board import ASSETS
from scripts.install_skill import install


class InstallTest(unittest.TestCase):
    def test_standalone_skill_keeps_project_files(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "项目 A"
            project.mkdir()
            instructions = project / "AGENTS.md"
            instructions.write_text("Existing instructions", encoding="utf-8")
            skill = install(project)
            self.assertEqual(skill, project.resolve() / ".agents" / "skills" / "handoffdeck")
            self.assertIn("name: handoffdeck\n", (skill / "SKILL.md").read_text(encoding="utf-8"))
            self.assertIn("$handoffdeck ", (skill / "agents/openai.yaml").read_text(encoding="utf-8"))
            files = {p.relative_to(skill).as_posix() for p in skill.rglob("*") if p.is_file()}
            expected = {"SKILL.md", "agents/openai.yaml", "LICENSE", "board.py", "scripts/launch.py"}
            self.assertEqual(files, expected | {"web/" + name for name in ASSETS})
            self.assertFalse((project / ".handoffdeck").exists())
            run = [sys.executable, "-B", str(skill / "board.py"), "--project", str(project)]
            subprocess.check_output([*run, "init"])
            self.assertEqual(json.loads(subprocess.check_output([*run, "list"])), [])
            self.assertFalse((skill / ".handoffdeck").exists())
            (skill / "SKILL.md").write_text("Local changes", encoding="utf-8")
            with self.assertRaises(ValueError):
                install(project)
            self.assertEqual((skill / "SKILL.md").read_text(encoding="utf-8"), "Local changes")
            self.assertEqual(instructions.read_text(encoding="utf-8"), "Existing instructions")

    def test_no_redirect_through_existing_agents_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            other = project / "other"
            other.mkdir()
            try:
                (project / ".agents").symlink_to(other, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Cannot create a symlink")
            with self.assertRaises(ValueError):
                install(project)
            self.assertFalse((other / "skills").exists())
