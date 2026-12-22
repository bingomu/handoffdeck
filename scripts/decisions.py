"""Derived indicators and optional local business canvas drafts for the board, portfolio and daily agenda."""
from contextlib import closing
from datetime import date
import json
import re
import sqlite3

from board import Problem


def save_canvas_draft(hub, instance, fingerprint, raw):
    """Bind a proposed canvas to a specific study without touching the project board."""
    from board import CANVAS_KEYS
    from scripts.research import _read
    try:
        entries = json.loads(raw) if len(raw) <= 16000 else None
        if (not isinstance(entries, dict) or set(entries) != CANVAS_KEYS
                or any(not isinstance(v, str) or not 1 <= len(v.strip()) <= 400
                       or not v.isprintable() for v in entries.values())):
            raise ValueError
        data = json.dumps({k: v.strip() for k, v in entries.items()}, sort_keys=True, ensure_ascii=False)
    except (ValueError, RecursionError):
        raise Problem("请提供商业画布和 SWOT 的 13 项初稿，每格限 400 字。", code="canvas_invalid") from None
    conflict = Problem("请先更新项目调研，再生成画布。", 409, code="research_conflict")
    project = next((p for p in hub.projects() if p["instance"] == instance
                    and not p.get("demo") and p.get("available")), None)
    if not project:
        raise conflict
    path, day = project["path"], date.today()
    with hub.registry(write=True) as db:
        if not db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (instance, path)).fetchone():
            raise conflict
        study = _read(db, project, day)[2]
        if study["status"] != "ready" or study["fingerprint"] != fingerprint:
            raise conflict
        db.execute("""CREATE TABLE IF NOT EXISTS canvas_drafts(
                   instance TEXT, path TEXT, study TEXT, updated TEXT, entries TEXT,
                   PRIMARY KEY(instance,path,study))""")
        db.execute("""INSERT INTO canvas_drafts VALUES (?,?,?,?,?)
                   ON CONFLICT(instance,path,study) DO UPDATE SET entries=excluded.entries,updated=excluded.updated
                   WHERE canvas_drafts.entries<>excluded.entries""", (instance, path, fingerprint, str(day), data))
    return dict(instance=instance, count=len(entries))


def project_insights(home, board, snapshot, pulse):
    from scripts import evidence
    result = dict(kind=evidence.classify(dict(snapshot, pulse=pulse)), market=None)
    if snapshot.get("demo"):
        return result
    from scripts.launch import check_file
    from scripts.research import _read
    try:
        p = home / "projects.sqlite3"
        if not p.exists() or p.resolve() != p:
            return result
        check_file(p)
        with closing(sqlite3.connect(p.as_uri() + "?mode=ro", uri=True, timeout=.3)) as db:
            uid, path = snapshot["instance"], str(board.folder.parent)
            if db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (uid, path)).fetchone():
                from scripts import history
                project = dict(snapshot, path=path)
                overlay = history.read(db, dict(project, pulse=pulse), detail=True)
                if overlay:
                    result["history"] = overlay
                doc = evidence._read(db, project)[2]
                if doc.get("kind") in evidence.LABELS:
                    result["kind"] = doc["kind"]
                market = _read(db, project, date.today())[2]
                if market.get("score") is not None:
                    result["market"] = {k: market[k] for k in ("status", "reviewed", "report")}
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='canvas_drafts'").fetchone():
                        draft = db.execute("SELECT updated,entries FROM canvas_drafts WHERE instance=? AND path=? AND study=?",
                                           (uid, path, market["fingerprint"])).fetchone()
                        if draft:
                            result["canvasDraft"] = dict(updated=draft[0], entries=json.loads(draft[1]))
                from scripts.canvas_review import for_board
                result.update(for_board(db, dict(project, pulse=pulse), market))
    except (Problem, OSError, ValueError, KeyError, sqlite3.Error, RuntimeError):
        pass
    return result


def impacts(items):
    """Rows come in topological order. Count merged branches only once."""
    children, descendants = {}, {}
    for i, node in enumerate(reversed(items)):
        edges = children.get(node["id"], [])
        mask = 0
        unlocked = 0
        for child in edges:
            mask |= descendants[child["id"]]
            if (node["state"] != "done" and child["state"] in ("waiting", "scheduled")
                    and all(d["id"] == node["id"] or d["state"] == "done" for d in child["requires"])):
                unlocked += 1
        node["impact"] = dict(total=bin(mask).count("1"), unlocks=unlocked)
        descendants[node["id"]] = mask | (0 if node["state"] == "done" else 1 << i)
        for dep in node["requires"]:
            children.setdefault(dep["id"], []).append(node)


