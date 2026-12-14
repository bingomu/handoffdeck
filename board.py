#!/usr/bin/env python3
"""HandoffDeck: one local task store for the browser and command line."""
import argparse
import json
import os
import re
import sqlite3
import sys
import uuid
import webbrowser
from contextlib import closing
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"index.html", "board.css", "board.js", "roadmap.js", "roadmap.css",
          "channels.js", "launch-plan.js", "i18n.js"}
MIME = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
MODULES = {"product": "需求与体验", "ui": "界面", "core": "核心功能", "data": "数据",
           "quality": "测试与验收", "release": "交付", "unassigned": "待归类"}
STAGES = {
    "define": dict(order="01", title="确定范围", outcome="约定本次要解决的问题和验收标准", branch="备选需求"),
    "build": dict(order="02", title="实现功能", outcome="让核心操作可以使用", branch="体验改进"),
    "verify": dict(order="03", title="测试验收", outcome="验证实际结果和失败后的恢复", branch="补充测试"),
    "ship": dict(order="04", title="版本交付", outcome="提供可使用、可回退的版本", branch="后续版本"),
}
DEFAULTS = dict(title="", module="unassigned", owner="unassigned", human_step="", status="todo",
                note="", starts="", ends="", priority="", track="unassigned", stage="")
CHOICES = {"module": MODULES, "stage": ("", *STAGES), "track": ("main", "branch", "unassigned"),
           "owner": ("ai", "human", "joint", "unassigned"), "status": ("todo", "active", "later", "done"),
           "priority": ("", "P0", "P1", "P2", "暂缓")}


class Problem(Exception):
    def __init__(self, message, status=400, **fields):
        super().__init__(message)
        self.status = status
        self.body = {"error": message, **fields}


def check(task):
    if any(not isinstance(task[k], str) for k in DEFAULTS):
        raise Problem("待办字段须为文字。")
    for k, choices in CHOICES.items():
        if task[k] not in choices:
            raise Problem(f"请检查 {k} 的取值。")
    task["title"] = task["title"].strip()
    if not 1 <= len(task["title"]) <= 170:
        raise Problem("标题须为 1 至 170 字。")
    if len(task["note"]) > 12000 or len(task["human_step"]) > 400:
        raise Problem("备注最多 12000 字，下一步最多 400 字。")
    if task["owner"] == "joint" and not task["human_step"].strip():
        raise Problem("共同办理需要写明人的下一步。")
    if task["track"] != "unassigned" and not task["stage"]:
        raise Problem("请为主干或分支选择阶段。")
    start, end = task["starts"], task["ends"]
    if start or end:
        try:
            if not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s) for s in (start, end)):
                raise ValueError
            if date.fromisoformat(start) > date.fromisoformat(end):
                raise Problem("结束日期不能早于开始日期。")
        except ValueError:
            raise Problem("起止日期请同时留空或填写 YYYY-MM-DD 日期。") from None
    return task


