"""Check the contents and boundaries of a project-scoped Skill install."""
import json
import os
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
            expected = {"SKILL.md", "agents/openai.yaml",
                        "references/decisions.md", "references/project.md", "references/manager.md", "references/business.md", "references/analytics.md", "scripts/install_skill.py", "LICENSE", "board.py",
                        "scripts/continuity.py", "scripts/resume_chat.py", "scripts/launch.py", "scripts/hub.py", "scripts/discovery.py", "scripts/assist.py", "scripts/note_chat.py", "scripts/note_threads.py",
                        "scripts/versions.py", "scripts/diagrams.py", "scripts/architecture.py", "scripts/architecture.html", "scripts/decisions.py", "scripts/choices.py", "scripts/owner_review.py", "scripts/decision_check.py", "scripts/owner_sources.py", "scripts/collaboration.py", "scripts/canvas_review.py", "scripts/activity_history.py", "scripts/history.py", "scripts/usage.py", "scripts/project_library.py", "scripts/version_history.py", "scripts/version_chats.py", "scripts/version_files.py", "scripts/version_sources.py", "scripts/operating_history.py", "scripts/creation.py", "scripts/creation_sources.py", "scripts/creation_review.py", "scripts/creation_daily.py", "scripts/toolbox.py", "scripts/tool_suggestions.py", "scripts/brief.py", "scripts/proposals.py", "scripts/journey.py",
                        "scripts/pulse.py", "scripts/value.py", "scripts/research.py", "scripts/investment.py", "scripts/evidence.py", "scripts/local_usage.py", "docs/metrics.md", "scripts/play.py", "scripts/focus_analysis.py", "scripts/github_data.py",
                        "scripts/focus.py", "scripts/daily.py", "scripts/daily_scope.py", "scripts/chat_shelf.py", "scripts/shelf_review.py", "scripts/dispatch.py", "scripts/relay.py", "scripts/agent.py",
                        "scripts/backlog.py", "scripts/development.py", "scripts/code_workspace.py", "scripts/codex_runner.py", "scripts/focus_time.py"}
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

    def test_personal_install_accepts_a_packaged_skill_and_does_not_replace_it(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            project = home / "Example project"
            project.mkdir()
            skill = install(project)
            env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
            for extra, location in (([], ".agents"), (["--claude"], ".claude")):
                command = [sys.executable, "-I", "-B", str(skill / "scripts/install_skill.py"), "--user", *extra]
                result = subprocess.check_output(command, env=env, cwd=project, text=True)
                installed = home / location / "skills" / "handoffdeck"
                self.assertEqual(Path(result.strip()), installed)
                self.assertEqual((installed / "SKILL.md").read_bytes(), (skill / "SKILL.md").read_bytes())
                (installed / "SKILL.md").write_text("Owner edits", encoding="utf-8")
                self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
                self.assertEqual((installed / "SKILL.md").read_text(encoding="utf-8"), "Owner edits")
            self.assertFalse((home / ".handoffdeck").exists())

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
