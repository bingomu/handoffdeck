"""Project-local operating history. Keep observed native units separate from people and money."""
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re

from board import Problem
from scripts import journey, local_usage, pulse

# Order is the tie-breaker for a single calendar date. Don't make a synthetic
# funnel from browsers on one site and customers observed by another provider.
_PEOPLE = {
    "usage": {"activations": "activated", "returning": "returning", "buyers": "buyers"},
    "a7s": {"visitors": "visitors"},
    "github": {"visitors": "visitors"},
}
_LABELS = {"usage": "Usage", "a7s": "A7s", "github": "GitHub · UTC"}
_FIELDS = {**pulse.WEB_FIELDS, **pulse.LOCAL_FIELDS, "github_release": ({"package_downloads"},),
           "play": ({"start", "finish", "again"},)}


def _scope(project, source):
    # Rebinding a board, moving it or changing the provider's reporting scope
    # must never transfer old rows. No paths, report URLs or IDs in this result.
    identity = [project.get("instance"), str(project.get("path")), source["provider"],
                source.get("mode"), source.get("scope")]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _observed(source, row, start, end):
    key = source["provider"]
    stamp = row.get("date")
    try:
        if str(date.fromisoformat(stamp)) != stamp or not start <= stamp <= end:
            return
    except (TypeError, ValueError):
        return
    metrics = row.get("metrics")
    fields = _FIELDS[key]
    if key == "usage":
        fields = (local_usage.FIELDS.get(source.get("scope"), set()),)
    if (not isinstance(metrics, dict) or not metrics or not any(metrics.keys() <= f for f in fields)
            or not all(type(v) is int and 0 <= v <= 10**12 for v in metrics.values())):
        return
    kind = "day"
    if key in ("github_release", "waitlist"):
        kind = "snapshot"
    elif key == "cloudflare" and ("visits_7d" in metrics or "views_7d" in metrics):
        kind = "rolling7"
    result = dict(date=stamp, provider=key, metrics=dict(metrics), kind=kind)
    if source["state"] != "synced":
        result["stale"] = True
    if key == "github_release":
        version = row.get("version")
        if not isinstance(version, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", version):
            return
        result["version"] = version
    return result


def _periods(observations):
    periods = {}
    for provider, fields in _PEOPLE.items():
        for row in observations:
            day = row["date"]
            if day in periods or row["provider"] != provider:
                continue
            values = {target: str(row["metrics"][key]) for key, target in fields.items() if key in row["metrics"]}
            if values:
                period = dict.fromkeys(journey.PERIOD_FIELDS, "")
                period.update(start=day, end=day, provider=provider, source=_LABELS[provider], **values)
                if row.get("stale"):
                    period["stale"] = True
                periods[day] = period
    return [periods[day] for day in sorted(periods, reverse=True)]


def _local_history(project, source, since, until, last):
    """Extend local reports past their normal 31/90-day pulse when collecting, never on page load."""
    key, scope = source["provider"], source.get("scope")
    if (source.get("mode") != "local" or source["state"] not in ("synced", "empty")
            or key not in ("editorial", "usage") or not project.get("path") or not project.get("instance")):
        return [], last
    day = min(date.today() - timedelta(days=1), until)
    days = min((day - since).days + 1, pulse.HISTORY_DAYS)
    if days <= (local_usage.EDITORIAL_DAYS if key == "editorial" else 31):
        return [], last
    # Revisit longer editorial histories monthly or following
    # downtime. Pulse handles current corrections. Usage exports are <= 128 KiB.
    if key == "editorial" and last and str(day - timedelta(days=30)) < last <= str(day):
        return [], last
    root = Path(project["path"])
    try:
        if not root.is_absolute() or root.resolve(strict=True) != root:
            return [], last
        if key == "usage":
            rows = local_usage.report(root, day, project["instance"], scope, days=days)
        elif scope == "editorial":
            rows = local_usage.report(root, day, project["instance"], scope, days=days, editorial=True)
        else:
            return [], last
    except (ValueError, OSError, RuntimeError, Problem):
        return [], last
    return rows, str(day) if rows else last


def collect(project, since, until, previous=None, *, remote=False):
    """Merge verified pulse reports and older observations into a read-only view.

    The caller supplies inclusive ISO dates and a previously saved result. Network
    and browser requests belong exclusively to the existing authorized pulse jobs.
    remote=True permits an additional local aggregate read during background sync.
    """
    start, stop = date.fromisoformat(since), min(date.fromisoformat(until), date.today())
    result = dict(periods=[], observations=[], alerts=[], scopes={}, backfilled={})
    if project.get("demo") or not project.get("available", True) or stop < start:
        return result
    previous = previous or {}
    report = project.get("pulse") or {}
    sources = {s["provider"]: s for s in report.get("sources", [])
               if s.get("provider") in _FIELDS and s.get("mode") != "detected"
               and s.get("state") in ("synced", "empty", "auth", "error", "ready")}
    observed = {}

    def add(source, row):
        item = _observed(source, row, since, str(stop))
        if item:
            observed[item["date"], item["provider"]] = item

    for key, source in sources.items():
        result["scopes"][key] = _scope(project, source)
        if source["state"] == "auth":
            result["alerts"].append(dict(provider=key, state="auth"))
    matches = {k for k in sources if previous.get("scopes", {}).get(k) == result["scopes"][k]}
    for row in previous.get("observations", []):
        if row["provider"] in matches:
            add(sources[row["provider"]], row)
    for key, source in sources.items():
        last = previous.get("backfilled", {}).get(key) if key in matches else None
        if remote:
            rows, last = _local_history(project, source, start, stop, last)
            for row in rows:
                add(source, row)
        if last:
            result["backfilled"][key] = last
    for row in report.get("signals", []):
        if row["provider"] in sources:
            add(sources[row["provider"]], row)
    result["observations"] = [observed[key] for key in sorted(observed, reverse=True)]
    result["periods"] = _periods(result["observations"])
    return result