def demo_items(language="zh"):
    def day(offset):
        return (date.today() + timedelta(days=offset)).isoformat()

    if language == "en":
        return [
            dict(title="Keep journals offline by default", module="product", stage="define",
                 owner="human", track="main", status="done", starts=day(-3), ends=day(-2)),
            dict(title="Save a draft in airplane mode", module="core", stage="build",
                 owner="ai", track="main", status="done", starts=day(-2), ends=day(-1)),
            dict(title="Restore drafts after a restart", module="data", stage="build",
                 owner="ai", track="main", status="active", starts=day(-1), ends=day(1),
                 note="Keep the original photo and the last saved caption."),
            dict(title="Choose a cover photo ratio", module="ui", stage="build", owner="human",
                 human_step="Choose a square or landscape crop.", track="main", priority="P1"),
            dict(title="Verify the offline export", module="quality", stage="verify",
                 owner="joint", track="main", status="active", starts=day(0), ends=day(2),
                 human_step="Open the exported journal on your phone.",
                 note="Include saved walks only. Exclude drafts and deleted entries."),
            dict(title="Write the first-run guide", module="release", stage="ship", owner="ai",
                 track="main", starts=day(3), ends=day(4)),
            dict(title="Show photo locations on a map", module="core", stage="build",
                 owner="ai", track="branch", status="later"),
            dict(title="Export trips in bulk", module="data", stage="ship", owner="joint",
                 track="branch", status="later", human_step="Pick the first file format to support."),
        ]

    return [
        dict(title="确定首版只支持离线记录", module="product", stage="define", owner="human",
             track="main", status="done", starts=day(-2), ends=day(-2), note="暂不做账号和云同步。"),
        dict(title="断网时也能保存文字与照片", module="core", stage="build", owner="ai",
             track="main", status="done", starts=day(-1), ends=day(0)),
        dict(title="重启后恢复未写完的手记", module="data", stage="build", owner="ai",
             track="main", status="active", starts=day(0), ends=day(1), note="在飞行模式下退出应用再打开，核对草稿。"),
        dict(title="选定手记封面的照片比例", module="ui", stage="build", owner="human", track="main",
             human_step="对比横版和方形封面，选出默认比例。", priority="P1"),
        dict(title="在手机上走一遍离线记录流程", module="quality", stage="verify", owner="joint",
             track="main", human_step="开启飞行模式，拍照并保存一篇手记，记录重启后的结果。",
             note="AI 准备样例并核对反馈。", starts=day(2), ends=day(3)),
        dict(title="整理试用包和安装说明", module="release", stage="ship", owner="ai",
             track="main", starts=day(4), ends=day(4)),
        dict(title="按拍摄地点在地图上查看手记", module="core", stage="build", owner="ai",
             track="branch", status="later"),
        dict(title="为长途旅行增加批量导出", module="data", stage="ship", owner="joint",
             track="branch", status="later", human_step="选择首个支持的导出格式。"),
    ]


