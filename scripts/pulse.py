"""Project-scoped read-only discovery and daily aggregates. Never run project code."""
from contextlib import closing
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
from urllib.parse import quote

from board import Problem
from scripts import github_data, local_usage

# Signatures are hints. A library, tag or verification file alone is not proof of a live installation.
TAGS = {
    "a7s": r"a7s\.ai/js/a7s|data-a7s-event",
    "cloudflare": r"static\.cloudflareinsights\.com/beacon|data-cf-beacon",
    "search_console": r'google-site-verification|search\.google\.com/search-console',
    "ga4": r"googletagmanager\.com/gtag/js|gtag\(\s*['\"]config['\"]\s*,\s*['\"]G-",
    "plausible": r"plausible\.io/js/|plausible-tracker",
    "umami": r"umami\.is/script\.js|umami\.track\(",
    "posthog": r"posthog\.init\(|posthog-js",
    "mixpanel": r"mixpanel\.init\(|mixpanel-browser",
    "clarity": r"clarity\.ms/tag/|@microsoft/clarity",
    "firebase": r"firebase/analytics|FirebaseAnalytics|firebase-analytics",
    "matomo": r"matomo\.js|_paq\.push\(",
}
SIGNATURE = re.compile("|".join("(?P<%s>%s)" % item for item in TAGS.items()), re.I)
SKIP = {"node_modules", "vendor", "target", "dist", "build", "out", "output", "coverage", "tests", "test",
        "__tests__", "docs", "demo", "fixtures", "samples", "examples", "backup", "backups", "cache", "pods",
        "data", "artifacts", "qa", "archive", "logs", "tmp", "temp", "deriveddata", "third_party"}
WEB_FIELDS = {"cloudflare": ({"views_7d", "visits_7d"}, {"views", "visits"}),
              "search_console": ({"clicks", "impressions"},), "a7s": ({"visitors", "views"},),
              "waitlist": ({"waiting"},)}
LOCAL_FIELDS = {"github": ({"views", "visitors", "clones", "cloners"},),
                "editorial": (local_usage.EDITORIAL_FIELDS,), "usage": tuple(local_usage.FIELDS.values())}
# Only these signed-in reports expose dated pairs. Rolling totals and queue sizes
# have no recoverable day-by-day distribution.
DAILY_WEB = {"search_console", "a7s"}
HISTORY_DAYS = 366
_HOST = re.compile(r"(?=.{3,180}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
_ACCOUNT = re.compile("[a-f0-9]{32}")
_DATABASE = re.compile("[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")
EMPTY = {"sources": [], "signals": [], "checked": ""}


def _stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _invalid():
    raise Problem("请核对来源、项目和报表日期。", code="invalid_report")


def detect(root):
    """Bounded scan of ordinary source files only. No env files, secrets, notes or raw snippets leave here."""
    hints = set()
    total = 0
    remaining = 2500
    for folder, subs, names in os.walk(root):
        path = Path(folder)
        if path.resolve() != path or len(path.relative_to(root).parts) >= 7:
            subs.clear()
            continue
        subs[:] = sorted(d for d in subs if not d.startswith(".") and d.lower() not in SKIP)[:100]
        remaining -= 1
        if remaining <= 0:
            break
        for name in sorted(names):
            if remaining <= 0 or total >= 12_000_000:
                return hints
            if (name.startswith(".") or re.search(r"(?i)(secret|token|credent|password|\.min\.|\.test\.|\.spec\.)", name)
                    or not re.search(r"(?i)(?:\.(html?|m?js|jsx|ts|tsx|vue|astro|svelte|swift|kt|java|php)|^package\.json)$", name)):
                continue
            remaining -= 1
            file = path / name
            try:
                meta = file.lstat()
                if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_size > 400_000
                        or file.resolve() != file):
                    continue
                with os.fdopen(os.open(file, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                                       getattr(os, "O_NONBLOCK", 0)), "rb") as f:
                    data = f.read(400001)
                total += len(data)
                for match in SIGNATURE.finditer(data.decode("utf-8", "ignore")):
                    hints.add(match.lastgroup)
            except (OSError, RuntimeError):
                continue
    return hints


