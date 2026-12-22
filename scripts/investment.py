"""Personal allocation reviews live in the local hub, never in a project or a market brief."""
from datetime import date
import json

from board import Problem
from scripts import evidence, research, canvas_review

WEIGHTS = dict(market=25, fit=30, payoff=30, ease=15)
THRESHOLDS = dict(market=60, proof=40)
NOTES = ("resources", "goal", "move", "risk", "limits")
RATINGS = ("fit", "payoff", "ease")


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS allocation_reviews (
        id INTEGER PRIMARY KEY, instance TEXT NOT NULL, path TEXT NOT NULL, study TEXT NOT NULL,
        context TEXT NOT NULL, reviewed TEXT NOT NULL, assessment TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS allocation_history ON allocation_reviews(instance,path,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS allocation_notes (
        instance TEXT NOT NULL, path TEXT NOT NULL, version INTEGER NOT NULL, note TEXT NOT NULL,
        PRIMARY KEY(instance,path,version))""")


def _validate(d):
    invalid = Problem("请核对资源、目标、下一步和调研依据。", code="invalid_investment")
    if not isinstance(d, dict) or set(d) != {*NOTES, *RATINGS, "coverage"}:
        raise invalid
    for key in NOTES:
        v = d[key]
        if not isinstance(v, str) or not v.strip() or not v.isprintable() or len(v) > 240:
            raise invalid
    if any(type(d[k]) is not int or not 0 <= d[k] <= 10 for k in RATINGS):
        raise invalid
    c = d["coverage"]
    if (not isinstance(c, dict) or c.keys() != research.WEIGHTS.keys()
            or any(type(v) is not int or not 0 <= v <= 4 for v in c.values())):
        raise invalid


def _context(p, note):
    profile = p.get("profile") or {}
    plan = profile.get("business") or {}
    journey = p.get("journey") or {}
    # A new operational period or an actual decision warrants a review. Daily page views,
    # ticket edits and timers do not change the commercial thesis or stale every ranking.
    steps = journey.get("steps", {})
    states = {key: (v.get("state"), v.get("evidence")) for key, v in steps.items()
              if key in ("validate", "build", "launch", "attract", "pay", "retain", "profit")}
    okrs = [dict(objective=item["objective"],
                 results=[{k: v for k, v in result.items() if k != "current"} for result in item["results"]])
            for item in profile.get("okrs", [])]
    return dict(okrs=okrs, stage=p.get("stage"), revenue=p.get("revenue"), stage_note=p.get("stage_note", ""),
                plan={k: v for k, v in plan.items() if k != "aliases"}, draft=bool(profile.get("draft")),
                north_star={k: v for k, v in profile.get("metric", {}).items() if k != "current"},
                journey_draft=bool(journey.get("draft")),
                validation=dict(kind=p.get("kind"), scores=p.get("validation_steps"), revision=p.get("evidence_revision")),
                milestones=states, latest=(journey.get("periods") or [None])[0], owner_note=note)


def _read(db, p, market):
    identity = p["instance"], p.get("path", "")
    version, note = db.execute("SELECT version,note FROM allocation_notes WHERE instance=? AND path=? "
                               "ORDER BY version DESC LIMIT 1", identity).fetchone() or (0, "")
    context = _context(p, note)
    key = research._hash(context, version)
    last = db.execute("SELECT id,study,context,reviewed,assessment FROM allocation_reviews "
                      "WHERE instance=? AND path=? ORDER BY id DESC LIMIT 1", identity).fetchone()
    study = market["fingerprint"]
    fingerprint = research._hash(study, key if market["score"] is not None else version, last[0] if last else 0)
    paused = p.get("stage") == "paused"
    result = dict(score=None, reliability=None, paused=paused, note=note, fingerprint=fingerprint,
                  status="research" if market["score"] is None else "pending")
    if market["score"] is None or not last or last[1] != study:
        return context, key, result
    doc = json.loads(last[4])
    # Evidence quality belongs to the external study, not to the owner's latest goals.
    result.update(reliability=sum(doc["coverage"].values()) * 5, coverage=doc["coverage"],
                  limits=doc["limits"], reviewed=last[3])
    if key != last[2]:
        result.update(status="changed")
        return context, key, result
    parts = dict(market=market["score"], **{k: doc[k] * 10 for k in RATINGS})
    total = sum(parts[k] * weight for k, weight in WEIGHTS.items())
    result.update(status="ready", score=0 if paused else int(total / 100 + 0.5), parts=parts,
                  **{k: doc[k] for k in NOTES if k != "limits"})
    return context, key, result


def enrich(hub, projects, today=False):
    """Attach the same scalar to the hub matrix and the daily planner. No model run on page load."""
    day = date.today()
    with hub.registry() as db:
        for p in projects:
            if p.get("demo") or not p.get("available", True):
                continue
            evidence.enrich(db, p)
            market = research._read(db, p, day)[2]
            review = canvas_review.brief(db, p, market)
            p.pop('_canvas_key', None)
            if review:
                p['canvas_review'] = review
            if today:
                p.pop("pulse", None)
                p.pop("observations", None)
            if market["score"] is None:
                continue
            info = canvas_review.adjust(_read(db, p, market)[2], review)
            p["investment"] = dict(score=info["score"])
            if not today:
                p["investment"].update(status=info["status"], fingerprint=info["fingerprint"])


def apply(hub, projects, items):
    rows = {p["instance"]: p for p in projects}
    with hub.registry() as db:
        for item in items:
            p = rows[item["instance"]]
            market = item["market"]
            item["investment"] = canvas_review.adjust(_read(db, p, market)[2], p.get("canvas_review"))
            v = item["verification"]
            quadrant = None
            if market["score"] is not None and v is not None:
                high = market["score"] >= THRESHOLDS["market"]
                validated = v >= THRESHOLDS["proof"]
                quadrant = ("invest" if high else "maintain") if validated else ("test" if high else "watch")
            item["quadrant"] = quadrant
    # Preserve the prior order on ties and for legacy projects without personal reviews.
    items.sort(key=lambda r: (r["investment"]["paused"], r["investment"]["score"] is None,
                              -(r["investment"]["score"] or 0)))


def inbox(hub, instance=None, include_all=False):
    projects = hub.projects()
    jobs = []
    with hub.registry() as db:
        for p in projects:
            uid = p["instance"]
            if p["demo"] or not p["available"] or instance and uid != instance:
                continue
            market = research._read(db, p, date.today())[2]
            if market["score"] is None:
                continue
            context, _, info = _read(db, p, market)
            if info["status"] == "ready" and not (include_all or instance):
                continue
            jobs.append(dict(instance=uid, project=p["project"], fingerprint=info["fingerprint"],
                             evidence=evidence.assess(p, date.today()), context=context, market=market["report"], reviewed=market["reviewed"]))
    return dict(weights=WEIGHTS, jobs=jobs)


def save(hub, instance, fingerprint, *, raw=None, note=None):
    if raw is not None:
        try:
            if len(raw) > 16000:
                raise ValueError
            doc = json.loads(raw)
        except (ValueError, RecursionError):
            raise Problem("请提供有效的投入评估。") from None
        _validate(doc)
    elif (not isinstance(note, str) or len(note) > 600 or
          not all(c.isprintable() or c in "\n\r\t" for c in note)):
        raise Problem("请用 600 字以内补充资源和目标。")
    conflict = Problem("调研或项目资料有更新，请刷新后再试。", 409, code="investment_conflict")
    p = next((p for p in hub.projects() if p["instance"] == instance and p["available"] and not p["demo"]), None)
    if not p:
        raise conflict
    identity = instance, p["path"]
    with hub.registry(write=True) as db:
        if not db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", identity).fetchone():
            raise conflict
        live = hub.read_stage(db, instance)
        if (live["stage_version"] != p["stage_version"]
                or evidence._read(db, p)[0] != p["evidence_revision"]):
            raise conflict
        market = research._read(db, p, date.today())[2]
        _, key, prior = _read(db, p, market)
        if prior["fingerprint"] != fingerprint:
            raise conflict
        if raw is None:
            if prior["note"] != note.strip():
                version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM allocation_notes "
                                     "WHERE instance=? AND path=?", identity).fetchone()[0]
                db.execute("INSERT INTO allocation_notes VALUES(?,?,?,?)", (*identity, version, note.strip()))
        else:
            if market["score"] is None:
                raise conflict
            db.execute("INSERT INTO allocation_reviews(instance,path,study,context,reviewed,assessment) "
                       "VALUES(?,?,?,?,?,?)", (*identity, market["fingerprint"], key, str(date.today()),
                                              json.dumps(doc, ensure_ascii=False)))
        result = canvas_review.adjust(_read(db, p, market)[2], p.get('canvas_review'))
        return {k: result[k] for k in ("score", "reliability", "status", "fingerprint")}


def set_note(hub, data):
    if not isinstance(data, dict) or data.keys() != {"instance", "fingerprint", "note"}:
        raise Problem("请核对项目和补充资料。")
    return save(hub, **data)