class Board:
    def __init__(self, project, expect_instance=None):
        root = Path(project).resolve()
        self.folder = root / ".handoffdeck"
        # Reuse a preview database in place. Never split tasks across two stores.
        legacy = root / ".relayboard"
        if legacy.exists() or legacy.is_symlink():
            if self.folder.exists() or self.folder.is_symlink():
                raise Problem("同一项目下存在新旧两个待办目录，请先核对备份和要使用的目录。", 409,
                              code="ambiguous_store")
            self.folder = legacy
        self.path = self.folder / "tasks.sqlite3"
        self.expect_instance = expect_instance

    def init(self, name=None, demo=False, language="zh"):
        if name is None:
            name = ("Field Notes" if language == "en" else "山野手记") if demo else self.folder.parent.name
        name = name.strip()
        if not 1 <= len(name) <= 120:
            raise Problem("项目名称须为 1 至 120 字。")
        try:
            self.folder.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            raise Problem("该目录已有待办库，未覆盖。请选择其他目录或直接打开。") from None
        (self.folder / ".gitignore").write_text("*\n", encoding="utf-8")
        self.path.touch(mode=0o600, exist_ok=False)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE project (name TEXT, demo INTEGER, instance TEXT)")
            db.execute("INSERT INTO project VALUES (?, ?, ?)", (name, int(demo), str(uuid.uuid4())))
            db.execute("CREATE TABLE items (id TEXT PRIMARY KEY, task TEXT NOT NULL)")
            if demo:
                for item in demo_items(language):
                    self.insert(db, item)
        return self.info()

    def connect(self):
        if not self.path.is_file() or self.path.resolve() != self.path:
            raise Problem("未找到本项目的待办库，请先在项目目录运行 init。")
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=5)
        if self.expect_instance is not None:
            try:
                if db.execute("SELECT instance FROM project").fetchone() != (self.expect_instance,):
                    raise Problem("交接任务属于其他项目，请核对工作目录。", 409, code="project_mismatch")
            except Exception:
                db.close()
                raise
        return db

    def info(self):
        with closing(self.connect()) as db:
            name, demo, instance = db.execute("SELECT name, demo, instance FROM project").fetchone()
        return dict(app="handoffdeck", project=name, demo=bool(demo), instance=instance)

    def items(self):
        with closing(self.connect()) as db:
            return [json.loads(row[0]) for row in db.execute("SELECT task FROM items ORDER BY rowid")]

    def board(self):
        return dict(**self.info(), items=self.items(), modules=MODULES, roadmap={"stages": STAGES},
                    handoff_layout=self.handoff_layout())

    def handoff_layout(self):
        # Only send a known layout, never a local path or a shell fragment.
        root = self.folder.parent
        app = WEB.parent
        if root == app / "demo":
            return "demo"
        if app == root:
            return "root"
        if app == root / "tools" / "handoffdeck":
            return "tools"
        if app == root / ".agents" / "skills" / "handoffdeck":
            return "project-skill"
        return "external"

    @staticmethod
    def read(db, key):
        row = db.execute("SELECT task FROM items WHERE id=?", (key,)).fetchone()
        if not row:
            raise Problem("找不到这项待办。", 404)
        return json.loads(row[0])

    def show(self, key):
        with closing(self.connect()) as db:
            return self.read(db, key)

    def insert(self, db, data):
        if data.keys() - DEFAULTS.keys() - {"id"}:
            raise Problem("包含未知字段。")
        key = data.get("id", "U-" + str(uuid.uuid4()))
        if not isinstance(key, str) or not re.fullmatch(r"U-[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}", key, re.ASCII):
            raise Problem("待办编号须为 U- 加 UUID。")
        task = check({**DEFAULTS, **data, "group": "custom", "id": key, "version": 0})
        if "priority" not in data:
            task["priority"] = {"main": "P0", "branch": "P2"}.get(task["track"], "")
        try:
            db.execute("INSERT INTO items VALUES (?, ?)", (key, json.dumps(task)))
        except sqlite3.IntegrityError:
            old = self.read(db, key)
            if task == old:
                return old
            raise Problem("已有同编号的待办，请刷新。", 409, item=old) from None
        return task

    def add(self, data):
        with closing(self.connect()) as db, db:
            return self.insert(db, data)

    def update(self, key, data, append_note=None):
        changes, previous = data.get("changes"), data.get("previous")
        if not isinstance(changes, dict) or (not changes and append_note is None) or changes.keys() - DEFAULTS.keys():
            raise Problem("请提供有效的变更字段。")
        if append_note is not None and not append_note.strip():
            raise Problem("请填写要追加的备注。")
        if "version" in data:
            if type(data["version"]) is not int:
                raise Problem("版本号须为整数。")
        elif not isinstance(previous, dict) or changes.keys() - previous.keys():
            raise Problem("更新时请提供原版本号或字段旧值。")
        with closing(self.connect()) as db, db:
            # Keep the read, stale-write check and update in a single writer transaction.
            db.execute("BEGIN IMMEDIATE")
            old = self.read(db, key)
            if "version" in data:
                stale = data["version"] != old["version"]
            else:
                stale = any(old[k] not in (previous[k], v) for k, v in changes.items())
            if stale:
                raise Problem("待办已更改，请核对最新内容后重试。", 409, code="field_conflict", item=old)
            if append_note is not None:
                changes["note"] = old["note"] + ("\n" if old["note"] else "") + append_note
            task = check({**old, **changes})
            if task != old:
                task["version"] += 1
                db.execute("UPDATE items SET task=? WHERE id=?", (json.dumps(task), key))
            return task