def enrich(hub, projects):
    """Use only verified, currently actionable decisions. Never create or dispatch work."""
    from scripts import backlog
    from scripts.focus import _WAIT
    current = {p["instance"]: p for p in projects if p.get("available") and not p.get("demo")
               and p.get("stage") != "paused"}
    if not current:
        return
    with hub.registry() as db:
        items = backlog.build(db, instances=current)["items"]
    tasks = {uid: {t["id"]: t for t in p.get("mine", [])} for uid, p in current.items()}
    best = {}
    for item in items:
        uid = item["instance"]
        if uid not in current or item["outdated"] or item["state"] != "manual":
            continue
        impact = item["impact"]
        if not impact["unlocks"] or item["outcome"] == "measurement":
            continue
        task = tasks[uid].get(item.get("task_id"))
        if task:
            title = task["human_step"] if task["owner"] == "joint" else task["title"]
            if (not title or _WAIT.search(title) or task.get("starts", "") > str(date.today())
                    or task.get("priority") == "暂缓"):
                continue
        elif not item["can_check"]:
            continue
        rank = (impact["unlocks"], impact["total"], item["score"])
        if rank > best.get(uid, ()):
            best[uid] = rank
            current[uid]["decision_link"] = dict(id=item["id"], title=item["title"], criteria=item["criteria"],
                                                  impact=impact, task_id=item.get("task_id"))


def brief(projects, day, lang):
    from scripts.focus_analysis import analysis
    cards = []
    for p in projects.values():
        if not p.get("available") or p.get("demo") or p.get("stage") == "paused":
            continue
        signal = analysis(p, date.fromisoformat(day), lang == "en")
        issue = signal[1] if signal and signal[1]["alert"] and not signal[2] else None
        steps = p.get("journey", {}).get("steps", {})
        blocked = sum(s.get("state") == "blocked" for s in steps.values())
        cards.append(dict(instance=p["instance"], project=p["project"], blocked=blocked,
                          score=(p.get("investment") or {}).get("score"), decision=p.get("decision_link"),
                          alert=issue))
    return sorted(cards, key=lambda p: -(p["score"] if p["score"] is not None else -1))


# Being assigned a task is not, on its own, a reason to interrupt the owner.
_CALL = re.compile(r"是否(?:同意|授权|允许|发布|开放|批准|购买|继续|追加|接受)|拍板|请决定|请选择|请确认|决定是否|待你授权|"
                   r"你来决定|确认是否|^(?:请)?(?:批准|审批|授权|敲定|选定|决定|签署|核准)|"
                   r"(?:选择|确定|确认)(?:首发|价格|定价|售价|预算|收款|发布|上线|发售)|"
                   r"\b(?:choose between|decide whether|approve|sign off|authorize)\b", re.I)


