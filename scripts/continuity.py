"""Small, project-bound checkpoints for a new conversation. No worker, network or model."""
import json
import os
import re
import sqlite3
import tempfile
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from board import Problem, check, stored_task
from scripts import creation
from scripts.agent import _PRIVATE
from scripts.creation_sources import _SENSITIVE
from scripts.hub import data_folder
from scripts.launch import check_file, project_board

# A follow-up is not an approval. Archived tasks are never revived by a note.
HOLD = re.compile(r"(?:^|[\s。，：、；:！【「])(?:本项|此项|这项|继续|先|已|暂时)?(?:暂缓|搁置|先放着|先放一放|"
                  r"暂不(?:处理|开发|执行)|先(?:别|不|不要)(?:做|执行|开发|处理)|仅记录|只记(?:录|下来))|"
                  r"\b(?:on hold|deferred|do not (?:start|execute))\b", re.I)
AWAIT_OWNER = re.compile(r"等(?:待)?(?:我|本人|用户).{0,8}(?:授权|批准|确认)|\bwait for approval\b", re.I)
FIELDS = {"progress": 220, "next": 150, "needs": 120}
LISTS = ("decisions", "paused")
POINTER = "last-handoff.json"


def short(text, limit):
    if creation.SECRET.search(text) or _SENSITIVE.search(text):
        return "〔敏感内容省略〕"
    return _PRIVATE.sub("〔省略〕", " ".join(text.split()))[:limit]


def held(task, pauses=()):
    return (task["status"] == "later" or task["priority"] == "暂缓"
            or bool(HOLD.search(task["note"]) or AWAIT_OWNER.search(task["note"]))
            or any(task["id"] in line or task["title"] == line for line in pauses))


