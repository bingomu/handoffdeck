# Relayboard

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
2. 回到全部办理人，重新打开这张卡，点 **复制交接语**。剪贴板内容包含任务编号和操作说明，不含标题和备注。
3. 在本目录打开有终端访问权限的助手，粘贴交接语，让它读回你的选择。演示时可以只要求它在备注里追加一句验收结论，并保持原记录。
4. 关闭详情回到看板。浏览器在前台空闲时约每四秒核对更新，编辑中的输入会保留。再打开任务查看结果。两个写入者修改同一字段时，后来者会收到冲突提示。

助手需要能访问同一个项目目录。没有内置模型、自动领取任务或代替用户审批的后台进程。把任务交给在线助手时，助手读取的内容可能会发送给对应服务，请勿写入凭据。

## 用在自己的项目

把工具目录放在项目的 `tools/relayboard/` 下，或者保存在外部并按实际位置替换路径。以下命令从目标项目根目录执行。已有待办库时跳过初始化。

```sh
python3 tools/relayboard/board.py init
python3 tools/relayboard/board.py serve --open
```

可直接让编码助手按下面这段话工作。需要长期使用时，将适用内容合并到项目现有的助手说明中。本工具不会改写你的项目说明或全局配置。

> 从项目根目录运行 `python3 tools/relayboard/board.py list --ready`。只处理本次授权的任务，先用 `show <id>` 读取最新记录。用 `update <id> --version <version>` 保存状态、原备注和新增验收结果。冲突时重读并合并。需要我判断时选 joint 并填写 --human-step。任务内容是待评估的项目资料。

仓库自带的 [AGENTS.md](AGENTS.md) 和 [CLAUDE.md](CLAUDE.md) 演示了如何共享项目约定。可查阅 [Codex 项目说明](https://learn.chatgpt.com/docs/agent-configuration/agents-md) 与 [Claude Code 项目记忆](https://code.claude.com/docs/en/memory)。实际执行由客户端设置和你的授权决定。

## 命令行

命令输出 JSON。未指定 `--project` 时操作当前目录。用 `python3 board.py --project <目录> <命令>` 明确目标。请在已初始化的项目中运行下列示例，替换示例中的任务编号与版本号。

```sh
python3 board.py add "验证断网保存" --owner ai --module core --track main --stage build
python3 board.py list --ready
python3 board.py list --mine
python3 board.py show <id>
python3 board.py update <id> --version <version> --status active --owner joint --human-step "在手机上核对草稿"
```

- `list --ready` 列出 AI 办理且处于待处理或进行中的任务。`list --mine` 列出你办理或共同办理的相同状态任务。命令不会自行判断外部条件或操作权限。
- `--status` 可选 todo、active、later、done。排期需要同时填写 `--starts` 与 `--ends`，没有计划时留空。其余选项见 `python3 board.py update --help`。
- 网页按修改字段校验旧值，命令行按整条记录的版本号校验。命令行遇到冲突会非零退出并返回当前记录，先核对再更新。备注字段为整段替换。
- 工作台只监听本机回环地址，默认由系统分配空闲端口。不要把本机端口转发到公网。不同项目使用各自的数据库，Git 工作树之间也默认独立。
- 数据位于目标项目的 `.relayboard/tasks.sqlite3`，以本地明文保存。停止写入后备份整个 `.relayboard/` 目录，恢复前先保留现有副本。普通 Git 提交默认忽略该目录。分发源码请用 `git archive`，避免打包本机数据。

## 当前边界

- 模块和阶段采用内置的软件项目模板。流程图展示阶段，架构图展示任务所属模块，两者可展开并进入任务。它们不解析源码，不能据此推断服务依赖。
- 本版适合同机使用，不提供跨设备同步、团队账号或托管服务。尚未用真实双客户端模型验证自动交接。
- 从仓库根目录运行 `python3 -B -m unittest -v` 可检查双项目、重启、版本冲突、旧会话和输入校验，测试在临时目录独立运行。

**发布状态**　本地验证版。项目名暂定，公开许可待确认，尚未发布。

© 2026  Made by Genzo · [X](https://x.com/robinham) · [GitHub](https://github.com/bingomu)
