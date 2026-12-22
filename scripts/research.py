"""Agent-owned market research inbox. Project progress never enters the opportunity score."""
from datetime import date
import hashlib
import json
import re
from urllib.parse import urlsplit

from board import Problem

WEIGHTS = {"size": 20, "demand": 25, "edge": 20, "money": 20, "cost": 15}
TTL = 30
RUBRIC = 1


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS market_studies (
        id INTEGER PRIMARY KEY, instance TEXT NOT NULL, path TEXT NOT NULL, topic TEXT NOT NULL,
        reviewed TEXT NOT NULL, report TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS market_history ON market_studies(instance,path,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS market_requests (
        instance TEXT PRIMARY KEY, path TEXT NOT NULL, topic TEXT NOT NULL)""")


def _public_link(link):
    if not isinstance(link, str) or not link.isascii() or len(link) > 520 or re.search(r'[\s\\<>"\x00-\x1f\x7f]', link):
        return False
    try:
        parsed = urlsplit(link)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.username is not None or parsed.port not in (None, 443)
                or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}", host)
                or host.endswith((".local", ".internal", ".localhost", ".home", ".lan"))):
            return False
        return True
    except ValueError:
        return False


def validate(doc):
    invalid = Problem("请核对调研内容、公开来源和各项依据。", code="invalid_research")

    def fields(item, keys):
        if not isinstance(item, dict) or set(item) != set(keys):
            raise invalid

    def check(item, key, limit):
        text = item[key]
        if not (isinstance(text, str) and text.strip() and len(text) <= limit and text.isprintable()):
            raise invalid

    fields(doc, ("audience", "thesis", "test", "stop", "factors", "sources"))
    for key in ("audience", "thesis", "test", "stop"):
        check(doc, key, 220)
    sources = doc["sources"]
    if not isinstance(sources, list) or not 3 <= len(sources) <= 8:
        raise invalid
    urls = set()
    for source in sources:
        fields(source, ("url", "title", "fact"))
        check(source, "title", 100)
        check(source, "fact", 280)
        if not _public_link(source["url"]) or source["url"].split("#")[0] in urls:
            raise invalid
        urls.add(source["url"].split("#")[0])
    fields(doc["factors"], WEIGHTS)
    used = set()
    for key, factor in doc["factors"].items():
        fields(factor, ("rating", "why", "refs"))
        check(factor, "why", 240)
        score, refs = factor["rating"], factor["refs"]
        if (type(score) is not int or not 0 <= score <= 10 or not isinstance(refs, list)
                or not refs and key != "cost"
                or any(type(i) is not int or not 1 <= i <= len(sources) for i in refs)
                or len(set(refs)) != len(refs)):
            raise invalid
        used.update(refs)
    if len(used) != len(urls):
        raise invalid


def _hash(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _read(db, project, day):
    uid, path = project["instance"], project.get("path", "")
    profile = project.get("profile") or {}
    idea = (project.get("journey") or {}).get("steps", {}).get("idea", {}).get("evidence", "").strip()
    summary = profile.get("summary", "").strip()
    # An asynchronously generated draft cannot invalidate the founder's original brief.
    if idea and profile.get("draft") and db.execute("SELECT 1 FROM idea_requests WHERE instance=?", (uid,)).fetchone():
        summary = ""
    brief = "\n".join(dict.fromkeys(filter(None, (idea, summary))))
    topic = _hash(RUBRIC, uid, path, project["project"], brief)
    last = db.execute("SELECT id,topic,reviewed,report FROM market_studies WHERE instance=? AND path=? "
                      "ORDER BY id DESC LIMIT 1", (uid, path)).fetchone()
    requested = db.execute("SELECT 1 FROM market_requests WHERE instance=? AND path=? AND topic=?",
                           (uid, path, topic)).fetchone()
    key = _hash(topic, last[0] if last else 0)
    result = dict(status="pending", fingerprint=key, score=None)
    if last and last[1] != topic:
        result.update(status="changed")
    elif last:
        report = json.loads(last[3])
        score = sum(report["factors"][k]["rating"] * w for k, w in WEIGHTS.items()) / 10
        overdue = (day - date.fromisoformat(last[2])).days >= TTL
        result.update(status="expired" if overdue else "queued" if requested else "ready",
                      reviewed=last[2], score=None if overdue else score, report=report)
    if not brief:
        result.update(status="incomplete", score=None)
    return topic, brief, result


def markets(hub, projects, day):
    with hub.registry() as db:
        return {p["instance"]: _read(db, p, day)[2] for p in projects
                if not p.get("demo") and p.get("available", True)}


def inbox(hub, instance=None, include_all=False):
    projects = hub.projects()
    jobs = []
    with hub.registry() as db:
        for p in projects:
            uid = p["instance"]
            if p.get("demo") or not p.get("available", True) or instance and uid != instance:
                continue
            _, brief, review = _read(db, p, date.today())
            if review["status"] == "incomplete" or (review["status"] == "ready" and not (include_all or instance)):
                continue
            jobs.append(dict(instance=uid, fingerprint=review["fingerprint"], brief=brief, status=review["status"]))
    return dict(weights=WEIGHTS, jobs=jobs)


def save(hub, instance, fingerprint, raw=None):
    """Only the CLI supplies a document. HTTP may request a refresh, never assign points."""
    if raw is not None:
        if len(raw) > 48000:
            raise Problem("调研报告太长。")
        try:
            document = json.loads(raw)
        except (ValueError, RecursionError):
            raise Problem("调研报告需要 JSON 格式。") from None
        validate(document)
    conflict = Problem("项目或调研记录有变化，请刷新后重试。", 409, code="research_conflict")
    project = next((p for p in hub.projects() if p["instance"] == instance
                    and not p.get("demo") and p.get("available")), None)
    if not project:
        raise conflict
    path = project["path"]
    day = date.today()
    with hub.registry(write=True) as db:
        if not db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (instance, path)).fetchone():
            raise conflict
        topic, brief, previous = _read(db, project, day)
        if not brief or fingerprint != previous["fingerprint"]:
            raise conflict
        if raw is None:
            db.execute("INSERT OR REPLACE INTO market_requests VALUES(?,?,?)", (instance, path, topic))
        else:
            db.execute("INSERT INTO market_studies(instance,path,topic,reviewed,report) VALUES(?,?,?,?,?)",
                       (instance, path, topic, str(day), json.dumps(document, ensure_ascii=False)))
            db.execute("DELETE FROM market_requests WHERE instance=?", (instance,))
        result = _read(db, project, day)[2]
        return dict(instance=instance, status=result["status"], score=result["score"])


def request_refresh(hub, data):
    if not isinstance(data, dict) or set(data) != {"instance", "fingerprint"}:
        raise Problem("请指定需要调研的项目。")
    return save(hub, **data)