def handler(board):
    # A tab can outlive the process and its port can later serve another project.
    session = str(uuid.uuid4())

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, content, mime="application/json"):
            raw = content if isinstance(content, bytes) else json.dumps(content).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)

        def route(self):
            host = self.headers.get("Host")
            port = self.server.server_port
            if (host not in {f"127.0.0.1:{port}", f"localhost:{port}"}
                    or self.headers.get("Origin") not in (None, "http://" + host)):
                raise Problem("仅支持本机访问。", 403)
            path = urlsplit(self.path).path
            if self.command in ("GET", "HEAD"):
                if path == "/health":
                    return self.send(200, dict(board.info(), session=session))
                if path == "/api/board":
                    return self.send(200, dict(board.board(), session=session))
                name = "index.html" if path == "/" else path[1:]
                file = WEB / name
                if name not in ASSETS or file.resolve() != file or not file.is_file():
                    raise Problem("找不到该资源。", 404)
                return self.send(200, file.read_bytes(), MIME[file.suffix])
            if self.headers.get_all("X-HandoffDeck-Session") != [session]:
                raise Problem("工作台已重启或切换项目，请重新打开对应项目。", 409, code="session_changed")
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 100000 or self.headers.get_content_type() != "application/json":
                raise Problem("请用 JSON 提交待办。")
            data = json.loads(self.rfile.read(size).decode())
            if not isinstance(data, dict):
                raise Problem("请提交 JSON 对象。")
            if self.command == "POST" and path == "/api/items":
                return self.send(201, board.add(data))
            if self.command == "PATCH" and re.fullmatch(r"/api/items/[^/]+", path):
                return self.send(200, board.update(path.split("/")[-1], data))
            raise Problem("找不到该操作。", 404)

        def dispatch(self):
            try:
                self.route()
            except Problem as error:
                self.send(error.status, error.body)
            except (ValueError, RecursionError):
                self.send(400, {"error": "请检查请求格式。"})
            except (sqlite3.Error, OSError):
                self.send(503, {"error": "暂时无法读写，请刷新核对。"})
        do_GET = do_HEAD = do_POST = do_PATCH = dispatch

    return Handler


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description="HandoffDeck（接力板）本地项目工作台")
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="项目目录，默认当前目录")
    parser.add_argument("--expect-instance", help="仅操作交接语指定的项目库")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="创建本地待办库")
    init.add_argument("--name")
    init.add_argument("--demo", action="store_true")
    init.add_argument("--lang", choices=("en", "zh"), default="zh", help="Language of the sample tasks")
    serve = commands.add_parser("serve", help="在本机打开工作台")
    serve.add_argument("--port", type=int, default=0)
    serve.add_argument("--open", action="store_true")
    serve.add_argument("--lang", choices=("en", "zh"), help="Open the board in English or Chinese")
    filters = commands.add_parser("list", help="列出待办").add_mutually_exclusive_group()
    filters.add_argument("--mine", action="store_true", help="本人或共同办理的未完成、未暂缓待办")
    filters.add_argument("--ready", action="store_true", help="AI 办理的待处理及进行中待办")
    commands.add_parser("show", help="查看详情").add_argument("id")
    add = commands.add_parser("add", help="创建待办")
    add.add_argument("title")
    update = commands.add_parser("update", help="按已读版本更新待办")
    update.add_argument("id")
    update.add_argument("--version", required=True, type=int)
    note = update.add_mutually_exclusive_group()
    note.add_argument("--append-note", help="在原备注后另起一行追加记录")
    for command in (add, update):
        for field in DEFAULTS:
            if command is add and field == "title":
                continue
            target = note if command is update and field == "note" else command
            target.add_argument("--" + field.replace("_", "-"), choices=CHOICES.get(field))
    args = parser.parse_args()
    if args.expect_instance is not None and args.command == "init":
        raise Problem("交接任务不能初始化新的待办库。", 409, code="project_mismatch")
    board = Board(args.project, args.expect_instance)
    fields = {k: v for k, v in vars(args).items() if k in DEFAULTS and v is not None}
    if args.command == "init":
        emit(board.init(args.name, args.demo, args.lang))
    elif args.command == "serve":
        info = board.info()
        board.expect_instance = info["instance"]
        if not 0 <= args.port <= 65535:
            raise Problem("端口须在 0 至 65535 之间。")
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler(board)) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            if args.lang:
                url += "?lang=" + args.lang
            emit(dict(**info, url=url))
            if args.open:
                webbrowser.open(url)
            server.serve_forever()
    elif args.command == "show":
        emit(board.show(args.id))
    elif args.command == "add":
        emit(board.add(fields))
    elif args.command == "update":
        emit(board.update(args.id, {"version": args.version, "changes": fields}, args.append_note))
    elif args.command == "list":
        items = board.items()
        if args.mine or args.ready:
            owners = {"human", "joint"} if args.mine else {"ai"}
            items = [t for t in items if t["owner"] in owners and t["status"] in {"todo", "active"}]
        emit(items)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Problem as error:
        emit(error.body)
        sys.exit(1)
    except (OSError, sqlite3.Error) as error:
        emit({"error": str(error)})
        sys.exit(1)
