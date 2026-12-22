"""Project-specific verification from checked facts, never from ticket counts or plan text."""
from datetime import date
from decimal import Decimal
import json
import re

from board import Problem
from scripts import research
from scripts.journey import AMOUNTS

# The last two milestones measure value and net benefit, including for non-commercial work.
KEYS = ("idea", "product", "usage", "demand", "return", "economics")
LIMITS = (10, 20, 20, 20, 20, 10)
LABELS = {
    "general": ("实际问题|产品交付|触达与激活|复用与意向|实际付费|经营净额",
                "Problem|Delivery|Reach & activation|Returns & intent|Payments|Net income"),
    "game": ("玩法反馈|试玩版本|触达与试玩|复玩与愿望单|真实购买|发行净额",
             "Player feedback|Playable build|Reach & play|Replay & wishlists|Purchases|Net sales"),
    "desktop": ("使用痛点|安装与交付|触达与激活|预约与回访|付费许可|经营净额",
                "Use case|Installation|Reach & activation|Waitlist & returns|Paid licenses|Net income"),
    "ai": ("创作需求|生成流程|触达与生成|导出与复用|付费使用|扣除推理成本后净额",
           "Creative need|Generation flow|Reach & generation|Export & reuse|Paid usage|Net after inference"),
    "internal": ("流程痛点|工作流交付|实际试产|采用与复用|实测节省|净收益",
                 "Workflow need|Delivery|Pilot runs|Adoption & reuse|Measured savings|Net benefit"),
    "open_source": ("实际问题|发布与安装|触达与使用|外部复用|贡献或节省|维护净收益",
                    "Problem|Distribution|Reach & use|External reuse|Contribution or savings|Net benefit"),
}

