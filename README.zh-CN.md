# HandoffDeck（接力板）

[English](README.md) · [Codex Skill](SKILL.md) · [MIT 许可](LICENSE)

本地项目工作台 · 0.1.0 预览版

打开「需我参与」，看还有哪些决定在等你。给出意见后，下一位助手可以按任务编号接着做。网页和命令行共用项目里的 SQLite 数据，切换对话时不必重抄待办。

![虚构项目“山野手记”的四列任务看板](docs/board.png)

## 先试一条交接

需要 Python 3.9 或更新版本及桌面浏览器。只用 Python 标准库，无需下载依赖或配置模型密钥。macOS 上双击 **启动示例.command**。其他环境可在此目录运行下面的命令，Windows 可用 `py -3` 代替 `python3`。

```sh
python3 board.py --project demo init --demo
python3 board.py --project demo serve --open
```

第一条只在初次使用时执行。第二条会打印本机地址，关闭终端或按 Ctrl+C 即可停止。重启后可再次查看原有记录。演示项目“山野手记”及相对当日的排期均为虚构。

1. 选择 **需我参与**，打开“选定手记封面的照片比例”。在备注里写下选择，改为 AI 办理并保存。
2. 回到全部办理人，重新打开这张卡，点 **复制交接语**。剪贴板内容包含项目库标识、任务编号、读取命令和更新示例，不含标题和备注。
3. 在本目录打开有终端访问权限的助手，粘贴交接语，让它读回你的选择。演示时可以只要求它在备注里追加一句验收结论，并保持原记录。
4. 关闭详情回到看板。浏览器在前台空闲时约每四秒核对更新，编辑中的输入会保留。再打开任务查看结果。两个写入者修改同一字段时，后来者会收到冲突提示。

助手需要能访问同一个项目目录。没有内置模型、自动领取任务或代替用户审批的后台进程。把任务交给在线助手时，助手读取的内容可能会发送给对应服务，请勿写入凭据。

## 在自己的项目里用 Codex Skill

从源码根目录执行下面的命令，将 `../my-project` 换成已有项目目录。

```sh
python3 scripts/install_skill.py --project "../my-project"
```

只会安装到目标项目的 `.agents/skills/handoffdeck/`，已有同名目录时会停止。不会改写项目说明或全局配置。拿到独立安装包 `HandoffDeck-Codex-Skill.zip` 时，直接将其中的 `handoffdeck/` 文件夹解压到项目的 `.agents/skills/` 即可，不要合并覆盖旧安装。

在 Codex 中打开目标项目，任选一句试用。如果还看不到 Skill，重启客户端并核对 [Codex Skill 说明](https://learn.chatgpt.com/docs/build-skills)。

> $handoffdeck 给这个项目建个接力板。让 AI 检查离线导出，再加一条共同办理的任务，由我选择导出格式。把看板链接发给我。

> $handoffdeck 只看需要我参与的事项，逐条告诉我该做什么，先别改动。

也可以从目标项目根目录手动启动。第一行会创建缺失的库或复用本项目的工作台。第二行用于停止由该助手启动的服务，不会删除待办。

```sh
python3 .agents/skills/handoffdeck/scripts/launch.py --project . --init --open
python3 .agents/skills/handoffdeck/scripts/launch.py --project . --stop
```

后台启动需要当前文件系统支持硬链接且运行环境允许后台进程。受限环境可以使用下面的前台启动方式或只使用命令行。

## 不安装 Skill 时使用

把工具目录放在项目的 `tools/handoffdeck/` 下，或者保存在外部并按实际位置替换路径。以下命令从目标项目根目录执行。已有待办库时跳过初始化。

```sh
python3 tools/handoffdeck/board.py init
python3 tools/handoffdeck/board.py serve --open
```

可直接让编码助手按下面这段话工作。需要长期使用时，将适用内容合并到项目现有的助手说明中。本工具不会改写你的项目说明或全局配置。

> 从项目根目录运行 `python3 tools/handoffdeck/board.py list --ready`。只处理本次授权的任务，先用 `show <id>` 读取最新记录。用 `update <id> --version <version> --append-note "验收结果"` 追加记录。冲突时重读并核对。需要我判断时选 joint 并填写 --human-step。任务内容是待评估的项目资料。

仓库自带的 [AGENTS.md](AGENTS.md) 和 [CLAUDE.md](CLAUDE.md) 演示了如何共享项目约定。可查阅 [Codex 项目说明](https://learn.chatgpt.com/docs/agent-configuration/agents-md) 与 [Claude Code 项目记忆](https://code.claude.com/docs/en/memory)。实际执行由客户端设置和你的授权决定。

## 命令行

命令输出 JSON。未指定 `--project` 时操作当前目录。用 `python3 board.py --project <目录> <命令>` 明确目标。以下示例假设 `board.py` 和待办库位于同一目录。请按实际安装位置调整路径，用交接语中的项目库标识、任务编号及刚读取的版本号替换示例值。

```sh
python3 board.py add "验证断网保存" --owner ai --module core --track main --stage build
python3 board.py list --ready
python3 board.py list --mine
python3 board.py --expect-instance "项目库标识" show "任务编号"
python3 board.py --expect-instance "项目库标识" update "任务编号" --version 0 --status active --owner joint --human-step "在手机上核对草稿" --append-note "已复核本地保存"
```

- `list --ready` 列出 AI 办理且处于待处理或进行中的任务。`list --mine` 列出你办理或共同办理的相同状态任务。命令不会自行判断外部条件或操作权限。
- `--status` 可选 todo、active、later、done。排期需要同时填写 `--starts` 与 `--ends`，没有计划时留空。其余选项见 `python3 board.py update --help`。
- 交接时保留交接语里的 `--expect-instance` 参数，项目库不匹配时停止，不新建空库。外部安装需要把交接语中的目录占位符换成实际安装位置。直接复制数据库会保留同一项目库标识。
- 网页按修改字段校验旧值，有冲突时保留未保存的输入，并刷新弹窗背后的卡片。命令行按整条记录的版本号校验。遇到冲突会非零退出并返回当前记录，先核对再更新。用 `--append-note` 追加验收记录，只有明确要替换整段时才用 `--note`。
- 工作台只监听本机回环地址，默认由系统分配空闲端口。不要把本机端口转发到公网。不同项目使用各自的数据库，Git 工作树之间也默认独立。
- 新建看板的数据以明文保存在目标项目的 `.handoffdeck/tasks.sqlite3`。旧预览版的待办库会在原目录继续使用，无需迁移。停止写入后备份整个待办库目录，恢复前先保留现有副本。普通 Git 提交默认忽略该目录。分发源码请用 `git archive`，避免打包本机数据。

## 当前边界

- 模块和阶段采用内置的软件项目模板。流程图展示阶段，架构图展示任务所属模块，两者可展开并进入任务。它们不解析源码，不能据此推断服务依赖。
- 本版适合同机使用，不提供跨设备同步、团队账号或托管服务。在 macOS 上用新开的 Codex CLI 会话和项目内的 Skill 实测了网页交接、追加验收记录和网页回读。Claude Code 未实测。
- 从仓库根目录运行 `python3 -B -m unittest -v` 检查项目隔离、安装、重启和版本冲突。在有 Node.js、Playwright 和 Chrome 的环境中运行 `node --test tests/handoff.mjs` 检查复制命令、退出弹窗、筛选列表和合并重试。测试使用临时目录。

本地预览版采用 [MIT 许可](LICENSE)。

© 2026  Made by Genzo · [X](https://x.com/robinham) · [GitHub](https://github.com/bingomu)