def _binding(b):
    """Only local CLI bindings. Generate report links from validated parts, never follow a project URL."""
    if not isinstance(b, dict) or not isinstance(b.get("scope"), str):
        _invalid()
    p, scope = b.get("provider"), b["scope"]
    host, slash, page = scope.partition("/")
    if not _HOST.fullmatch(host) or not re.fullmatch(r"(?:[a-zA-Z0-9_-]{1,90}/){0,6}", page):
        _invalid()
    shared = {}
    if "parent" in b:
        parent = b["parent"]
        if (not isinstance(parent, str) or not _HOST.fullmatch(parent)
                or not (host.endswith("." + parent) or (host == parent and page))):
            _invalid()
        shared["parent"] = parent
    if p == "search_console" and set(b) == {"provider", "scope"} and not page:
        links = ["https://search.google.com/search-console/performance/search-analytics?resource_id=https%3A%2F%2F"
                 + host + "%2F"]
    elif (p == "a7s" and set(b) - shared.keys() == {"provider", "scope", "site"}
          and isinstance(b["site"], str) and re.fullmatch(r"[A-Za-z0-9_-]{6,90}", b["site"])
          and slash and (page or shared)):
        base = "https://a7s.ai/zh/dashboard/sites/" + b["site"] + "?f=" + quote("page_url:" + scope, safe="")
        links = [base, base + "&metric=pageviews"]
    elif (p == "cloudflare" and set(b) - shared.keys() == {"provider", "scope", "account", "site"}
          and all(isinstance(b[k], str) and _ACCOUNT.fullmatch(b[k]) for k in ("account", "site"))):
        filters = "&host=" + host
        if slash:
            filters += "&path=" + quote("/" + page, safe="")
        links = [f"https://dash.cloudflare.com/{b['account']}/web-analytics/overview/{kind}"
                 f"?siteTag~in={b['site']}&excludeBots=Yes{filters}&time=7d" for kind in ("visits", "page-views")]
    elif (p == "waitlist" and set(b) == {"provider", "scope", "account", "database"} and not slash
          and isinstance(b["account"], str) and _ACCOUNT.fullmatch(b["account"])
          and isinstance(b["database"], str) and _DATABASE.fullmatch(b["database"])):
        links = [f"https://dash.cloudflare.com/{b['account']}/workers/d1/databases/{b['database']}"]
    else:
        _invalid()
    return dict(provider=p, scope=scope, links=links, **shared)


def _require_scope(b):
    return ("parent" in b or b["provider"] == "waitlist"
            or b["provider"] == "cloudflare" and "&host=" in b["links"][0]
            or b["provider"] == "a7s" and "?f=page_url%3A" in b["links"][0])


def _checks(b):
    """The browser reader must verify the selected filters, not just the landing URL."""
    if b["provider"] == "waitlist":
        return {"query": "SELECT COUNT(*) AS waiting FROM recipients WHERE state='waiting'"}
    if b["provider"] in ("a7s", "cloudflare"):
        host, slash, page = b["scope"].partition("/")
        return {"host": host, "exact_path": slash + page}
    return {}


def _web_window(hub, source, today):
    """Ask for older visible rows once, and catch up on gaps after extended downtime."""
    if source["provider"] not in DAILY_WEB:
        return {}
    from scripts import history
    if not history.enabled(hub):
        return {}
    start = today - timedelta(days=HISTORY_DAYS)
    if source.get("history_checked") and source.get("last"):
        last = datetime.fromisoformat(source["last"]).date()
        if last >= today - timedelta(days=31):
            return {}
        start = max(start, last - timedelta(days=7))
    return dict(history_start=str(start), history_end=str(today - timedelta(days=1)))


