# Decision evidence / 拍板前核对

Use the installed Skill directory as `SKILL` and the selected project as `ROOT`. Keep the current authorization and project identity.

### 拍板前核对

已绑定的 `provider` 先看首页和接续点共用的核对结果。Cloudflare 的 `scope` 只证明目标账号和 Workers 权限范围匹配，获准操作时按 `profile` 使用对应 Wrangler 登录，不能据此部署或发布。只有首页本人点击「登录 Cloudflare」才发起授权。已验收的预发布流程不反推云端部署权限。正式包签名只复核本机身份是否可用，不代替团队确认、公证或上传授权。账单实扣、参考汇率折算与用完剩余额度的估计分开看，预留不重复计费。来源失效时保留提醒。接续命令保持本机只读，接力板首页按需复核已绑定来源，不触发模型、派工或额外扫描。

首页 `attention` 和接续 `resume` 的 `checks` 来自同一组本机证据。先看预算、临期、权限与依据变化，再说真正需要用户拍板的事。每项都按项目和原事项核对。保留 `settled` 的决定，`later` 等待条件，`manual` 只说本人或外部实际要做的步骤，`verify` 在已有授权内先补证据。旧交接语、旧选项或无关进展不能推翻已有决定。`recheck` 先核对变化依据，不重放旧问题。缺账、信息过时、看板失联或权限未核实时不能报平安。接续、记录证据和选择方案均不扩大授权。

在现有获准的交接或证据整理中，用本轮已核实的决定、账单、有效期和权限变更更新每日名单内的相关项目。让 Agent 承担整理，无需用户另填表。不新增任务、扫描、模型调用或定时作业。只读会话跳过写入。先核对总览和项目实例，运行 `python3 -I -B "$SKILL/scripts/hub.py" --daily-only decision-checks --expect-instance "$HUB" --instance "$INSTANCE"`。有实质变化才加 `--save`，标准输入为 JSON，包含本次读取的 `token` 及 `changes`。冲突时重读原证据。保留其他事项。

- `changes` 用稳定的英文短名为键。值含 `kind, subject, summary, source`，简写对象、结论、来源和适用范围。不要放凭据、私人路径或原始对话。已核实解除的提醒可传 null，保留旧版。
- `settled/later/manual/verify` 加确切的 `key`（原任务编号或 `plan:` 加路线项编号，路线项用原题），可附依赖任务编号数组 `refs`。延后项可指定 `until_stage` 为 ready、released 或 operating。本人决定须有明确证据，不能以建议、同名或沉默推断。不要代替验收。
- 每个预算周期和币种单独用 `budget`，填 `currency` 三位大写币种、`limit` 上限、`spent` 实付、`committed` 已承诺未付、`forecast` 本期预计总额，金额为十进制字符串，未知金额填 null，上限须已知。`as_of` 为核账日 YYYY-MM-DD。没有汇率依据时不相加。
- `deadline` 加含时区偏移的 ISO 时间 `at` 和提前小时数 `hours`。到期后也须保留，直至核实解除。`authority` 记清允许和禁止范围，变更时 `changed` 为 true。经核对且范围未再变才可记 false，不能据此执行外部操作。
