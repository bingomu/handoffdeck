"""Project-scoped, read-only sources for creation review. Never return whole transcripts."""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

from scripts.activity_history import _open, _rollout
from scripts.creation import SECRET, digest, git
from scripts.note_threads import _ID, _local_index_uri


def _threads(root, *, bound=False):
    uri = _local_index_uri()
    if not uri:
        raise FileNotFoundError
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='threads' AND type='table'").fetchone():
            raise ValueError
        columns = {r[1] for r in db.execute("PRAGMA table_info(threads)")}
        # Include archived chats here. The conversation picker only offers active chats.
        filters = ["cwd COLLATE BINARY=?", "source IN ('vscode','cli')"]
        args = [str(root)]
        if "thread_source" in columns:
            filters.append("thread_source IN ('user','agent_created_thread')" if bound else "thread_source='user'")
        for key in ("agent_role", "agent_path", "agent_nickname"):
            if key in columns:
                filters.append(f"NULLIF({key},'') IS NULL")
        anchor = os.environ.get("CODEX_THREAD_ID", "")
        for key in ("creator_account_id", "creator_user_id"):
            if key not in columns:
                continue
            owner = f"SELECT NULLIF({key},'') FROM threads WHERE id=?"
            if _ID.fullmatch(anchor) and db.execute(owner, (anchor,)).fetchone() not in (None, (None,)):
                filters.append(f"{key}=({owner})")
                args.append(anchor)
            elif db.execute(f"SELECT COUNT(DISTINCT {key}) FROM threads WHERE " +
                            " AND ".join(filters), args).fetchone()[0] > 1:
                raise PermissionError
        return db.execute("SELECT id, rollout_path FROM threads WHERE " +
                          " AND ".join(filters) + " ORDER BY id", args).fetchall()


def _segments(home, rows, coverage):
    """The index points to the latest segment, sometimes days after the original."""
    targets = {}
    for thread, name in rows:
        try:
            path = _rollout(home, thread, name)
            if path.resolve() != path:
                raise ValueError
            targets[thread] = path
        except (OSError, ValueError, RuntimeError, TypeError):
            coverage["errors"] += 1
    paths = {thread: {path} for thread, path in targets.items()}
    rotated = {t for t, p in targets.items() if t + "_" in p.name}
    if rotated:
        # Match file names only. Never open or parse any unrelated thread.
        pattern = re.compile(r"(?:^|-)(" + _ID.pattern + r")(?:_" + _ID.pattern + r")?\.jsonl(?:\.zst)?$")
        for folder, glob in (("sessions", "????/??/??/*.jsonl*"), ("archived_sessions", "*.jsonl*")):
            for path in (home / folder).glob(glob):
                match = pattern.search(path.name)
                if match and match[1] in rotated and path.resolve() == path:
                    try:
                        paths[match[1]].add(_rollout(home, match[1], str(path)))
                    except (OSError, ValueError, RuntimeError):
                        coverage["errors"] += 1
    return paths


def _stamp(value):
    if not isinstance(value, str):
        raise ValueError
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not date.tzinfo:
        raise ValueError
    return date.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


_REQUEST = re.compile(r"(?im)^##\s+My request(?: for Codex)?\s*[:：]")
_INJECTED = re.compile(
    r"(?i)^(?:<|#\s*(?:AGENTS\.md instructions|Response annotations|Selected text|Files mentioned|"
    r"Context from my IDE)|Side conversation boundary|Automation(?: ID)?:|This is an automated|"
    r"\[?(?:heartbeat|turn_aborted)\b|You are a helpful assistant|"
    r"A(nother)? language model started to solve)")
_SENSITIVE = re.compile(
    r"(?i)(?:[\w.+-]{1,80}@[\w.-]+\.\w+|(?<!\d)\d{11,}(?!\d)|"
    r"\b(?:cookie|access[_ -]?key|authorization|secret|private[_ -]?key|sessionid|passwd|验证码|卡号|身份证)"
    r"\s*[:=： ]\s*\S+|\beyJ[\w-]{12,}\.[\w-]+\.|\b(?:gh[opsur]|xox[aprs])[-_][\w-]{10,}|"
    r"(?i:api.?key|token|password|密码|密钥|bearer)\s*[：]\s*\S+)")
_PATH = re.compile(r"(?i)(?:[a-z][\w+.-]{0,15}://|(?:~|[a-z]:)?[/\\](?:Users|home|tmp|var|private|Volumes|mnt|root)[/\\])[^\s)）>，。]*")
_LINK = re.compile(r"\[([^\]\n]{1,240})\]\((?:/|[a-zA-Z][\w+.-]*://)[^\n)]*\)")