def _rows(provider, rows, today, *, history_window=False):
    limit = local_usage.EDITORIAL_DAYS if provider == "editorial" else 31
    if history_window and provider in DAILY_WEB:
        limit = HISTORY_DAYS
    if not isinstance(rows, list) or len(rows) > limit:
        _invalid()
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"date", "metrics"} or not isinstance(row["date"], str):
            _invalid()
        try:
            day = date.fromisoformat(row["date"])
        except ValueError:
            _invalid()
        values = row["metrics"]
        if not isinstance(values, dict) or not values or not any(
                set(values) == fields or provider in LOCAL_FIELDS and set(values) <= fields
                for fields in (WEB_FIELDS.get(provider) or LOCAL_FIELDS[provider])):
            _invalid()
        snapshot = "views_7d" in values or provider == "waitlist"
        if (str(day) != row["date"] or day in seen or day < today - timedelta(days=limit) or
                (day != today if snapshot else day >= today) or
                any(type(v) is not int or not 0 <= v <= 10**12 for v in values.values())):
            _invalid()
        seen.add(day)
    return [dict(r, provider=provider) for r in rows]


def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS playtests (instance TEXT PRIMARY KEY, path TEXT NOT NULL, "
               "scope TEXT NOT NULL, version TEXT NOT NULL, digest TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS pulse (instance TEXT PRIMARY KEY, path TEXT NOT NULL, "
               "rev INTEGER NOT NULL, summary TEXT NOT NULL, bindings TEXT NOT NULL, enabled INTEGER NOT NULL)")


def read(db, instance, path):
    row = db.execute("SELECT rev,summary,bindings,enabled FROM pulse WHERE instance=? AND path=?",
                     (instance, str(path))).fetchone()
    if not row:
        return 0, dict(EMPTY), {}, False
    return row[0], json.loads(row[1]), json.loads(row[2]), bool(row[3])


def on_board(home, board, info):
    """A standalone project may only read its own verified link. Don't create a hub on a GET."""
    if info["demo"]:
        return EMPTY
    try:
        from scripts.launch import check_file
        p = home / "projects.sqlite3"
        if not p.exists() or p.resolve() != p:
            return EMPTY
        check_file(p)
        with closing(sqlite3.connect(p.as_uri() + "?mode=ro", uri=True, timeout=.3)) as db:
            uid, path = info["instance"], str(board.folder.parent)
            if db.execute("SELECT 1 FROM projects WHERE instance=? AND path=?", (uid, path)).fetchone():
                return read(db, uid, path)[1]
    except (Problem, OSError, ValueError, sqlite3.Error, RuntimeError):
        pass
    return EMPTY


def _write(hub, uid, path, rev, doc, bindings, enabled=True):
    from scripts.launch import project_board
    with hub.registry(write=True) as db:
        if (not db.execute("SELECT 1 FROM projects WHERE instance=? AND path=? AND demo=0", (uid, path)).fetchone()
                or Path(path).resolve() != Path(path) or project_board(Path(path), uid).info()["demo"]):
            _invalid()
        if rev != read(db, uid, path)[0]:
            raise Problem("另一窗口已更新统计，请刷新后重试。", 409, code="sync_conflict")
        db.execute("INSERT OR REPLACE INTO pulse VALUES (?,?,?,?,?,?)",
                   (uid, path, rev + 1, json.dumps(doc), json.dumps(bindings), int(enabled)))


def _source(provider, mode, scope, state, last="", link=""):
    return dict(provider=provider, mode=mode, scope=scope, state=state, last=last, link=link)


def _key(uid, path, binding):
    return hashlib.sha256(json.dumps([uid, path, binding], sort_keys=True).encode()).hexdigest()[:24]


def _get(hub, uid):
    with hub.registry() as db:
        row = db.execute("SELECT path FROM projects WHERE instance=? AND demo=0", (uid,)).fetchone()
        if not row:
            _invalid()
        return row[0], *read(db, uid, row[0])


