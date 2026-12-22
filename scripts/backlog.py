"""Dependency-aware project roadmaps. Reading and reviewing suggestions never dispatches work."""
from datetime import date
import heapq
import json
import re
import sqlite3

from board import Problem
from scripts import agent, development, dispatch, evidence, focus_analysis, investment, pulse, relay, research
from scripts.journey import STEPS

_PHASES = ("product", "release", "sales", "delivery", "operate")
_NODE = {"key", "phase", "owner", "depends_on"}
_RANK = ("impact", "urgency", "effort")
_FIELDS = {"title": 160, "criteria": 400, "reason": 160}
_PRIORITY = {"P0": (5, 5), "P1": (4, 4), "P2": (3, 2), "": (3, 3)}
_LABELS = dict(validate="需求验证", build="产品交付", launch="发行准备", attract="获客", pay="付费",
               retain="留存", profit="利润")
_PRIVATE = re.compile(r"(?:https?://|(?:/Users/|/home/)|[A-Za-z]:[\\/])\S+|[\w.+-]+@[\w.-]+\.[a-zA-Z]+|"
                      r"(?:密码|验证码|密钥|(?i:token|password|secret|api[_-]?key))\s*[=:：]\s*\S+")
_OUTCOMES = {"launch": "上线", "revenue": "变现", "experience": "使用体验", "delivery": "交付",
             "support": "辅助", "measurement": "统计"}
# Classify the deliverable, never supporting facts in the rationale (such as last week's traffic).
_MEASUREMENT = re.compile(
    r"^(?:(?:按|在|为|给).{1,28})?(?:新增|增加|添加|开发|实现|补齐|接入|优化|完善|本地|自动)?"
    r"(?:每周|每日|用户|使用|行为|数据|事件|转化|运营|复玩|留存){0,3}"
    r"(?:统计|埋点|采集|追踪|监测|分析报表|转化漏斗)|"
    r"(?:统计|埋点|计数器|分析报表|周报|数据看板|转化漏斗|转化率|复玩率|使用率|趋势图)(?:功能|模块|面板|报告|图表|页面|系统|工具|接入)?[。！]?$|"
    r"(?:记录|计算|区分|汇总|展示|追踪|衡量|收集|分析).{0,48}(?:人数|天数|次数|比例|占比|时长|耗时|活跃度|开局数|转化|中途重试)|"
    r"\b(?:track|measure|count|instrument)\b.*\b(?:events?|users?|conversions?|retention|usage|sessions?|clicks?)\b|"
    r"\b(?:telemetry|analytics|instrumentation|metrics dashboard)\b", re.I)
_SUPPORT = re.compile(r"^(?:整理|梳理|列出|编写|起草|试算|测算|估算|拟定|调研|撰写)|"
                      r"(?:成本测算|试算|核算|验收清单|检查清单|调研报告|复盘报告|计划书|评估表)|"
                      r"\b(?:draft a|checklist|estimate costs)\b", re.I)
