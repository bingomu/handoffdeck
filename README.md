<p align="center">
  <img src="docs/assets/cover.en.png" width="100%" alt="HandoffDeck — Pick up where the last session left off.">
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> &nbsp; / &nbsp;
  <a href="https://github.com/bingomu/handoffdeck/releases/download/v0.47.0/HandoffDeck-0.47.0.zip"><strong>Download workbench</strong></a> ·
  <a href="https://github.com/bingomu/handoffdeck/releases/download/v0.47.0/HandoffDeck-Skill-0.47.0.zip">Download Agent Skill</a> ·
  <a href="https://github.com/bingomu/handoffdeck/releases/tag/v0.47.0">v0.47.0</a> · <a href="LICENSE">MIT</a>
</p>

**HandoffDeck is a local workspace for people and coding agents.** See which projects have shipped, which earn revenue and which need a decision. Open a project to hand one task to a fresh Codex session and review its findings beside your original note.

## Install or update with one prompt

Copy this line into Codex, Cindy, Orca or T3 Code. Use an agent with internet access and a local shell. Send the same line again for updates.

```text
Install or update HandoffDeck via https://raw.githubusercontent.com/bingomu/handoffdeck/main/llms.txt
```

The Skill includes the local workbench. Your agent checks for a newer stable release, backs up before upgrading and stops if local edits are at risk. In a new chat, say “Open my HandoffDeck project hub.”