def _clean(text):
    text = re.sub(r"(?s)<oai-mem-citation>.*?(?:</oai-mem-citation>|$)", "", text)
    text = _LINK.sub(r"\1", text)
    text = _PATH.sub("〔地址省略〕", text)
    if SECRET.search(text) or _SENSITIVE.search(text):
        return ""
    return text.strip()


def _message(data):
    role = data.get("role")
    if role not in ("assistant", "user") or (role == "assistant" and data.get("phase") != "final_answer"):
        return ""
    kind = "input_text" if role == "user" else "output_text"
    parts = []
    for part in data.get("content") or []:
        if isinstance(part, dict) and part.get("type") == kind and isinstance(part.get("text"), str):
            text = part["text"].strip()
            if role == "user":
                if text.startswith(("<", "Side conversation boundary")):
                    continue
                request = _REQUEST.search(text)
                if request:
                    text = text[request.end():].strip()
                if _INJECTED.match(text):
                    continue
            parts.append(text)
    return "\n".join(parts).strip()


def _records(stream, coverage):
    # Drain large tool outputs in chunks. Screenshot turns can contain several MB
    # of base64 following a short user prompt, so retain a bounded message record.
    for number in range(1, 500001):
        line = stream.readline(256 * 1024)
        if not line:
            return
        head = line[:320]
        relevant = (number == 1 or b'"turn_context"' in head or b'"session_meta"' in head or
                    (b'"response_item"' in head and b'"message"' in head and
                     (b'"user"' in head or b'"assistant"' in head)) or
                    (b'"event_msg"' in head and (b'"task_started"' in head or b'"turn_aborted"' in head)))
        chunks = [line]
        while not line.endswith(b"\n"):
            line = stream.readline(256 * 1024)
            if not line:
                break
            if relevant:
                if len(chunks) >= 64:
                    relevant = False
                    coverage["truncated"] += 1
                else:
                    chunks.append(line)
        if relevant:
            try:
                entry = json.loads(b"".join(chunks))
                if not isinstance(entry, dict) or not isinstance(entry.get("payload"), dict):
                    raise ValueError
                yield number, entry
            except (ValueError, RecursionError):
                if number == 1:
                    raise ValueError from None
                coverage["errors"] += 1
    coverage["truncated"] += 1


def _scan(thread, path, root, coverage, *, bound=False, file_names=None):
    match = re.search(thread + r"(?:_(" + _ID.pattern + r"))?\.jsonl(?:\.zst)?$", path.name)
    if not match:
        raise ValueError
    segment = match[1] or thread
    with _open(path) as stream:
        records = _records(stream, coverage)
        number, first = next(records, (0, {}))
        data = first.get("payload", {})
        if (number != 1 or first.get("type") != "session_meta" or data.get("id") != thread or
                data.get("source", "cli") not in ("vscode", "cli") or
                data.get("thread_source", "user") not in (("user", "agent_created_thread") if bound else ("user",)) or
                any(data.get(key) for key in ("agent_path", "agent_role", "agent_nickname"))):
            raise ValueError
        # A generated initial handoff is not a personal request. Require an explicit composer turn.
        delegated = data.get("thread_source") == "agent_created_thread"
        base = data.get("history_base") or {}
        fork = bool(data.get("forked_from_id"))
        if not isinstance(base, dict) or (not fork and base.get("thread_id", thread) != thread):
            raise ValueError
        initial = data.get("cwd")
        # Desktop may start a projectless chat, then bind that same thread to
        # a checkout. Require a real turn_context in that checkout before use.
        generated = (isinstance(initial, str) and
                     re.fullmatch(re.escape(str(Path.home() / "Documents/Codex")) +
                                  r"/\d{4}-\d{2}-\d{2}/new-chat(?:-\d+)?", initial))
        if initial != root and not generated:
            raise ValueError
        matched = initial == root
        # A side conversation can inherit parent context. Only take its own turns.
        allowed = not fork
        active = not (fork or delegated)
        messages = []
        for line, entry in records:
            data = entry["payload"]
            kind = entry.get("type")
            if kind == "session_meta":
                raise ValueError
            if fork and kind == "response_item" and data.get("role") == "user" and any(
                    isinstance(x, dict) and str(x.get("text", "")).startswith("Side conversation boundary")
                    for x in data.get("content", [])):
                fork = False
                continue
            if fork:
                continue
            if kind == "turn_context":
                current = data.get("cwd")
                matched |= current == root
                allowed = current == root or (bool(generated) and current == initial and not matched)
            elif kind == "event_msg":
                if data.get("type") == "task_started":
                    attribution = data.get("turn_attribution") or {}
                    trigger = data.get("turn_trigger") or (
                        attribution.get("turn_trigger") if isinstance(attribution, dict) else "invalid")
                    active = trigger in ("composer", "user", "cli") or (not delegated and trigger is None)
                elif data.get("type") == "turn_aborted":
                    active = False
            elif (active and allowed and kind == "response_item" and data.get("type") == "message" and
                  data.get("thread_id", thread) == thread):
                original = _message(data)
                if not original:
                    continue
                if len(original) > 100000:
                    coverage["truncated"] += 1
                    continue
                text = _clean(original)
                if not text:
                    coverage["skipped"] += 1
                    continue
                try:
                    at = _stamp(entry.get("timestamp"))
                except (ValueError, OverflowError):
                    coverage["errors"] += 1
                    continue
                if len(text) > 32000:
                    coverage["truncated"] += 1
                    text = text[:32000]
                messages.append(dict(id=f"{segment}:{line}", thread=thread, segment=segment, line=line,
                                     role=data["role"], at=at, text=text, hash=digest(original)))
                # An optional scoped extractor can recover safe basenames before
                # Markdown destinations are lost. Never return the raw answer.
                if file_names and data["role"] == "assistant":
                    messages[-1]["files"] = file_names(original)
                if len(messages) >= 10000:
                    coverage["truncated"] += 1
                    break
        if not matched or fork:
            raise ValueError
    return messages