# Agent evidence is categorical and attributed. Neither direct scores nor arbitrary paths are accepted.
LEVELS = {
    "idea": {"owner": 5, "interview": 8, "observed": 10},
    "product": {"prototype": 5, "playable": 12, "accepted": 16, "released": 20},
    "usage": {"self": 6, "pilot": 10, "external": 14, "cohort": 20},
    "demand": {"intent": 6, "reuse": 14, "repeat": 20, "none": 0},
    "return": {"contribution": 10, "savings": 14, "sustained": 20, "none": 0},
    "economics": {"loss": 0, "even": 4, "positive": 10},
}
_SAMPLE = re.compile(r"模拟|示例|测试|演示|沙盒|演练|假设|试算|\b(sample|test|fake|demo|sandbox|mock|synthetic)\b", re.I)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS evidence_reviews(
        instance TEXT NOT NULL, path TEXT NOT NULL, rev INTEGER NOT NULL, reviewed TEXT NOT NULL,
        facts TEXT NOT NULL, PRIMARY KEY(instance,path,rev))""")


def _read(db, p):
    row = db.execute("SELECT rev,reviewed,facts FROM evidence_reviews WHERE instance=? AND path=? "
                     "ORDER BY rev DESC LIMIT 1", (p["instance"], p.get("path", ""))).fetchone()
    return (row[0], row[1], json.loads(row[2])) if row else (0, "", {})


def _key(p, revision):
    return research._hash(p["instance"], p["path"], revision, p["stage_version"],
                          p["profile"].get("version"), p["journey"].get("version"))


def inbox(hub, uid=None):
    projects = hub.projects()
    jobs = []
    with hub.registry() as db:
        for p in projects:
            if not p["available"] or p["demo"] or uid and uid != p["instance"]:
                continue
            rev, stamp, doc = _read(db, p)
            jobs.append(dict(instance=p["instance"], project=p["project"], fingerprint=_key(p, rev),
                             reviewed=stamp, record=doc, kind=p["kind"], missing=p["missing"],
                             coverage=p["coverage"], verification=p["verification"]))
    return dict(jobs=jobs)


def save(hub, uid, fingerprint, raw):
    bad = Problem("请核对项目类型、各项证据、日期和出处。", code="invalid_evidence")
    try:
        if len(raw) > 12000:
            raise bad
        doc = json.loads(raw)
        if (not isinstance(doc, dict) or set(doc) != {"kind", "facts"} or doc["kind"] not in LABELS
                or not isinstance(doc["facts"], dict) or not doc["facts"].keys() <= LEVELS.keys()):
            raise bad
        for k, f in doc["facts"].items():
            if (not isinstance(f, dict) or set(f) != {"level", "date", "source"}
                    or f["level"] not in LEVELS[k] or str(date.fromisoformat(f["date"])) != f["date"]
                    or date.fromisoformat(f["date"]) > date.today()
                    or not isinstance(f["source"], str) or not f["source"].isprintable()
                    or not 4 <= len(f["source"].strip()) <= 240):
                raise bad
            if k == "return" and doc["kind"] not in ("open_source", "internal"):
                raise bad
            if f["level"] == "contribution" and doc["kind"] != "open_source":
                raise bad
    except (TypeError, ValueError, RecursionError):
        raise bad from None
    conflict = Problem("项目或证据已更新，请重新核对。", 409, code="evidence_conflict")
    p = next((p for p in hub.projects() if p["instance"] == uid and p["available"] and not p["demo"]), None)
    if not p:
        raise conflict
    with hub.registry(write=True) as db:
        rev, _, previous = _read(db, p)
        if (not db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0",
                           (uid, p["path"])).fetchone() or _key(p, rev) != fingerprint
                or hub.read_stage(db, uid)["stage_version"] != p["stage_version"]):
            raise conflict
        if previous != doc:
            rev += 1
            db.execute("INSERT INTO evidence_reviews VALUES(?,?,?,?,?)",
                       (uid, p["path"], rev, str(date.today()), json.dumps(doc, ensure_ascii=False)))
    return dict(instance=uid, revision=rev)


def periods(journey, day):
    """Recent, completed reports with no simulated or impossible counts."""
    return sorted((r for r in journey.get("periods", [])
                   if 0 <= (day - date.fromisoformat(r["end"])).days <= 90
                   and not _SAMPLE.search(r.get("source", ""))
                   and not (r.get("visitors") and any(int(r.get(k) or 0) > int(r["visitors"])
                                                     for k in ("activated", "buyers", "returning")))),
                  key=lambda r: r["end"], reverse=True)


def classify(p):
    sources = {s["provider"]: s.get("scope") for s in (p.get("pulse") or {}).get("sources", [])}
    if sources.get("usage") in ("game", "desktop", "ai"):
        return sources["usage"]
    if "play" in sources:
        return "game"
    if "editorial" in sources:
        return "internal"
    profile = p.get("profile") or {}
    text = " ".join([profile.get("summary", ""), (profile.get("business") or {}).get("channels", "")])
    for kind, pattern in (("open_source", r"开源|open[- ]source"), ("game", r"游戏|试玩|steam|game"),
                          ("internal", r"内部工具|内部生产|internal tool"), ("desktop", r"macOS|桌面|Mac |Windows"),
                          ("ai", r"\bAI\b|生成式|生成视频")):
        if re.search(pattern, text, re.I):
            return kind
    return "general"


def assess(p, day, en=False):
    def tr(zh, english):
        return english if en else zh

    journey = p.get("journey") or {}
    profile = p.get("profile") or {}
    record = p.get("observations") or {}
    kind = record.get("kind") or classify(p)
    labels = LABELS[kind][en].split("|")
    answers = {}
    steps = journey.get("steps", {})
    internal = kind in ("open_source", "internal")

    def offer(key, score, message):
        # One strongest observation per milestone. Never add overlapping counters or daily uniques.
        if key not in answers or answers[key][0] < score:
            answers[key] = (score, message)

    for k, f in record.get("facts", {}).items():
        age = (day - date.fromisoformat(f["date"])).days
        if age >= 0 and (k in ("idea", "product") or age <= 90):
            offer(k, LEVELS[k][f["level"]], f["date"] + " · " + f["source"])

    if not journey.get("draft"):
        for step, key, points in (("idea", "idea", 5), ("validate", "idea", 8), ("build", "product", 12),
                                  ("launch", "product", 20), ("attract", "usage", 3), ("retain", "demand", 14),
                                  ("pay", "return", 10)):
            item = steps.get(step, {})
            if item.get("state") == "proven" and item.get("evidence", "").strip():
                offer(key, points, tr("已核对路径", "Confirmed journey") + " · " + item["evidence"][:180])
    if p.get("stage") in ("released", "operating"):
        offer("product", 20, " · ".join(filter(None, [tr("已发布或运营", "Released or operating"),
                                                      p.get("stage_note", "")[:160]])))
    if p.get("revenue") == "earning" or (not profile.get("draft") and
            Decimal((profile.get("business") or {}).get("current") or 0) > 0):
        offer("return", 10, tr("已记录收入，待核对账目", "Revenue reported, ledger pending"))

    history = periods(journey, day)
    latest = history[0] if history else {}
    if latest:
        stamp = latest["end"] + " · "
        active, repeat, buyers = (int(latest.get(k) or 0) for k in ("activated", "returning", "buyers"))
        gross = Decimal(latest.get("gross") or 0)
        if active or repeat or buyers:
            offer("idea", 10, stamp + tr("已有实际使用或购买", "Use or purchase observed"))
            offer("usage", 20 if active >= 3 or buyers >= 3 else 14,
                  stamp + tr(f"激活 {latest.get('activated') or '—'} · 付费人数 {latest.get('buyers') or '—'}",
                             f"Activated {latest.get('activated') or '—'} · Buyers {latest.get('buyers') or '—'}"))
        elif latest.get("activated"):
            offer("usage", 0, stamp + tr("激活为 0", "Zero activations"))
        elif latest.get("visitors"):
            offer("usage", 3 if int(latest["visitors"]) else 0,
                  stamp + tr("访客 ", "Visitors ") + latest["visitors"])
        if latest.get("returning"):
            offer("demand", 20 if repeat >= 3 else 14 if repeat else 0,
                  stamp + tr("回访 ", "Returning ") + str(repeat))
        if gross > 0:
            offer("return", 20 if any(Decimal(r.get("gross") or 0) > 0 for r in history[1:]) else 16,
                  stamp + tr("销售总额 ", "Gross ") + f"{latest['currency']} {gross:,.2f}")
        elif buyers or latest.get("buyers") or latest.get("gross"):
            offer("return", 12 if buyers else 0, stamp + tr("付费人数 ", "Buyers ") + (latest.get("buyers") or "—"))
        if all(latest.get(k) for k in AMOUNTS):
            net = gross - sum(Decimal(latest[k]) for k in ("refunds", "marketing", "costs"))
            offer("economics", 10 if net > 0 else 4 if net == 0 else 0,
                  stamp + tr("经营净额 ", "Net ") + f"{latest['currency']} {net:,.2f}")

    pulse = p.get("pulse") or {}
    allowed = {s["provider"]: s.get("scope") for s in pulse.get("sources", []) if s.get("state") == "synced"}
    release = next((s.get("version") for s in pulse.get("sources", []) if s["provider"] == "github_release"), None)
    by_field = {}
    for row in pulse.get("signals", []):
        src = row["provider"]
        age = (day - date.fromisoformat(row["date"])).days
        if src not in allowed or not 0 <= age <= (90 if src == "editorial" else 30):
            continue
        if src == "github_release" and (not release or row.get("version") != release):
            continue
        for key, count in row["metrics"].items():
            if isinstance(count, int) and count >= 0:
                by_field.setdefault((src, key), []).append((row["date"], count))

    for (src, field), readings in by_field.items():
        # Use the latest snapshot for a stock/rolling count. Daily activity uses the best observed day.
        snapshot = field.endswith("_7d") or src in ("waitlist", "github_release")
        stamp, count = max(readings) if snapshot else max(readings, key=lambda r: (r[1], r[0]))
        if src == "github_release" and field == "package_downloads" and count:
            offer("usage", 4, f"{stamp} · GitHub {release}" + tr(
                f" · 分发包累计下载 {count} 次，未核实安装", f" · {count} package downloads, installs unverified"))
        if src == "play" and kind == "game" and field == "finish" and count:
            offer("usage", 6, stamp + tr(f" · 本机完成 {count} 局，非外部玩家数",
                                        f" · {count} local completions, external players unknown"))
        if src == "waitlist":
            offer("demand", 8 if count >= 3 else 6 if count else 0,
                  stamp + tr(f" · 等候开放 {count} 人，仅计意向", f" · Waiting {count}, intent only"))
        if src in ("cloudflare", "a7s", "search_console", "github") and field in (
                "visits_7d", "visits", "views_7d", "visitors", "views", "clicks", "clones") and count:
            name = {"cloudflare": "Cloudflare", "a7s": "A7s", "github": "GitHub", "search_console": "Search Console"}[src]
            suffix = tr("仅触达，未证实激活", "Reach only, activation unknown")
            offer("usage", 3 if count >= 10 else 2, f"{stamp} · {name} · {field} {count} · {suffix}")
        if src == "editorial" and kind == "internal":
            if field == "submitted" and count:
                offer("usage", 8, stamp + tr(f" · 非示例提交 {count} 次，试产待核", f" · Non-demo submissions {count}, pilot pending"))
            if field == "delivered":
                offer("demand", 14 if count else 0,
                      stamp + tr(f" · 非示例交付定稿 {count} 条", f" · Non-demo final drafts {count}"))
        if src != "usage" or allowed[src] != kind:
            continue
        title = {"players": "玩家", "completions": "完成试玩", "replays": "复玩", "wishlists": "新增愿望单",
                 "downloads": "下载", "activations": "激活", "returning": "回访", "generations": "生成",
                 "exports": "导出", "buyers": "付费人数"}.get(field, field)
        msg = stamp + " · " + tr(title, field) + " " + str(count)
        if field in ("players", "activations", "generations", "completions"):
            offer("usage", (20 if count >= 3 else 14) if count else 0, msg)
            if count:
                offer("idea", 10, msg)
        elif field == "downloads" and count:
            offer("usage", 5, msg)
        elif field in ("returning", "replays", "exports", "wishlists"):
            points = 8 if field == "wishlists" else 20 if count >= 3 else 14
            offer("demand", points if count else 0, msg)
        elif field == "buyers":
            offer("return", 12 if count else 0, msg)

    missing = tr(("待核实实际问题", "缺交付验收", "缺可归属的使用记录", "缺采用或再用记录",
                  "未核实实际节省或贡献" if internal else "缺成交记录", "缺收益与完整成本"),
                 ("Problem not checked", "Delivery unconfirmed", "No attributable usage", "Adoption unmeasured",
                  "Savings or contributions unmeasured" if internal else "Payments unknown", "Benefits or costs missing"))
    parts = []
    for i, key in enumerate(KEYS):
        points, message = answers.get(key, (None, missing[i]))
        state = "missing" if points is None else "known" if points else "zero"
        parts.append(dict(key=key, label=labels[i], score=points, base=points,
                          max=LIMITS[i], evidence=message, state=state))
    score = sum(v[0] for v in answers.values()) if answers else None
    gaps = [r["key"] for r in parts if r["score"] is None]
    return dict(kind=kind, parts=parts, verification=score, missing=gaps, coverage=round(len(answers)*100/len(KEYS)),
                ceiling=(score or 0) + sum(r["max"] for r in parts if r["score"] is None))


def enrich(db, p):
    rev, _, doc = _read(db, p)
    if doc:
        p["observations"] = doc
    result = assess(p, date.today())
    # Roll up only score changes for the allocation inbox. URLs, visitor histories and raw facts stay out.
    p["validation_steps"] = [r["score"] for r in result.pop("parts")]
    p.update(result)
    p["evidence_revision"] = rev
