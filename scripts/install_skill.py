#!/usr/bin/env python3
"""Install HandoffDeck in a shared or project-local Agent Skills directory."""
import argparse
import shutil
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(SOURCE))
from board import ASSETS


def install(project, *, claude=False):
    if not project.is_dir() or project.is_symlink():
        raise ValueError("Choose an existing project directory without a symlink.")
    dest = project.resolve()
    for name in (".claude" if claude else ".agents", "skills"):
        dest = dest / name
        if dest.is_symlink():
            raise ValueError(f"Refusing to install through a symlink at {dest}")
        dest.mkdir(exist_ok=True)
    target = dest / "handoffdeck"
    if target.exists() or target.is_symlink():
        raise ValueError(f"Existing skill left untouched at {target}")
    files = ["LICENSE", "SKILL.md",
             "references/decisions.md", "references/project.md", "references/manager.md", "references/business.md", "references/analytics.md", "scripts/install_skill.py", "agents/openai.yaml", "board.py",
             "scripts/continuity.py", "scripts/resume_chat.py", "scripts/launch.py", "scripts/hub.py", "scripts/discovery.py", "scripts/assist.py", "scripts/note_chat.py", "scripts/note_threads.py",
             "scripts/versions.py", "scripts/diagrams.py", "scripts/architecture.py", "scripts/architecture.html", "scripts/decisions.py", "scripts/choices.py", "scripts/owner_review.py", "scripts/decision_check.py", "scripts/owner_sources.py", "scripts/collaboration.py", "scripts/canvas_review.py", "scripts/activity_history.py", "scripts/history.py", "scripts/usage.py", "scripts/project_library.py", "scripts/version_history.py", "scripts/version_chats.py", "scripts/version_files.py", "scripts/version_sources.py", "scripts/operating_history.py", "scripts/creation.py", "scripts/creation_sources.py", "scripts/creation_review.py", "scripts/creation_daily.py", "scripts/toolbox.py", "scripts/tool_suggestions.py", "scripts/brief.py", "scripts/proposals.py", "scripts/journey.py",
             "scripts/focus.py", "scripts/daily.py", "scripts/daily_scope.py", "scripts/chat_shelf.py", "scripts/shelf_review.py", "scripts/dispatch.py", "scripts/relay.py", "scripts/agent.py",
             "scripts/backlog.py", "scripts/development.py", "scripts/code_workspace.py", "scripts/codex_runner.py", "scripts/focus_time.py",
             "scripts/focus_analysis.py", "scripts/github_data.py", "scripts/pulse.py", "scripts/value.py", "scripts/research.py", "scripts/investment.py", "scripts/evidence.py", "scripts/local_usage.py", "docs/metrics.md", "scripts/play.py"]
    files += ["web/" + asset for asset in sorted(ASSETS)]
    target.mkdir()
    try:
        for name in files:
            path = SOURCE / name
            if not path.is_file() or path.resolve() != path:
                raise ValueError(f"Missing or linked source file {name}")
            (target / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(path, target / name)
    except BaseException:
        shutil.rmtree(target)
        raise
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    location = parser.add_mutually_exclusive_group(required=True)
    location.add_argument("--project", help="Existing project directory")
    location.add_argument("--user", action="store_true", help="Install for this user in ~/.agents/skills")
    parser.add_argument("--claude", action="store_true", help="Use .claude/skills instead of .agents/skills")
    args = parser.parse_args()
    if args.project is not None and not args.project.strip():
        parser.error("Specify a project directory.")
    try:
        print(install(Path.home() if args.user else Path(args.project), claude=args.claude))
    except (OSError, ValueError) as error:
        parser.error(str(error))
