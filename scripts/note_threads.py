"""Read the current project's local Codex conversation picker, without resuming threads."""
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from scripts.agent import _PRIVATE

_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _local_index_uri():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    if not home.is_absolute():
        return None
    versions = {int(match[1]): path for path in home.glob("state_*.sqlite")
                if (match := re.fullmatch(r"state_([0-9]+)\.sqlite", path.name))}
    if not versions:
        return None
    path = versions[max(versions)]
    if path.is_symlink() or not path.is_file():
        return None
    wal, shm, journal = (path.with_name(path.name + suffix) for suffix in ("-wal", "-shm", "-journal"))
    for sidecar in (wal, shm, journal):
        if sidecar.is_symlink() or (sidecar.exists() and not sidecar.is_file()):
            return None
    # Even mode=ro can create a missing WAL index. Use existing live WAL files
    # together or read the checkpointed file alone. Never ignore pending writes.
    if wal.exists() != shm.exists() or journal.exists():
        return None
    return path.as_uri() + ("?mode=ro" if wal.exists() else "?mode=ro&immutable=1")


def _project_rows(db, project, links=()):
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='threads'").fetchone():
        return None
    columns = {row[1] for row in db.execute("PRAGMA table_info(threads)")}
    if not {"id", "cwd", "source", "archived"} <= columns:
        return None
    # The hub may have explicit historical chat bindings outside the board root.
    # Only whole-thread bindings match. Never expose siblings in the same directory.
    locations = ["cwd COLLATE BINARY=?"]
    args = [str(project)]
    for folder, uid in links:
        locations.append("(cwd COLLATE BINARY=? AND id=?)")
        args.extend((folder, uid))
    filters = ["(" + " OR ".join(locations) + ")", "archived=0", "source IN ('vscode','cli')"]
    if "thread_source" in columns:
        filters.append("thread_source='user'")
    for key in ("agent_role", "agent_path", "agent_nickname"):
        if key in columns:
            filters.append(f"NULLIF({key}, '') IS NULL")

    # Compare owners inside SQLite, without reading credentials or returning account IDs.
    # A standalone process can lack a thread binding. Don't mix multiple accounts then.
    anchor = os.environ.get("CODEX_THREAD_ID", "")
    for key in ("creator_account_id", "creator_user_id"):
        if key not in columns:
            continue
        owner = f"SELECT NULLIF({key}, '') FROM threads WHERE id=?"
        if _ID.fullmatch(anchor) and db.execute(f"SELECT ({owner}) IS NOT NULL", (anchor,)).fetchone()[0]:
            filters.append(f"{key}=({owner})")
            args.append(anchor)
        elif db.execute(f"SELECT count(DISTINCT {key}) FROM threads WHERE " + " AND ".join(filters),
                        args).fetchone()[0] > 1:
            return None

    # Desktop's title may be the entire initial prompt. Prefer its short display name.
    # has_user_event can be false even in active desktop threads.
    label = "name" if "name" in columns else "title"
    times = [f"NULLIF({key},0)" + ("" if key.endswith("_ms") else "*1000")
             for key in ("recency_at_ms", "recency_at", "updated_at_ms", "updated_at") if key in columns]
    if not times or label not in columns:
        return None
    timestamp = "COALESCE(" + ", ".join(times + ["0"]) + ")"
    parent = "attached_thread_parent_id" if "attached_thread_parent_id" in columns else "NULL"
    evidence = ["NULLIF(trim(" + label + "), '') IS NOT NULL"]
    if label == "name" and "title" in columns:
        evidence.append("NULLIF(trim(title), '') IS NOT NULL")
    if "tokens_used" in columns:
        evidence.append("tokens_used>0")
    filters.append("(" + " OR ".join(evidence) + ")")
    return db.execute(f"SELECT id, CASE WHEN length({label})<=100 THEN {label} END, {timestamp}, {parent}, cwd "
                      "FROM threads WHERE " + " AND ".join(filters) + " ORDER BY 3 DESC, id DESC", args)


def _whole_threads(links):
    for link in links:
        if not isinstance(link, (list, tuple)) or len(link) != 3:
            continue
        folder, uid, segment = link
        if (segment or not isinstance(folder, str) or not Path(folder).is_absolute()
                or not isinstance(uid, str) or not _ID.fullmatch(uid)):
            continue
        yield folder, uid


def list_threads(board, *, links=()):
    """Use the caller's verified Board path and a fresh snapshot for each selection."""
    unavailable = {"available": False, "threads": []}
    main, sides = [], []
    try:
        uri = _local_index_uri()
        if uri is None:
            return unavailable
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as db:
            bound = set(_whole_threads(links))
            rows = _project_rows(db, board.folder.parent, bound)
            if rows is None:
                return unavailable
            for thread_id, name, ms, parent, folder in rows:
                if not isinstance(thread_id, str) or not _ID.fullmatch(thread_id):
                    continue
                if not isinstance(ms, (int, float)) or not 0 < ms < 253402300800000:
                    continue
                moment = datetime.fromtimestamp(ms / 1000, timezone.utc)
                date = moment.isoformat(timespec="milliseconds" if ms % 1000 else "seconds").replace("+00:00", "Z")
                title = name.strip() if isinstance(name, str) else ""
                if not title or not title.isprintable() or _PRIVATE.search(title):
                    title = "#" + thread_id[:8]
                item = dict(id=thread_id, title=title, updated_at=date)
                if parent is None:
                    main.append(item)
                else:
                    # An explicitly linked side conversation may have a parent in another
                    # project. Show that conversation alone, without exposing its parent.
                    sides.append((parent, dict(item, side=True), (folder, thread_id) in bound))
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        return unavailable
    visible = {item["id"] for item in main}
    return dict(available=True, threads=main + [item for parent, item, linked in sides if linked or parent in visible])
