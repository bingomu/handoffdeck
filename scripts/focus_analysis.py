"""Read-only, bounded suggestions from business periods and provider measurements."""
from datetime import date, timedelta
from decimal import Decimal
import re

from scripts.journey import AMOUNTS, COUNTS


def analysis_links(tasks):
    """Link converted suggestions by the date line prefilled in web/insights.js, never by raw notes."""
    links = {}
    for task in tasks:
        if task.get("module") == "data":
            label = task.get("note", "").partition("\n")[0].strip()
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?: – [0-9]{4}-[0-9]{2}-[0-9]{2})?", label):
                links[task["id"]] = label
    return links


def _period(record):
    start, end = record["start"], record["end"]
    return start if start == end else f"{start} – {end}"


def _business(periods, today, en):
    if not periods:
        return
    p = periods[0]  # Validated, newest first. Do not silently fall back to a different row.
    age = (today - date.fromisoformat(p["end"])).days
    if not 0 <= age <= 35:
        return
    period = _period(p)
    currency = p["currency"]
    visitors, activated, buyers, returning = (int(p[key]) if p.get(key) else None for key in COUNTS)

    def issue(score, key, title, reason, evidence, *, alert=True):
        return (score - min(age, 21),
                dict(key=f"{p['start']}-{p['end']}-{key}", titles=title, reason=reason[en], alert=alert,
                     period=period, evidence=period + " · " + evidence[en]))

    for n, label in [(activated, ("激活人数", "Activated")), (buyers, ("付费人数", "Payers")),
                     (returning, ("回访人数", "Returning"))]:
        if n is not None and visitors is not None and n > visitors:
            return issue(84, label[1].lower(), ("核对人数统计范围", "Check who was counted"),
                         (f"{label[0]} {n:,}，超过访客 {visitors:,}", f"{label[1]} {n:,} exceeds {visitors:,} visitors"),
                         ("核对渠道、统计时段和去重方式。", "Check channels, dates and deduplication."))
    if all(p.get(k) for k in AMOUNTS):
        amounts = {k: Decimal(p[k]) for k in AMOUNTS}
        expenses = dict(refunds=("退款", "refunds"), marketing=("获客投入", "acquisition spend"),
                        costs=("其他支出", "other costs"))
        loss = sum(amounts[k] for k in expenses) - amounts["gross"]
        if loss > 0:
            biggest = max(expenses, key=amounts.get)
            zh, english = expenses[biggest]
            value = f"{currency} {loss:,.2f}"
            amount = f"{currency} {amounts[biggest]:,.2f}"
            return issue(96, f"{biggest}-{currency}", (f"复查本期{zh}", f"Review {english}"),
                         (f"收支缺口 {value}", f"Net loss {value}"),
                         (f"最大扣减项为{zh} {amount}。核对明细，找出可以减少的一笔。",
                          f"Largest deduction was {english} at {amount}. Look for one avoidable expense."))

    if visitors is not None and visitors >= 20 and activated == 0 and not buyers:
        return issue(85, "no-activation", ("排查首次使用流程", "Inspect onboarding"),
                     (f"{visitors:,} 位访客，激活 0 人", f"0 activations from {visitors:,} visitors"),
                     ("确认激活口径，再复现新用户的首次操作。", "Check event coverage and try the first action."))
    if len(periods) < 2:
        return
    prev = periods[1]
    start, end = date.fromisoformat(p["start"]), date.fromisoformat(p["end"])
    before = date.fromisoformat(prev["end"])
    if (start - before).days != 1 or end - start != before - date.fromisoformat(prev["start"]):
        return
    if visitors is not None and visitors >= 20 and buyers is not None and prev.get("visitors") and prev.get("buyers"):
        old_visits, old_buyers = int(prev["visitors"]), int(prev["buyers"])
        if old_visits >= 20 and old_buyers <= old_visits and max(buyers, old_buyers) >= 3:
            last, now = Decimal(old_buyers) / old_visits, Decimal(buyers) / visitors
            if abs(now - last) >= Decimal("0.01"):
                rates = f"{last:.1%} → {now:.1%}"
                if not buyers:
                    title = "排查付费入口", "Inspect the purchase flow"
                elif now < last:
                    title = "按渠道复查付费率下降的环节", "Review conversion by channel"
                else:
                    title = "找出付费率提升的渠道", "Identify channels with conversion gains"
                proof = f"{buyers:,}/{visitors:,}"
                prior = f"{_period(prev)} · {old_buyers:,}/{old_visits:,}"
                return issue(89 if now < last else 51, "conversion-down" if now < last else "conversion-up",
                             title, (f"付费率 {rates}", f"Conversion {rates}"),
                             (f"付费人数 / 访客 {proof}。上期 {prior}。按渠道对比两期数据。",
                              f"Payers / visitors {proof}. Previous period {prior}. Compare both periods by channel."),
                             alert=now < last)
    if (visitors is not None and visitors >= 20 and activated is not None and (activated or not buyers)
            and prev.get("activated") and int(prev.get("visitors") or 0) >= 20):
        old = Decimal(prev["activated"]) / int(prev["visitors"])
        now = Decimal(activated) / visitors
        if old <= 1 and old - now >= Decimal("0.1"):
            rates = f"{old:.1%} → {now:.1%}"
            return issue(81, "activation-down", ("检查首次使用的流失点", "Review onboarding drop-off"),
                         (f"激活率 {rates}", f"Activation {rates}"),
                         (f"本期 {activated}/{visitors}。对比两期渠道与首次操作。",
                          f"{activated}/{visitors} this period. Compare channels and first actions."))
    if currency == prev["currency"] and p.get("gross") and prev.get("gross"):
        old, now = Decimal(prev["gross"]), Decimal(p["gross"])
        if old > 0 and abs(now - old) >= old * Decimal("0.2"):
            down = now < old
            delta = f"{(now - old) / old:+.1%}"
            value = f"{currency} {old:,.2f} → {now:,.2f}"
            return issue(78 if down else 48, ("sales-down-" if down else "sales-up-") + currency,
                         ("核对销售额下降的渠道", "Review sales declines by channel") if down else
                         ("找出销售增长的来源", "Trace sales growth"),
                         (f"销售总额 {delta}", f"Gross sales {delta}"),
                         (f"对比 {_period(prev)}，{value}。按渠道复查订单量与客单价。",
                          f"Compared with {_period(prev)}, {value}. Check orders and average value by channel."),
                         alert=down)


