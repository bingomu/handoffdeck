"""Aggregate observed Codex consumption. Never expose transcripts, identifiers, rates or prompts."""
from collections import Counter, defaultdict
from datetime import date
import json

KEYS = ("total_tokens", "input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
FIELDS = ("tokens", "input", "cached", "output", "reasoning")
INTERACTIVE = {"composer", "user", "cli", "queue", "edit_user_message", None}


def _values(record):
    if not isinstance(record, dict):
        return None
    values = [record.get(k) for k in KEYS]
    if not all(n is None or type(n) is int and 0 <= n < 2**53 for n in values):
        return None
    if values[0] is None and values[1] is not None and values[3] is not None:
        values[0] = values[1] + values[3]
    return values if values[0] is not None else None


class Meter:
    """One counter per segment. Branches and continuations can inherit very large initial totals."""

    def __init__(self):
        self.previous = None
        self.pending = Counter()
        self.owners = defaultdict(Counter)
        self.windows = defaultdict(list)
        self.partial = False

    def observe(self, line):
        try:
            info = json.loads(line)["payload"].get("info")
            if not info:  # Rate-limit announcements have no usage.
                return
            total = _values(info.get("total_token_usage"))
            last = _values(info.get("last_token_usage"))
        except (KeyError, TypeError, ValueError, AttributeError):
            self.partial = True
            return
        old = self.previous
        if total:
            self.previous = total
        if old and total and total[0] == old[0]:
            return
        if old and total and total[0] > old[0]:
            delta = [n - p if n is not None and p is not None and n >= p else None
                     for n, p in zip(total, old)]
            # A missing event can span turns. Never silently move those tokens to a different owner.
            if last and last[0] != delta[0]:
                self.partial = True
                delta = last
        elif last:
            delta = last
            if not total or (old and total[0] < old[0]):
                self.partial = True
        else:
            # Without a last-call value, a first snapshot might be inherited from a parent.
            self.partial = True
            return
        if delta[0]:
            for field, n in zip(FIELDS, delta):
                if n is None:
                    self.pending["unknown_" + field] = 1
                else:
                    self.pending[field] += n

    def finish(self, uid, trigger, start, end, agent=False):
        if uid:
            target = self.owners[uid]
            amount = self.pending["tokens"]
            target.update(self.pending)
            if agent:
                target["agentTokens"] += amount
            else:
                self.windows[uid].append([start, end])
                if trigger in INTERACTIVE:
                    target["turns"] += 1
                    target["measured"] += int(amount > 0)
                elif trigger and ("automation" in trigger or "heartbeat" in trigger):
                    target["automationTokens"] += amount
        self.pending.clear()


def children(db):
    """Follow actual spawn relationships only, never same-directory or textual guesses."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='thread_spawn_edges'").fetchone():
        return {}
    columns = {r[1] for r in db.execute("PRAGMA table_info(threads)")}
    if not {"thread_source", "created_at"} <= columns:
        return {}
    same = "".join(f" AND a.{k} IS b.{k}" for k in ("creator_user_id", "creator_account_id") if k in columns)
    result = defaultdict(list)
    for parent, child, file, created in db.execute(
        "SELECT a.id,b.id,b.rollout_path,b.created_at FROM thread_spawn_edges e "
        "JOIN threads a ON a.id=e.parent_thread_id JOIN threads b ON b.id=e.child_thread_id "
        "WHERE b.thread_source='subagent'" + same):
        result[parent].append((child, file, created))
    return result


def report(activity, timers, until):
    """Use actual focus time in preference to a same-day estimate, across all available history."""
    if "usage" not in activity:
        return None
    usage = activity["usage"]
    days = {d["date"]: d for d in activity.get("lifetime", []) if d["date"] <= until}
    active = set(days).union(timers)
    timed = sum(timers.values())
    estimate = sum(d["seconds"] for k, d in days.items() if not timers.get(k))
    first = min(active, default="")
    first_day = days.get(first, {})
    origins = [label for label, found in (("timer", timers.get(first)), ("git", first_day.get("commits")),
                                         ("codex", first_day.get("events"))) if found]
    origin = "mixed" if len(origins) > 1 else next(iter(origins), "")
    since = (date.fromisoformat(until) - date.fromisoformat(first)).days + 1 if first else None
    have_tokens = usage.get("tokens", 0) > 0
    counts = {k: usage.get(k, 0) if have_tokens and not usage.get("unknown_"+k) else None
              for k in (*FIELDS, "agentTokens", "automationTokens")}
    turns = usage.get("turns") or None
    errors = ("partial", "denied", "error")
    partial = bool(usage.get("partial") or activity.get("codex") in (*errors, "missing") or activity.get("git") in errors
                   or (turns and usage.get("measured", 0) < turns))
    return dict(**counts, threads=usage.get("threads") or None, turns=turns,
                measured=usage.get("measured", 0) if turns else None,
                seconds=timed + estimate or None, timed=timed, estimate=estimate,
                active=len(active) or None, first=first, firstSource=origin, last=max(active, default=""), elapsedDays=since,
                commits=sum(d.get("commits", 0) for d in days.values()) if activity.get("git") == "ok"
                or any(d.get("commits") for d in days.values()) else None,
                partial=partial)


def combine(cache):
    values = Counter()
    for item in cache.values():
        if isinstance(item, dict):
            meter = item.get("usage", {})
            values.update(meter)
            values["threads"] += int(meter.get("turns", 0) > 0)
    return dict(values)
