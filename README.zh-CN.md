<p align="center">
  <img src="docs/assets/cover.zh-CN.png" width="100%" alt="HandoffDeck 接力板，换个会话也能接着上次的进度做">
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> &nbsp; / &nbsp;
  <a href="https://github.com/bingomu/handoffdeck/releases/download/v0.1.0/HandoffDeck-0.1.0.zip"><strong>下载工作台</strong></a> ·
  <a href="https://github.com/bingomu/handoffdeck/releases/download/v0.1.0/HandoffDeck-Codex-Skill.zip">Codex Skill</a> ·
  <a href="https://github.com/bingomu/handoffdeck/releases/tag/v0.1.0">v0.1.0</a> · <a href="LICENSE">MIT</a>
</p>

**接力板是你和 AI 编程助手共用的本地项目工作台。** 打开「需要我参与」，只看等你拍板或验收的事项。把决定写在卡片上，新开的 Codex 会话就能接着做，验收结果也写回同一张卡。

<picture>
  <source media="(max-width: 560px)" srcset="docs/assets/decisions-mobile.zh-CN.png">
  <img src="docs/assets/decisions.zh-CN.png" width="100%" alt="山野手记示例项目按推进顺序筛出两件需要我参与的事，选择封面比例和在手机上验收离线记录。">
</picture>

网页、命令行和可选的 Codex Skill 共用项目里的 SQLite 数据库。运行工作台只需 **Python 3.9 或更新版本**和现代浏览器，无需安装第三方依赖、注册账号或配置模型密钥。

## 先试一次交接