[Agent instructions](llms.txt) · [Manual Skill setup](#connect-an-ai-assistant) · [Standalone workbench](#start-in-the-project-hub) · [Try a demo](#try-a-handoff)

<picture>
  <source media="(max-width: 560px)" srcset="docs/assets/board-mobile.en.png">
  <img src="docs/assets/board.en.png" width="100%" alt="Field Notes demo. Eight tasks across four columns, with two awaiting human input and one shared export check in progress.">
</picture>

The browser, CLI and optional Agent Skill share a SQLite database in your project. The core board needs **Python 3.9+** and a current browser. [Interactive workflows](#explore-the-workflow-and-architecture) use a local Archify installation. [Version checks](#check-for-updates) contact public release services by default.

## Start a new chat with “continue”

An assistant with the local skill and shell access can resume a project without a copied prompt. It reads the previous checkpoint, explicit decisions, deferred work and live tasks. A changed task list or Git head invalidates old next steps. A new chat grants no new permission to execute, dispatch, publish or pay.

The assistant saves a compact checkpoint in the original board as part of an authorized turn with material changes. The local reader needs no service or separate model call. If available, a short excerpt from the previous Codex main chat in the exact directory can supply unverified context. Unrecorded decisions may be missing. An empty generated Codex chat can recall the last deliberately saved registered project for review. Otherwise, name the project when it cannot be identified. Copied handoffs still work for a specific task.

## Project usage and delivery

- Open **Home → Project usage** for first and last activity, elapsed and active days, tracked and estimated time, chats, turns and locally recorded tokens. The earliest trace may differ from kickoff. Sort projects by usage in hub Analytics.
- Opt in to local history to refresh daily. Totals use all attributable history, while the activity heatmap covers 366 days. Tracked days replace estimates. Estimates may include machine time. Rotated sessions count once. Linked subagents and automations contribute tokens without inflating personal turn counts. Cache and reasoning are already included. Partial coverage is marked. Token counts cannot establish cost, hardware use or remaining quota.
- **Versions & files** reads local Git tags, version manifests, version headings and file metadata on demand. Search, filter and reveal files in Finder. Discovery is bounded to common output directories and local bindings, excluding links, private names and nested projects. Link deliverables to a local milestone, candidate or release. Changed files are flagged. Recording a version never edits Git or publishes anything.

Use **Versions & files → Sync now & daily** to reconstruct local history from attributable Codex deliveries, Git ancestry, changelogs and output metadata. A configured offline Qwen model can help categorize changes. It cannot link a file or publish anything. Unnumbered deliveries are kept separate. Coverage depends on surviving evidence. Recorded dates do not prove release.

- The running hub checks at 09:15 local time, catches up on restart and updates on opening a changed library. Pause from **Daily local sync**. No cloud inference, rebuild or task dispatch is involved.
- Versioned filenames, application manifests, demo titles, unchanged Git blobs and delivery links connect builds to versions. Review uncertain matches in the overview or project. Decisions refer to a specific file identity.
- Summaries, references and incremental caches live in the local manager, separate from manual milestones. Pausing retains them. Disconnecting removes the automatic journal. Full conversations and copies of deliverables are not stored.

## Creation log

Select the entries you reviewed, or select the entire filtered list. A stale selection cancels the whole batch. Export PDF uses the selected entries or the current list. Pending PDFs include private excerpts. Confirmed PDFs retain source references. Check for quotes in the statements before sharing.

Opted-in projects are checked at 09:15 local time while the hub runs, with catch-up on reopening. Local rules process new messages, commits and note revisions without model calls. Only unread additions appear on the overview. Opening an item clears its reminder and leaves the draft pending. Disconnecting a project stops checks. See SKILL.md for opt-in and standalone scheduling.

In **Project space → Creation log**, choose **Organize with AI** to review excerpts from local project Codex messages, current notes and Git history. Local rules work offline, with optional on-device classification of recent requests. Copy the prompt to Codex for a close reading on demand. Check sources, edit and confirm or exclude proposals. Automatic privacy filters are imperfect. Confirmed text may retain quotes.

Under manual entry and edit history, select a note or task to inspect its revision history. Record a specific human choice, AI assistance, review and deliverable. Confirm your own account only. Corrections preserve the original. Printable HTML and JSON include all personal statements, including prior versions, with revision IDs and checksums. Check the text before sharing. Exports omit original notes, tasks, source files and conversations.

Keep the project database and Git history for verification. Save channels, checksums and local times cannot authenticate authorship. A writer with database access can rebuild the chain. Old records show the observed state at import. Git HEAD at save is distinct from a commit referencing a task or note explicitly. This is supporting documentation only.

## Business tools

Go to **Business → Business tools**, then choose a category and a tool. Old canvas bookmarks still work.

- **Analysis** includes the five tools and the PDF report below.
- **Marketing** covers acquisition strategy, social scheduling and a growth loop.
- **Discovery** covers experiment tracking, personas with jobs to be done, and positioning.
- **Financials** estimates unit contribution, break-even volume and six months of cash flow.
- **Release & review** covers evidence for launch checks and a retrospective.

Use **AI draft** on demand, then check or adjust proposals before adopting them. Each project keeps Codex suggestions and saved plans separate. Missing amounts remain unknown.

The ten planning tools store up to 300 entries each per project, with a single current scenario per financial tool. Projections stay separate from receipts. Scheduling and release checks never publish or dispatch work. Edits in the fictional tour last only on the page.

### Analysis and reports

The business model, Lean Canvas, SWOT, market research and target calculator each support **Full screen**, **PNG** and **PDF**. Select a block to edit, a rating to see its sources or a different price to try a scenario. Use **Exit full screen** or Esc to return. The view fills the window when system fullscreen is unavailable.

Download a 3840 × 2600 PNG or a single landscape A4 PDF. **Full report PDF** adds an executive summary, any reviewed chapters and all five tools, including every market rating and your current scenario. PDFs pair a high-resolution page with searchable, selectable text and can link to public sources. Generation is local, works offline and never triggers a review. Separate evidence notes and approval prompts stay out of exports. Check the statements and financial figures before sharing.

Open **Business tools → Analysis** in a project. Use **Lean Canvas** to consider the problem, the solution, key metrics and the advantage competitors would struggle to copy. Its nine blocks draw on existing project material and save your changes separately. Only matching claims inherit evidence. A review can show why another look is due if tasks, inputs or the evidence window change.

The nine business model cells and four SWOT cells prefer your saved entries over suggestions from current research or project details. Select a cell to review context, record evidence or restore automatic content.

Select **AI draft** to review recorded outcomes, tasks, operating reports and existing market studies on demand. Manual claims take precedence. Optional offline inference links completed work and next steps. Local rules evaluate observed outcomes. No Codex session, web research or dispatch starts. Unchanged sources reuse the same day's result. Page loads and daily sync never initiate a review. Changed or expired reviews need a fresh click. A current review can adjust a base priority by up to five points and highlight decisions in Today. Dismissal only hides a reminder.

**Market & competitors** links each research dimension to its rationale and references. A changed idea or expired study retires its suggestions. Drafting an experiment opens an ordinary task form for review. Saving a task never authorizes dispatch.

**Target calculator** works backwards from gross sales to orders and visitors at one order per buyer. Unknown sales use the full target. The editable 15% channel fee is an example. Proceeds exclude other costs, refunds and taxes. Scenarios stay on the current page. All five tools are available in the interactive sample.

## Local history and interactive sample

In **Analytics → Project history**, opt in to local backfill. The CLI equivalent is `python3 -I -B scripts/hub.py history enable`. Use `status`, `refresh` or `pause` to manage it. The daily sync updates registered projects. An open hub checks again after 09:15 local time. Browser reports still require an authorized signed-in daily job.

Codex events and current Git history estimate activity over 366 days. Gaps are capped at five minutes and uncovered commits receive up to ten minutes. Overlaps are merged within a project. Tracked days replace estimates. Manual hours exclude estimates from that project's returns. The local registry caches anonymous intervals, timestamps and aggregate counts without message text. Pausing hides and stops history without deleting saved data or disabling regular reports.

Compatible daily people counts from one provider form read-only periods. Snapshots and rolling windows remain separate. Missing values stay unknown. Open the interactive sample in Analytics to explore fictional results without writing to any connected board.


## Start in the project hub

Run `python3 scripts/launch.py --hub --open` or double-click **启动项目总览.command** on macOS. When opening a hub or project, the 0.47.0 launcher restarts its verified 0.2–0.46.0 server if needed. Save edits before upgrading and use the link returned by the launcher.

**Homepage checks** apply only to explicitly linked sources on the daily list. The page reuses results for 24 hours, rechecks local login changes and retries network errors after 15 minutes. Browser consent for Cloudflare starts only on a sign-in click. The hub checks the account and Workers scopes again on return. Budget estimates use the payment record and its dated exchange rate, with read-only metered totals from the linked OpenRouter key. These checks neither invoke a model nor authorize deployment, renewal or payment.

Open **Project collection** to switch between saved projects and daily sync. Once a selection is made, new projects stay saved only until you add them. Changing a stage or the sync list never starts development.

You can ask Codex to group important sidebar chats about unconnected projects in Candidates. Filter by category or stage, search aliases and progress, and follow links to the source chats. These dated summaries stay local to the hub. They create no boards and never run on a schedule.

Use **Archive** beside a candidate and choose **Undecided** or **Not pursuing**. To move, relabel or restore several projects at once, check their boxes or select all the current results. Filtering removes hidden projects from the selection. Find it in Archive by name or alias, open the original chats, change the label or choose **Restore**. Reassessing candidates and archived projects preserves your decisions, stages and daily selection.

Ask the agent for a one-off review of the collection. Compare priority, market potential and the trial that could validate payment. Reassess explicitly recalculates the saved collection with local assumptions, stages, studies and recorded purchases. It does not scan chats, browse, invoke a model, or dispatch work. Unassessed entries stay unscored.

You can run HandoffDeck without Codex or an account. Projects live on your computer. On desktop, click the divider arrow to collapse the sidebar to icons. Hover over an icon or focus it with the keyboard to see its name. Click the arrow again to restore the labels. **Settings** also controls navigation, language and version checks.

In **Settings → Appearance**, choose **System** (the default), **Light** or **Dark**. System follows your device as it changes. The hub and projects on the same host remember your choice in this browser. The appearance button in the demo header affects only that session.

Have an idea but no project folder? In **New idea**, enter a working name and the problem. The hub creates a planning project under `ideas/` in its data directory and keeps the original text in a note, the journey and the project README. If configured, the local model drafts a profile for review. Disconnecting keeps the files.

Click the HandoffDeck logo in the upper left to return to **Business overview** for all projects.

1. **Connect project** accepts several names at once. Try “Find Field Notes, Trail Map” and click **Find projects**. Check the suggested folder for each name, choose another location if needed and connect the checked projects together. Use **Choose a folder** to select a folder manually. Use **Find more projects** to browse recent local candidates without entering any names. Existing boards keep their data. New boards start with no tasks. Importing a separate task list requires reviewing its format and authorizing a migration.
2. **Business overview** opens by default (`?tab=overview`). In **Plan & progress**, projects appear in descending order of investment priority, with paused projects last. Open the relevant project to review its **Business journey**.
3. **Portfolio** (`?tab=portfolio`) keeps the stage and revenue views. Filter by project stage or revenue. In **Progress**, click **Update** to record the stage, revenue status and latest progress. Leave revenue **Unconfirmed** until verified. Switch to **Business goals** to compare channels, pricing, targets, actual revenue and budget caps. Click a project name to edit its plan on **Home**. **Project cards** shows task progress.
4. **Needs me** and **Assigned to AI** show open work across boards. Click a title to reach that task. **Project brief** highlights overdue work, priorities and next steps. To review several boards in a dedicated Codex conversation, open the [manager workspace](manager/).
5. **New note** captures an idea, improvement or reflection from any view. New notes start with a random color. Existing notes without a saved color alternate between eight stable warm and cool shades. Choose a swatch or a custom color at any time. Tags are optional. Type them or select suggestions from the on-device model, with keyword matching as a fallback. Filter by tag, pin, search, archive or restore notes. Converting one to a task links the two and copies the text once. Later edits are independent.

   Click a note to read or copy its full text. **AI polish** prepares an editable prompt on this device. Long or sensitive notes and unavailable models use a labeled template. The draft stays on this page until reload or a change to that note.

   **Open in Codex** lets you continue a main or side chat in the same project, or start a [new chat](https://learn.chatgpt.com/docs/app/commands#chats) with the visible text prefilled. For an existing chat, macOS tries to fill the draft only after verifying that the selected chat is in front and its input is empty. Otherwise HandoffDeck copies the text and opens the chat for you to paste. You decide when to send. No work is dispatched. On macOS, the project picker may use Codex’s default **Copy chat deep link** shortcut (⌘⌥L) to check the selected chat. This can replace the clipboard with the draft.

   The picker reads Codex’s local index and requires an exact project folder match. This index has no official API guarantee, so a Codex update may affect the list. **Copy** remains available.

**Today** checks active projects in the daily selection locally. It puts one owner action first, explains what another day would delay using recorded deadlines and dependencies, and takes you to the source. Other decisions stay folded. Reopening the overview rechecks the source. Incomplete checks are flagged. Viewing this page requires no manual upkeep or model, and never authorizes work. Use `python3 -I -B scripts/hub.py attention` for the same check in a terminal.

**Collaboration review** reads local creation archives on demand. It shows dated excerpts behind habits, preferences, strengths and possible blind spots. Only user messages count toward a finding. Check the linked context, including unconfirmed material. No transcript upload, new profile or model call is required.

**Before asking again** the overview and resume command check the same local evidence. An existing decision is separate from a deadline, access change or cost warning. Each budget uses the higher of known paid plus committed costs and the forecast total. Alerts start at 80%. Missing or stale figures remain unverified. Checkpoints and reviewed records supply the facts. No billing API or new model run is required.

**Local decision watch** starts with `python3 -I -B scripts/hub.py decision-watch enable`. While the hub runs it checks for changed tasks and plans every 20 seconds and catches up on restart. Use `status`, `scan` or `pause` instead of `enable` to check, run once or pause. It uses local records, rules and an already configured offline model. Missing evidence stays open. There are no network lookups, paid calls or approvals. For a plan without a task, a confirmed preference creates a project note and leaves verification open.

**Decide on the overview**. When the manager has checked a question, compare the alternatives, reasoning and sources. Nothing is preselected. **Confirm & sync** records your answer in the original task. An owner-only decision can close. Joint work or pending checks stay in progress. No accounts, payments, approvals, dispatches or releases are initiated. A changed task, changed reference or review over 30 days old invalidates the options. Page refreshes use local records only. Research runs during an authorized manager review.

**Plan & progress** shows up to three projects, with up to three actions grouped under each one. Your decisions appear first within each project. Expand the progress summary on a project card to see the remaining actions. Each has its own check and timer. Open an action for evidence and the latest agent report. You can undo your own checks without editing the original task. Copying an AI brief does not run it.

Paused projects and demos stay out of the list. Overdue work and today's deadlines come first, followed by urgent tasks, blockers and analytics alerts. When urgency is similar, a higher investment priority helps. Missing scores have no effect. The planner also considers commercial targets, progress and ownership. An optional local model can refine close choices. The view labels the fallback to local rules.

Each project can contribute one analytics suggestion from its latest business period ending within 35 days or from the last seven complete days of platform data. For a net loss, a change in conversion or a sharp drop in traffic across consecutive days, choose **Open analytics** to check the figures. A matching task keeps its owner and status.

The daily percentage counts handled actions across all groups, including completed source tasks and verified agent results. The project percentage counts completed tasks out of all tasks. Allowances are estimates by type. Starting a timer pauses the previous one. Elapsed time includes sleep and closed tabs, splits at local midnight and displays one day per 24 hours. The hub stores checks and time separately from source tasks.

Run `python3 -I -B scripts/hub.py today --lang en` for the same list. Installation creates no schedule or notifications.

### Select tasks for Codex

Open **Backlog** (`?tab=backlog`) from the sidebar, **Business overview** or **Portfolio**. Filter by project to see what still blocks launch or revenue and which decisions need you. The AI manager reviews recent progress, operating data and goals, then recommends concrete product changes alongside existing AI tasks. Expand a task for the evidence and acceptance criteria. Local rules can suggest work before the first review.

Each roadmap covers the remaining work through release, first sale, delivery and settlement, or adoption for a free product. Include as many steps as the project needs. Select a project to follow the numbered dependencies. Filter by status to see work ready for confirmation, owner decisions and waiting steps. Update linked tasks on the original board. For an independent manual step, record the actual outcome in the hub. Select later AI steps in advance. They wait for all prerequisites to finish. An unselected prerequisite never receives automatic approval.

**Task priority** is a separate score from project business value. The 100 points cover direct outcomes (30), user impact (25), project investment priority (20), urgency (15) and ease of implementation (10). P0 starts at 85 and P1 at 65. Other tasks are P2. Support work scores at most 59 and measurement alone at most 39.

The list starts unchecked. Select any number of AI tasks across projects, individually or across the current filter. Check the scope, criteria and outstanding prerequisites, then confirm once. The manager picks the highest-priority eligible task after each acceptance. Until confirmation, suggestions stay in the hub. Reviewing the list leaves project files and tasks unchanged and runs no tests.

Use **Plan one project** to select eligible AI tasks or create and check a new one. Choose **Confirm and start** to dispatch or **Save only** to keep a new to-do and its criteria for later. A daily check, a new AI task, a restart or a quota reset never approves work.

The hub dispatches confirmed work serially through the local Codex CLI. Development takes place in a separate source copy. A fresh read-only reviewer examines the diff and reruns tests. Both roles need successful command receipts with passing tests. The hub rechecks the task version, source tree and exact patch before applying accepted changes locally, retaining originals and advancing. Start a title with **Test only** for a read-only task. No existing chat is resumed and nothing is pushed or published.

A rejected result can return for two fixes. A failed step or owner decision holds its dependent tasks. Other approved work can continue even within the same project. Changes to the approved scope or dependency chain require fresh approval. **Activity** shows results and lets you cancel individual approvals. Pausing dispatch holds the next step. Pausing or disconnecting a project revokes pending approvals. Daily analytics and Today run independently. Upgrading retains prior receipts and retires automatic drafts.

Keep the computer awake and the hub running. Each regular quota window needs at least 10% remaining. Unavailable or unknown quota triggers periodic checks. In-flight work can still consume credits. The hub never buys credits. Only approve projects whose tasks and source excerpts can be sent to Codex. Exclude the local `development` directory containing copies, receipts and backups from shared archives.

Dispatch is off by default. Enable specific board IDs and directories before approving tasks. It targets small macOS source changes with a compatible sandboxed Codex CLI signed into ChatGPT. A patch can affect up to 32 files and 48 KiB of diff. Missing dependencies, unsupported resources or missing test evidence may leave a task open. See [setup and controls](references/manager.md#project-agent-dispatch).

### Working with the visual views

- Open **Plan & progress → Today → Decision brief** for a two-hour plan, priority comparison and bottlenecks. The plan selects one personal action per project. Decisions that unblock work and comparable operational alerts feed the daily ranking. Existing linked tasks keep their identity and owner.
- In **Backlog → Decision map**, select a node to trace prerequisites and downstream work. Simulate acceptance of the prerequisites and the selected step. Immediate unlocks and unique unfinished descendants are counted separately. Exploring the graph selects and dispatches nothing.
- In **Business value**, compare all tracked focus time with sales or savings by currency. Check reporting ranges before comparing. Use the resource planner to divide weekly hours, quota percentage, spending and sales targets by priority, equally, by hand or across one project.
- On a project, use the **strategy map** to open goals, market research, distribution plans, blockers and notes. In **Analytics** compare stages in the same source, follow the profit waterfall and test unit economics. Count ratios alone do not establish cohort drop-off. Open the **idea board** in Notes to move, group, link and convert existing notes.

These views use local calculations and follow synced board data. Additional hours, savings and whiteboard layouts stay in that browser, per origin and project. Simulations leave actuals, approvals and schedules unchanged and never call Codex.

## Compare business value

In **Business value** (`?tab=value`), add an idea or compare existing projects. Each of the four scores is out of 100. Sort by any score, hide paused projects, or click a score to inspect its assumptions. When priorities are close, start with the cheapest test that could change the decision.

- **Priority** helps you decide what to do next. It weighs potential (25%), fit with your resources (30%), proximity to sales or savings (30%) and ease of testing (15%). Paused projects score zero after review. A high priority can mean running one quick experiment.
- **Potential** considers the opportunity from scratch. Reachable market carries 20%, demand 25%, competitive advantage 20%, monetization 20% and lower development cost 15%. Inspect source observations, assumptions, a proposed test and its stopping rule. Comparable prices and reviews cannot predict revenue.
- **Research quality** measures how directly the sources support each of the five market judgments. Rate each from 0 (missing) through 1 (estimate), 2 (indirect), 3 (direct) and 4 (independently corroborated). Multiply the sum by five. Strong evidence can also support a low potential score.
- **Validation** is the lower bound supported by your project's own evidence. Idea, product, use, demand, returns and economics are worth up to 10, 20, 20, 20, 20 and 10 points respectively. The hub takes the strongest observation for each stage and sums the known scores. Missing stages stay blank, with no rescaling. If all six are missing, the project stays **Pending** and off the chart.

### Read the outer ring

**Data coverage** counts the stages with observations out of six. A game with a playable build and player feedback covers two stages, or 33%. Confirming zero replays gives demand a score of zero. Coverage rises to 50% while the horizontal position stays the same. Hover over the logo or focus it with Tab to see the scores and recommendation. Click or tap to inspect the evidence and gaps.

| Project type | Examples of relevant evidence |
| --- | --- |
| Game | Play, replay, wishlist additions and purchases |
| Desktop app | Installation, activation, returns and paid licenses |
| AI product | Generation, export, reuse and net income after inference costs |
| Internal tool | Pilot runs, adoption, measured savings and net benefit |
| Open source | Distribution, external reuse, contributions or savings and net benefit after maintenance |
| General business | Activation, intent to return, payments and net income |

The hub checks confirmed journey steps, release and revenue records, operating periods ending within 90 days and synced statistics. It considers up to 30 days of channel and external usage signals and 90 days of Editorial activity activity. Visits show reach and waitlists show intent. Of 20 possible points for use, a GitHub package download supports 4 and a local game completion in the hub supports 6. Downloads cannot establish installation. Local play cannot establish external usage. Simulations, targets and price plans cannot establish sales. An agent can [record dated observations](references/business.md#project-evidence) from feedback, delivery checks and actual use.

### Choose the next investment

The **Investment quadrants** chart plots validation on the horizontal axis and market potential on the vertical axis, both from 0 to 100. Each bubble shows a project logo. Larger bubbles indicate higher priority. When bubbles would overlap, lines connect the separated logos to their exact scores. Use **Zoom to projects** to inspect a cluster and **Full scale** to reset the axes. The hub keeps imported logos locally and uses project icons as fallbacks.

The chart follows the current filters. Select its heading to collapse or expand it.

At 60 or more for potential, **Test cheaply** until validation reaches 40, then **Invest**. Below 60, **Watch** when validation is below 40 and **Maintain** otherwise. The chart requires both potential and validation scores. Check the evidence before committing time or money.

New ideas, changed briefs, requested reviews and studies at least 30 days old enter the [market research queue](references/business.md#market-research-and-validation). Expired or superseded studies drop out of the ranking. With a current study, open **Priority** and choose **Add resources and goals** to update your constraints. Saving a change sets aside the old priority and queues a local [investment review](references/business.md#investment-review). Your note stays in the hub. It leaves market evidence and validation intact.

Changes to goals, stage, the latest operating period, project type, recorded evidence or any of the six validation scores also retire the old priority. Business overview and Today use the new priority after review. Validation informs the judgment about the next sale or savings. Daily traffic changes alone leave priority intact when validation scores stay the same.

Copy the request to an agent with local hub access or schedule a daily review separately. Sync reports first, check evidence, refresh market studies due for review, process investment reviews, update backlog proposals where authorized and read Today last. Market research needs web access. Browser reports require permission to view each dashboard. Installing the package creates no schedule and uploads no projects.

## Analyze operating data

Open **Analytics** in the hub (`?tab=analytics`) to see each project's latest period, dates and currency. Select a project (`?view=analytics`) to explore conversion, sales and net result. The chart compares periods of equal length and uses matching currencies for amounts. Review **Suggested check** and choose **Create task** to draft a follow-up.

### Connect daily reports

Choose **Connect with AI** in a registered project to check just that project, or in the hub to check the available projects matching your search. Demos are excluded. The scanner checks a limited set of local files for analytics tags and supported sources. It never runs project code. Open **Review sources** to see the scope, access status and last read. A detected tag alone cannot confirm that tracking is live.

After the first check, the hub refreshes enabled projects daily from **09:15 local time** while its launcher service runs. If you start it later, it checks then. To refresh manually, click the button again or run `python3 -I -B scripts/hub.py sync --instance "$ID"` with the board’s `instance` as `ID`. The standalone service can read the following sources without Codex.

| Source | What the hub reads |
| --- | --- |
| GitHub | Sign in to GitHub CLI with access to repository traffic. Install `gh` in `/opt/homebrew/bin`, `/usr/local/bin` or `/usr/bin`. A standard `.git/config` must identify a GitHub `origin`. The hub checks the repository name and write or admin access, skips forks and reads [daily traffic](https://docs.github.com/en/rest/metrics/traffic) through `gh`. Views, unique visitors, clones and unique cloners use UTC dates. |
| GitHub release packages | After verifying repository access, the hub also checks the latest stable release. It records cumulative downloads of identifiable installers and distribution archives with the version and local observation date. It skips source archives, checksums and unlabelled ZIPs. Repeated downloads can count more than once. Never sum snapshots or infer installs. |
| Editorial activity | Reads up to 90 complete days from [editorial.json](docs/metrics.md) in the board directory. Sample or unverified activity stays separate. |
| External usage | A trusted exporter can supply daily totals for games, desktop apps or AI products in `.handoffdeck/metrics.json`. Match the project instance and exclude self-tests, bots and simulated payments before marking the totals verified. The hub imports the latest 31 completed days. See [file format and metrics](docs/metrics.md). |

Choose a source and metric, then select a bar to see the day and count. Charts show up to 14 days. Gaps stay blank. The hub keeps up to 90 records for Editorial activity and 31 for each other provider per project in `projects.sqlite3`, along with report bindings, links and sync status. Keep that file and CLI output private. Platform totals stay separate from business periods. For example, a repository visitor need not be a paying customer.

<details>
<summary><strong>Optional Codex schedule for browser reports</strong></summary>

The standalone service never opens dashboards or reads browser sessions. Installation creates no scheduled task. Browser reports require a separately scheduled Codex task with permission to use the signed-in browser and local CLI. Use the same hub data directory as the app. Confirm the project and site before granting access.

Bind each verified report with `python3 -I -B scripts/hub.py bind-report --instance "$ID"`. Pass JSON on standard input, e.g. `{"provider":"search_console","scope":"www.example.com"}`. Use a lowercase hostname without a protocol. On shared sites, set `parent` to the shared domain for Cloudflare Web Analytics and A7s. Bind only a dedicated subdomain or an exact product page. Include the trailing slash for a page.

| Provider | Binding fields in addition to `provider` | What to verify and record |
| --- | --- | --- |
| `search_console` | `scope` such as `www.example.com` | HTTPS URL-prefix property, daily `clicks` and `impressions`. |
| `cloudflare` | `account`, `site` (both 32 lowercase hex digits), `scope` such as `app.example.com` or `example.com/product/en/`, optional `parent` | Exact host, exact path when supplied, bots excluded and seven-day window. Record `visits_7d` and `views_7d` as a snapshot today. |
| `a7s` | Dashboard `site`, `scope` such as `example.com/product/en/`, optional `parent` (required for `app.example.com/`) | Exact host and page in the `page_url` filter. Pair daily `visitors` and `views` for the same date. |
| `waitlist` | `account` (32 lowercase hex digits), `database` (D1 UUID), `scope` such as `app.example.com` | Only for a verified, project-specific launch list with one row per recipient. Use only `SELECT COUNT(*) AS waiting FROM recipients WHERE state='waiting'` in the official Cloudflare D1 console. Record `waiting` as a snapshot today. |

1. Run `sync` without `--daily` once after binding. To upgrade an older Cloudflare or A7s filter, rebind the same verified site and scope and refresh the job. Check the historical scope before reusing older totals.
2. Schedule `python3 -I -B scripts/hub.py sync --daily --instance "$ID"` after 09:00. Omit `--instance "$ID"` to check all registered non-demo projects. The command reuses completed checks since 09:00 and returns `browser_jobs` for the reporting agent. It does not fetch dashboards itself.
3. Verify each job's visible site, filters and date range. Send only aggregate counts to `python3 -I -B scripts/hub.py record-report --instance "$ID"` on standard input. Copy the job’s `provider`, `target` and `scope`. Use `state` of `synced` with `rows` containing `date` and `metrics`, including measured zeros. Daily counts use the last 31 completed days. Never sum snapshots or substitute whole-site totals. Use `rows: []` with `auth` for explicit access requirements, `empty` for confirmed absence or `error` for failures and unverified filters.
4. For a scheduled reassessment, [check evidence](references/business.md#project-evidence), refresh due studies and process investment reviews after recording results. If authorized, [refresh backlog suggestions](references/manager.md#backlog-review) for changed projects. Run `python3 -I -B scripts/hub.py today --lang en` last. Keep credentials, cookies and customer-level data out of the reports. If sign-in is needed, leave the job for the account owner.

</details>

### Add business periods

Analytics and **Business journey** share the same operating records. Start in a project or pick an input method in the hub and choose a project.

- **Manual entry** records one period. To correct a saved figure, use **Edit period**.
- **Import data** accepts a UTF-8 CSV or TSV table with headers, or a JSON array. Choose a file or paste up to 650,000 bytes. Download the CSV template for field names. Preview before confirming. Imports only append.
- **AI assistance** can match unfamiliar table headers with optional local Qwen. Only the column names go to the model. Review each match and resolve missing or duplicate fields before importing. **Copy prompt** gives you instructions for another assistant. You decide which redacted totals to share, then paste its JSON back for review.
- **API access** shows the local project interface for your own integration. Keep provider credentials in your adapter's secure storage.

<details>
<summary><strong>Record format and examples for the local CLI and API</strong></summary>

Each project holds up to 120 non-overlapping periods, inclusive of both dates. Each requires `YYYY-MM-DD` dates, a three-letter uppercase currency code and at least one count or amount. Use nonnegative counts and amounts with up to 12 integer digits. Only amounts can include decimals, up to two places. The source can contain up to 300 characters. Use strings for all 12 fields in CLI and API records, `""` for unknowns and `"0"` for confirmed zeros.

For a browser import, use the template headers or JSON field names below. You can omit optional fields. Local AI matching accepts 4–12 distinct column names, each up to 64 characters with at least one letter or Chinese character.

**CLI.** Set `ROOT` to the project directory and `ID` to the board's `instance` from initialization. Read the current journey version with `python3 -I -B board.py --project "$ROOT" --expect-instance "$ID" journey`. Save the example as `periods.json` with the actual version and your own data. For browser import, paste only the array inside `periods`.

```json
{
  "version": 0,
  "periods": [{
    "start": "2026-01-01", "end": "2026-01-07", "currency": "USD",
    "visitors": "120", "activated": "38", "buyers": "4", "returning": "",
    "gross": "50.00", "refunds": "0", "marketing": "8.00", "costs": "",
    "source": "Store"
  }]
}
```

Validate the batch without saving.

```sh
python3 -I -B board.py --project "$ROOT" --expect-instance "$ID" periods --append - < periods.json
```

Check the project, dates and the returned `added` and `total` counts. To append the reviewed batch, run the following command.

```sh
python3 -I -B board.py --project "$ROOT" --expect-instance "$ID" periods --append - --commit < periods.json
```

**HTTP.** On the local project server, read `GET /api/board`. Verify `instance` and `journey.version`. Send `POST /api/periods` to the same origin with `Content-Type: application/json` and the current `session` in `X-HandoffDeck-Session`. Keep that value private.

Add `"instance": "BOARD_UUID"` and `"commit": false` to the top level of the example, using the verified ID. A preview on an empty board returns `{"version":0,"added":1,"total":1,"committed":false}`. After review, resend with `"commit": true`. The request body limit is 650,000 bytes. If the version changes, re-read the records and validate again.

</details>

### Local playtests

If no source is confirmed, the hub suggests a starting point based on the project. A trusted offline playtest prepared by your agent can be opened in Analytics. Only sessions launched there count starts, finishes and replays in the same tab. Daily totals do not measure unique players, retention or market demand. Existing builds and saves stay separate.

Private snapshots live in `playtests/` in the hub data directory. They run on a separate loopback origin which expires after two idle hours. Install only trusted builds. No game or project data ships in the open-source package. For external testing, consider [GameAnalytics progression events](https://docs.gameanalytics.com/events-metrics-and-filtering/event-types/event-types-introduction/) after reviewing account access, costs and data-sharing permissions. See [agent instructions](SKILL.md) for local setup.

## Track business progress

In **Business journey**, select a step to record evidence, the next action, its owner and a review date. For example, open `?view=journey&step=validate` on a project to check demand. Record what potential users actually did. Completing a task leaves the evidence status unchanged. Choosing **Verified**, **Blocked** or **N/A** requires an explanation.

Convert the saved action to a task to copy the owner, evidence and review date into the board. The date is a reminder in the task notes. Editing the action unlinks its previous task and preserves the original. For AI drafts, review all steps, check **I reviewed the entire journey** and save.

Under **Operating metrics**, choose **Add period** and use one currency per inclusive date range. Ranges within a project cannot overlap. Count visitors, people who completed the core action, unique paying customers and active users who had used the product before. A returning user count alone cannot establish a cohort retention rate. Leave unknown figures blank and record a verified zero as `0`. Net result equals gross sales minus refunds, acquisition spending and other costs including fees. It stays unknown if any component is missing. These records are independent of **Revenue goals** and Portfolio status.

For CLI access run `python3 board.py --project "$ROOT" --expect-instance "$ID" journey` with the selected project folder and board ID. To save, send the entire edited object with its original version on standard input to the same command with `--set -`. Re-read on a conflict.

## Review a project plan

**Home** brings together the project description, aliases, mission, vision, North Star metric and OKRs. In **Release plan**, record where you intend to launch, the proposed price, your assumptions and what each milestone should achieve. A stage such as “After review” works when the date is unknown.

In **Revenue goals**, enter the period, target, actual revenue and budget cap. For example, a USD 500 target in the first seven days at USD 12.50 per sale takes 40 sales before fees and refunds. Use one currency and period for the figures. Leave unknown amounts blank. Enter `0` only for a verified zero. Editing a plan leaves the portfolio stage and revenue status unchanged.

- **First draft.** With local Qwen available, connecting a project in the web hub or first opening **Home** can start a draft for an untouched, empty profile. The local draft suggests what to validate and leaves new amounts blank. The board checks the profile version before writing. A saved edit takes precedence. If generation is unavailable, no template is saved automatically.
- **Revise.** On **Home**, choose **Draft with AI** and optionally describe your users, constraints or next launch. Choose **Fill missing sections** or **Rewrite overview, mission and vision**. Click **Generate draft** to preview and edit. Only **Save profile** applies the preview. Without a model, choose **Use template**. The preview identifies a local template if the model fails.
- **Confirm.** Saving a draft keeps it marked **Draft for review** unless you check **Plan reviewed** before saving. Confirmation records your decision on the board. It does not launch a product or spend the budget.

For CLI updates, read `profile`, keep its version and pass the complete JSON object to `profile --set -` on standard input. The `business` fields `price`, `target`, `current` and `cost` (budget cap) use nonnegative decimal strings, up to 12 digits before the decimal point and two after it. Use `""` for an unknown amount. Supply a three-letter uppercase `currency` code such as `USD` whenever you enter any amount.

<details>
<summary><strong>Local search, optional offline Qwen and storage</strong></summary>

- Search checks registered projects and a [bounded list of local folders](scripts/discovery.py), including `~/Projects`, `~/Developer`, `~/Code`, `~/Documents/Codex` and `~/.codex/worktrees`. It matches folder names, board names, package labels and README titles. Set `HANDOFFDECK_SEARCH_ROOTS` to absolute project parent directories to replace the search locations. Separate paths with a colon on macOS and Linux or a semicolon on Windows. Set it to an empty string to search registered projects only. Restart the hub after environment changes.
- Optionally supply a Qwen3 GGUF model and an offline-capable `llama-completion` executable. Put the model’s absolute path on one line in `qwen-model.txt` in the hub data directory or set `HANDOFFDECK_QWEN` to that path. The environment variable takes precedence. **Find projects** gives the model only your search description. Local name matching still works if the model is unavailable. The package contains no model.
- **Local drafts** can use the project name, summary, any extra context and up to five task titles with their stages. With Qwen available and no summary, context or tasks, HandoffDeck tries up to 500 characters from the beginning of `README.zh-CN.md` or `README.md` in the project root. It skips symbolic links. If only a name is available, the draft leaves the purpose open and suggests interview questions and a channel to explore.
- The launcher registers non-demo boards automatically. `board.py serve` and other standalone project commands stay local to one project until you choose **All projects** or connect explicitly. The hub keeps paths, names, demo flags, IDs, stages, revenue statuses, stage notes, market studies, resource notes and investment reviews in `projects.sqlite3` in the user data directory (macOS `~/Library/Application Support/HandoffDeck`). Set `HANDOFFDECK_HOME` to an absolute path for a separate index. Disconnecting leaves project files intact. Reconnecting the same board ID restores its stage and revenue status. After a move, disconnect the old entry before reconnecting. Stopping the hub leaves individual project servers running.

</details>

## Try a handoff

Open a terminal in the 0.47.0 source folder containing `board.py`.

```sh
python3 board.py --project demo init --demo --lang en
python3 board.py --project demo serve --open --lang en
```

The browser opens **Field Notes**, a fictional journal project with eight tasks. On subsequent visits run only the second command. Press Ctrl+C in the terminal to stop the server. Your cards stay on disk.

1. **Decide.** Go to **Board** and open **Choose a cover photo ratio**. In **Notes**, write “Use a square crop. Keep the original photo.” Set **Owner** to **AI** and save.
2. **Hand off.** Reopen that card and click **Copy handoff**. Paste it into a fresh coding session with terminal access to the same folder. Add the instruction below.
3. **Review.** Close the dialog. With the tab visible, the board checks for changes to tasks about every four seconds. Reopen the completed card to see the decision and confirmation together.

> Read back the choice, append a one-line confirmation and mark this decision done. Leave the photos, code and other tasks untouched.

<p align="center">
  <img src="docs/assets/handoff.en.png" width="560" alt="Completed cover decision. The original instruction is followed by a separate confirmation of the 1:1 crop.">
</p>

The copied prompt carries the board ID, task ID and CLI instructions. It leaves out the title and notes. The assistant reads the current record from disk. A mismatched board or stale version stops the update.

## Use it in your project

### Connect an AI assistant

To have your agent do the setup, [copy the prompt above](#install-or-update-with-one-prompt). The steps below are for manual installation.

Unzip either archive. In the `handoffdeck` folder containing `SKILL.md`, run the following command or ask your local assistant to run it.

```sh
python3 -I -B scripts/install_skill.py --user
```

Check for `~/.agents/skills/handoffdeck/SKILL.md`. Alternatively, place the whole `handoffdeck` directory in a compatible client's skills folder. Keep its scripts and web files together. Use one installation method. The assistant needs Python 3.9+, project file access and a local shell.

- **Cindy** — reopen the local project and enable `handoffdeck` in a new session.
- **Orca** — use a local workspace. Check discovery with `orca skills installed`. With Codex, invoke `$handoffdeck` in a new session.
- **T3 Code** — select the local Codex provider, open the project in a new thread and enter `$handoffdeck`. For remote workspaces, install on the host with access to the project files.

For one project replace `--user` with `--project "../my-project"`. Add `--claude` for clients scanning only `.claude/skills`. All clients share tasks and checkpoints. Codex history lookup, chat integration and dispatch depend on the host and permissions. Installing the Skill does not enable dispatch.

**Upgrading** — save work, stop the old server and back up the old folder, project `.handoffdeck` or `.relayboard` and hub data. Extract to a new directory. The installer refuses to overwrite a Skill. Move the previous Skill outside all skill search paths, retain custom edits and install the new version. Reopen the existing project using its original board.

Try this in a new chat.

> $handoffdeck Set up a board for this project. Add an AI task to test offline export and a shared task where I choose the file format. Give me the local link.

For multiple projects, ask Codex to find and connect boards by name. For example, “Find Field Notes and Trail Map. Connect existing boards. If a folder has no board, tell me before creating one.” When connecting a project, the Skill asks Codex to use authorized project evidence to draft missing goals, milestones and pricing assumptions where relevant. Existing decisions and stage records take precedence.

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

**Needs me** brings together your open decisions and shared tasks. **Workstreams** separates the main release from follow-up ideas. The Gantt chart keeps undated tasks in an unscheduled list.

![The Field Notes workstreams view separates four release stages from deferred improvements and follow-up features.](docs/assets/tracks.en.png)

## Explore the workflow and architecture

**Architecture** builds an interactive layered map locally. Select a module to inspect incoming and outgoing references and their evidence. The view rechecks changes every minute while visible. You can also rescan or download an HTML snapshot. A bounded static scan of conventional source locations skips links and sensitive paths and never runs project code. Inferred dependencies and SDK hints cannot establish deployment or service status. The module task list stays available even without readable sources.

Open **Workflow** to see how current tasks move through stages and branches.

With [Archify](https://github.com/tt-a1i/archify), Node.js and Chrome or Chromium installed locally, choose **Full screen** to explore the workflow or **Download HTML** to save a standalone snapshot. The live view refreshes when tasks or the selected Archify version change. Edits to the snapshot leave your board unchanged. Review the project name and sample task titles before sharing. Diagrams are cached in the hub data directory under `diagrams/`.

HandoffDeck uses the highest eligible stable version in `~/.agents/skills/archify` or `~/.codex/skills/archify`. Set `HANDOFFDECK_ARCHIFY` to the absolute path of a trusted Archify installation to select it explicitly, or to an empty string to turn off Archify workflow rendering.

## Check for updates

For an update, [send the same prompt](#install-or-update-with-one-prompt) to your agent. No version number is needed.

Every hub and project view shows the installed HandoffDeck and Archify versions in the footer. When you open the workspace and while the tab is active, HandoffDeck checks [HandoffDeck releases](https://github.com/bingomu/handoffdeck/releases/latest) and the [Archify stable manifest](https://archify.si/skill-updates/archify/stable.json) or [Archify releases](https://github.com/tt-a1i/archify/releases/latest). These requests omit project data, credentials and local versions. Automatic checks share a 24-hour cache in `versions.sqlite3`. A failed check leaves the latest version unconfirmed.

Choose **Check for updates** to refresh the result. **Copy for Agent** copies an installation or upgrade request for you to review and paste into your coding session. HandoffDeck never downloads or installs updates automatically. To disable all online version checks, set `HANDOFFDECK_UPDATE_CHECK_DISABLED=1` before starting the hub and project servers. Restart existing servers to apply environment changes.

Back up your boards, hub data and local customizations before upgrading. The manager and individual projects can have independent Skill copies. Check which copy serves each workspace before replacing files.

## What stays local

- **Storage.** New boards keep plaintext data in `.handoffdeck/tasks.sqlite3`. The hub keeps aggregate reports, source scopes, evidence revisions, resource notes, investment reviews, agent bindings and dispatch records in a separate local database. Include it in a full backup. Keep personal details, secrets and private paths out of source notes. Existing preview databases stay in place. Stop writers before copying the board directory for backup. Keep a recovery copy before restoring. Initialization adds a local ignore file. Exclude task data from shared archives.
- **Access.** The server binds to loopback. Keep the port private. Both parties need access to the same project files. Worktrees are separate by default, and copied databases retain their board IDs.
- **Agents.** The hub can extract project names offline. Project text grants no permissions. Confirmed development can send selected code and task details to Codex. Limit its scope and keep secrets out of cards, handoffs and receipts.

The UI supports English and Simplified Chinese. Switching languages leaves task text intact. Some terminal help and errors are in Chinese. We tested the handoff with Codex CLI on macOS. Other assistants can use the CLI with local file access. Claude Code has not been tested.

## Help and development

[Report an issue](https://github.com/bingomu/handoffdeck/issues/new) with your OS, Python version and steps using sample data. Please omit private notes and credentials. Small, focused pull requests are welcome.

Run `python3 -B -m unittest -v` from the source root. [Browser tests](tests/handoff.mjs) use Node.js, Playwright and Google Chrome. Run `node --test tests/*.mjs` with Playwright installed, or set `PLAYWRIGHT_MODULE` to its absolute entry file. Both suites use isolated projects.

[v0.1.0 archive](https://github.com/bingomu/handoffdeck/releases/tag/v0.1.0) · [MIT License](LICENSE)

© 2026  Made by Genzo · [X](https://x.com/robinham) · [GitHub](https://github.com/bingomu)
