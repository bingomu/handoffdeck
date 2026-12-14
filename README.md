<p align="center">
  <img src="docs/assets/cover.en.png" width="100%" alt="HandoffDeck — Pick up where the last session left off.">
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> &nbsp; / &nbsp;
  <a href="https://github.com/bingomu/handoffdeck/releases/download/v0.1.0/HandoffDeck-0.1.0.zip"><strong>Download the board</strong></a> ·
  <a href="https://github.com/bingomu/handoffdeck/releases/download/v0.1.0/HandoffDeck-Codex-Skill.zip">Codex Skill</a> ·
  <a href="https://github.com/bingomu/handoffdeck/releases/tag/v0.1.0">v0.1.0</a> · <a href="LICENSE">MIT</a>
</p>

**HandoffDeck is a local task board for people and coding agents.** Make a decision in your browser, hand one card to a fresh Codex session, and see what it verified beside your original note.

<picture>
  <source media="(max-width: 560px)" srcset="docs/assets/board-mobile.en.png">
  <img src="docs/assets/board.en.png" width="100%" alt="Field Notes demo. Eight tasks across four columns, with two awaiting human input and one shared export check in progress.">
</picture>

The browser, CLI and optional Codex Skill share a SQLite database in your project. **Python 3.9+** and a current browser are enough to run the board. No package install, account or model key required.

## Try a handoff