def collect(board, *, links=()):
    """Optional, locally verified (project directory, thread, segment) bindings.
    Empty segment selects a whole conversation. Never accept these from HTTP or a repository.
    """
    root = board.folder.parent
    coverage = dict(threads=0, segments=0, skipped=0, errors=0, truncated=0)
    messages, commits, notes = [], [], []
    for note in board.notes():
        text = _clean(note["body"])
        if text:
            notes.append(dict(id=note["id"], at=_stamp(note["updated_at"]), text=text,
                              version=note["version"], hash=digest(note["body"])))
        else:
            coverage["skipped"] += 1
    lines = git(root, "log", "--no-show-signature", "--no-notes", "--max-count=10001",
                "--format=%H%x00%cI%x00%s", "HEAD", "--")
    if len(lines) > 10000:
        coverage["truncated"] += 1
    for row in lines[:10000]:
        fields = row.split("\0")
        if len(fields) != 3 or not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", fields[0]):
            coverage["errors"] += 1
            continue
        text = _clean(fields[2])
        if text:
            commits.append(dict(id=fields[0], at=_stamp(fields[1]), text=text))
        else:
            coverage["skipped"] += 1
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
        pairs = _threads(root)
        extra = {}
        for directory, ident, segment in links:
            directory = Path(directory)
            if not directory.is_absolute() or directory.resolve() != directory or not _ID.fullmatch(ident):
                raise ValueError
            matching = [(t, file) for t, file in _threads(directory, bound=True) if t == ident]
            if not matching:
                coverage["errors"] += 1
                continue
            pairs.extend(matching)
            extra[ident] = (str(directory), segment)
        paths = _segments(home, pairs, coverage)
        seen = set()
        for thread, parts in paths.items():
            previous = coverage["segments"]
            for path in sorted(parts):
                try:
                    if thread in extra:
                        directory, segment = extra[thread]
                        if segment and not re.search(r"(?:-|_)" + re.escape(segment) + r"\.jsonl(?:\.zst)?$", path.name):
                            continue
                        items = _scan(thread, path, directory, coverage, bound=True)
                    else:
                        items = _scan(thread, path, str(root), coverage)
                    if items and items[0]["segment"] in seen:
                        continue
                    if items:
                        seen.add(items[0]["segment"])
                    messages.extend(items)
                    coverage["segments"] += 1
                except (ValueError, OSError, RuntimeError, TypeError, subprocess.SubprocessError):
                    coverage["errors"] += 1
            coverage["threads"] += coverage["segments"] > previous
    except (ValueError, OSError, RuntimeError, TypeError, sqlite3.Error):
        coverage["errors"] += 1
    for rows in (messages, commits, notes):
        rows.sort(key=lambda x: x["at"])
    coverage.update(users=sum(m["role"] == "user" for m in messages),
                    assistants=sum(m["role"] == "assistant" for m in messages),
                    commits=len(commits), notes=len(notes))
    return dict(messages=messages, commits=commits, notes=notes, coverage=coverage)