def _owner_actions(project, day, routes, waiting, questions, handled, offers=None, research=False):
    """Join evidence by source identity before ranking, never by a matching title alone."""
    from scripts.focus import _WAIT, step_action_id

    uid = project["instance"]
    steps = {} if project["journey"].get("draft") else project["journey"]["steps"]
    linked = {s["task_id"]: s for s in steps.values() if s["task_id"] and s["state"] not in ("skip", "proven")}
    resolved = set(project.get("resolved_refs", ())) | handled

    def consider(kind, key, text, task=None, step=None, route=None):
        ref = f"{uid}:{kind}:{key}"
        if kind == "step":
            ref += "@" + step_action_id(step["owner"], text)
        if ref in resolved or not text.strip() or _WAIT.search(text):
            return
        ask = questions.get(ref) or (text if task and task.get("await_owner") else "")
        if (task or step or {}).get("owner") == "ai" and not ask:
            return
        # An in-progress joint task can ask for a preference in parallel.
        # Its dependencies still gate execution and acceptance.
        preference = (task and task["owner"] == "joint" and task["status"] == "active"
                      and (research or (uid, key) in (offers or {})))
        if route and (route["state"] in ("waiting", "scheduled", "later", "done")
                      or not preference and any(dep["state"] != "done" for dep in route["requires"])):
            return
        task, step = task or {}, step or {}
        due = min(filter(None, (task.get("ends"), step.get("due"))), default="")
        days = (date.fromisoformat(day) - date.fromisoformat(due)).days if due else None
        blocked = step.get("state") == "blocked"
        # Approving a successor changes the portfolio fingerprint. The scheduler
        # independently rechecks the approved scope and each dependency digest.
        current = route and (not route["outdated"] or route.get("known_decisions"))
        downstream = route.get("next", []) if route and (ref in waiting or current) else []
        offer = (offers or {}).get((uid, key)) if kind in ("task", "roadmap", "step") else None
        if kind == "step":
            from scripts.choices import step_version
            if offer and offer.get("review") != step_version(step):
                offer = None
        if kind == "roadmap" and (not current or offer and offer.get("review") != route["review_id"]):
            offer = None
        urgent = days is not None and days >= 0
        # Dependencies awaiting a real sign-off take precedence over advisory questions.
        if ref in waiting:
            reason = "waiting"
        elif ask and not (task.get("owner") in ("joint", "human") and (research or offer)):
            reason = "review"
        elif blocked:
            reason = "blocked"
        elif kind == "roadmap":
            if not offer and not (research and current):
                return
            reason = "call"
        elif urgent:
            reason = "due"
        elif due and not (offer or research):
            return
        elif offer:
            reason = "call"
        elif downstream and (task.get("priority") == "P0" or task.get("status") == "active"):
            reason = "gate"
        elif _CALL.search(text) or research and kind in ("task", "step"):
            reason = "call"
        else:
            return
        extras = {}
        if offer and reason not in ("waiting", "review"):
            if "covered" in offer:
                if not urgent and task.get("version") == offer["covered"]:
                    return
                offer = {}
            if offer.get("answered") and (not urgent or offer["day"] == day):
                return
            if not offer.get("answered"):
                extras = offer
                downstream = []
        if research and kind == "roadmap":
            extras = dict(extras, review=route["review_id"], criteria=route["criteria"])
        if research and kind == "step":
            extras = dict(extras, review=step_version(step), criteria=step["evidence"])
        yield dict(instance=uid, project=project["project"], kind=kind, key=key,
                   subject=task["title"] if task.get("owner") == "joint" and task["title"] != text else "",
                   title=text.strip(), reason=reason, due=due, late=days if urgent else None,
                   next=downstream[:3], unlocks=len(downstream), priority=task.get("priority", ""),
                   question=ask or "", **extras)

    by_task = {r["task_id"]: r for r in routes if r.get("task_id")}
    for t in project["mine"] + project["ai"]:
        if (t.get("held") or t["priority"] == "暂缓" or t.get("starts", "") > day
                or t["status"] not in ("todo", "active") or _WAIT.search(t["title"])):
            continue
        title = t["human_step"] if t["owner"] == "joint" else t["title"]
        yield from consider("task", t["id"], title, t, linked.get(t["id"]), by_task.get(t["id"]))
    for key, step in steps.items():
        if not step["task_id"] and step["state"] not in ("skip", "proven"):
            yield from consider("step", key, step["action"], step=step)
    for row in routes:
        if row["can_check"]:
            yield from consider("roadmap", row["id"], row["title"], route=row)
    # An alert by itself belongs in the plan. Only a current, returned assignment
    # is an owner decision. A later analytics period has a different reference.
    if any(ref.startswith(uid + ":analysis:") for ref in questions):
        from scripts.focus_analysis import analysis
        signal = analysis(project, date.fromisoformat(day), False)
        if signal and not signal[2]:
            finding = signal[1]
            for action in consider("analysis", finding["key"], finding["title"], dict(owner="ai")):
                yield dict(action, provider=finding.get("provider"), metric=finding.get("metric"))
    if project.get("access_needed"):
        yield dict(instance=uid, project=project["project"], kind="analysis", key="", title="",
                   reason="access", late=None, unlocks=0, sources=project["access_needed"])


def _open_questions(db, active):
    """Match decisions from existing assignments to their live task revisions."""
    from scripts import dispatch
    tasks = {p["instance"] + ":task:" + t["id"]: t for p in active.values() for t in p["ai"]}
    questions = {}
    for uid, ref, title, signature, note in db.execute(
            """SELECT j.instance,j.ref,j.title,j.signature,j.note FROM dispatch_jobs j
               JOIN projects USING(instance,path) WHERE j.state='decision'
               AND j.signature NOT LIKE 'released:%' ORDER BY j.updated"""):
        if uid not in active:
            continue
        if ":task:" in ref:
            task = tasks.get(ref)
            if not task or task["title"] != title or signature not in (
                    dispatch._hash([ref, task["version"]]),
                    "work:" + dispatch._hash([ref, [title, task["version"]]])):
                continue
        questions[ref] = note or title
    return questions