_KINDS = ("feature", "improve", "fix")
_ONLY_LOCAL = "只使用本地样例，给出正常情况和边界情况的自动化测试结果。"


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS backlog_reviews (
               id INTEGER PRIMARY KEY, instance TEXT NOT NULL, path TEXT NOT NULL, brief TEXT NOT NULL,
               snapshot TEXT NOT NULL, reviewed TEXT NOT NULL, suggestions TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS backlog_checks (
               id INTEGER PRIMARY KEY, instance TEXT NOT NULL, path TEXT NOT NULL, step TEXT NOT NULL,
               digest TEXT NOT NULL, evidence TEXT NOT NULL, checked TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS plan_history ON backlog_reviews(instance,path,id)")


def _clean(text, length=130):
    return _PRIVATE.sub("〔省略〕", agent._clean(text, length * 2))[:length]


def _key(title):
    return re.sub(r"[\W_]+", "", title).casefold()


def _read_plan(raw):
    """Accept v0.18 arrays without rewriting their history; new reviews separate decisions from code."""
    doc = json.loads(raw)
    if isinstance(doc, list):
        _validate(doc)
        return {}, "", doc
    if not isinstance(doc, dict) or set(doc) != {"gaps", "decision", "items"}:
        raise Problem("请分别提供上线与变现差距、人工决定及开发建议。")
    gaps, decision, items = doc["gaps"], doc["decision"], doc["items"]
    if not isinstance(gaps, dict) or set(gaps) != {"launch", "revenue"}:
        raise Problem("请说明项目的上线和变现差距。")
    for v in [*gaps.values(), decision]:
        if (not isinstance(v, str) or len(v) > 160 or not v.isprintable() or v.strip() != v
                or agent._PRIVATE.search(v) or _PRIVATE.search(v)):
            raise Problem("项目差距和待决定事项请用简短文字，不含链接、个人信息或凭据。")
    if not all(gaps.values()):
        raise Problem("请说明每个阶段的实际差距，证据不足时写明未知原因。")
    _validate(items, outcomes=True)
    return gaps, decision, items


def _ordered(rows, priority):
    """Kahn's algorithm with a priority queue. Long paths do not consume the call stack."""
    nodes = {r["key"]: r for r in rows}
    remaining = {k: len(r["depends_on"]) for k, r in nodes.items()}
    children = {k: [] for k in nodes}
    available = []
    for k, row in nodes.items():
        if remaining[k] == 0:
            heapq.heappush(available, (priority(row), k))
        for parent in row["depends_on"]:
            if parent not in children:
                raise Problem("前置任务须来自同一项目的本次路线。")
            children[parent].append(k)
    while available:
        _, k = heapq.heappop(available)
        yield nodes[k]
        del remaining[k]
        for child in children[k]:
            remaining[child] -= 1
            if not remaining[child]:
                heapq.heappush(available, (priority(nodes[child]), child))
    if remaining:
        raise Problem("前置任务不能指向自己或形成循环。")


def _validate(batch, outcomes=False):
    if outcomes and batch == []:
        return
    err = Problem("请提供互不重复的任务、依据与验收标准。")
    if not isinstance(batch, list) or not batch:
        raise err
    seen, keys, links = set(), set(), set()
    fields = {*_FIELDS, *_RANK, "kind", "focus"}
    if outcomes:
        fields.add("outcome")
    roadmap = outcomes and isinstance(batch[0], dict) and "key" in batch[0]
    if roadmap:
        fields.update(_NODE)
    for row in batch:
        if (not isinstance(row, dict) or not (set(row) == fields or roadmap and set(row) == fields | {"task_id"})
                or (outcomes and (not isinstance(row["outcome"], str) or row["outcome"] not in _OUTCOMES))
                or row["kind"] not in _KINDS or row["focus"] not in STEPS[1:]
                or any(type(row[k]) is not int or not 1 <= row[k] <= 5 for k in _RANK)):
            raise err
        if roadmap:
            key, deps = row["key"], row["depends_on"]
            if (not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key) or key in keys
                    or row["phase"] not in _PHASES or row["owner"] not in ("ai", "human", "joint")
                    or not isinstance(deps, list) or not all(isinstance(d, str) for d in deps)
                    or len(set(deps)) != len(deps)):
                raise Problem("请核对任务标识、阶段、负责人和前置关系。")
            keys.add(key)
            if "task_id" in row:
                ref = row["task_id"]
                if not isinstance(ref, str) or not ref or ref in links:
                    raise Problem("每条原待办只能关联一次。")
                links.add(ref)
        for k, limit in _FIELDS.items():
            v = row[k]
            if (not isinstance(v, str) or not v.strip() or len(v) > limit or v.strip() != v or not v.isprintable()
                    or agent._PRIVATE.search(v) or _PRIVATE.search(v)
                    or (k != "reason" and row.get("owner", "ai") == "ai"
                        and (not development._safe(v) or development._DEVICE.search(v)))):
                raise Problem(f"请核对第 {len(seen)+1} 项的 {k}，AI 仅限本机工作，不含个人信息或凭据。")
        key = _key(row["title"])
        if not key or key in seen:
            raise err
        seen.add(key)
    if roadmap:
        list(_ordered(batch, lambda row: 0))


def _observations(p, day):
    """Select a dated observation. Never conflate traffic, forecasts and cash receipts."""
    periods = evidence.periods(p["journey"], day)
    p = dict(p, journey=dict(p["journey"], periods=periods))
    finding = focus_analysis.analysis(p, day, False)
    context = focus_analysis.context(p, day, False)
    alerts = []
    lines = []
    if finding:
        _, value, _ = finding
        lines.append(_clean(value["evidence"]))
        if value.get("alert"):
            alerts.append(value["reason"])
    if context:
        lines.append(_clean(context["reason"] + "。" + context["evidence"]))
    recent = {}
    for record in sorted(p["signals"], key=lambda s: s["date"]):
        if 0 <= (day - date.fromisoformat(record["date"])).days <= 35:
            recent[record["provider"]] = record
    labels = (("cloudflare", "visits_7d", "Cloudflare 近 7 天访问", "次"),
              ("github_release", "package_downloads", "GitHub 发行包累计下载", "次"),
              ("usage", "activations", "激活", "次"), ("usage", "exports", "导出", "次"),
              ("usage", "players", "游玩人数", "人"), ("play", "starts", "本机开局", "次"),
              ("search_console", "impressions", "Google 搜索曝光", "次"), ("a7s", "visitors", "A7s 访客", "人"))
    if not context:
        for provider, field, label, unit in labels:
            record = recent.get(provider)
            if record and field in record["metrics"]:
                lines.append(f"{record['date']} · {label} {record['metrics'][field]} {unit}")
                break
    if periods:
        latest = periods[0]
        values = [desc + str(latest[k]) for k, desc in (("visitors", "访客 "), ("buyers", "付费人数 "),
                                                         ("gross", latest["currency"] + " 销售额 "))
                  if latest.get(k) not in ("", None)]
        if values:
            lines.append(f"{latest['start']} 至 {latest['end']} · " + "，".join(values))
    return list(dict.fromkeys(lines))[:3], bool(alerts)


def _roadmap_snapshot(p, tasks):
    return dispatch._hash(["roadmap-v1", p["brief"], p["checks"], p["receipts"], p["stage"], p["stage_note"],
                           p["revenue"], p["profile"], p["journey"], p["investment"], p["facts"],
                           p["evidence_revision"], sorted(tasks)])


def _project(db, uid):
    from scripts.hub import Hub, summary
    board, path, eligible = development._project(db, uid, "backlog")
    p = dict(summary(board, for_today=True, for_investment=True), **Hub.read_stage(db, uid))
    p["pulse"] = pulse.read(db, uid, path)[1]
    live = {s["provider"] for s in p["pulse"]["sources"] if s["state"] == "synced"}
    p["signals"] = [s for s in p["pulse"]["signals"] if s["provider"] in live]
    evidence.enrich(db, p)
    day = date.today()
    market = research._read(db, p, day)[2]
    allocation = investment._read(db, p, market)[2]
    # A canvas review changes live prioritization without invalidating approved scopes.
    from scripts import canvas_review
    p["investment"] = allocation.get("score")
    p["reviewed_priority"] = canvas_review.adjust(allocation, canvas_review.brief(db, p, market)).get("score")
    p["facts"], p["alert"] = _observations(p, day)
    p["eligible"] = eligible["tasks"]
    p["tasks"] = board.items()
    p["titles"] = {_key(t["title"]) for t in p["tasks"]}
    p["received"] = []
    p["seen"] = set()
    p["dispatched"] = set()
    p["busy"] = set()
    p["receipts"] = {}
    # A materialized suggestion may be offered for explicit re-approval after a
    # cancellation or a decision. Never claim an unrelated task by title alone.
    p["previous_tasks"] = {source: task for source, task in db.execute(
        "SELECT source_id,task FROM development WHERE instance=? AND path=? AND source_id!='' "
        "AND create_pending=0 ORDER BY rowid", (uid, path))}
    p["checks"] = {step: (digest, checked, note) for step, digest, checked, note in db.execute(
        "SELECT step,digest,checked,evidence FROM backlog_checks WHERE instance=? AND path=? ORDER BY id", (uid, path))}
    for identity, task, title, state in db.execute(
            "SELECT source_id,task,title,state FROM development WHERE instance=? AND path=? AND "
            f"(state IN {development._PENDING} OR state='done') ORDER BY rowid DESC", (uid, path)):
        if identity:
            p["receipts"].setdefault(identity, (task, state, title))
        p["titles"].add(_key(title))
        p["received"].append(title)
        p["seen"].add(identity)
        p["dispatched"].add(_key(title))
        p["busy"].add(task)
    # A different product or board must never inherit old suggestions, even with a similar name.
    p["brief"] = dispatch._hash([uid, path, p["project"], p["kind"], p["profile"].get("summary")])
    p["snapshot"] = _roadmap_snapshot(p, ((t["id"], t["version"], t["status"]) for t in p["tasks"]))
    latest = db.execute("""SELECT id,brief,snapshot,reviewed,suggestions FROM backlog_reviews
                            WHERE instance=? AND path=? ORDER BY id DESC LIMIT 1""", (uid, path)).fetchone()
    p["gaps"], p["decision"], p["review"] = {}, "", []
    p["outdated"] = True
    p["reviewed"] = ""
    if latest and latest[1] == p["brief"]:
        p["review_id"] = latest[0]
        p["review_snapshot"] = latest[2]
        p["gaps"], p["decision"], p["review"] = _read_plan(latest[4])
        p["reviewed"] = latest[3]
        p["outdated"] = p["snapshot"] != latest[2]
    p["fingerprint"] = dispatch._hash([p["snapshot"], latest[0] if latest else 0])
    return p


def _boards(db, held, instance=None, instances=None):
    scope = relay._scope(db)
    for uid, path, name, stage in db.execute("""SELECT instance,path,name,stage FROM projects
            LEFT JOIN project_stage USING(instance) WHERE demo=0 ORDER BY projects.rowid"""):
        if (instance and uid != instance) or (instances is not None and uid not in instances):
            continue
        if stage == "paused":
            reason = "项目已暂缓，不参与开发派工"
        elif scope.get(uid) != path:
            reason = "未启用开发派工"
        else:
            try:
                project = _project(db, uid)
            except (Problem, sqlite3.Error, OSError, ValueError, KeyError, TypeError, RuntimeError):
                reason = "无法核对项目资料，请检查原接力板"
            else:
                yield project
                continue
        held.append(dict(instance=uid, project=name, reason=reason))


def _brief(p):
    profile, steps = p["profile"], p["journey"]["steps"]
    business = profile["business"]
    # Do not emit raw task notes, paths, URLs, analytics credentials or account records.
    return dict(instance=p["instance"], project=_clean(p["project"]), fingerprint=p["fingerprint"],
                kind=p["kind"], previous_gaps=p["gaps"], previous_decision=p["decision"],
                stage=p["stage"], progress=p["counts"], context=_clean(p["stage_note"] or profile["summary"]),
                metric={k: _clean(v) for k, v in profile["metric"].items()},
                objectives=[_clean(v["objective"]) for v in profile["okrs"][:4]],
                plan={k: _clean(business[k]) for k in ("period", "currency", "target", "pricing", "channels")},
                investment=p["investment"], evidence=p["facts"], missing=p.get("missing", []),
                steps={k: dict(state=v["state"], owner=v["owner"], due=v["due"],
                               action=_clean(v["action"]), evidence=_clean(v["evidence"]))
                       for k, v in steps.items() if v["state"] != "skip"},
                outstanding=[dict(id=t["id"], priority=t["priority"], title=_clean(t["title"]), status=t["status"], owner=t["owner"])
                             for t in p["tasks"] if t["status"] != "done"],
                completed=[_clean(t["title"]) for t in p["tasks"] if t["status"] == "done"],
                milestones=[_clean(t["title"]) for t in p["tasks"] if t["status"] == "done" and
                            re.search(r"交付|候选|发行|试用|激活|权益|原图|打包|安装|选稿|定稿|发布|打通|release|launch|trial",
                                      t["title"], re.I)],
                dispatched=[_clean(t) for t in p["received"]],
                previous=p["review"],
                progress_by_key={k: node["state"] for k, node in _states(p).items()})


def inbox(hub, instance=None, include_all=False):
    with hub.registry() as db:
        held = []
        from scripts.daily_scope import selected
        instances = selected(db) if hub.daily_only else None
        jobs = [_brief(p) for p in _boards(db, held, instance, instances) if p["outdated"] or include_all]
    return dict(jobs=jobs, held=held)


def save(hub, instance, fingerprint, raw):
    try:
        gaps, decision, rows = _read_plan(raw)
    except (ValueError, RecursionError):
        raise Problem("请提供有效的开发建议。") from None
    with hub.registry(write=True) as db:
        p = _project(db, instance)
        if p["fingerprint"] != fingerprint:
            raise Problem("项目依据已变化，请重新核对。", 409)
        if any(p["journey"]["steps"][r["focus"]]["state"] == "skip" for r in rows):
            raise Problem("建议对应的经营环节不适用于此项目。")
        tasks = {t["id"]: t for t in p["tasks"]}
        prior = {r["key"]: r for r in p["review"] if "key" in r}
        pending = {k for k, r in prior.items() if _identity(p, r) in p["receipts"]
                   and p["receipts"][_identity(p, r)][1] != "done"}
        if not pending.issubset({r.get("key") for r in rows}):
            raise Problem("请保留所有已确认、尚未结束的路线步骤。", 409)
        for r in rows:
            ref = r.get("task_id")
            if ref and ref not in tasks:
                raise Problem("关联的原待办不在此项目中。", 409)
            receipt = p["receipts"].get(_identity(p, r))
            if receipt and (r["key"] not in prior or r["criteria"] != prior[r["key"]]["criteria"]
                            or (ref and ref != receipt[0]) or
                            (not ref and r["title"] != receipt[2]) or r.get("owner") != "ai"):
                raise Problem("已派工步骤不能改作其他用途，请保留原标识。", 409)
            previous = tasks.get(p["previous_tasks"].get(_identity(p, r)))
            if (_key(r["title"]) in p["titles"] and not receipt
                    and not (previous and previous["title"] == r["title"])
                    and not (ref and _key(r["title"]) == _key(tasks[ref]["title"]))):
                raise Problem("已有同名待办或执行记录，请核对原任务。", 409)
        doc = dict(gaps=gaps, decision=decision, items=rows) if gaps else rows
        db.execute("""INSERT INTO backlog_reviews(instance,path,brief,snapshot,reviewed,suggestions)
                   VALUES(?,?,?,?,?,?)""", (instance, p["path"], p["brief"], p["snapshot"], str(date.today()),
                                          json.dumps(doc, ensure_ascii=False)))
    return dict(instance=instance, suggested=len(rows))


# Conservative starting points for newly connected boards, before the first manager review.
_RULES = {
    "game": ("retain", "本局结束后可直接重试并保留上次设置", "用离线样例验证能直接开始下一局，上次配置保留，旧成绩不重复写入。"),
    "desktop": ("build", "首次打开时引导用户完成一次可撤销的核心操作", "用临时资料走完首次操作，可跳过、可撤销，退出后不改原始文件。"),
    "ai": ("build", "生成中断后保留输入并支持手动重试", "用本地模拟响应验证中断、成功和连续点击，重试前保留输入，不重复提交。"),
    "internal": ("build", "交付前定位缺失内容并直接返回补齐", "用本地样例验证缺项可直达对应步骤，补齐后继续交付，不重复录入。"),
    "open_source": ("validate", "用隔离示例引导新用户完成首次操作", "首次打开可选示例，能完整体验主要路径，退出示例后原有数据不变。"),
    "general": ("validate", "让新用户从空白页面一步进入首次操作", "使用本地样例，从空状态进入主要操作，中途取消后能重新开始。"),
}


def _rule(p):
    focus, title, criteria = _RULES[p["kind"]]
    metric = p["profile"]["metric"]["name"]
    goal = _clean(metric, 46) or _LABELS[focus]
    return dict(title=title, criteria="先核实是否已具备，已有则不改。" + criteria, focus=focus,
                outcome="experience", impact=3, urgency=2, effort=3,
                reason=f"围绕「{goal}」的初步建议，待项目经理复评。", kind="feature")


def _existing(p, t):
    impact, urgency = _PRIORITY.get(t["priority"], (3, 3))
    focus = next((k for k, v in p["journey"]["steps"].items()
                  if k in _LABELS and v["task_id"] == t["id"]), "build")
    kind = "feature"
    if re.search(r"修复|修正|排错|排查|bug|fix", t["title"], re.I):
        kind = "fix"
    elif re.search(r"优化|改进|完善|提速|提升|改版|improve|optimi[sz]", t["title"], re.I):
        kind = "improve"
    priority = t["priority"] or "未分级"
    return dict(title=t["title"], criteria=t.get("criteria") or _ONLY_LOCAL, focus=focus,
                reason=f"原看板 {priority} 待办，已分给 AI，可在本机处理。",
                kind=kind, impact=impact, urgency=urgency, effort=3)


def _outcome(row):
    title = row["title"]
    if row.get("outcome") == "measurement":
        return "measurement"
    # A crash or wrong charge in a reporting surface is a product failure, not new instrumentation.
    if row.get("kind") == "fix" and re.search(r"崩溃|闪退|丢失|重复扣|打不开|无法启动|crash|double charge", title, re.I):
        return "experience"
    if _MEASUREMENT.search(title):
        return "measurement"
    if _SUPPORT.search(title):
        return "support"
    if "outcome" in row:
        return row["outcome"]
    # Old reviews and board tasks have no outcome label. A blocked stage alone is not evidence.
    if re.search(r"首次安装|候选包|兼容|升级迁移|离线启动|启动失败|installer|crash on launch", title, re.I):
        return "launch"
    if re.search(r"试用|激活|套餐|结算|领取|订单|解锁|checkout|activation", title, re.I):
        return "revenue"
    if row["focus"] in ("validate", "retain", "attract") or row.get("kind") == "improve":
        return "experience"
    return "delivery"


def _rank(p, row, day):
    outcome = _outcome(row)
    step = p["journey"]["steps"][row["focus"]]
    direct = {"launch": 30, "revenue": 30, "experience": 28, "delivery": 26}.get(outcome, 0)
    # A signature, device or owner decision cannot be cleared by more engineering.
    due = step["due"] and step["due"] <= str(day) and step["state"] == "active"
    external = step["state"] == "blocked" and (step.get("owner") in ("human", "joint") or p.get("decision"))
    blocked = step["state"] == "blocked" and not external
    boost = 2 if direct and (due or blocked) else 0
    if direct and p["alert"] and row["focus"] in ("attract", "pay", "retain", "profit"):
        boost += 1
    allocation = p.get("reviewed_priority", p["investment"])
    weight = round((50 if allocation is None else allocation) * .20)
    impact = row["impact"] * 5
    urgency = min(15, row["urgency"] * 3 + boost)
    waiting = outcome == "revenue" and row["focus"] == "pay" and external
    if waiting:
        urgency = min(9, urgency)
    ease = (6 - row["effort"]) * 2
    subtotal = weight + impact + urgency + ease
    factors = [f"用户影响 {impact}/25", f"项目投入 {weight}/20" if allocation is not None else "项目待评，暂取 10/20",
               f"紧迫性 {urgency}/15", f"易实施 {ease}/10"]
    if waiting:
        factors.append("收款另需人工处理，紧迫性最高 9 分")
    if direct:
        score = direct + subtotal
        factors.insert(0, f"直接成果 · {_OUTCOMES[outcome]} {direct}/30")
    else:
        # Preserve differences within secondary work instead of pinning every item to its ceiling.
        ceiling = 39 if outcome == "measurement" else 59
        score = round(subtotal * ceiling / 70)
        factors.insert(0, f"仅{_OUTCOMES[outcome]} · {subtotal}/70 折算为 {score}/{ceiling}")
    return score, factors


def _basis(p, focus, source):
    counts = p["counts"]
    step = p["journey"]["steps"][focus]
    metric, plan = p["profile"]["metric"], p["profile"]["business"]
    name = _LABELS[focus]
    lines = [f"已完成 {counts['done']}/{sum(counts.values())} 项 · " + _clean(p["stage_note"] or p["profile"]["summary"], 90)]
    if step["state"] == "blocked":
        name += "受阻"
    detail = step["evidence"] or step["action"]
    if detail and not (p["gaps"] and focus in ("launch", "pay", "profit")):
        lines.append(name + " · " + _clean(detail, 96))
    if metric["name"]:
        lines.append(_clean(f"指标目标 · {metric['name']} {metric['target']}{metric['unit']}".strip()))
    if plan["target"]:
        lines.append(_clean(f"营收计划 · {plan['period']} {plan['currency']} {plan['target']}"))
    lines.extend(p["facts"] or ["暂无可用的近期运营数据，效果待验证。"])
    if source == "manager":
        lines.append(p["reviewed"] + " · 项目资料有变化，待复评" if p["outdated"] else p["reviewed"] + " · 项目经理梳理")
    return lines


def _identity(p, row):
    return dispatch._hash([p["instance"], p["path"], "roadmap", row.get("key")])


def _states(p):
    """Resolve linked work and receipts before deciding whether successors may start."""
    states = {}
    tasks = {t["id"]: t for t in p["tasks"]}
    titles = {_key(t["title"]): t for t in p["tasks"]}
    eligible = {t["id"] for t in p["eligible"]}
    for r in _ordered([r for r in p["review"] if "key" in r], lambda row: 0):
        identity = _identity(p, r)
        deps = [states[k] for k in r["depends_on"]]
        ready = all(d["state"] == "done" for d in deps)
        digest = dispatch._hash([p["brief"], identity, r["owner"], r["title"], r["criteria"],
                                 r.get("task_id"), sorted(d["digest"] for d in deps)])
        receipt = p["receipts"].get(identity)
        ref = r.get("task_id") or (receipt and receipt[0])
        previous = tasks.get(p["previous_tasks"].get(identity))
        if not ref and previous and previous["title"] == r["title"]:
            ref = previous["id"]
        task = tasks.get(ref) if ref else titles.get(_key(r["title"]))
        checked = p["checks"].get(identity, (None,))[0] == digest
        owner = r["owner"]
        status = task and task["status"]
        local = (owner == "ai" and not receipt and (not task or (ref and task["id"] in eligible))
                 and p["journey"]["steps"][r["focus"]]["state"] != "skip")
        if receipt and receipt[1] != "done":
            state = "scheduled" if receipt[1] == "waiting" or not ready else "active"
        elif (ref and not task and not receipt) or (task and not ref):
            # A name collision is not an acceptance receipt.
            state = "later"
        elif status == "done" or (receipt and not task) or (checked and not task):
            # An original task can finish out of order or have a predecessor reopened.
            state = "done" if ready else "waiting"
        elif status == "later" or task and task["priority"] == "暂缓":
            state = "later"
        elif status == "active" or task and task["id"] in p["busy"]:
            state = "active"
        elif not ready:
            state = "waiting"
        elif owner != "ai" or task and task["id"] not in eligible:
            state = "manual"
        elif p["journey"]["steps"][r["focus"]]["state"] == "skip":
            state = "later"
        else:
            state = "ready"
        states[r["key"]] = dict(id=identity, digest=digest, state=state, task=task, unlocked=ready,
                                selectable=bool(local and state in ("ready", "waiting")))
    return states


def filter_single(db, project):
    """Show roadmap-linked work in a single place with its prerequisites and criteria."""
    if not project["tasks"]:
        return
    uid = project["instance"]
    if not db.execute("SELECT 1 FROM backlog_reviews WHERE instance=?", (uid,)).fetchone():
        return
    rows = [r for r in _project(db, uid)["review"] if "key" in r]
    linked = {r.get("task_id") for r in rows}
    names = {_key(r["title"]) for r in rows}
    remaining = []
    for task in project["tasks"]:
        if task["id"] in linked or _key(task["title"]) in names:
            project["excluded"].append(dict(title=task["title"], reason="roadmap"))
        else:
            remaining.append(task)
    project["tasks"] = remaining


def schedule(db, uid):
    """Resolve exactly one current project. Approval binds scope, not priority or status."""
    p = _project(db, uid)
    nodes = _states(p)
    by_id = {}
    day = date.today()
    for r in p["review"]:
        if "key" in r:
            node = nodes[r["key"]]
            by_id[node["id"]] = dict(node, owner=r["owner"], score=_rank(p, r, day)[0],
                                     title=r["title"], criteria=r["criteria"],
                                     enabled=p["journey"]["steps"][r["focus"]]["state"] != "skip",
                                     parents=[nodes[k]["id"] for k in r["depends_on"]])
    return by_id


def approved_step(plan, row):
    step = plan.get(row["source_id"])
    if (not step or step["owner"] != "ai" or not step["enabled"]
            or step["digest"] != row["plan_digest"] or step["criteria"] != row["criteria"]):
        raise Problem("任务范围或前置关系已改变，请重新确认。", 409)
    return step


def decisions(db):
    """Only surface actionable human gates on the path of work the owner chose."""
    pending = {}
    for uid, in db.execute("SELECT DISTINCT instance FROM development WHERE state='waiting'"):
        try:
            plan = schedule(db, uid)
        except development._FAILURES:
            continue
        frontier = []
        for source, digest in db.execute("SELECT source_id,plan_digest FROM development "
                                         "WHERE instance=? AND state='waiting'", (uid,)):
            node = plan.get(source)
            if node and node["digest"] == digest:
                frontier.extend(node["parents"])
        seen = set()
        while frontier:
            source = frontier.pop()
            if source in seen:
                continue
            seen.add(source)
            node = plan[source]
            # Do not ask for decisions on behalf of an unapproved AI prerequisite.
            if node["state"] == "later" or node["selectable"]:
                continue
            if not node["unlocked"]:
                frontier.extend(node["parents"])
            elif node["state"] == "manual" and node["owner"] in ("human", "joint"):
                task = node["task"]
                ref = uid + (":task:" + task["id"] if task else ":roadmap:" + source)
                pending[node["digest"]] = (uid, ref, node["title"], "已确认的后续任务在等这一步。")
    return pending


def guard(db, uid, task_id, title, source=None):
    """The single-board entry and quota retries must respect the same dependencies."""
    if not db.execute("SELECT 1 FROM backlog_reviews WHERE instance=?", (uid,)).fetchone():
        return
    p = _project(db, uid)
    nodes = _states(p)
    for r in p["review"]:
        if "key" not in r:
            continue
        node = nodes[r["key"]]
        if source and node["id"] == source:
            if not node["unlocked"] or r["owner"] != "ai":
                raise Problem("路线前置条件已变化，请重新核对。", 409)
            return
        if r.get("task_id") == task_id or _key(r["title"]) == _key(title):
            raise Problem("这项任务已列入项目路线，请从全局待开发勾选确认。", 409)


def check(db, listing, data):
    row = next((i for i in listing["items"] if i["id"] == data["id"]), None)
    if not row or not row["can_check"]:
        raise Problem("请核对该步骤的前置条件和原看板状态。", 409)
    note = data["evidence"]
    if (not isinstance(note, str) or not note.strip() or len(note) > 160 or not note.isprintable()
            or _PRIVATE.search(note) or agent._PRIVATE.search(note)):
        raise Problem("请用 160 字内说明完成依据，不含链接、个人信息或凭据。")
    p = _project(db, row["instance"])
    node = _states(p)[row["key"]]
    if node["state"] != "manual" or node["task"] or node["digest"] != row["digest"]:
        raise Problem("路线已变化，请重新核对。", 409)
    db.execute("INSERT INTO backlog_checks(instance,path,step,digest,evidence,checked) VALUES(?,?,?,?,?,?)",
               (p["instance"], p["path"], row["id"], node["digest"], note.strip(), dispatch._now()))


def _item(p, r, source, identity, day, task=None):
    score, factors = _rank(p, r, day)
    item = dict(id=identity, instance=p["instance"], project=p["project"], score=score, factors=factors,
                outcome=_outcome(r), gaps=p["gaps"], decision=p["decision"],
                outdated=bool(p["reviewed"]) and p["outdated"],
                priority="P0" if score >= 85 else "P1" if score >= 65 else "P2", source=source,
                evidence=_basis(p, r["focus"], source), kind=r["kind"],
                phase=r.get("phase", {"launch": "release", "pay": "sales", "retain": "operate",
                                      "profit": "operate"}.get(r["focus"], "product")),
                owner=r.get("owner", "ai"), state="ready", selectable=True, dispatchable=True, requires=[], can_check=False,
                **{k: r[k] for k in _FIELDS})
    if task:
        item.update(task_id=task["id"], version=task["version"])
    return item


def _roadmap(p, day):
    nodes = _states(p)
    indexed = {}
    for r in p["review"]:
        k = r["key"]
        node = nodes[k]
        task, state = node["task"], node["state"]
        item = _item(p, r, "task" if task else "manager", node["id"], day, task)
        if state == "done" and not task and node["id"] in p["checks"]:
            _, checked, evidence_note = p["checks"][node["id"]]
            item["evidence"].insert(0, f"{checked[:10]} · 完成依据 · {evidence_note}")
        if task and node["selectable"]:
            # Existing-task dispatch always uses the exact title reviewed by the board owner.
            item["title"] = task["title"]
        item.update(key=k, digest=node["digest"], review_id=p.get("review_id"), state=state, selectable=node["selectable"],
                    dispatchable=state == "ready" and node["selectable"],
                    can_check=state == "manual" and not task and r["owner"] != "ai")
        indexed[k] = item
    for r in p["review"]:
        item = indexed[r["key"]]
        item["requires"] = [{k: indexed[parent][k] for k in ("id", "title", "state")}
                            for parent in r["depends_on"]]
        yield item


def build(db, *, owner_history=None, instances=None):
    day = date.today()
    items, held, revisions = [], [], []
    for p in _boards(db, held, instances=instances):
        revisions.append(p["fingerprint"])
        start = len(items)
        roadmap = bool(p["review"] and "key" in p["review"][0])
        linked = set()
        listed = set(p["dispatched"])
        if roadmap:
            # Only the read-only home view may retain independent gates. Check that
            # recorded votes explain the entire drift. Never reuse an approval digest.
            prior = (owner_history or {}).get(p["instance"])
            known = False
            if prior and p["outdated"]:
                tasks = ((t["id"], *prior.get((t["id"], t["version"]), (t["version"], t["status"])))
                         for t in p["tasks"])
                known = _roadmap_snapshot(p, tasks) == p["review_snapshot"]
            for item in _roadmap(p, day):
                if known:
                    item["known_decisions"] = True
                items.append(item)
                listed.add(_key(item["title"]))
                linked.add(item.get("task_id"))
        rows = [("task", _existing(p, t), t) for t in p["eligible"]
                if t["id"] not in p["busy"] and t["id"] not in linked]
        if p["review"] and not roadmap:
            rows.extend(("manager", r, None) for r in p["review"])
        elif not p["gaps"] and (p["kind"] != "general" or p["profile"]["summary"]
                                or p["profile"]["metric"]["name"]):
            rows.append(("rule", _rule(p), None))
        for source, r, task in rows:
            key = _key(r["title"])
            if key in listed:
                continue
            if not task and (key in p["titles"] or p["journey"]["steps"][r["focus"]]["state"] == "skip"):
                continue
            identity = dispatch._hash([p["instance"], p["path"], "task" if task else "suggestion",
                                       task["id"] if task else key])
            if (identity in p["seen"] or not development._safe(r["criteria"])
                    or development._DEVICE.search(r["criteria"])):
                continue
            listed.add(key)
            items.append(_item(p, r, source, identity, day, task))
        if len(items) == start:
            held.append(dict(instance=p["instance"], project=p["project"], reason="暂无新增可派工任务",
                             gaps=p["gaps"], decision=p["decision"], outdated=p["outdated"]))
    # Compare only steps whose predecessors have already been listed. Never let a high
    # sales score push a checkout ahead of its necessary product and owner decisions.
    state_order = ("ready", "manual", "active", "scheduled", "waiting", "later", "done")
    graph = [dict(key=i["id"], depends_on=[d["id"] for d in i["requires"]], item=i) for i in items]

    def priority(row):
        i = row["item"]
        return state_order.index(i["state"]), -i["score"], i["project"]

    ordered, counts = [], {}
    for row in _ordered(graph, priority):
        item = row["item"]
        uid = item["instance"]
        counts[uid] = item["order"] = counts.get(uid, 0) + 1
        ordered.append(item)
    from scripts.decisions import impacts
    impacts(ordered)
    return dict(items=ordered, held=held, revision=dispatch._hash([str(day), revisions]))
