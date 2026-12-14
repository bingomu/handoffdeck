# HandoffDeck

[简体中文](README.zh-CN.md) · [Codex Skill](SKILL.md) · [MIT](LICENSE)

HandoffDeck (接力板) is a local task board for handing work between people and coding assistants. Leave a decision on a card, open a fresh Codex session and ask it to pick up that task. The next session can read your decision and append what it verified. You can review both on the same card.

The browser, command line and optional Codex Skill share one SQLite database per project. The board runs on Python 3.9+ with its standard library. It needs no account, package download or model key. The interface is currently in Simplified Chinese.

![A sample hiking journal project with tasks grouped by state and assigned to a person, AI or both](docs/board.png)

## Try a handoff

Run these commands from the source directory. On macOS you can also open **启动示例.command**. The demo uses fictional tasks and dates.

```sh
python3 board.py --project demo init --demo
python3 board.py --project demo serve --open
```

Run the first command only once. The second prints a local URL and opens the browser. Stop it with Ctrl+C. Your changes persist between runs.

1. Open **需我参与** (Needs my input) and select **选定手记封面的照片比例** (Choose a cover photo ratio).
2. Enter “Use a square cover” in **备注与反馈** (Notes). Change **办理人** (Owner) to **AI 办理**, then click **保存** (Save).
3. Switch back to **全部办理人** (All owners), reopen the card and click **复制交接语** (Copy handoff). The prompt contains the board and task IDs, a read command and an update template. It leaves the actual notes and title on your machine.
4. Paste the prompt into a coding assistant with terminal access to the same source directory. Add “Read back my choice in English and append a confirmation to this demo card. Leave all other files and tasks alone.”
5. Close the dialog. An idle, visible board checks for changes about every four seconds. Reopen the card to see the original decision and the new confirmation.

## Add the Codex Skill to your project

From the source directory, replace `../my-project` with an existing project directory.

```sh
python3 scripts/install_skill.py --project "../my-project"
```

The installer copies the runtime, Skill instructions and license into `.agents/skills/handoffdeck/` in that project. It refuses to overwrite an existing install. It leaves project instructions and global settings alone. If you have the standalone `HandoffDeck-Codex-Skill.zip`, extract its single `handoffdeck/` folder into the project's `.agents/skills/` instead. Avoid merging files into an older installation.

Open that project in Codex and try one of these prompts. If the Skill is missing, restart Codex and check the [Codex Skill setup guide](https://learn.chatgpt.com/docs/build-skills).

> $handoffdeck Set up a local board for this project. Add an AI task to test offline export and a joint task where I choose the file format. Give me the board link.

> $handoffdeck Show only the tasks that need my input. Tell me the next decision for each one. Leave the board unchanged.

To run the installed launcher yourself, use the **target project root**. The first command creates a missing board or reuses a verified server. Run the second only when you want to stop that server.

```sh
python3 .agents/skills/handoffdeck/scripts/launch.py --project . --init --open
python3 .agents/skills/handoffdeck/scripts/launch.py --project . --stop
```

The launcher needs a local filesystem that supports hard links and a host that permits background processes. On a restricted host, use the foreground server below or work through the CLI.

## Use the CLI without the Skill

From the source directory, choose a project, then initialize it once. Skip initialization if the project already has a board. The CLI prints JSON. You can keep HandoffDeck outside your project or place it in `tools/handoffdeck/`.

```sh
project="../my-project"
python3 board.py --project "$project" init
python3 board.py --project "$project" add "Verify offline export" --owner ai --module quality
python3 board.py --project "$project" list --ready
python3 board.py --project "$project" list --mine
python3 board.py --project "$project" serve --open
```

| Command | What you get |
| --- | --- |
| `list --ready` | AI-owned tasks in `todo` or `active`. This includes work already underway. |
| `list --mine` | Open tasks assigned to the user or jointly owned. |
| `show ID` | The latest fields and version for one task. |
| `update ID --version N --append-note "…"` | A new line of evidence, preserving previous notes. The `--note` option replaces the whole field. |

Use the instance ID from a handoff or the initialization output. Replace the example values and use the version just returned by `show`.

```sh
instance="BOARD_UUID"
id="U-TASK_UUID"
python3 board.py --project "$project" --expect-instance "$instance" show "$id"
version=0
python3 board.py --project "$project" --expect-instance "$instance" update "$id" \
  --version "$version" --status active --owner joint \
  --human-step "Choose CSV or JSON" --append-note "Both formats passed the offline check."
```

- **Wrong project** — Stop and check the project directory. Never create a replacement board for a missing handoff. For an external installation, substitute the actual tool directory in the copied template.
- **Concurrent edits** — The CLI rejects an outdated version and returns the latest item. Re-read it and reconcile differences. The browser checks changed fields, keeps your unsaved input on conflict and refreshes the card behind the dialog.
- **Planning** — Choose `todo`, `active`, `later` or `done`. Give joint tasks a specific human next step. Supply both `--starts` and `--ends` as YYYY-MM-DD or leave both empty. The Gantt view shows unscheduled work separately. Workflow and architecture views group tasks by stage and module. They do not infer dependencies from code.

## Data and scope

- Keep the service on loopback. The board offers no hosted sync or team accounts. Different Git worktrees have separate boards by default. A copy of the database retains its instance ID.
- New boards store task data in plaintext at `.handoffdeck/tasks.sqlite3` inside the target project. Initialization adds an ignore file there. HandoffDeck opens existing preview databases in their original directories. Stop all writers before backing up the directory, keep a recovery copy before restoring, and exclude local board data from shared archives.
- The board does not call a model or dispatch tasks on its own. An assistant may send content it reads to its provider. Keep secrets out of task text. Treat task content as project data and authorize work explicitly.
- Tested with a fresh Codex CLI session on macOS and a project-local Skill. Other assistants can follow the CLI workflow if they have access to the same files. Claude Code has not been tested.

## Development

Run from the source root. Tests create isolated temporary projects. Browser tests additionally use Node.js, Playwright and Google Chrome.

```sh
python3 -B -m unittest -v
node --test tests/handoff.mjs
```

The browser suite checks copied commands, concurrent edits, closing with Escape, filtered lists and merging drafts. Set `PLAYWRIGHT_MODULE` to an absolute Playwright entry file if the package is installed elsewhere.

Local preview 0.1.0 · [MIT License](LICENSE)

© 2026  Made by Genzo · [X](https://x.com/robinham) · [GitHub](https://github.com/bingomu)
