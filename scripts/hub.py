#!/usr/bin/env python3
"""A local index of explicitly connected projects. Tasks and notes stay in each project."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import struct
import subprocess
import sys
import tempfile
import uuid
import zlib
from contextlib import closing, contextmanager
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from board import Board, Problem, emit
from scripts.assist import assist, available
from scripts import owner_sources, decision_check, chat_shelf, shelf_review, daily_scope, backlog, choices, owner_review, development, relay, dispatch, evidence, investment, pulse, research, history
from scripts.discovery import discover, suggestions
from scripts.launch import check_file, checked_snapshot, launch, prepare, project_board

ASSETS = {"hub.html", "hub.js", "hub.portfolio.js", "hub.connect.js", "hub.css", "board.css", "common.js", "i18n.js",
          "updates.js", "updates.css", "development.js", "backlog.js", "backlog.css", "today.js", "today.css", "collaboration.js", "collaboration.css", "hub.overview.js", "pathway.js", "ledger.js", "ledger.css", "studio.css", "journey.css",
          "theme.js", "theme.css", "shell.js", "shell.css", "interaction.css", "pulse.js", "pulse.css", "value.js", "value.css", "investment.js", "plot.js", "plot.css", "sources.js", "analytics.css", "hub.analytics.js", "hub.decisions.js", "hub.returns.js", "hub.visual.css", "showcase.html", "showcase.css", "showcase.js", "showcase.data.js", "tools.js", "tools.css", "growth.js", "growth.css", "strategy.js", "strategy.css", "viability.js", "viability.css", "canvas.js", "canvas.css", "canvas.view.js", "canvas.export.js", "canvas.files.js", "canvas.draw.js", "canvas.text.js", "canvas.reading.js", "lean.js", "targets.export.js", "canvas.report.js", "targets.js", "targets.css",
          "history.js", "history.css", "economics.js", "economics.css", "mind.css", "mind.js", "whiteboard.js"}
INVALID = (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, RuntimeError)
NOT_CONNECTED = "这个项目已移出总览，请刷新后重试。"
UNAVAILABLE = "无法核对原项目，请检查路径、项目库和权限。"
STAGES = ("unknown", "planning", "development", "ready", "released", "operating", "paused")
REVENUES = ("unknown", "none", "earning")
STAGE_DEFAULTS = dict(stage="unknown", revenue="unknown", stage_note="", stage_version=0)
LOGO_LIMIT = 1024 * 1024


def check_logo(png):
    """Accept bounded, static, non-interlaced PNGs only; never serve a file by name."""
    invalid = Problem("请使用 1 MB 以内、宽高各 1–1024 像素的非交错静态 PNG。", code="invalid_logo")
    if not isinstance(png, bytes) or len(png) > LOGO_LIMIT or not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise invalid
    compressed = bytearray()
    pos = 8
    while pos + 12 <= len(png):
        size, kind = struct.unpack_from(">I4s", png, pos)
        end = pos + 8 + size
        if end + 4 > len(png) or zlib.crc32(png[pos+4:end]) != struct.unpack_from(">I", png, end)[0]:
            raise invalid
        if pos == 8:
            if kind != b"IHDR" or size != 13:
                raise invalid
            w, h, bits, color, method, filters, interlace = struct.unpack_from(">IIBBBBB", png, pos+8)
            channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
            if (not 1 <= w <= 1024 or not 1 <= h <= 1024 or method or filters or interlace
                    or not channels or bits not in (1, 2, 4, 8, 16)
                    or (bits < 8 and color not in (0, 3)) or (bits == 16 and color == 3)):
                raise invalid
            stride = 1 + (w * bits * channels + 7) // 8
        elif kind == b"IDAT":
            compressed.extend(png[pos+8:end])
        elif kind == b"IEND" and not size and end + 4 == len(png):
            decoder = zlib.decompressobj()
            try:
                pixels = decoder.decompress(compressed, h * stride + 1)
            except zlib.error:
                raise invalid from None
            if (not decoder.eof or decoder.unused_data or len(pixels) != h * stride
                    or any(value > 4 for value in pixels[::stride])):
                raise invalid
            return w, h
        elif kind in (b"IHDR", b"IEND", b"acTL", b"fcTL", b"fdAT"):
            raise invalid
        pos = end + 4
    raise invalid


def stage_values(row):
    if not row or row[0] is None:
        return STAGE_DEFAULTS.copy()
    return dict(zip(STAGE_DEFAULTS, row))


def check_stage(data):
    if (data.keys() != STAGE_DEFAULTS.keys() or data["stage"] not in STAGES or data["revenue"] not in REVENUES
            or not isinstance(data["stage_note"], str) or len(data["stage_note"]) > 500
            or type(data["stage_version"]) is not int or data["stage_version"] < 0):
        raise Problem("请检查项目阶段、收入状态和版本，说明最多 500 字。", code="invalid_stage")


def data_folder():
    if "HANDOFFDECK_HOME" in os.environ:
        path = Path(os.environ["HANDOFFDECK_HOME"]).expanduser()
        if not path.is_absolute():
            raise Problem("HANDOFFDECK_HOME 必须是绝对路径。")
        return path
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "HandoffDeck"


def registered_path(path):
    project = Path(path)
    if project.resolve() != project:
        raise Problem(UNAVAILABLE, 409, code="unavailable")
    return project


def summary(board, *, for_today=False, for_investment=False, for_decisions=False):
    snapshot = checked_snapshot(board, for_decisions=for_decisions)
    counts = dict(todo=0, active=0, later=0, done=0)
    mine, ai = [], []
    for task in snapshot["items"]:
        counts[task["status"]] += 1
        if task["status"] in ("todo", "active"):
            if task["owner"] == "unassigned":
                continue
            group = ai if task["owner"] == "ai" else mine
            entry = {k: task[k] for k in ("id", "title", "human_step", "status", "priority", "owner", "ends")}
            if for_today:
                from scripts.continuity import AWAIT_OWNER, HOLD
                if HOLD.search(task["note"]):
                    entry["held"] = True
                elif AWAIT_OWNER.search(task["note"]):
                    entry["await_owner"] = True
                entry["starts"] = task["starts"]
                entry["version"] = task["version"]
            group.append(entry)
    result = dict(instance=snapshot["instance"], project=snapshot["project"], path=str(board.folder.parent),
                demo=snapshot["demo"], available=True, counts=counts, mine=mine, ai=ai,
                ready=len(ai), profile=snapshot["profile"], journey=snapshot["journey"],
                notes=sum(not note["archived"] for note in snapshot["notes"]))

    if not for_today and not snapshot["demo"]:
        from scripts.creation_review import unread
        result["new_creation"] = unread(board)
    if for_investment and not snapshot['demo']:
        from scripts.canvas_review import board_key
        result['_canvas_key'] = board_key(snapshot)
    if for_today:
        if for_decisions:
            result["_owner"] = snapshot["_owner"]
        from scripts.focus import analysis_links
        result["analysis_links"] = analysis_links(snapshot["items"])
        result['completed'] = {t['id']: (t['title'], t['owner']) for t in snapshot['items']
                               if t['status'] == 'done'}
    return result


class Hub:
    assets = ASSETS

    def __init__(self, *, daily_only=False):
        self.daily_only = daily_only
        home = data_folder()
        if home.is_symlink():
            raise Problem("总览数据目录不能是链接。")
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.folder = home.resolve()
        self.path = self.folder / "projects.sqlite3"
        with self.registry(create=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS hub (id INTEGER PRIMARY KEY, instance TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO hub VALUES (1, ?)", (str(uuid.uuid4()),))
            from scripts import creation_daily
            creation_daily.setup(db)
            from scripts import version_history
            version_history.setup(db)
            daily_scope.setup(db)
            chat_shelf.setup(db)
            shelf_review.setup(db)
            pulse.setup(db)
            history.setup(db)
            research.setup(db)
            investment.setup(db)
            evidence.setup(db)
            dispatch.setup(db)
            relay.setup(db)
            development.setup(db)
            backlog.setup(db)
            choices.setup(db)
            decision_check.setup(db)
            owner_sources.setup(db)
            owner_review.setup(db)
            self.instance = db.execute("SELECT instance FROM hub WHERE id=1").fetchone()[0]
            db.execute("CREATE TABLE IF NOT EXISTS projects (instance TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, "
                       "name TEXT NOT NULL, demo INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS project_logos (instance TEXT NOT NULL, path TEXT NOT NULL, "
                       "token TEXT NOT NULL UNIQUE, png BLOB NOT NULL, PRIMARY KEY(instance, path))")
            # A disconnected project keeps its own stage, even if another project later reuses its path.
            db.execute("CREATE TABLE IF NOT EXISTS project_stage (instance TEXT PRIMARY KEY, stage TEXT NOT NULL, "
                       "revenue TEXT NOT NULL, stage_note TEXT NOT NULL, stage_version INTEGER NOT NULL)")

            # Receipts survive disconnection so an old retry cannot recreate or silently reconnect a board.
            db.execute("CREATE TABLE IF NOT EXISTS idea_requests (id TEXT PRIMARY KEY, digest TEXT NOT NULL, "
                       "instance TEXT NOT NULL UNIQUE)")

    @contextmanager
    def registry(self, create=False, write=False):
        if self.folder.resolve() != self.folder:
            raise Problem("总览数据目录不能是链接。")
        for file in [self.path, *self.folder.glob("projects.sqlite3-*")]:
            check_file(file)
        mode = "rwc" if create else "rw"
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True)) as db, db:
            db.execute("BEGIN IMMEDIATE" if create or write else "BEGIN")
            if not create and db.execute("SELECT instance FROM hub WHERE id=1").fetchone() != (self.instance,):
                raise Problem("总览数据库已更换，请重新打开。", 409, code="session_changed")
            yield db

    def info(self):
        return dict(app="handoffdeck-hub", instance=self.instance)

    def daily_scope(self):
        with self.registry() as db:
            return daily_scope.read(db)

    def set_daily_scope(self, data):
        with self.registry(write=True) as db:
            return daily_scope.save(db, data)

    def projects(self, *, for_today=False, with_logos=False, daily_only=False, instances=None, for_decisions=False):
        with self.registry() as db:
            rows = db.execute("SELECT instance, path, name, demo, stage, revenue, stage_note, stage_version "
                              "FROM projects LEFT JOIN project_stage USING(instance) ORDER BY projects.rowid").fetchall()
            if daily_only or self.daily_only:
                selected = daily_scope.selected(db)
                if selected is not None:
                    rows = [row for row in rows if row[0] in selected]
            if instances is not None:
                rows = [row for row in rows if row[0] in instances]
            summaries = {uid: pulse.read(db, uid, path)[1] for uid, path, name, demo, *_ in rows if not demo}
            resolved = dispatch.resolved(db) if for_today else {}
            logos = {}
            if with_logos and not for_today:
                logos = {(uid, path): token for uid, path, token in db.execute(
                    "SELECT instance, path, token FROM project_logos JOIN projects USING(instance, path) WHERE demo=0")}
        projects = []
        for instance, path, name, demo, *stage in rows:
            try:
                project = summary(project_board(registered_path(path), instance), for_today=for_today, for_investment=True,
                                  for_decisions=for_decisions)
                if not project["demo"]:
                    report = summaries.get(instance, pulse.EMPTY)
                    project["pulse"] = report
                    if for_today:
                        project["resolved_refs"] = resolved.get((instance, path), [])
                        active = {s["provider"] for s in report["sources"] if s["state"] == "synced"}
                        project["signals"] = [r for r in report["signals"] if r["provider"] in active]

            except (Problem, *INVALID):
                # A missing or replaced board must not leak the replacement's data or break other projects.
                project = dict(instance=instance, project=name, path=path, demo=bool(demo), available=False,
                               counts=dict(todo=0, active=0, later=0, done=0), mine=[], ai=[], ready=0, notes=0,
                               profile={}, journey={})
            projects.append(dict(project, **stage_values(stage)))
        investment.enrich(self, projects, today=for_today)
        if with_logos or for_today:
            with self.registry() as db:
                for p in projects:
                    if not p["available"] or p["demo"]:
                        continue
                    if for_today:
                        # Investment scoring strips raw pulse data from the daily payload.
                        # Retain only the names of sources which explicitly requested access.
                        report = summaries.get(p["instance"], pulse.EMPTY)
                        needed = history.access(db, p, report)
                        if needed:
                            p["access_needed"] = needed
                    elif with_logos:
                        watch = db.execute("SELECT pending FROM version_watch WHERE instance=? AND path=? AND enabled=1",
                                           (p["instance"],p["path"])).fetchone()
                        if watch and watch[0]:
                            p["version_pending"] = watch[0]
                        overlay = history.read(db, p)
                        if overlay:
                            p["history"] = overlay
        for project in projects:
            token = logos.get((project["instance"], project["path"]))
            if token and project["available"] and not project["demo"]:
                project["logo"] = f"/api/logo/{token}.png"
        return projects

    @staticmethod
    def real_project(instance, path):
        try:
            return not project_board(registered_path(path), instance).info()["demo"]
        except (Problem, *INVALID):
            return False

    def record_logo(self, instance, file):
        file = file.expanduser().absolute()
        check_file(file)
        try:
            with file.open("rb") as source:
                png = source.read(LOGO_LIMIT + 1)
        except OSError:
            raise Problem("无法读取本机 PNG 文件。", code="invalid_logo") from None
        width, height = check_logo(png)
        with self.registry(write=True) as db:
            row = db.execute("SELECT path FROM projects WHERE instance=? AND demo=0", (instance,)).fetchone()
            if not row or not self.real_project(instance, row[0]):
                raise Problem(UNAVAILABLE, 409, code="unavailable")
            db.execute("INSERT INTO project_logos (instance, path, token, png) VALUES (?, ?, ?, ?) "
                       "ON CONFLICT(instance, path) DO UPDATE SET token=excluded.token, png=excluded.png "
                       "WHERE png != excluded.png", (instance, row[0], uuid.uuid4().hex, png))
        return dict(instance=instance, width=width, height=height)

    def read_logo(self, token):
        with self.registry() as db:
            row = db.execute("SELECT instance, path, png FROM project_logos JOIN projects USING(instance, path) "
                             "WHERE demo=0 AND token=? AND length(png) <= ?", (token, LOGO_LIMIT)).fetchone()
            if not row or not self.real_project(row[0], row[1]):
                raise Problem("找不到项目图标。", 404)
            check_logo(row[2])
            return row[2]

    @staticmethod
    def read_stage(db, instance):
        row = db.execute("SELECT stage, revenue, stage_note, stage_version FROM projects "
                         "LEFT JOIN project_stage USING(instance) WHERE instance=?", (instance,)).fetchone()
        if row is None:
            raise Problem(NOT_CONNECTED, 404, code="not_connected")
        return stage_values(row)

    def stage(self, instance, data=None, *, partial=False):
        with self.registry(write=data is not None) as db:
            current = self.read_stage(db, instance)
            if data is None:
                return dict(instance=instance, **current)
            if partial:
                if "stage_version" not in data or len(data) == 1:
                    raise Problem("请同时提供 --version 和要更新的字段。", code="invalid_stage")
                data = dict(current, **data)
            check_stage(data)
            if data["stage_version"] != current["stage_version"]:
                raise Problem("项目阶段已更改，请核对最新内容后重试。", 409, code="stage_conflict",
                              current=dict(instance=instance, **current))
            saved = dict(instance=instance, **data)
            if data == current:
                return saved
            saved["stage_version"] += 1
            if data["stage"] == "paused":
                development.revoke(db, instance)
            db.execute("INSERT OR REPLACE INTO project_stage (instance, stage, revenue, stage_note, stage_version) "
                       "VALUES (:instance, :stage, :revenue, :stage_note, :stage_version)", saved)
            return saved

    def remember(self, board, info):
        path, instance = str(board.folder.parent), info["instance"]
        with self.registry(write=True) as db:
            if db.execute("SELECT 1 FROM projects WHERE path=? AND instance<>?", (path, instance)).fetchone():
                raise Problem("此目录已接入过其他项目库，请核对后先移除原记录。", 409, code="path_conflict")
            if db.execute("SELECT 1 FROM projects WHERE instance=? AND path<>?", (instance, path)).fetchone():
                raise Problem("此项目库已从另一目录接入。若已迁移，请先移除原记录。", 409, code="duplicate_instance")
            db.execute("INSERT OR IGNORE INTO projects VALUES (?, ?, ?, ?)", (instance, path, info["project"], info["demo"]))
            return self.read_stage(db, instance)

    def connect(self, data):
        raw, name, create = data.get("path"), data.get("name", ""), data.get("create", False)
        if (data.keys() - {"path", "name", "create"} or not isinstance(raw, str) or not raw.strip()
                or "\0" in raw or type(create) is not bool):
            raise Problem("请提供项目目录的完整路径。", code="invalid_path")
        if not isinstance(name, str) or len(name.strip()) > 120:
            raise Problem("项目名称不能超过 120 字。", code="invalid_name")
        try:
            project = Path(raw).expanduser()
            if not project.is_absolute() or project.is_symlink() or not project.is_dir():
                raise ValueError
            project = project.resolve()
        except (OSError, RuntimeError, ValueError):
            raise Problem("请填写已存在、非链接的项目目录完整路径。", code="invalid_path") from None
        if create:
            with self.registry() as db:
                if db.execute("SELECT 1 FROM projects WHERE path=?", (str(project),)).fetchone():
                    raise Problem("此目录已有接入记录，请核对原项目。", 409, code="path_conflict")
            name = name.strip() or project.name
            if not 1 <= len(name) <= 120:
                raise Problem("请填写 1 至 120 字的项目名称。", code="invalid_name")
        try:
            board = project_board(project, None, create=create, name=name)
            info = summary(board, for_investment=True)
        except (Problem, *INVALID) as error:
            if isinstance(error, Problem) and error.body.get("code") in {"missing_board", "board_exists"}:
                raise
            raise Problem(UNAVAILABLE, 409, code="unavailable") from None
        stage = self.remember(board, info)
        if not info["demo"]:
            with self.registry() as db:
                info["pulse"] = pulse.read(db, info["instance"], info["path"])[1]
        info.update(stage)
        if not info["demo"]:
            investment.enrich(self, [info])
        return info

    def create_idea(self, data):
        if (not isinstance(data, dict) or data.keys() != {"id", "name", "idea", "lang"}
                or not all(isinstance(v, str) and v.strip() and not re.search(r"[\0\ud800-\udfff]", v)
                           for v in data.values())
                or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", data["id"])
                or len(data["name"]) > 80 or len(data["idea"]) > 800 or data["lang"] not in ("zh", "en")):
            raise Problem("请填写项目名称（最多 80 字）和想法（最多 800 字），并核对请求编号。", code="invalid_idea")

        key, idea, lang = data["id"], data["idea"], data["lang"]
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        parent = self.folder / "ideas"
        project = parent / key
        conflict = Problem("这个想法的创建记录已变动或目录已被占用，请核对项目总览。", 409, code="idea_conflict")
        # One writer across all local hub processes. User text never forms part of a path.
        with self.registry(write=True) as db:
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()) or project.is_symlink():
                raise Problem(UNAVAILABLE, 409, code="unavailable")
            row = db.execute("SELECT digest, instance FROM idea_requests WHERE id=?", (key,)).fetchone()
            existing = db.execute("SELECT instance FROM projects WHERE path=?", (str(project),)).fetchone()
            if row:
                if row[0] != digest or existing != (row[1],):
                    raise conflict
                try:
                    info = summary(project_board(registered_path(project), row[1]))
                except (Problem, *INVALID):
                    raise Problem(UNAVAILABLE, 409, code="unavailable") from None
                result = dict(info, pulse=pulse.read(db, row[1], project)[1], **self.read_stage(db, row[1]))
                evidence.enrich(db, result)
                return result
            if existing or project.exists():
                raise conflict

            parent.mkdir(mode=0o700, exist_ok=True)
            registered_path(parent)
            # Build privately first. A failed note or journey write leaves no half-created project.
            with tempfile.TemporaryDirectory(dir=parent) as scratch:
                staged = Path(scratch) / "project"
                staged.mkdir(mode=0o700)
                board = Board(staged)
                instance = board.init(data["name"])["instance"]
                board.add_note(dict(kind="idea", body=idea))
                journey = board.journey()
                journey["draft"] = True
                journey["steps"]["idea"].update(
                    state="active", evidence=idea,
                    action=("Identify the first users and their current workarounds." if lang == "en"
                            else "明确首批用户和他们现在的解决办法"))
                journey["steps"]["validate"]["action"] = (
                    "Prepare a small test of demand." if lang == "en" else "准备一次小规模需求验证")
                board.update_journey(journey)
                with (staged / "README.md").open("x", encoding="utf-8", newline="") as file:
                    file.write(idea)
                info = summary(board)
                db.execute("INSERT INTO projects VALUES (?, ?, ?, 0)", (instance, str(project), info["project"]))
                db.execute("INSERT INTO project_stage VALUES (?, 'planning', 'unknown', '', 1)", (instance,))
                db.execute("INSERT INTO idea_requests VALUES (?, ?, ?)", (key, digest, instance))
                result = dict(info, path=str(project), pulse=dict(pulse.EMPTY), **self.read_stage(db, instance))
                evidence.enrich(db, result)
                registered_path(parent)
                if project.is_symlink() or project.exists():
                    raise conflict
                staged.rename(project)

        if available(self.folder):
            from scripts.proposals import enqueue
            enqueue(self, instance, lang)
        return result

    def disconnect(self, instance):
        with self.registry(write=True) as db:
            daily_scope.forget(db, instance)
            db.execute("DELETE FROM owner_sources WHERE instance=?", (instance,))
            from scripts.focus_time import pause_project
            pause_project(db, instance)
            development.revoke(db, instance)
            from scripts import project_library
            project_library.unbind(db, instance)
            db.execute("DELETE FROM version_watch WHERE instance=?", (instance,))
            db.execute("DELETE FROM history_links WHERE instance=?", (instance,))
            db.execute("DELETE FROM creation_watch WHERE instance=?", (instance,))
            db.execute("DELETE FROM owner_runs WHERE instance=?", (instance,))
            db.execute("DELETE FROM owner_briefs WHERE instance=?", (instance,))
            if not db.execute("DELETE FROM projects WHERE instance=?", (instance,)).rowcount:
                raise Problem(NOT_CONNECTED, 404, code="not_connected")
        return dict(removed=True)

    def open_project(self, instance):
        with self.registry() as db:
            row = db.execute("SELECT path FROM projects WHERE instance=?", (instance,)).fetchone()
        if not row:
            raise Problem(NOT_CONNECTED, 404, code="not_connected")
        try:
            board, info = prepare(registered_path(row[0]), False, instance)
        except (Problem, *INVALID):
            raise Problem(UNAVAILABLE, 409, code="unavailable") from None
        try:
            result = launch(board, info)
        except (Problem, *INVALID):
            raise Problem("无法启动项目工作台，请检查运行记录。", 503, code="launch_failed") from None
        return dict(url=result["url"] + "?instance=" + instance)

    def route(self, request, path, session, data):
        if data is None:
            if path == "/api/projects":
                from scripts.focus_time import read_time
                from datetime import date
                projects = self.projects(with_logos=True)
                with self.registry() as db:
                    shelf = chat_shelf.read(db, overview=True)
                    if review_id := shelf_review.revision(db):
                        shelf['review_revision'] = review_id
                    if archive_id := shelf_review.archive_revision(db):
                        shelf['archive_revision'] = archive_id
                times = read_time(self, date.today().isoformat())["projects"]
                return request.send(200, dict(session=session, projects=projects, chat_shelf=shelf, daily_scope=self.daily_scope(), history=history.status(self), picker=sys.platform == "darwin",
                                              effort={p["instance"]: times.get(p["instance"], 0) for p in projects},
                                              local_ai=available(self.folder)))
            logo = re.fullmatch(r"/api/logo/([0-9a-f]{32})\.png", path)
            if logo:
                if (request.headers.get("Sec-Fetch-Site") not in (None, "same-origin")
                        or request.headers.get("Sec-Fetch-Dest") not in (None, "image", "empty")):
                    raise Problem("仅支持本机同源访问。", 403)
                return request.send(200, self.read_logo(logo[1]), "image/png")
        elif request.command == "POST":
            if path in ("/api/daily-scope", "/api/project-threads", "/api/chat-shelf", "/api/shelf-review", "/api/shelf-archive"):
                if (request.headers.get("Origin") != "http://" + request.headers["Host"]
                        or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin")):
                    raise Problem("请从本机项目经理操作。", 403)
                if path == "/api/shelf-review":
                    return request.send(200, shelf_review.update(self, data))
                if path == "/api/shelf-archive":
                    with self.registry(write=True) as db:
                        result = shelf_review.save_archive(db, data)
                    return request.send(200, result)
                if path == "/api/chat-shelf":
                    if data:
                        raise Problem("项目合集只供查看。")
                    with self.registry() as db:
                        return request.send(200, shelf_review.collection(db))
                if path == "/api/daily-scope":
                    return request.send(200, self.set_daily_scope(data))
                if set(data) != {"instance"} or not isinstance(data["instance"], str):
                    raise Problem("请核对项目。")
                from scripts.note_threads import list_threads
                with self.registry() as db:
                    row = db.execute("SELECT path FROM projects WHERE instance=? AND demo=0",
                                     (data["instance"],)).fetchone()
                    if not row:
                        raise Problem(NOT_CONNECTED, 404, code="not_connected")
                    links = history.bindings(db, dict(instance=data["instance"], path=row[0]))
                board = project_board(registered_path(row[0]), data["instance"])
                return request.send(200, list_threads(board, links=links))
            if path == "/api/history":
                if (request.headers.get("Origin") != "http://" + request.headers["Host"]
                        or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin")
                        or set(data) != {"action"}):
                    raise Problem("请从本机项目经理设置同步。", 403)
                return request.send(200, history.refresh(self, data["action"], background=True))
            if path == "/api/development":
                if (request.headers.get("Origin") != "http://" + request.headers["Host"]
                        or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin")):
                    raise Problem("请从本机项目经理确认开发。", 403)
                return request.send(200, development.route(self, data, session))
            if path == "/api/relay/pause":
                if set(data) != {"paused"} or type(data["paused"]) is not bool:
                    raise Problem("请核对派工设置。")
                relay.pause(self, data["paused"])
                return request.send(200, dispatch.decorate(self, dict(items=[]))["dispatch"])
            if path == "/api/folder" and sys.platform == "darwin":
                # A user gesture opens the local chooser. The selected path still needs explicit submission.
                try:
                    result = subprocess.run(["/usr/bin/osascript", "-e",
                                             "try\nreturn POSIX path of (choose folder)\non error number -128\nreturn \"\"\nend try"],
                                            capture_output=True, text=True, timeout=120, check=True)
                except (OSError, subprocess.SubprocessError):
                    raise Problem("未能打开文件夹选择器，请粘贴项目路径。", code="picker_failed") from None
                return request.send(200, dict(path=result.stdout.removesuffix("\n")))
            if path == "/api/investment-note":
                return request.send(200, investment.set_note(self, data))
            if path == "/api/research":
                return request.send(200, research.request_refresh(self, data))
            if path == "/api/value":
                from scripts.value import route
                return request.send(200, route(self, data))
            if path == "/api/play":
                from scripts.play import launch as open_play
                return request.send(200, open_play(self, data))
            if path == "/api/pulse":
                return request.send(200, pulse.run_http(self, data))
            if path == "/api/collaboration":
                from scripts.collaboration import analyze
                if (request.headers.get("Origin") != "http://" + request.headers["Host"]
                        or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin")):
                    raise Problem("请从本机项目经理查看协作诊断。", 403)
                return request.send(200, analyze(self, data))
            if path in ("/api/decision", "/api/owner-source"):
                if (request.headers.get("Origin") != "http://" + request.headers["Host"]
                        or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin")):
                    raise Problem("请从本机项目经理首页拍板。", 403)
                if path == "/api/owner-source":
                    return request.send(200, owner_sources.start(self, data))
                return request.send(200, choices.confirm(self, data))
            if path == "/api/attention":
                from scripts.decisions import attention
                if data:
                    raise Problem("请核对请求参数。")
                scan = attention(self)
                if (request.headers.get("Origin") == "http://" + request.headers["Host"]
                        and request.headers.get("Sec-Fetch-Site") in (None,"same-origin")):
                    owner_sources.refresh_due(self, scan)
                return request.send(200, scan)
            if path in ("/api/today", "/api/today/time"):
                return request.send(200, dispatch.route(self, path, data))
            if path == "/api/ideas":
                return request.send(201, self.create_idea(data))
            if path == "/api/projects":
                lang = data.pop("lang", "zh")
                if lang not in ("zh", "en"):
                    raise Problem("请核对资料语言。")
                project = self.connect(data)
                if not project["demo"] and not project["profile"]["version"] and available(self.folder):
                    from scripts.proposals import enqueue
                    enqueue(self, project["instance"], lang)
                return request.send(201, project)
            if path == "/api/discover":
                return request.send(200, discover(data.get("query"), self.projects()))
            if path == "/api/suggestions":
                return request.send(200, suggestions(self.projects()))
            if path == "/api/assist":
                return request.send(200, assist(data.get("query"), self.projects(), self.folder))
            match = re.fullmatch(r"/api/projects/([a-f0-9-]{36})/(open|remove|stage)", path)
            if match:
                instance, action = match.groups()
                if action == "stage":
                    return request.send(200, self.stage(instance, data))
                result = self.open_project(instance) if action == "open" else self.disconnect(instance)
                return request.send(200, result)
        raise Problem("找不到该操作。", 404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-only", action="store_true", help="Limit manager reviews to the saved daily selection")
    commands = parser.add_subparsers(dest="command", required=True)
    dispatch.commands(commands)
    relay.commands(commands)
    shelf = commands.add_parser("chat-shelf", help="Read or merge reviewed Codex projects without connecting boards")
    shelf.add_argument("--expect-instance", required=True)
    shelf.add_argument("--save", action="store_true")
    rank = commands.add_parser("shelf-review", help="Review saved projects once, separate from daily sync")
    rank.add_argument("--expect-instance", required=True)
    rank.add_argument("--save", action="store_true")
    scope = commands.add_parser("daily-scope", help="Read the daily selection or save a reviewed set from stdin")
    scope.add_argument("--set", action="store_true")
    scope.add_argument("--expect-instance")
    plan = commands.add_parser("backlog-inbox", help="Review changed project inputs for development suggestions")
    plan.add_argument("--instance")
    plan.add_argument("--all", action="store_true")
    suggest = commands.add_parser("record-backlog", help="Save suggestions to the manager only. Never dispatch.")
    suggest.add_argument("--instance", required=True)
    suggest.add_argument("--fingerprint", required=True)
    commands.add_parser("list").add_argument("--mine", action="store_true", help="Only projects needing you or offline")
    inbox = commands.add_parser("research", help="List ideas due for agent market research")
    inbox.add_argument("--instance")
    inbox.add_argument("--all", action="store_true")
    report = commands.add_parser("record-research", help="Save a sourced market study from stdin")
    report.add_argument("--instance", required=True)
    report.add_argument("--fingerprint", required=True)
    draft = commands.add_parser("record-canvas", help="Save a study-specific canvas draft from stdin")
    draft.add_argument("--instance", required=True)
    draft.add_argument("--fingerprint", required=True)
    review_canvas = commands.add_parser("record-canvas-review", help="Record a project-specific evidence review via stdin")
    review_canvas.add_argument("--instance", required=True)
    review_canvas.add_argument("--token", required=True, help="Current project canvas revision fingerprint")
    allocation = commands.add_parser("investments", help="List local allocation reviews due after research")
    allocation.add_argument("--instance")
    allocation.add_argument("--all", action="store_true")
    decision = commands.add_parser("record-investment", help="Save an allocation review from stdin")
    decision.add_argument("--instance", required=True)
    decision.add_argument("--fingerprint", required=True)
    review = commands.add_parser("evidence", help="Read current verified milestones and missing observations")
    review.add_argument("--instance")
    facts = commands.add_parser("record-evidence", help="Store typed and dated observations from stdin")
    facts.add_argument("--instance", required=True)
    facts.add_argument("--fingerprint", required=True)
    logo = commands.add_parser("record-logo", help="Store a local, static PNG in the hub for a connected project")
    logo.add_argument("--instance", required=True)
    logo.add_argument("--file", required=True, type=Path)
    scores = commands.add_parser("value", help="Review current commercial evidence")
    scores.add_argument("--lang", choices=("zh", "en"), default="zh")
    scores.add_argument("--force", action="store_true")
    play = commands.add_parser("bind-play", help="Install a trusted offline browser playtest archive locally")
    play.add_argument("--instance", required=True)
    play.add_argument("--scope", choices=("round", "match", "night", "campaign"), required=True)
    play.add_argument("--version", required=True)
    play.add_argument("--archive", type=Path, required=True)
    commands.add_parser("history", help="Local aggregate history").add_argument(
        "action", nargs="?", default="status", choices=("enable", "pause", "refresh", "status"))
    scan = commands.add_parser("sync", help="Check connected analytics sources and list browser reports")
    scan.add_argument("--daily", action="store_true", help="Reuse today's completed source reads")
    scan.add_argument("--instance", action="append", help="Restrict to this registered board")
    for kind in ("bind-report", "record-report"):
        cmd = commands.add_parser(kind, help="Bind a verified report or record its visible totals from stdin")
        cmd.add_argument("--instance", required=True)
    checks = commands.add_parser("decision-checks", help="Local owner evidence for one member. Does not authorize work.")
    checks.add_argument("--expect-instance",required=True)
    checks.add_argument("--instance",required=True)
    checks.add_argument("--save",action="store_true")
    commands.add_parser("attention", help="Current owner decisions across all projects, without changing the plan")
    commands.add_parser("decision-inbox", help="Find unprepared owner decisions to research locally").add_argument("--instance")
    commands.add_parser("decision-watch", help="Prepare local proposals while the hub is running").add_argument(
        "action", choices=("status", "enable", "pause", "scan"), nargs="?", default="status")
    brief = commands.add_parser("prepare-decision", help="Propose verified alternatives on stdin. Does not vote.")
    brief.add_argument("--instance", required=True)
    brief.add_argument("--task", required=True)
    brief.add_argument("--version", type=int, required=True)
    commands.add_parser("today", help="Today’s ranked actions and tracked hours").add_argument(
        "--lang", choices=("zh", "en"), default="zh")
    commands.add_parser("discover").add_argument("query", help="Search for local projects")
    connect = commands.add_parser("connect")
    connect.add_argument("path", help="Existing project directory")
    connect.add_argument("--create", action="store_true", help="Create a new board in this directory")
    connect.add_argument("--name", default="", help="Project name, only with --create")
    stage = commands.add_parser("stage", help="Read the current stage or update selected fields with --version")
    stage.add_argument("instance", help="Connected project instance")
    stage.add_argument("--stage", choices=STAGES)
    stage.add_argument("--revenue", choices=REVENUES)
    stage.add_argument("--note", "--stage-note", dest="stage_note")
    stage.add_argument("--version", "--stage-version", type=int, dest="stage_version")
    commands.add_parser("disconnect").add_argument("instance", help="Remove only the registry entry")
    args = parser.parse_args()
    hub = Hub(daily_only=args.daily_only)
    if args.daily_only:
        selected = hub.daily_scope()
        ids = getattr(args, "instance", None)
        if not selected["revision"] or ids and not set(ids if isinstance(ids, list) else [ids]) <= set(selected["instances"]):
            raise Problem("请先核对项目合集中的每日同步名单。")
    if args.command == "decision-checks":
        if args.expect_instance != hub.instance:
            raise Problem("请核对总览实例。")
        change = json.loads(sys.stdin.read(65537)) if args.save else None
        if args.save and not isinstance(change, dict):
            raise Problem("请核对证据记录。")
        emit(decision_check.review(hub,args.instance,change))
    elif args.command == "shelf-review":
        if args.daily_only or args.expect_instance != hub.instance:
            raise Problem("请核对总览实例。项目合集不参加每日复评。")
        if args.save:
            review = shelf_review.update(hub, json.loads(sys.stdin.read(1048577)), curated=True)
            emit(dict(revision=review['revision'], count=len(review['rows'])))
        else:
            emit(shelf_review.inbox(hub))
    elif args.command == "chat-shelf":
        if args.daily_only or args.expect_instance != hub.instance:
            raise Problem("请核对总览实例。对话项目不参加每日同步。")
        if args.save:
            emit(chat_shelf.save(hub, json.loads(sys.stdin.read(1048577))))
        else:
            with hub.registry() as db:
                emit(chat_shelf.read(db))
    elif args.command == "daily-scope":
        if args.expect_instance and args.expect_instance != hub.instance or args.set and not args.expect_instance:
            raise Problem("请核对总览实例。")
        scope = hub.set_daily_scope(json.loads(sys.stdin.read(65537))) if args.set else hub.daily_scope()
        emit(dict(instance=hub.instance, **scope))
    elif args.command == "list":
        projects = hub.projects()
        if args.mine:
            projects = [p for p in projects if p["mine"] or not p["available"]]
        emit(dict(projects=projects))
    elif args.command == "backlog-inbox":
        emit(backlog.inbox(hub, args.instance, args.all))
    elif args.command == "record-backlog":
        emit(backlog.save(hub, args.instance, args.fingerprint, sys.stdin.read()))
    elif args.command.startswith("relay-"):
        emit(relay.run(hub, args))
    elif args.command == "research":
        emit(research.inbox(hub, args.instance, args.all))
    elif args.command == "record-canvas-review":
        from scripts.canvas_review import record
        emit(record(hub, args.instance, args.token, sys.stdin.read(48001)))
    elif args.command == "record-canvas":
        from scripts.decisions import save_canvas_draft
        emit(save_canvas_draft(hub, args.instance, args.fingerprint, sys.stdin.read(16001)))
    elif args.command == "record-research":
        emit(research.save(hub, args.instance, args.fingerprint, sys.stdin.read(48001)))
    elif args.command == "investments":
        emit(investment.inbox(hub, args.instance, args.all))
    elif args.command == "record-investment":
        emit(investment.save(hub, args.instance, args.fingerprint, raw=sys.stdin.read(16001)))
    elif args.command == "evidence":
        emit(evidence.inbox(hub, args.instance))
    elif args.command == "record-evidence":
        emit(evidence.save(hub, args.instance, args.fingerprint, sys.stdin.read(12001)))
    elif args.command == "record-logo":
        emit(hub.record_logo(args.instance, args.file))
    elif args.command == "value":
        from scripts.value import evaluate
        emit(evaluate(hub, args.lang, wait=True, force=args.force))
    elif args.command == "bind-play":
        from scripts.play import install
        build = install(hub, args.instance, args.archive.absolute(), args.scope, args.version)
        result = pulse.synchronize(hub, [args.instance])
        if not any(s["provider"] == "play" and s["state"] != "error"
                   for p in result["projects"] for s in p.get("sources", [])):
            raise Problem("试玩包已保存，请重新检查来源。", code="sync_failed")
        emit(build)
    elif args.command == "history":
        emit(history.status(hub) if args.action == "status" else history.refresh(hub, args.action))
    elif args.command == "sync":
        emit(pulse.synchronize(hub, args.instance, daily=args.daily))
    elif args.command in ("bind-report", "record-report"):
        limit = 65536 if args.command == "record-report" else 16384
        raw = sys.stdin.buffer.read(limit+1)
        if len(raw) > limit:
            raise Problem("报表内容过长。")
        operation = pulse.bind if args.command == "bind-report" else pulse.record
        emit(operation(hub, args.instance, json.loads(raw)))
    elif args.command == "decision-inbox":
        emit(choices.inbox(hub, args.instance))
    elif args.command == "decision-watch":
        emit(owner_review.scan(hub) if args.action == "scan" else owner_review.configure(hub, args.action))
    elif args.command == "prepare-decision":
        emit(choices.prepare(hub, args.instance, args.task, args.version, sys.stdin.read(16001)))
    elif args.command == "attention":
        from scripts.decisions import attention
        emit(attention(hub))
    elif args.command == "today":
        from scripts.daily import today
        plan = today(hub, args.lang)
        emit(plan if args.daily_only else dispatch.decorate(hub, plan))
    elif args.command.startswith("dispatch"):
        emit(dispatch.run(hub, args))
    elif args.command == "discover":
        emit(discover(args.query, hub.projects()))
    elif args.command == "connect":
        if not args.path.strip():
            raise Problem("请明确指定项目目录。", code="invalid_path")
        if args.name and not args.create:
            raise Problem("指定项目名称时请同时使用 --create。", code="invalid_name")
        emit(hub.connect(dict(path=str(Path(args.path).expanduser().absolute()), create=args.create, name=args.name)))
    elif args.command == "stage":
        changes = {key: vars(args)[key] for key in STAGE_DEFAULTS if vars(args)[key] is not None}
        emit(hub.stage(args.instance, changes or None, partial=True))
    else:
        emit(hub.disconnect(args.instance))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Problem as error:
        emit(error.body)
        sys.exit(1)
    except INVALID:
        emit({"error": "请检查总览数据目录和项目库。"})
        sys.exit(1)