def bind(hub, uid, raw):
    path, rev, doc, bindings, enabled = _get(hub, uid)
    b = _binding(raw)
    provider = b["provider"]
    old = bindings.get(provider)
    if old and old != b:
        # A local rebind can narrow a legacy path filter to the exact same
        # registered host, path and site. Never reuse another site's history.
        legacy = None
        if provider == "a7s":
            page = "/" + b["scope"].partition("/")[2]
            base = "https://a7s.ai/zh/dashboard/sites/" + raw["site"] + "?f=" + quote("page:" + page, safe="")
            legacy = dict(provider=provider, scope=b["scope"], links=[base, base + "&metric=pageviews"])
        elif provider == "cloudflare" and "/" not in b["scope"]:
            links = [url.replace("&host=" + b["scope"], "") for url in b["links"]]
            legacy = dict(provider=provider, scope=b["scope"], links=links)
        if old != legacy:
            raise Problem("该项目已绑定其他统计范围。请先核对历史数据。", code="scope_conflict")
        for source in doc["sources"]:
            if source["provider"] == provider:
                source.update(state="pending", link=b["links"][0])
    bindings[provider] = b
    _write(hub, uid, path, rev, doc, bindings, enabled)
    return dict(instance=uid, provider=provider, scope=b["scope"])


def _merge(doc, provider, rows):
    merged = {(r["provider"], r["date"]): r for r in doc["signals"] + rows}
    doc["signals"] = [r for key, r in sorted(merged.items()) if key[0] != provider]
    keep = local_usage.EDITORIAL_DAYS if provider == "editorial" else 31
    doc["signals"].extend([r for key, r in sorted(merged.items()) if key[0] == provider][-keep:])


def record(hub, uid, data):
    """Only the trusted local reporting agent records a verified, visible aggregate. No arbitrary text."""
    path, rev, doc, bindings, enabled = _get(hub, uid)
    if not isinstance(data, dict) or data.keys() - {"scope"} != {"provider", "target", "state", "rows"} or not enabled:
        _invalid()
    provider, state = data["provider"], data["state"]
    b = bindings.get(provider) if isinstance(provider, str) else None
    if (not b or state not in ("synced", "empty", "auth", "error") or
            ("scope" in data or _require_scope(b)) and data.get("scope") != b["scope"] or
            data["target"] != _key(uid, path, b) or (state == "synced") != bool(data["rows"])):
        _invalid()
    source = next((s for s in doc["sources"] if s["provider"] == provider and s["mode"] == "browser"
                   and s["scope"] == b["scope"]), None)
    if not source:
        _invalid()
    from scripts import history
    history_window = provider in DAILY_WEB and history.enabled(hub)
    today = date.today()
    rows = _rows(provider, data["rows"], today, history_window=history_window)
    source.update(state=state, attempted=_stamp())
    if state in ("synced", "empty"):
        source["last"] = source["attempted"]
        if history_window:
            source["history_checked"] = True
    current = rows
    if history_window:
        # A sparse backfill might otherwise bring a year-old value into the
        # current report. Still accept corrections to an existing pulse date.
        earliest = str(today - timedelta(days=31))
        known = {r["date"] for r in doc["signals"] if r["provider"] == provider}
        current = [r for r in rows if r["date"] >= earliest or r["date"] in known]
    _merge(doc, provider, current)
    _write(hub, uid, path, rev, doc, bindings)
    # Keep long backfills out of current pulse charts and ranking inputs. The
    # historical overlay archives older, out-of-window rows under the same scope.
    history.report_changed(hub, uid, rows if history_window else (), rev + 1)
    return dict(instance=uid, provider=provider, state=state, received=len(rows))


def recommendation(project, root):
    """Suggest a starting point without assuming access to third-party platforms."""
    profile = project.get("profile") or {}
    channels = (profile.get("business") or {}).get("channels", "")
    context = " ".join((profile.get("summary", ""), channels))
    if re.search(r"游戏|手游|玩法|玩家|\b(steam|games?|gaming)\b", context, re.I) or (root / "game/index.html").is_file():
        return "game"
    if re.search(r"客户端|桌面应用|手机应用|小程序|\b(macos|ios|android|desktop|mobile)\b", context, re.I):
        return "app"
    if re.search(r"网页|网站|官网|落地页|\b(web|website|landing page)\b", context, re.I) or (root / "index.html").is_file():
        return "web"
    return "unknown"


