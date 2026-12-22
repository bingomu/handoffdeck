# 外部使用日报 · External usage totals

接力板可以读取游戏、桌面应用和 AI 产品的真实外部使用汇总。由可信的统计导出程序在项目的 `.handoffdeck/metrics.json` 投递 UTF-8 文件。仍使用旧版 `.relayboard` 的项目沿用原目录，不要另建目录。同步只读这个汇总文件，未发现文件时不会推断使用人数。

**先核对来源。** 导出程序应核实报表属于当前项目，排除本人自测、机器人、演示、沙盒和模拟交易，按本机自然日汇总，完成后再将临时文件原子替换为正式文件。只传汇总数字，不放邮箱、设备标识、文件名、用户内容、密钥或其他个人资料。不要将该文件加入版本库或分发包。可信性由提供方负责。`verified` 是提供方声明，接力板无法独立验证上游是否确实排除了测试。

## 格式 · Format

以下示例只说明结构。将 `instance` 与 `scripts/hub.py list` 中目标项目的实例标识核对一致。不要把示例数字写入实际项目。

```json
{
  "version": 1,
  "instance": "<project-instance>",
  "kind": "game",
  "origin": "external",
  "verified": true,
  "rows": [
    {"date": "2026-01-20", "metrics": {"players": 8, "completions": 5, "replays": 2, "buyers": 0}}
  ]
}
```

| kind | 可用字段 | 单位 |
| --- | --- | --- |
| `game` | `players`、`completions`、`replays`、`wishlists` | 当日玩家人数、完成试玩人数、复玩人数、愿望单新增数 |
| `desktop` | `downloads`、`activations`、`returning` | 下载次数、激活人数、回访人数 |
| `ai` | `generations`、`exports`、`returning` | 成功生成次数、导出次数、回访人数 |
| 以上各类 | `buyers` | 当日真实付费人数 |

- 人数在当天去重。不能将每天的人数相加当作跨日去重人数。完成试玩和复玩人数均不能超过已报告的玩家人数。
- 每天一行，只接受截至昨天的完整日期，最近 31 天参与同步。当天实际测得为零时填 `0`，没测的指标直接省略，整天没数据就省略该行。重报同一天时请提供该日所有已知指标。
- 单个文件不超过 128 KiB，最多 366 行日报。拒绝链接、重复日期、重复键、额外字段、空指标行，非整数和超出 0 至 10¹² 的数字。
- 录入后从「数据分析」启动一次检查。已启用的项目随日常同步刷新。格式不符、实例不匹配或已接入的文件消失时，不会用零覆盖历史。查看来源状态以辨别异常。

## English

A trusted exporter can atomically replace `.handoffdeck/metrics.json` in an existing project. Legacy projects keep using their original `.relayboard` directory. Match the project instance from `scripts/hub.py list` and keep the file private. Supply only verified external totals. The exporter must exclude personal use, bots, QA and simulated sales before setting `verified` to true. This declaration is not independent authentication. Never include personal data or credentials.

Use the format and fields above. Report one row per complete local day through yesterday. Count people once per day for players, demo completions, replays, activations, returning users and buyers. Count new wishlist additions, downloads, successful generations and exports as events. Include measured zeroes and omit unknown metrics. Send all known fields together when correcting a date. The reader accepts a regular UTF-8 file of at most 128 KiB and 366 distinct dates. It imports the latest 31 completed days. Trigger an initial check in Analytics to enable daily refresh.

## 内容生产日报 / Editorial activity

可选的内部日报与外部使用数据分开。可信导出程序可在看板目录下写入 `editorial.json`，使用同样的版本、项目标识、日期和文件限制。只提供已核对的汇总，不提供原稿、姓名或客户数据。下例为虚构数据。

```json
{
  "version": 1, "origin": "internal", "verified": true, "kind": "editorial",
  "instance": "REPLACE_WITH_BOARD_INSTANCE",
  "rows": [
    {"date": "2026-01-20", "metrics": {"submitted": 7, "approved": 5, "delivered": 3, "sample_submitted": 1}}
  ]
}
```

Use this optional report for daily counts of submitted, approved and finalized drafts.
Report sample or unverified events only under `sample_submitted` and `sample_approved`.
Use the same file limits and board ID as above. Use complete local days, omit unknown counts,
and replace the file atomically. Analytics keeps 90 days. Opt-in project history can backfill
up to 366 days. Internal activity does not establish customer usage or sales.
