#!/usr/bin/env python3
"""Copy the self-contained Codex skill into one existing project."""
import argparse
import shutil
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(SOURCE))
from board import ASSETS


def install(project):
    if not project.is_dir() or project.is_symlink():
        raise ValueError("Choose an existing project directory without a symlink.")
    dest = project.resolve()
    for name in (".agents", "skills"):
        dest = dest / name
        if dest.is_symlink():
            raise ValueError(f"Refusing to install through a symlink at {dest}")
        dest.mkdir(exist_ok=True)
    target = dest / "handoffdeck"
    if target.exists() or target.is_symlink():
        raise ValueError(f"Existing skill left untouched at {target}")
    files = ["LICENSE", "SKILL.md", "agents/openai.yaml", "board.py", "scripts/launch.py"]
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
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    if not args.project.strip():
        parser.error("Specify a project directory.")
    try:
        print(install(Path(args.project)))
    except (OSError, ValueError) as error:
        parser.error(str(error))