def _github_release(doc, known, today):
    """Keep the observed release total independent from UTC traffic and its status."""
    provider = "github_release"
    previous = known.get(provider)
    repo = next((s for s in doc["sources"] if s["provider"] == "github"), None)
    if (not repo or repo["state"] not in ("empty", "synced")
            or previous and previous["scope"] != repo["scope"]):
        if previous:
            doc["sources"].append(dict(previous, state="error"))
        return
    scope = repo["scope"]
    source = _source(provider, "api", scope, "empty", link=f"https://github.com/{scope}/releases/latest")
    if previous:
        source = dict(previous)
    try:
        observation = github_data.latest_package(scope)
        if observation is None:
            if not previous:
                return  # A repository with no identifiable packages has no download count.
            source.update(state="empty", last=doc["checked"])
        else:
            version, count = observation
            source.update(state="synced", version=version, last=doc["checked"])
            doc["signals"].append(dict(provider=provider, version=version, date=str(today),
                                       metrics={"package_downloads": count}))
    except PermissionError:
        source["state"] = "auth"
    except (OSError, ValueError, RuntimeError):
        source["state"] = "error"
    doc["sources"].append(source)


def _scan(hub, project, daily, now):
    uid = project["instance"]
    path, rev, old, bindings, enabled = _get(hub, uid)
    root = Path(path)
    if path != project["path"] or root.resolve() != root:
        _invalid()
    today = now.date()
    browser = {s["provider"] for s in old["sources"] if s["mode"] == "browser"}
    if (daily and enabled and old["checked"] and bindings.keys() == browser and
            datetime.fromisoformat(old["checked"]) >= now.replace(hour=9, minute=0, second=0, microsecond=0)):
        return old
    hints = detect(root)
    known = {s["provider"]: s for s in old["sources"]}
    doc = dict(checked=now.isoformat(timespec="seconds"), sources=[], signals=[])
    for provider, b in bindings.items():
        prev = known.get(provider)
        if prev and prev["mode"] == "browser" and prev["scope"] == b["scope"]:
            source = dict(prev)
        else:
            link = "https://dash.cloudflare.com/" if provider == "waitlist" else b["links"][0]
            source = _source(provider, "browser", b["scope"], "pending", link=link)
        doc["sources"].append(source)
        hints.discard(provider)
    for provider, adapter in (("github", github_data), ("editorial", local_usage), ("usage", local_usage)):
        scope = (adapter.detect(root) if provider == "github" else
                 adapter.detect(root, uid, editorial=provider == "editorial"))
        prev = known.get(provider, {})
        if not scope or scope == "invalid" or (prev and prev["scope"] and prev["scope"] != scope):
            # Keep verified history, but never relabel it after a remote or path changes.
            if prev:
                doc["sources"].append(dict(prev, state="error"))
            elif scope == "invalid":
                doc["sources"].append(_source(provider, "local", "", "error"))
            continue
        source = _source(provider, "api" if provider == "github" else "local", scope, "empty",
                         last=prev.get("last", ""), link=f"https://github.com/{scope}/graphs/traffic" if provider == "github" else "")
        try:
            day = today - timedelta(days=1)
            if provider == "github":
                result = adapter.report(scope, day)
            elif provider == "editorial":
                result = adapter.report(root, day, uid, scope, days=local_usage.EDITORIAL_DAYS, editorial=True)
            else:
                result = adapter.report(root, day, uid, scope)
            rows = _rows(provider, result, today)
            source.update(last=doc["checked"], state="synced" if rows else "empty")
            doc["signals"].extend(rows)
        except PermissionError:
            source["state"] = "auth"
        except (Problem, OSError, ValueError, RuntimeError, sqlite3.Error):
            source["state"] = "error"
            if provider in ("usage", "editorial") and not source["last"]:
                source["scope"] = ""
        doc["sources"].append(source)
    _github_release(doc, known, today)
    from scripts.play import source as play_source
    local_play = play_source(hub, uid, path, old, doc["checked"])
    if local_play:
        doc["sources"].append(local_play)
    doc["sources"].extend(_source(p, "detected", "", "candidate") for p in sorted(hints))
    if not any(s["mode"] != "detected" for s in doc["sources"]):
        doc["recommend"] = recommendation(project, root)
    fresh = doc["signals"]
    doc["signals"] = []
    for s in doc["sources"]:
        key = s["provider"]
        if s["mode"] != "detected" and known.get(key, {}).get("scope") == s["scope"]:
            doc["signals"].extend(r for r in old["signals"] if r["provider"] == key)
        _merge(doc, key, [r for r in fresh if r["provider"] == key])
    _write(hub, uid, path, rev, doc, bindings)
    return doc


