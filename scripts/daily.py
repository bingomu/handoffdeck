"""Daily portfolio plan. Keep only selected references in the local registry."""
from datetime import date
import hashlib
import json
import threading

from board import Problem
from scripts.assist import available
from scripts import decisions
from scripts.focus import action_ref as _ref, candidates, focus, group_projects, progress
from scripts.focus_time import apply_time, read_time

_rank_lock = threading.Lock()


def _hash(data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _cached(hub, day):
    with hub.registry() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_focus'").fetchone():
            return "", "", []
        row = db.execute("SELECT digest, engine, refs FROM daily_focus WHERE day=?", (day,)).fetchone()
    if not row:
        return "", "", []
    return row[0], row[1], json.loads(row[2])


def _save(hub, day, digest, engine, refs):
    with hub.registry(write=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS daily_focus (day TEXT PRIMARY KEY, digest TEXT NOT NULL, "
                   "engine TEXT NOT NULL, refs TEXT NOT NULL)")
        db.execute("DELETE FROM daily_focus WHERE day<>?", (day,))
        db.execute("INSERT OR REPLACE INTO daily_focus VALUES (?, ?, ?, ?)", (day, digest, engine, json.dumps(refs)))


def _finished(projects, ref, lang):
    # A completed source task counts for today only if it was on today's shortlist.
    instance, kind, key = ref.split(":", 2)
    p = projects.get(instance)
    if not p or not p["available"] or p["stage"] == "paused" or p["demo"] or kind != "task":
        return
    if key in p["completed"]:
        title, owner = p["completed"][key]
        return dict(instance=instance, project=p["project"], title=title, owner="ai" if owner == "ai" else "human",
                    reason="项目待办已完成" if lang == "zh" else "Completed in the project", evidence="",
                    key=key, kind=kind, hours=0, source_done=True)


def _snapshot(hub):
    day = date.today().isoformat()
    projects = hub.projects(for_today=True, daily_only=True)
    decisions.enrich(hub, projects)
    # No file names or notes are sent to a model or saved in the cache.
    # Invalidate previous rankings when the set of available candidate types changes.
    digest = _hash(["grouped-focus-v3", day, available(hub.folder), projects])
    return day, projects, digest


def _canvas_reviews(projects, timer):
    """Show the latest valid review once per project, even outside today's three slots."""
    rows = []
    for uid, p in projects.items():
        review = p.get("canvas_review")
        if not review or not p.get("available") or p.get("demo") or p.get("stage") == "paused":
            continue
        row = {k: review.get(k) for k in ("reviewed", "verified", "total", "summary", "reason", "delta")}
        for key in ("confirm", "focus"):
            text = review.get(key) or ""
            tasks = p["mine"] if key == "confirm" else p["mine"] + p["ai"]
            linked = review.get(key + "_task") or next((t["id"] for t in tasks if t["title"] == text), None)
            if linked:
                ref = f"{uid}:task:{linked}"
                if (not any(t["id"] == linked and t["priority"] != "暂缓" for t in tasks)
                        or ref in p.get("resolved_refs", ()) or timer["items"].get(ref, {}).get("done")):
                    text = ""
            row[key] = text
        rows.append(dict(row, instance=uid, project=p["project"], score=(p.get("investment") or {}).get("score")))
    return sorted(rows, key=lambda r: (not r["confirm"], -(r["score"] if r["score"] is not None else -1)))


def _decorate(day, projects, digest, selected, engine, pending, timer, lang):
    items = []
    groups = {}
    running = timer["running"]
    for item in selected:
        ref = _ref(item)
        groups.setdefault(item["instance"], []).append(ref)
        times = timer["items"].get(ref, {})
        counts = projects[item["instance"]]["counts"]
        total = sum(counts.values())
        items.append(dict(item, ref=ref, done=bool(times.get("done") or item.get("source_done")),
                          seconds=times.get("seconds", 0), today_seconds=times.get("today_seconds", 0),
                          project_seconds=timer["projects"].get(item["instance"], 0),
                          progress=progress(counts), completed=counts["done"], total=total))
    n = sum(i["done"] for i in items)
    access = [dict(instance=uid, project=p["project"], sources=p["access_needed"])
              for uid, p in projects.items() if p.get("access_needed")]
    return dict(day=day, access=access, brief=decisions.brief(projects, day, lang), revision=_hash([digest, [i["ref"] for i in items]]), engine=engine, pending=pending,
                canvas=_canvas_reviews(projects, timer),
                version=timer["version"], running=running, day_seconds=timer["day_seconds"],
                project_times={i: seconds for i, seconds in timer["projects"].items()
                               if i in projects and projects[i]["available"]},
                running_seconds=timer["items"].get(running, {}).get("seconds", 0), items=items,
                groups=[dict(instance=instance, refs=refs) for instance, refs in groups.items()],
                done=n, percent=round(100 * n / len(items)) if items else None,
                hours=sum(i["hours"] for i in items if not i["done"]),
                unavailable=sum(not p["available"] for p in projects.values()))


def _list(hub, lang, preview):
    day, rows, digest = _snapshot(hub)
    projects = {p["instance"]: p for p in rows}
    timer = read_time(hub, day)
    old_digest, engine, previous = _cached(hub, day)
    ranked = candidates(rows, day, lang, include_review=True)
    pool = {_ref(item): item for item in ranked}
    running = timer["running"]
    obsolete = running and running not in pool
    for ref in previous:
        if ref not in pool:
            item = _finished(projects, ref, lang)
            if item:
                pool[ref] = item
    # A paused project, completed action or superseded suggestion retires its
    # timer. Its historical seconds still belong to the project.
    if obsolete:
        try:
            timer = apply_time(hub, day, running, running.partition(":")[0], "pause", timer["version"])
        except Problem as exc:
            if exc.status != 409:
                raise
            timer = read_time(hub, day)
    if digest == old_digest and all(key in pool for key in previous):
        return _decorate(day, projects, digest, [pool[r] for r in previous], engine, False, timer, lang)

    # Keep explicit checkmarks and tracked time. Untimed source completions fill spare slots only.
    pins, finished = [], []
    current = timer["running"]
    if current and current in pool:
        pins.append(current)
    for ref in dict.fromkeys([*previous, *pool]):
        status = timer["items"].get(ref, {})
        if ref not in pool or ref in pins:
            continue
        if status.get("done") or status.get("today_seconds"):
            pins.append(ref)
        elif pool[ref].get("source_done"):
            finished.append(ref)
    pins.extend(finished[:max(0, 3 - (len(pool) - len(finished)))])
    pending = preview and available(hub.folder) and len(pins) < min(3, len(pool))
    if len(pins) < min(3, len(pool)):
        selection = focus(rows, day, lang, hub.folder, use_model=not preview, exclude={k.partition("@")[0] for k in pins})
        preferred = selection["items"][:3 - len(pins)]
        engine = selection["engine"]
    else:
        preferred = []
        engine = engine or "rules"
    selected = group_projects(preferred, ranked, pinned=[pool[k] for k in pins])
    if not pending:
        # The model can take seconds. Never publish a ranking for a previous snapshot.
        if not preview and (_snapshot(hub)[2] != digest or read_time(hub, day)["version"] != timer["version"]):
            return _list(hub, lang, True)
        _save(hub, day, digest, engine, [_ref(item) for item in selected])
        timer = read_time(hub, day)
    return _decorate(day, projects, digest, selected, engine, pending, timer, lang)


def today(hub, lang="zh", *, preview=False):
    if preview:
        return _list(hub, lang, True)
    # Never hold a SQLite write transaction while running a local model.
    with _rank_lock:
        return _list(hub, lang, False)


def route(hub, path, data):
    lang = data.get("lang", "zh")
    if lang not in ("zh", "en"):
        raise Problem("请核对语言。")
    if path == "/api/today":
        if data.keys() - {"lang", "preview"} or type(data.get("preview", False)) is not bool:
            raise Problem("请核对今日重点参数。")
        return today(hub, lang, preview=data.get("preview", False))
    if data.keys() != {"lang", "day", "revision", "ref", "action", "version"} or not isinstance(data["ref"], str):
        raise Problem("请核对计时内容。")
    state = today(hub, lang, preview=True)
    ref = data["ref"]
    pause = data["action"] == "pause" and ref and ref == state["running"]
    if data["day"] != state["day"] or (not pause and (
            state["pending"] or data["revision"] != state["revision"] or
            not any(i["ref"] == ref and not i.get("source_done") for i in state["items"]))):
        raise Problem("今日重点有变化，请核对最新安排。", 409, code="focus_changed")
    apply_time(hub, state["day"], ref, ref.split(":", 1)[0], data["action"], data["version"])
    return today(hub, lang, preview=True)