# Platform counts stay separate from business visitor, payer and sales totals.
# Each metric has a minimum previous count to avoid promoting trivial fluctuations.
_PLATFORMS = {
    "a7s": ("A7s", {"visitors": ("产品页访客", "product page visitors", 10),
                    "views": ("产品页浏览量", "product page views", 10)}),
    "cloudflare": ("Cloudflare", {"visits": ("访问次数", "visits", 10), "views": ("浏览量", "views", 10),
                                  "visits_7d": ("近 7 天访问次数", "7-day visits", 10),
                                  "views_7d": ("近 7 天浏览量", "7-day views", 10)}),
    "search_console": ("Search Console", {"clicks": ("搜索点击", "search clicks", 5),
                                         "impressions": ("搜索曝光", "search impressions", 20)}),
    "usage": ("App", {"players": ("玩家数", "players", 10),
                         "activations": ("激活数", "activations", 5),
                         "generations": ("生成数", "generations", 10),
                         "returning": ("回访数", "returns", 5),
                         "exports": ("导出数", "exports", 5),
                         "buyers": ("付费人数", "buyers", 3)}),
    "editorial": ("内容生产", {"delivered": ("可交付定稿", "delivery-ready drafts", 3)}),
    "github": ("GitHub", {"visitors": ("仓库独立访客", "unique repo visitors", 10),
                          "views": ("仓库浏览量", "repo views", 10),
                          "cloners": ("独立克隆者", "unique cloners", 5),
                          "clones": ("仓库克隆次数", "repo clones", 5)}),
}


def _comparisons(signals, provider, today):
    # A rolling snapshot is dated when observed. Only another snapshot exactly one
    # window earlier is comparable, even if more recent snapshots are available.
    windows = {1: {}, 7: {}}
    for record in signals:
        if record.get("provider") != provider:
            continue
        try:
            day = date.fromisoformat(record.get("date"))
        except (ValueError, TypeError):
            continue
        values = record.get("metrics")
        if not isinstance(values, dict):
            continue
        rolling = provider == "cloudflare" and ("visits_7d" in values or "views_7d" in values)
        age = (today - day).days
        if (0 <= age <= 14 if rolling else 1 <= age <= 7):
            days = windows[7 if rolling else 1]
            days[day] = values if day not in days else {}
    pairs = {}
    for span, days in windows.items():
        if len(days) < 2:
            continue
        end = max(days)
        start = end - timedelta(days=span)
        if start in days and (today - end).days <= 7:
            pairs[span] = start, end, days
    return pairs