def synchronize(hub, instances=None, *, daily=False, background=False):
    """Isolate failed boards. Return browser jobs only to the owner CLI, never run browser code in a server."""
    now = datetime.now().astimezone()
    if instances is not None and (not isinstance(instances, list) or not instances or
                                  not all(isinstance(i, str) for i in instances)):
        _invalid()
    projects = hub.projects(daily_only=daily or background or instances is None, instances=instances)
    results, jobs = [], []
    if instances is not None and not set(instances).issubset(p["instance"] for p in projects):
        _invalid()
    for project in projects:
        uid = project["instance"]
        if project["demo"]:
            continue
        result = dict(instance=uid, project=project["project"])
        try:
            if not project["available"]:
                _invalid()
            if background and not _get(hub, uid)[-1]:
                continue
            doc = _scan(hub, project, daily, now)
            if doc.get("recommend"):
                result["recommend"] = doc["recommend"]
            result.update(checked=doc["checked"], sources=[{k: s[k] for k in ("provider", "state", "scope", "last", "version") if k in s}
                                                           for s in doc["sources"]])
            path, _, _, bindings, _ = _get(hub, uid)
            for s in doc["sources"]:
                if s["mode"] != "browser":
                    continue
                window = _web_window(hub, s, now.date())
                if (daily and not window and s["state"] in ("synced", "empty") and s["last"]
                        and datetime.fromisoformat(s["last"]) >= now.replace(hour=9, minute=0, second=0, microsecond=0)):
                    continue
                b = bindings[s["provider"]]
                jobs.append(dict(instance=uid, target=_key(uid, path, b), require_scope=_require_scope(b),
                                 **b, **_checks(b), **window))
        except (Problem, OSError, ValueError, RuntimeError, sqlite3.Error):
            result["error"] = "check_failed"
        results.append(result)
    response = dict(day=str(now.date()), projects=results, browser_jobs=jobs)
    if instances is None and daily:
        from scripts import history, version_history
        if not background:
            version_history.tick(hub, now)
        if history.enabled(hub):
            response["history"] = history.refresh(hub, daily=True)
    return response


def run_http(hub, data, board=None):
    if not isinstance(data, dict) or set(data) != {"instances"} or not isinstance(data["instances"], list):
        _invalid()
    if board:
        info = board.info()
        path = _get(hub, info["instance"])[0]
        if data["instances"] != [info["instance"]] or path != str(board.folder.parent):
            _invalid()
    result = synchronize(hub, data["instances"])
    if any("error" in p for p in result["projects"]):
        raise Problem("部分项目未能核对，请刷新后重试。", 409, code="sync_failed")
    return dict(checked=len(result["projects"]))


def background_sync(hub):
    """Standalone fallback for already enabled local sources while the hub is running."""
    previous = None
    while True:
        now = datetime.now()
        try:
            from scripts import creation_daily
            creation_daily.tick(hub, now)
        except (Problem, OSError, ValueError, RuntimeError, sqlite3.Error):
            pass
        try:
            from scripts import version_history
            version_history.tick(hub, now)
        except (Problem, OSError, ValueError, RuntimeError, sqlite3.Error):
            pass
        if (now.hour, now.minute) >= (9, 15) and now.date() != previous:
            try:
                synchronize(hub, daily=True, background=True)
                previous = now.date()
            except (Problem, OSError, ValueError, RuntimeError, sqlite3.Error):
                pass
        time.sleep(300)