@contextmanager
def readonly(path):
    """Do not create a database, journal or a missing WAL index for a resume."""
    if not path.is_file() or path.resolve() != path:
        raise Problem("找不到原项目记录，请核对目录。")
    wal, shm, journal = [path.with_name(path.name + x) for x in ("-wal", "-shm", "-journal")]
    for f in (path, wal, shm, journal):
        check_file(f)
    if wal.exists() != shm.exists() or journal.exists():
        raise Problem("接力板正在更新，请稍后重新读取。")
    opts = "?mode=ro" if wal.exists() else "?mode=ro&immutable=1"
    with closing(sqlite3.connect(path.as_uri()+opts, uri=True, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        yield db


def blank_chat(root):
    # Only an empty, generated desktop chat may consult the explicit last checkpoint.
    return (root.parent.parent == Path.home() / "Documents/Codex"
            and re.fullmatch(r"\d{4}-\d\d-\d\d", root.parent.name)
            and re.fullmatch(r"new-chat(?:-\d+)?", root.name)
            and root.is_dir() and not any(f.name != ".DS_Store" for f in root.iterdir()))


def resolve(root, expected, *, saving=False, last=False):
    root = root.absolute()
    if root.resolve() != root or not root.is_dir():
        raise Problem("请指定原项目的真实目录。")
    home = data_folder()
    registry = home / "projects.sqlite3"
    if last and (expected is not None or saving or any((root/k).exists() or (root/k).is_symlink()
                                                      for k in (".handoffdeck", ".relayboard"))):
        raise Problem("已有指定项目，不能用最近项目替代。", code="project_mismatch")
    recent = last or (expected is None and not saving and blank_chat(root))
    registered = False
    if recent:
        pointer = home / POINTER
        check_file(pointer)
        if not pointer.is_file() or pointer.stat().st_size > 512:
            raise Problem("没有可确定的上次项目，请先说项目名。", code="project_required")
        state = json.loads(pointer.read_bytes())
        expected = str(uuid.UUID(state["instance"]))
    if registry.exists() or registry.is_symlink() or recent:
        if not expected:
            local = project_board(root, None)
            with readonly(local.path) as db:
                expected = local._info(db)["instance"]
        with readonly(registry) as db:
            rows = db.execute("SELECT instance,path FROM projects WHERE path=? OR instance=?",
                              (str(root), expected)).fetchall()
        if rows:
            uid, path = rows[0]
            if (len(rows) != 1 or (expected and uid != expected)
                    or (not recent and path != str(root))
                    or (recent and creation.digest(path) != state["path_hash"])):
                raise Problem("原项目已变更，请核对项目目录与实例。", code="project_mismatch")
            root = Path(path)
            if not root.is_absolute() or root.resolve() != root:
                raise Problem("原项目目录已变更。")
            registered, expected = True, uid
        elif recent:
            raise Problem("上次的项目已断开，请先确认项目。", code="project_mismatch")
    board = project_board(root, expected)
    return board, registered, recent


def remember(board):
    """The machine-local pointer is a hint only. Never store a transcript or a path here."""
    home = data_folder()
    with tempfile.NamedTemporaryFile(dir=home, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(json.dumps(dict(instance=board.expect_instance,
                                     path_hash=creation.digest(str(board.folder.parent)))).encode())
    try:
        os.replace(tmp, home / POINTER)
    finally:
        tmp.unlink(missing_ok=True)


def read_saved(board, db, instance):
    if board._has_workspace(db):
        row = db.execute("SELECT data FROM workspace WHERE id GLOB 'handoff:[0-9]*' "
                         "ORDER BY id DESC LIMIT 1").fetchone()
        if row:
            saved = json.loads(row[0])
            if saved["instance"] != instance:
                raise Problem("接续记录与项目不匹配。", code="project_mismatch")
            return saved
    return dict(instance=instance, version=0, progress="", next="", needs="", decisions=[], paused=[])


def snapshot(board, db):
    info = board._info(db)
    uid = info["instance"]
    if info["demo"] or (board.expect_instance is not None and board.expect_instance != uid):
        raise Problem("无法接续示例或其他项目，请核对项目实例。", code="project_mismatch")
    if str(uuid.UUID(uid)) != uid:
        raise Problem("项目实例无效。")
    saved = read_saved(board, db, uid)
    tasks = {}
    for key, raw in db.execute("SELECT id,task FROM items ORDER BY rowid DESC"):
        task = check(stored_task(raw))
        if task["id"] != key:
            raise Problem("待办编号不匹配。")
        tasks[key] = task
    # Prefer true update order over insertion order, without loading the entire archive.
    order = {}
    if creation.exists(db):
        order = dict(db.execute("SELECT entity,MAX(seq) FROM creation_log WHERE kind='task' GROUP BY entity"))
    head = creation.head(board)
    digest = creation.digest(creation.encoded([head, list(tasks.values())]))
    revision = creation.digest(creation.encoded([str(board.folder.parent), uid, digest, saved]))
    current = dict(project=short(info["project"], 80), instance=uid, revision=revision, version=saved["version"])
    if head:
        current["git"] = head[:12]
    return current, saved, digest, tasks, order


def brief(current, saved, digest, tasks, order, checks=()):
    stale = bool(saved["version"] and saved["snapshot"] != digest)
    if saved["version"]:
        current.update(saved=saved["saved"], changed=stale)
        for key in ("progress", *LISTS):
            if saved[key]:
                current[key] = saved[key]
        if not stale:
            for key in ("next", "needs"):
                if saved[key]:
                    current[key] = saved[key]
    ordered = sorted(tasks.values(), key=lambda t: -order.get(t["id"], 0))
    done = [t for t in ordered if t["status"] == "done"]
    rest = [t for t in ordered if t["status"] != "done"]
    paused = [t for t in rest if held(t, saved["paused"])]
    paused_ids = {t["id"] for t in paused}
    todo = sorted((t for t in rest if t["id"] not in paused_ids), key=lambda t: (
        t["status"] != "active", t["priority"] or "P3", t["track"] != "main"))
    counts = dict(done=len(done), open=len(todo), held=len(paused))
    if checks:
        from scripts.decision_check import blocked
        current["checks"] = checks
        excluded = blocked(checks)
        todo = [t for t in todo if t["id"] not in excluded]
    human = [t for t in todo if t["owner"] in ("human", "joint")]
    candidates = [t for t in todo if t["owner"] in ("ai", "unassigned")]

    def row(t):
        item = dict(id=t["id"], title=short(t["title"], 80), status=t["status"], owner=t["owner"])
        if t["human_step"] and t in human:
            item["action"] = short(t["human_step"], 100)
        return item

    current["counts"] = counts
    if done:
        current["last_done"] = row(done[0])
        if not current.get("progress") or stale:
            current["last_done"]["result"] = short(done[0]["note"].splitlines()[-1] if done[0]["note"] else "", 130)
    for name, items, maximum in [("held", paused, 4), ("human", human, 2), ("work", candidates, 2)]:
        if items:
            current[name] = [row(t) for t in items[:maximum]]
    if not current.get("next") and candidates:
        current["suggested_task"] = candidates[0]["id"]
        if candidates[0]["status"] == "active" and candidates[0]["note"]:
            current["work"][0]["latest_note"] = short(candidates[0]["note"].splitlines()[-1], 120)
    current["authority"] = "context_only"
    return current


def patch(saved, data):
    if (not isinstance(data, dict) or not data.keys() - {"revision"}
            or data.keys() - {"revision", *FIELDS, *LISTS}):
        raise Problem("请提供接续版本和本轮发生变化的摘要字段。")
    updated = saved.copy()
    for k, value in data.items():
        if k == "revision":
            continue
        if k in LISTS:
            if not isinstance(value, list) or len(value) > 8:
                raise Problem("每类最多保留 8 条当前有效的结论。")
            values = value
        else:
            values = [value]
        for text in values:
            if (not isinstance(text, str) or len(text) > FIELDS.get(k, 100)
                    or (k in LISTS and not text.strip()) or text != text.strip()
                    or not text.isprintable() or _PRIVATE.search(text) or creation.SECRET.search(text)
                    or _SENSITIVE.search(text)):
                raise Problem("接续摘要请用简短单行文字，省略凭据、网址和私人路径。")
        updated[k] = list(dict.fromkeys(values)) if k in LISTS else value
    return updated


def run(project, expected=None, *, update=None, include_recent=False, last=False):
    saving = update is not None
    if saving and (not expected or not isinstance(update, dict)):
        raise Problem("保存接续点需要原项目实例和已读版本。")
    try:
        board, registered, recent = resolve(project, expected, saving=saving, last=last)
        with (closing(board.connect()) if saving else readonly(board.path)) as db:
            if saving:
                db.execute("BEGIN IMMEDIATE")
            current, saved, digest, tasks, order = snapshot(board, db)
            if not saving:
                if recent:
                    if not saved["version"]:
                        raise Problem("未找到原接续点，请先确认项目。")
                    current.update(match="last_checkpoint", directory=str(board.folder.parent))
                from scripts import decision_check, owner_sources
                source = None
                ctx = decision_check.board_context(board, db, tasks.values(), saved=saved)
                facts, stage, access = {}, None, ()
                if registered:
                    with readonly(data_folder() / "projects.sqlite3") as registry:
                        _, facts = decision_check.read(registry, current["instance"], board.folder.parent)
                        source = owner_sources.read(registry, current["instance"], board.folder.parent)
                        if registry.execute("SELECT 1 FROM sqlite_master WHERE name='pulse'").fetchone():
                            from scripts import history, pulse
                            project = dict(instance=current["instance"], path=str(board.folder.parent))
                            report = pulse.read(registry, project["instance"], project["path"])[1]
                            access = history.access(registry, project, report)
                        if facts:
                            from scripts.hub import Hub
                            stage = Hub.read_stage(registry, current["instance"])["stage"]
                checks = decision_check.evaluate(ctx, facts, stage, access=access)
                owner_sources.reconcile(checks, facts, source)
                result = brief(current, saved, digest, tasks, order, checks)
                owner_sources.apply_resume(result, checks)
                if include_recent and not recent:
                    from scripts.resume_chat import hints
                    result.update(hints(board.folder.parent, saved.get("saved")))
                return result
            if update.get("revision") != current["revision"]:
                raise Problem("项目或接续记录已变化，请重新读取后合并。", 409, code="resume_conflict")
            candidate = patch(saved, update)
            if candidate == saved and saved.get("snapshot") == digest:
                return dict(saved=False, version=saved["version"])
            if saved.get("snapshot") != digest:
                # A pre-existing recommendation is never silently renewed after a board change.
                for key in ("next", "needs"):
                    if key not in update:
                        candidate[key] = ""
            candidate.update(version=saved["version"]+1, snapshot=digest,
                             saved=datetime.now(timezone.utc).isoformat(timespec="microseconds"))
            key = "handoff:%012d" % candidate["version"]
            board._store(db, key, candidate)
            db.commit()
        remembered = False
        if registered:
            try:
                remember(board)
                remembered = True
            except OSError:
                pass  # The durable project record has already committed.
        return dict(saved=True, version=candidate["version"], remembered=remembered)
    except (ValueError, TypeError, AttributeError, IndexError, KeyError, RecursionError,
            OSError, sqlite3.Error) as error:
        raise Problem("接续记录暂不可用，请核对原项目和本机记录。", code="resume_unavailable") from error
