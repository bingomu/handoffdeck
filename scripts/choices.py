"""Research drafts live in the manager. Only an explicit first-party vote changes a task."""
from contextlib import closing
from datetime import date, datetime
import json
import re
import sqlite3
from urllib.parse import urlsplit
import uuid

from board import Problem
from scripts import agent, creation, decision_check
from scripts.launch import project_board


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS owner_briefs (
        instance TEXT, path TEXT, task TEXT, version INTEGER, token TEXT UNIQUE, brief TEXT,
        PRIMARY KEY (instance, task))""")


def stale():
    raise Problem("任务、依据或选项已变，请重新核对后再决定。", 409, code="stale_decision")


def _valid(brief):
    def require(condition):
        if not condition:
            raise Problem("请核对拍板问题、备选方案、推荐理由和查证来源。")

    def text(value, limit, *, link=False):
        require(isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value
                and not re.search(r"[\x00-\x1f\x7f]", value) and not creation.SECRET.search(value)
                and (link or not agent._PRIVATE.search(value)))

    require(isinstance(brief, dict) and type(brief.get("shared", False)) is bool and set(brief) - {"shared"} == {
        "question", "options", "recommended", "evidence", "refs", "delay", "effect", "next", "checked"})
    for field, limit in (("question", 100), ("next", 160), ("delay", 120), ("checked", 10)):
        text(brief[field], limit)
    age = (date.today() - date.fromisoformat(brief["checked"])).days
    require(0 <= age <= 30 and brief["effect"] in ("advance", "complete"))
    options = brief["options"]
    require(isinstance(options, list) and 2 <= len(options) <= 4)
    require(type(brief["recommended"]) is int and 0 <= brief["recommended"] < len(options))
    for item in options:
        require(isinstance(item, dict) and set(item) == {"label", "reason"})
        text(item["label"], 56)
        text(item["reason"], 140)
    require(len({o["label"].casefold() for o in options}) == len(options))
    require(isinstance(brief["evidence"], list) and 1 <= len(brief["evidence"]) <= 10)
    for item in brief["evidence"]:
        require(isinstance(item, dict) and set(item) in ({"source", "fact"}, {"source", "fact", "url"}))
        text(item["source"], 64)
        text(item["fact"], 240)
        if "url" in item:
            url = item["url"]
            text(url, 480, link=True)
            parts = urlsplit(url)
            require(url.startswith("https://") and re.fullmatch("[a-zA-Z0-9.-]+", parts.netloc)
                    and "." in parts.netloc and "\\" not in url and not re.search(r"\s", url))
    require(isinstance(brief["refs"], list) and len(brief["refs"]) <= 12)
    for item in brief["refs"]:
        require(isinstance(item, dict) and set(item) == {"id", "version", "name"})
        text(item["id"], 90)
        text(item["name"], 48)
        require(type(item["version"]) is int and item["version"] >= 0)
    require(len({r["id"] for r in brief["refs"]}) == len(brief["refs"]))
    return brief


def _board(hub, db, uid):
    from scripts.hub import registered_path
    row = db.execute("SELECT path FROM projects WHERE instance=? AND demo=0", (uid,)).fetchone()
    if not row or hub.read_stage(db, uid)["stage"] == "paused":
        stale()
    return project_board(registered_path(row[0]), uid), row[0]


def _check_refs(board, db, key, brief):
    for ref in brief["refs"]:
        t = board.read(db, ref["id"])
        if t["id"] == key or t["version"] != ref["version"]:
            stale()
        if brief["effect"] == "complete" and t["status"] != "done":
            raise Problem("还有核实事项未完成，只能记录选择并保持进行中。")


def _check_task(t, version, brief):
    from scripts.continuity import HOLD
    if (t["version"] != version or t["owner"] not in ("human", "joint")
            or t["priority"] == "暂缓" or t["status"] not in ("todo", "active")
            or HOLD.search(t["note"]) or t["starts"] > date.today().isoformat()):
        stale()
    if brief["effect"] == "complete" and t["owner"] != "human":
        raise Problem("共同办理的任务还需继续核实，不可直接完成。")


def _candidates(hub, *, research=False):
    from scripts.decisions import attention
    return {(a["instance"], a["key"]): a for a in attention(hub, research=research)["actions"]
            if a["kind"] in ("task", "roadmap", "step") and a["reason"] not in ("review", "waiting")}


def inbox(hub, instance=None, *, automatic=False):
    """CLI only. Let the manager read real sources before proposing any options."""
    rows, projects = [], {}
    from scripts.owner_review import needs_decision
    candidates = _candidates(hub, research=True)
    with hub.registry() as db:
        for (uid, key), action in candidates.items():
            if (action.get("brief") and not automatic) or (instance and uid != instance):
                continue
            if uid not in projects:
                board, path = _board(hub, db, uid)
                projects[uid] = path, {t["id"]: t for t in board.items()}
            path, tasks = projects[uid]
            if action["kind"] in ("roadmap", "step"):
                if needs_decision(action["title"]):
                    rows.append(dict(instance=uid, project=action["project"], path=path, task=key,
                                     version=action["review"], kind=action["kind"], related=[],
                                     title=agent._clean(action["title"]), human_step=agent._clean(action["criteria"])))
                continue
            t = tasks[key]
            if t["owner"] in ("human", "joint") and needs_decision(
                    t["human_step"] if t["owner"] == "joint" else t["title"]):
                # These are leads, never proof. Read the linked originals before citing them.
                prefix = re.split(r"\s+[·–—-]\s+", t["title"], maxsplit=1)[0]
                related = [dict(id=r["id"], version=r["version"], status=r["status"], title=agent._clean(r["title"]))
                           for r in tasks.values() if r["id"] != key and (
                               r["id"] in t["note"] or r["title"] in t["note"] or
                               (len(prefix) >= 3 and r["title"].startswith(prefix)) or r["title"] in action["next"])]
                rows.append(dict(instance=uid, project=action["project"], path=path, task=key,
                                 version=t["version"], kind="task", title=agent._clean(t["title"]),
                                 human_step=agent._clean(t["human_step"]), related=related))
    return dict(items=rows)


def step_version(step):
    from scripts.dispatch import _hash
    # Stable across unrelated journey edits and exactly representable as a JS integer.
    return int(_hash(step)[:13], 16)


def _check_plan(registry, board, db, action, version):
    from scripts import backlog
    uid, key = action["instance"], action["key"]
    if action["kind"] == "step":
        journey = board._journey(db)
        step = journey["steps"][key]
        if journey["draft"] or step_version(step) != version or step["task_id"] or step["owner"] == "ai":
            stale()
        return
    p = backlog._project(registry, uid)
    if p.get("review_id") != version or not any(row["id"] == key and row["can_check"]
                                                 for row in backlog._roadmap(p, date.today())):
        stale()


def prepare(hub, uid, key, version, raw, *, automatic=None):
    try:
        if len(raw) > 16000:
            raise ValueError
        brief = _valid(json.loads(raw))
    except (ValueError, RecursionError):
        raise Problem("请核对拍板提案的日期和 JSON 格式。") from None
    action = _candidates(hub, research=True).get((uid, key))
    if not action:
        stale()
    if not decision_check.grounded(action.get("subject","")+" "+action["title"], brief, automatic=bool(automatic)):
        raise Problem("选择题和原事项不一致，请核对当前事项的依据。",409,code="off_topic")
    plan = action["kind"] in ("roadmap", "step")
    stored = "plan:" + key if plan else key
    with hub.registry(write=True) as registry:
        board, path = _board(hub, registry, uid)
        with closing(board.connect()) as db, db:
            db.execute("BEGIN")
            if board._info(db)["demo"]:
                stale()
            if plan:
                if brief["effect"] != "advance":
                    raise Problem("计划选择仅记录方向，不代替实际验收。")
                _check_plan(registry, board, db, action, version)
            else:
                _check_task(board.read(db, key), version, brief)
            _check_refs(board, db, key, brief)
            if automatic:
                from scripts.owner_review import validate_context
                validate_context(registry, board, db, automatic)
        data = json.dumps(brief, sort_keys=True, ensure_ascii=False)
        previous = registry.execute("SELECT version,brief FROM owner_briefs WHERE instance=? AND path=? AND task=?",
                                    (uid, path, stored)).fetchone()
        if previous != (version, data):
            registry.execute("INSERT OR REPLACE INTO owner_briefs VALUES (?,?,?,?,?,?)",
                             (uid, path, stored, version, str(uuid.uuid4()), data))
        if automatic:
            signature, engine, day = automatic[7:]
            token, = registry.execute("SELECT token FROM owner_briefs WHERE instance=? AND path=? AND task=?",
                                      (uid, path, stored)).fetchone()
            registry.execute("INSERT OR REPLACE INTO owner_runs VALUES(?,?,?,?,?,?,?,?,?)",
                             (uid, path, stored, signature, engine, day, token, version, automatic[4]))
        else:
            registry.execute("DELETE FROM owner_runs WHERE instance=? AND path=? AND task=?", (uid, path, stored))
    return dict(prepared=True, instance=uid, task=key, version=version)


def _receipt(board, db, t, token):
    if board._has_workspace(db):
        row = db.execute("SELECT data FROM workspace WHERE id=?", ("owner-choice:" + t["id"],)).fetchone()
        if row:
            vote = json.loads(row[0])
            if vote["token"] == token and vote["version"] == t["version"]:
                return vote


def sources(hub, active, day):
    """Check only prepared sources. Never poll a model or a remote URL on page load."""
    offers, receipts, prior = {}, [], {}
    with hub.registry() as registry:
        rows = registry.execute("""SELECT instance, path, task, version, token, brief FROM owner_briefs
                                   JOIN projects USING(instance,path) WHERE demo=0""").fetchall()
        runs = {(u, p, k): (engine, token, ver, basis) for u, p, k, engine, token, ver, basis in
                registry.execute("SELECT instance,path,task,engine,token,version,basis FROM owner_runs")}
    for (uid, path, stored), (engine, _, ver, _) in runs.items():
        p = active.get(uid)
        if engine == "review" and p and p["path"] == path:
            if stored.startswith("plan:"):
                offers[uid, stored[5:]] = dict(unverified=True, review=ver)
            elif any(t["id"] == stored and t["version"] == ver for t in p["mine"]):
                offers[uid, stored] = dict(unverified=True)
    for uid, path, stored, version, token, raw in rows:
        plan = stored.startswith("plan:")
        key = stored[5:] if plan else stored
        binding = {"review": version} if plan else {}
        p = active.get(uid)
        if not p or not p["available"] or p["path"] != path:
            continue
        try:
            from scripts.hub import registered_path
            board = project_board(registered_path(path), uid)
            with closing(board.connect()) as db, db:
                db.execute("BEGIN")
                if board._info(db)["demo"]:
                    continue
                t = dict(id=stored, version=version) if plan else board.read(db, key)
                vote = _receipt(board, db, t, token)
                if not vote and t["version"] != version:
                    continue  # An edited, reopened or repurposed task stands on its own.
                offers[uid, key] = dict(recheck=True, **binding)
                brief = json.loads(raw)
                if vote:
                    if not plan:
                        prior.setdefault(uid, {})[key, t["version"]] = (version, vote["previous"])
                    if vote["day"] == day:
                        receipts.append(dict(instance=uid, project=p["project"], kind="note" if plan else "task",
                                             key=vote.get("note", key), label=vote["label"],
                                             status="recorded" if plan else t["status"], next=vote["next"],
                                             at=vote["at"], refs=brief["refs"]))
                    _check_refs(board, db, key, brief)
                    offers[uid, key] = dict(answered=True, day=vote["day"], **binding)
                    if brief.get("shared"):
                        offers[uid, key]["shared"] = brief["refs"]
                else:
                    from scripts.owner_review import _basis
                    run = runs.get((uid, path, stored))
                    if run and run[1] == token and (run[0] == "review" or run[3] != _basis(board, db, uid, stored)):
                        offers[uid, key] = dict(unverified=True, **binding)
                        continue
                    # An expired suggestion cannot be used to vote. Its age is
                    # not a change to a separately verified owner decision.
                    if (date.today() - date.fromisoformat(brief["checked"])).days > 30:
                        _check_refs(board, db, key, brief)
                        offers[uid, key] = dict(recheck=True, expired_draft=True, **binding)
                        continue
                    _valid(brief)
                    if not plan:
                        _check_task(t, version, brief)
                    _check_refs(board, db, key, brief)
                    offers[uid, key] = dict(brief=dict(brief, token=token, version=version), **binding)
        except (Problem, OSError, sqlite3.Error, ValueError, TypeError, KeyError):
            # A failed check must never produce a usable choice or a false all-clear.
            offers[uid, key] = dict(recheck=True, **binding)
    for (uid, _), item in list(offers.items()):
        brief = item.get("brief", {})
        for ref in (brief["refs"] if brief.get("shared") else item.get("shared", [])):
            offers.setdefault((uid, ref["id"]), dict(covered=ref["version"]))
    receipts.sort(key=lambda r: r["at"], reverse=True)
    return offers, receipts, prior


def confirm(hub, data):
    """No client-supplied text, state, path or automation. The board owns the atomic receipt."""
    if (set(data) != {"instance", "task", "token", "version", "index"}
            or not all(isinstance(data[k], str) for k in ("instance", "task", "token"))
            or type(data["index"]) is not int or type(data["version"]) is not int):
        raise Problem("请明确选择一项再确认。")
    uid, key, token, version, index = (data[k] for k in ("instance", "task", "token", "version", "index"))
    action = _candidates(hub).get((uid, key), {})
    offer = action.get("brief")
    if not offer or offer["token"] != token or offer["version"] != version:
        stale()
    with hub.registry(write=True) as registry:
        board, path = _board(hub, registry, uid)
        plan = action["kind"] in ("roadmap", "step")
        stored = "plan:" + key if plan else key
        row = registry.execute("SELECT brief FROM owner_briefs WHERE instance=? AND path=? AND task=? "
                               "AND version=? AND token=?", (uid, path, stored, version, token)).fetchone()
        if not row:
            stale()
        brief = _valid(json.loads(row[0]))
        basis = registry.execute("SELECT basis FROM owner_runs WHERE instance=? AND path=? AND task=? AND token=?",
                                 (uid, path, stored, token)).fetchone()

        def check_context(db):
            from scripts.owner_review import _basis
            if basis and _basis(board, db, uid, stored) != basis[0]:
                stale()

        if not 0 <= index < len(brief["options"]):
            raise Problem("选项不存在。")
        option = brief["options"][index]
        status = "done" if brief["effect"] == "complete" else "active"
        day = date.today().isoformat()
        note = (f"【首页拍板 · {day}】{brief['question']}\n"
                f"本人选择「{option['label']}」\n方案说明：{option['reason']}\n"
                f"后续：{brief['next']}\n本次拍板未授权代办、派工或发布。")
        receipt = dict(token=token, day=day, label=option["label"], next=brief["next"], at=datetime.now().isoformat())
        if plan:
            # There is no task to complete. Save an actual project note without
            # checking the milestone, changing any approval or opening its successors.
            with closing(board.connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if (board._info(db)["demo"] or brief["effect"] != "advance" or
                        _receipt(board, db, dict(id=stored, version=version), token)):
                    stale()
                _check_plan(registry, board, db, action, version)
                _check_refs(board, db, key, brief)
                check_context(db)
                record = board._insert_note(db, dict(body=note + "\n关联计划 · " + action["title"]))
                board._store(db, "owner-choice:" + stored, dict(receipt, version=version, note=record["id"]))
            return dict(instance=uid, task=key, version=version, status="recorded", label=option["label"])
        changes = dict(status=status)
        t = board.show(key)
        _check_task(t, version, brief)
        if t["owner"] == "joint":
            changes["human_step"] = brief["next"]

        def record(db, task):
            if board._info(db)["demo"]:
                stale()
            _check_refs(board, db, key, brief)
            check_context(db)
            from scripts.continuity import read_saved
            saved = read_saved(board, db, uid)
            signals = [decision_check.digest(s) for s in decision_check._signals({"saved":saved}) if s]
            board._store(db, "owner-choice:" + key, dict(receipt, signals=signals, version=task["version"], previous=t["status"],
                         binding=decision_check._binding(task), refs={r["id"]: r["version"] for r in brief["refs"]}))

        saved = board.update(key, dict(version=version, changes=changes), append_note=note, on_change=record)
        return dict(instance=uid, task=key, version=saved["version"], status=status, label=option["label"])