[Download the board ZIP](https://github.com/bingomu/handoffdeck/releases/download/v0.1.0/HandoffDeck-0.1.0.zip), unzip it and open a terminal in the folder containing `board.py`.

```sh
python3 board.py --project demo init --demo --lang en
python3 board.py --project demo serve --open --lang en
```

The browser opens **Field Notes**, a fictional journal project with eight tasks. On subsequent visits run only the second command. Press Ctrl+C in the terminal to stop the server. Your cards stay on disk.

1. **Decide.** Open **Choose a cover photo ratio**. In **Notes**, write “Use a square crop. Keep the original photo.” Set **Owner** to **AI** and save.
2. **Hand off.** Reopen that card and click **Copy handoff**. Paste it into a fresh coding session with terminal access to the same folder. Add the instruction below.
3. **Review.** Close the dialog. With the tab visible, the board checks for updates about every four seconds. Reopen the completed card to see the decision and confirmation together.

> Read back the choice, append a one-line confirmation and mark this decision done. Leave the photos, code and other tasks untouched.

<p align="center">
  <img src="docs/assets/handoff.en.png" width="560" alt="Completed cover decision. The original instruction is followed by a separate confirmation of the 1:1 crop.">
</p>

The copied prompt carries the board ID, task ID and CLI instructions. It leaves out the title and notes. The assistant reads the current record from disk. A mismatched board or stale version stops the update.

## Use it in your project

### With Codex

Download the [standalone Skill ZIP](https://github.com/bingomu/handoffdeck/releases/download/v0.1.0/HandoffDeck-Codex-Skill.zip). Extract its **handoffdeck** folder into your project's `.agents/skills/`. The resulting path should be `.agents/skills/handoffdeck/SKILL.md`. Open the project in Codex and try this.

> $handoffdeck Set up a board for this project. Add an AI task to test offline export and a shared task where I choose the file format. Give me the local link.

Later, in a new session, ask for the decisions that still need you.

> $handoffdeck Show what needs my input. Give me one next step per task. Leave the board unchanged.

<details>
<summary><strong>Install from source, restart or remove the Skill</strong></summary>

From the HandoffDeck source folder, replace `../my-project` with an existing project.

```sh
python3 scripts/install_skill.py --project "../my-project"
```

The installer copies only the Skill runtime and license. It refuses to overwrite an existing installation. It leaves global settings and project instructions alone. If Codex cannot find the Skill, check for a nested folder and restart Codex. See the [Codex Skill guide](https://learn.chatgpt.com/docs/build-skills).

Run these commands from the **target project**. The first opens or reuses its server. Use the second when finished.

```sh
python3 .agents/skills/handoffdeck/scripts/launch.py --project . --init --open
python3 .agents/skills/handoffdeck/scripts/launch.py --project . --stop
```

The launcher needs background processes and hard links. If unavailable, use the foreground CLI below. To uninstall, stop the launcher and remove only the installed Skill folder. Keep the database. Back up any local Skill edits before upgrading.

</details>

### With the CLI

Keep HandoffDeck outside your project and run these commands from the source folder. Use an existing project path. Skip `init` for a project with a board.

```sh
project="../my-project"
python3 board.py --project "$project" init
python3 board.py --project "$project" add "Verify offline export" --owner ai --module quality
python3 board.py --project "$project" list --ready
python3 board.py --project "$project" serve --open --lang en
```

<details>
<summary><strong>Read and update one task safely</strong></summary>

The CLI prints JSON. Use the board ID from initialization or the copied prompt and the task ID from `add` or `list`. Replace the example version with the value returned by `show`.

```sh
instance="BOARD_UUID"
id="U-TASK_UUID"
python3 board.py --project "$project" --expect-instance "$instance" show "$id"
version=0
python3 board.py --project "$project" --expect-instance "$instance" update "$id" \
  --version "$version" --status active --owner joint \
  --human-step "Choose CSV or JSON" --append-note "Ready for a format decision."
```

| What you need | Command or field |
| --- | --- |
| Open decisions and shared work | `list --mine` |
| AI tasks, including work in progress | `list --ready` |
| The latest single record | `show ID` |
| Add evidence while keeping earlier feedback | `update ID --version N --append-note "…"` |
| Replace the entire note intentionally | `--note` |

A version conflict returns the latest record and a nonzero exit code. Read it before reconciling. The browser checks each edited field and preserves your draft on conflict. For a handoff from an external install, fill in the actual tool path. Never create a new board to resolve a missing handoff.

</details>

## See what can wait

**Needs me** brings together your open decisions and shared tasks. **Workstreams** separates the main release from follow-up ideas. The Gantt chart keeps undated tasks in an unscheduled list. Workflow and Architecture group cards by stage and module, without scanning your code.

![The Field Notes workstreams view separates four release stages from deferred improvements and follow-up features.](docs/assets/tracks.en.png)

## What stays local

- **Storage.** New boards keep plaintext data in `.handoffdeck/tasks.sqlite3`. Existing preview databases stay in place. Stop writers before copying the board directory for backup. Keep a recovery copy before restoring. Initialization adds a local ignore file. Exclude task data from shared archives.
- **Access.** The server binds to loopback. Keep the port private. Both parties need access to the same project files. Worktrees are separate by default, and copied databases retain their board IDs.
- **Agents.** You choose when to hand off a task. The board never calls a model or schedules work. Your assistant may send what it reads to its provider. Keep secrets out of cards and authorize each action explicitly.

The UI supports English and Simplified Chinese. Switching languages leaves task text intact. Some terminal help and errors are in Chinese. We tested the handoff with Codex CLI on macOS. Other assistants can use the CLI with local file access. Claude Code has not been tested.

## Help and development

[Report an issue](https://github.com/bingomu/handoffdeck/issues/new) with your OS, Python version and steps using sample data. Please omit private notes and credentials. Small, focused pull requests are welcome.

Run `python3 -B -m unittest -v` from the source root. [Browser tests](tests/handoff.mjs) use Node.js, Playwright and Google Chrome. Run `node --test tests/handoff.mjs` with Playwright installed, or set `PLAYWRIGHT_MODULE` to its absolute entry file. Both suites use isolated projects.

[Release files and checksums](https://github.com/bingomu/handoffdeck/releases/tag/v0.1.0) · [MIT License](LICENSE)

© 2026  Made by Genzo · [X](https://x.com/robinham) · [GitHub](https://github.com/bingomu)