def _signals(signals, today, en):
    for provider, (name, metrics) in _PLATFORMS.items():
        pairs = _comparisons(signals, provider, today)
        if not pairs:
            continue
        for field, (zh, english, minimum) in metrics.items():
            span = 7 if field.endswith("_7d") else 1
            if span not in pairs:
                continue
            start, end, days = pairs[span]
            old, now = days[start].get(field), days[end].get(field)
            if not all(re.fullmatch("[0-9]{1,15}", str(n)) for n in (old, now)):
                continue
            old, now = int(old), int(now)
            if old < minimum or (old - now) * 10 < 3 * old:
                continue
            reason = f"{old:,} → {now:,}"
            if provider == "editorial" and en:
                name = "Editorial activity"
            titles = f"核对{zh}下降的原因", f"Review the drop in {english}"
            dates = f"{start} → {end}"
            if span == 7:
                dates = ("Snapshots " if en else "快照日期 ") + dates
            evidence = f"{name} · {dates} · {english if en else zh} {reason}"
            exposures = days[end].get("impressions")
            if (provider == "search_console" and field == "clicks" and now == 0 and
                    re.fullmatch("[0-9]{1,15}", str(exposures)) and int(exposures) >= 20):
                titles = "排查搜索有曝光无点击的原因", "Review search impressions without clicks"
                evidence += (f" · {int(exposures):,} impressions. Review queries and result titles." if en else
                             f"。当天曝光 {int(exposures):,} 次，复查搜索词和页面标题。")
            elif provider == "usage":
                evidence += (" · Check the reporting window and product changes." if en else
                             "。复核统计周期和产品版本变化。")
            elif provider == "editorial":
                evidence += " · Check the approval queue and daily output." if en else "。复查审核积压和当日产出。"
            else:
                evidence += " · Check coverage and traffic sources." if en else "。核对采集范围与流量来源。"
            yield (68 + (old - now) * 10 // old - (today - end).days,
                   dict(key=f"{provider}-{field}-{end}", titles=titles, reason=f"{name} · {reason}", alert=True,
                        period=str(end), evidence=evidence, provider=provider, metric=field))


def context(project, today, en):
    """Explain active work with measured context. A stock is never a conversion rate."""
    signals = project.get("signals", [])
    recent = {s["provider"]: s for s in sorted(signals, key=lambda r: r["date"])
              if 0 <= (today - date.fromisoformat(s["date"])).days <= 1}
    wait = recent.get("waitlist", {})
    cf = recent.get("cloudflare", {})
    count = wait.get("metrics", {}).get("waiting")
    visits = cf.get("metrics", {}).get("visits_7d")
    if count is not None and visits is not None and cf["date"] == wait["date"]:
        return dict(provider="waitlist", metric="waiting", period=wait["date"],
                    reason=wait["date"] + (f" · {visits} visits in 7 days · {count} waiting now" if en else
                                           f" · 近 7 天访问 {visits} 次 · 当前待通知 {count} 人"),
                    evidence="Different windows. Activation unknown." if en else "两者周期不同，暂不能计算转化率。")
    if project.get("kind") == "internal":
        runs = [s for s in signals if s["provider"] == "editorial" and "delivered" in s["metrics"]
                and 1 <= (today - date.fromisoformat(s["date"])).days <= 90]
        if runs:
            approved = sum(s["metrics"].get("approved", 0) for s in runs)
            delivered = sum(s["metrics"]["delivered"] for s in runs)
            if approved:
                end = max(s["date"] for s in runs)
                return dict(provider="editorial", metric="delivered", period=end,
                            reason=(f"90 days · {approved} non-demo drafts approved · {delivered} final drafts" if en
                                    else f"近 90 天 · 非示例过审 {approved} 条 · 交付定稿 {delivered} 条"),
                            evidence=("Latest record " + end + ". Delivery time still unverified." if en else
                                      f"最近记录 {end}。交接节时仍需实测。"))


def analysis(project, today, en):
    """At most one candidate per board, sourced strictly from recorded facts."""
    periods = (project.get("journey") or {}).get("periods", [])
    signals = project.get("signals", (project.get("pulse") or {}).get("signals", []))
    reports = [_business(periods, today, en), *_signals(signals, today, en)]
    best = max(filter(None, reports), key=lambda row: row[0], default=None)
    if best:
        score, finding = best
        titles = finding.pop("titles")
        finding["title"] = titles[en]
        related = set()
        links = project.get("analysis_links", {})
        if not finding.get("provider"):
            related = {k for k, period in links.items() if period == finding["period"]}
        if not related:
            # An identical manual action should keep its owner across both UI languages.
            tasks = project.get("mine", []) + project.get("ai", [])
            related = {t["id"] for t in tasks if t["id"] not in links and t["title"].strip() in titles}
        return score, finding, related
