"""Optional local fallback for missing checkpoints. Never infer approval from chat text."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

from scripts.activity_history import _rollout
from scripts.creation_sources import _clean, _message, _stamp
from scripts.note_threads import _ID, _local_index_uri, _project_rows

TAIL = 512 * 1024


def _read(root, thread, path, since):
    if path.suffix != ".jsonl" or path.resolve() != path:
        return {}
    with path.open("rb") as src:
        first = json.loads(src.readline(TAIL))
        meta = first["payload"]
        if (first["type"] != "session_meta" or meta.get("id") != thread or meta.get("cwd") != str(root)
                or meta.get("source") not in ("vscode", "cli") or meta.get("thread_source", "user") != "user"
                or any(meta.get(k) for k in ("agent_role", "agent_path", "agent_nickname", "forked_from_id"))
                or (meta.get("history_base") or {}).get("thread_id", thread) != thread):
            return {}
        start = src.tell()
        end = src.seek(0, 2)
        clipped = end - start > TAIL
        src.seek(max(start, end - TAIL))
        lines = src.read(TAIL).splitlines()[int(clipped):]
    matched = active = not clipped
    suppressed = False
    turn = {}
    for raw in lines:
        if not raw.strip():
            continue
        event = json.loads(raw)
        data, kind = event.get("payload"), event.get("type")
        if not isinstance(data, dict):
            continue
        if kind == "session_meta":
            return {}
        if kind == "turn_context":
            matched = data.get("cwd") == str(root)
        elif kind == "event_msg":
            if data.get("type") == "task_started":
                trigger = data.get("turn_trigger") or (data.get("turn_attribution") or {}).get("turn_trigger")
                active = trigger in (None, "user", "composer", "cli")
            elif data.get("type") == "turn_aborted":
                active = False
        elif (active and matched and kind == "response_item" and data.get("type") == "message"
              and data.get("thread_id", thread) == thread and _stamp(event.get("timestamp")) > since):
            text = _clean(_message(data))
            if data.get("role") == "user":
                # Never attach an answer to an earlier request if this one was suppressed.
                suppressed = not text or len(text) > 3000
            if not text or len(text) > 3000:
                continue
            excerpt = " ".join(text.split())
            if data.get("role") == "user":
                turn = {} if re.fullmatch(r"(?:继续|接着来|continue|resume)[。.!！]?", excerpt, re.I) else {
                    "request": excerpt[:160]}
            elif turn and not suppressed and data.get("role") == "assistant":
                turn["reply"] = excerpt[:160]
    return turn


def hints(root, saved):
    """Only the last other main chat for the exact folder and current local account."""
    anchor = os.environ.get("CODEX_THREAD_ID", "")
    if not _ID.fullmatch(anchor):
        return {}
    try:
        uri = _local_index_uri()
        if not uri:
            return {}
        with closing(sqlite3.connect(uri, uri=True, timeout=.3)) as db:
            rows = _project_rows(db, root)
            if rows is None or not db.execute("SELECT 1 FROM threads WHERE id=?", (anchor,)).fetchone():
                return {}
            row = next((r for r in rows if r[0] != anchor and not r[3]), None)
            if not row or "rollout_path" not in {x[1] for x in db.execute("PRAGMA table_info(threads)")}:
                return {}
            thread = row[0]
            name, = db.execute("SELECT rollout_path FROM threads WHERE id=?", (thread,)).fetchone()
        home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser()
        turn = _read(root, thread, _rollout(home, thread, name), _stamp(saved) if saved else "")
        return {"unverified_chat": turn} if turn else {}
    except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
        return {}
