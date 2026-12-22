"""Validate producer-attested aggregate reports in the board directory."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import stat

from board import Board, Problem


FIELDS = {
    "game": {"players", "completions", "replays", "wishlists", "buyers"},
    "desktop": {"downloads", "activations", "returning", "buyers"},
    "ai": {"generations", "exports", "returning", "buyers"},
}
EDITORIAL_DAYS = 90
EDITORIAL_FIELDS = {"submitted", "approved", "delivered", "sample_submitted", "sample_approved"}
_LIMIT = 128 * 1024


def _check(valid):
    if not valid:
        raise ValueError("Invalid local summary")


def _unique(pairs):
    data = dict(pairs)
    _check(len(data) == len(pairs))
    return data


def _load(root, instance, *, editorial=False):
    root = Path(root).absolute()
    _check(root.resolve(strict=True) == root)
    path = Board(root).folder / ("editorial.json" if editorial else "metrics.json")
    directory = path.parent.lstat()
    _check(stat.S_ISDIR(directory.st_mode) and path.parent.resolve(strict=True) == path.parent)
    meta = path.lstat()
    _check(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and 0 < meta.st_size <= _LIMIT)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        opened = os.fstat(f.fileno())
        _check(os.path.samestat(meta, opened) and stat.S_ISREG(opened.st_mode) and opened.st_nlink == 1)
        raw = f.read(_LIMIT + 1)
        _check(len(raw) == meta.st_size and os.fstat(f.fileno()).st_ctime_ns == meta.st_ctime_ns)
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _check(isinstance(doc, dict) and set(doc) == {"version", "instance", "kind", "origin", "verified", "rows"})
    _check(type(doc["version"]) is int and doc["version"] == 1 and doc["verified"] is True)
    _check(isinstance(instance, str) and instance and doc["instance"] == instance)
    if editorial:
        _check(doc["origin"] == "internal" and doc["kind"] == "editorial")
    else:
        _check(doc["origin"] == "external" and isinstance(doc["kind"], str) and doc["kind"] in FIELDS)
    _check(isinstance(doc["rows"], list) and len(doc["rows"]) <= 366)
    _check_rows(doc, EDITORIAL_FIELDS if editorial else FIELDS[doc["kind"]])
    return doc


def detect(root, instance, *, editorial=False):
    """Return the report's project type or distinguish missing from invalid files."""
    try:
        return _load(root, instance, editorial=editorial)["kind"]
    except FileNotFoundError:
        return ""
    except (OSError, ValueError, RuntimeError, Problem):
        return "invalid"


def _check_rows(doc, allowed):
    seen = set()
    for row in doc["rows"]:
        _check(isinstance(row, dict) and set(row) == {"date", "metrics"} and isinstance(row["date"], str))
        stamp = date.fromisoformat(row["date"])
        _check(str(stamp) == row["date"] and stamp not in seen)
        seen.add(stamp)
        counts = row["metrics"]
        _check(isinstance(counts, dict) and counts and counts.keys() <= allowed)
        _check(all(type(n) is int and 0 <= n <= 10**12 for n in counts.values()))
        if "players" in counts:
            _check(all(counts.get(k, 0) <= counts["players"] for k in ("completions", "replays")))


def report(root, day, instance, expected_kind=None, *, days=31, editorial=False):
    """Return complete local days ending on day, with absent metrics omitted."""
    try:
        doc = _load(root, instance, editorial=editorial)
    except (RuntimeError, Problem):
        raise ValueError("Cannot read local summary") from None
    _check(expected_kind is None or expected_kind == doc["kind"])
    _check(1 <= days <= 366)
    start = (day - timedelta(days=days-1)).isoformat()
    end = day.isoformat()
    _check(all(row["date"] <= end for row in doc["rows"]))
    return sorted((row for row in doc["rows"] if row["date"] >= start), key=lambda row: row["date"])