def attention(hub, *, research=False):
    """Read fresh evidence across the entire portfolio without scheduling, ranking models or writes."""
    from scripts import backlog, choices, decision_check, development, dispatch, owner_sources, relay
    from scripts.focus_time import read_time

    day = date.today().isoformat()
    rows = [p for p in hub.projects(for_today=True, daily_only=True, for_decisions=True) if not p["demo"]]
    active = {p["instance"]: p for p in rows if p["stage"] != "paused"}
    timer = read_time(hub, day)
    handled = {ref for ref, state in timer["items"].items() if state.get("done")}
    offers, receipts, prior = choices.sources(hub, active, day)
    with hub.registry() as db:
        checks = {}
        for uid, p in active.items():
            if p.get("available"):
                _, facts = decision_check.read(db, uid, p["path"])
                records = decision_check.evaluate(p.pop("_owner"), facts, p["stage"], access=p.get("access_needed", ()))
                checks[uid] = owner_sources.reconcile(records, facts, owner_sources.read(db, uid, p["path"]))
        plan = backlog.build(db, owner_history=prior, instances=active)
        scope = relay._scope(db)
        waiting = {r[1] for r in backlog.decisions(db).values()}
        questions = _open_questions(db, active)
    incomplete = {p["instance"] for p in plan["held"] if p["instance"] in scope and "gaps" not in p}
    missing = [dict(instance=uid, project=p["project"]) for uid, p in active.items()
               if not p["available"] or uid in incomplete]
    questions.update({ref: note or title for _, ref, title, note in development.questions(hub).values()})
    # The manager may still have the previous polling cycle's decision. Match a live source.
    for q in relay.status(hub)["decisions"]:
        p = active.get(q["instance"])
        if p and q["note"] and any(q["ref"] == p["instance"] + ":task:" + t["id"] and
                                   t["title"] == q["title"] and q["id"] == dispatch._hash([q["ref"], t["version"]])
                                   for t in p["ai"]):
            questions.setdefault(q["ref"], q["note"])

    routes, by_id = {}, {}
    for row in plan["items"]:
        routes.setdefault(row["instance"], []).append(row)
        by_id[row["id"]] = row
        pending = [d for d in row["requires"] if d["state"] != "done"]
        if len(pending) == 1 and row["state"] in ("waiting", "scheduled"):
            by_id[pending[0]["id"]].setdefault("next", []).append(row["title"])
    scores = {uid: (p.get("investment") or {}).get("score") for uid, p in active.items()}

    def rank(item):
        return (item["late"] is not None, item["reason"] in ("waiting", "review"),
                item["reason"] == "blocked", item["late"] == 0, bool(item.get("brief")), item["unlocks"],
                item.get("priority") == "P0", item["late"] or 0,
                50 if scores[item["instance"]] is None else scores[item["instance"]])

    actions, evidence = [], []
    for uid, records in checks.items():
        p = active[uid]
        bound = {r["key"]:r for r in records if r.get("key")}
        for a in _owner_actions(p, day, routes.get(uid, []), waiting, questions, handled, offers, research):
            key = ("plan:" if a["kind"] == "roadmap" else "") + a["key"]
            row = bound.get(key)
            if row and a["kind"] == "roadmap" and row["subject"] != a["title"]:
                row["state"] = "recheck"
            if row:
                # Expired sources, returned work and hard deadlines always surface,
                # but an old decision is never offered as an answer to a new risk.
                if (row["state"] != "recheck" and a.get("late") is None
                        and (not a.get("recheck") or a.get("expired_draft"))
                        and a["reason"] not in ("waiting","review","blocked","access")):
                    continue
                a.pop("brief",None)
                a["recheck"] = True
            if a.get("brief") and not decision_check.grounded(a.get("subject","")+" "+a["title"],a["brief"]):
                a.pop("brief")
                a["unverified"] = True
            actions.append(a)
        evidence.extend(dict(row,instance=uid,project=p["project"]) for row in records)
    actions.sort(key=rank, reverse=True)
    unique = {}
    for a in actions:
        identity = a["key"] if research or a.get("brief") else "".join(a["title"].split()).casefold()
        unique.setdefault((a["instance"], a["kind"], identity), a)
    return dict(day=day, checked=len(active) - len(missing), missing=missing, paused=len(rows) - len(active),
                actions=list(unique.values()), timing=bool(timer["running"]),
                **({"checks":evidence} if evidence else {}), **({"receipts": receipts} if receipts else {}))