[下载工作台 ZIP](https://github.com/bingomu/handoffdeck/releases/download/v0.1.0/HandoffDeck-0.1.0.zip) 并解压。macOS 用户可双击 **启动示例.command**。也可以在包含 `board.py` 的目录里打开终端，运行下面两行。

```sh
python3 board.py --project demo init --demo --lang zh
python3 board.py --project demo serve --open --lang zh
```

浏览器会打开虚构的「山野手记」项目，里面有 8 条示例待办。第一行只运行一次。以后用第二行重新打开，回到终端按 Ctrl+C 就能停止服务，记录会保留。

1. **留下决定。** 在「推进顺序」里点「需要我参与」，打开「选定手记封面的照片比例」。备注填写「封面用正方形，保留原图」，将办理人改成「AI 办理」，保存。
2. **交给新会话。** 切回「全部待办」，打开同一张卡，点「复制交接语」。在当前源码目录打开一个能用终端的 Codex 会话，粘贴交接语，再补上下面这句话。
3. **核对结果。** 关闭详情。看板在前台空闲时约每四秒检查一次更新。到「已完成」中重新打开这张卡，原来的决定和助手追加的确认记录都应该在。

> 请读回我选的比例，在原备注后追加一句确认结果，并将这项决定标为完成。不要改动照片、代码或其他任务。

交接语含项目库标识、任务编号和读写命令，省去了标题和备注。助手在本地读取最新记录。进错项目会被拦住，使用旧版本写入也会收到冲突提示。

## 用在自己的项目

### 配合 Codex

[下载独立 Skill 包](https://github.com/bingomu/handoffdeck/releases/download/v0.1.0/HandoffDeck-Codex-Skill.zip)，把压缩包里的 **handoffdeck** 文件夹解压到项目的 `.agents/skills/` 下。确认路径为 `.agents/skills/handoffdeck/SKILL.md`，在 Codex 中打开该项目，试着用下面这句话创建看板。

> $handoffdeck 给这个项目建个接力板。让 AI 检查离线导出，再加一条共同办理的任务，由我选择导出格式。把本地看板链接发给我。

换个会话后，可以只看自己要做的事。

> $handoffdeck 只看需要我参与的事项，逐条告诉我下一步该做什么，先别改动看板。

<details>
<summary><strong>从源码安装、重新打开和移除 Skill</strong></summary>

从工作台源码目录运行下面的命令，把 `../my-project` 换成已有项目目录。

```sh
python3 scripts/install_skill.py --project "../my-project"
```

安装脚本只复制 Skill 运行文件及许可，遇到同名安装会停止。原有项目说明和全局配置保持不变。如果 Codex 找不到 Skill，先检查是否多套了一层目录，再重启 Codex。也可参考 [Codex Skill 说明](https://learn.chatgpt.com/docs/build-skills)。

下面的命令从**目标项目根目录**执行。第一行会打开或复用该项目的工作台，第二行用于停止服务。

```sh
python3 .agents/skills/handoffdeck/scripts/launch.py --project . --init --open
python3 .agents/skills/handoffdeck/scripts/launch.py --project . --stop
```

后台启动需要文件系统支持硬链接，运行环境允许后台进程。受限环境可用下方的前台命令。卸载时先停止服务，仅移除安装的 Skill 目录，保留待办库。升级前请备份自己对 Skill 的修改。

</details>

### 直接使用命令行

工具可以保存在项目外。以下命令从工作台源码目录运行，把路径换成实际项目目录。已有待办库时跳过 `init`。

```sh
project="../my-project"
python3 board.py --project "$project" init
python3 board.py --project "$project" add "验证离线导出" --owner ai --module quality
python3 board.py --project "$project" list --ready
python3 board.py --project "$project" serve --open --lang zh
```

<details>
<summary><strong>读取单条待办，保留已有反馈</strong></summary>

命令输出 JSON。用初始化结果或交接语里的项目库标识、`add` 或 `list` 返回的任务编号，以及 `show` 刚读到的版本号替换示例值。

```sh
instance="项目库标识"
id="任务编号"
python3 board.py --project "$project" --expect-instance "$instance" show "$id"
version=0
python3 board.py --project "$project" --expect-instance "$instance" update "$id" \
  --version "$version" --status active --owner joint \
  --human-step "选择 CSV 或 JSON" --append-note "已准备好两种格式的样例。"
```

| 想做什么 | 命令或参数 |
| --- | --- |
| 查看自己或双方正在办理、等待办理的事项 | `list --mine` |
| 查看 AI 待办和进行中的事项 | `list --ready` |
| 读回一条任务的最新内容 | `show ID` |
| 保留原文并追加记录 | `update ID --version N --append-note "…"` |
| 整段替换原备注 | `--note` |

版本冲突时命令会非零退出并返回当前记录，先核对再合并。网页会检查改动过的字段，冲突时保留未保存的输入。若使用外部工具目录，请把交接语中的占位路径换成实际位置。找不到原库时不要另建空库。

</details>

## 看清哪些事情已经排期

「山野手记」的 8 条待办中，5 条有起止日期，另外 3 条留在「待排期」。点进甘特图上的任务就能修改日期。主干与分支用来区分本次交付和后续想法。流程图和架构图按阶段、模块展示待办，不会扫描源码推断依赖。

![甘特图按日期展示从离线保存到整理试用包的五项工作，并标出各项任务的办理人。](docs/assets/schedule.zh-CN.png)

## 数据和使用范围

- **存储。** 新项目的待办以明文存放在 `.handoffdeck/tasks.sqlite3`，旧预览库会在原目录继续使用。备份前停止写入，复制整个待办库目录。恢复前保留当前副本。初始化会写入忽略规则，分享压缩包时也请排除本地待办。
- **访问。** 服务只监听本机回环地址，请勿转发到公网。交接双方需能访问同一项目文件。不同 Git 工作树默认独立，直接复制数据库会保留原库标识。
- **助手。** 由你决定何时交接。工作台本身不会调用模型或自动派发任务。助手可能将读取的内容发送给相应服务，请勿在任务里写凭据，并明确授权范围。

界面支持简体中文和英文，切换语言时任务原文保持不变。已在 macOS 上用 Codex CLI 实测交接。其他能读写同一项目的助手可按命令行流程接入。Claude Code 尚未实测。

## 反馈与开发

[报告问题](https://github.com/bingomu/handoffdeck/issues/new)时，请附操作系统、Python 版本及示例项目的复现步骤，隐去私人记录和凭据。欢迎提交聚焦单个问题的改进。

从源码根目录运行 `python3 -B -m unittest -v`。[浏览器测试](tests/handoff.mjs)还需要 Node.js、Playwright 和 Google Chrome。安装 Playwright 后运行 `node --test tests/handoff.mjs`，也可以用 `PLAYWRIGHT_MODULE` 指定其入口文件的绝对路径。两组测试均使用隔离项目。

[下载和校验文件](https://github.com/bingomu/handoffdeck/releases/tag/v0.1.0) · [MIT 许可](LICENSE)

© 2026  Made by Genzo · [X](https://x.com/robinham) · [GitHub](https://github.com/bingomu)
