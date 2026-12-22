#!/usr/bin/env python3
"""Open or stop a project or the local HandoffDeck hub without trusting saved PIDs."""
import argparse
import hashlib
import http.client
import json
import os
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from contextlib import closing
from pathlib import Path

SCRIPT = Path(__file__).resolve()
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPT.parents[1]))
from board import Board, Problem, WorkspaceServer, check, emit, handler

HOST = "127.0.0.1"


def check_file(path):
    # A SQLite journal can disappear between listing the folder and inspecting it.
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
        raise Problem("不支持链接或非普通文件。")


def project_board(project, expected, init=False, *, create=False, name=None):
    if not project.is_dir() or project.is_symlink():
        raise Problem("请指定已存在、非符号链接的项目目录。")
    board = Board(project, expected)
    if board.folder.is_symlink():
        raise Problem("不支持链接的待办目录。")
    if create and board.folder.exists():
        raise Problem("目录已有项目库，请选择接入已有项目。", 409, code="board_exists")
    if not board.folder.exists():
        if not (create or init):
            raise Problem("目录中没有接力板，请先创建。", code="missing_board")
        board.init(name)
    for path in [board.path, *board.folder.glob("tasks.sqlite3-*"), board.folder / "launcher.json",
                 board.folder / "launcher-v2.json"]:
        check_file(path)
    return board


def prepare(project, init, expected):
    board = project_board(project, expected, init)
    with closing(board.connect()) as db:
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise Problem("待办库未通过完整性检查，请从备份恢复。")
    snapshot = checked_snapshot(board)
    return board, {k: snapshot[k] for k in ("app", "instance", "project", "demo")}


def checked_snapshot(board, *, for_decisions=False):
    snapshot = board.board(for_decisions=True) if for_decisions else board.board()
    if (str(uuid.UUID(snapshot["instance"])) != snapshot["instance"]
            or not isinstance(snapshot["project"], str) or not snapshot["project"].strip()):
        raise Problem("待办库缺少项目信息。")
    for task in snapshot["items"]:
        check(task)
        if not isinstance(task["id"], str) or not task["id"]:
            raise Problem("待办库缺少待办编号。")
    return snapshot


def fingerprint(board, info, port, pid):
    # Connect directly to loopback. Never follow redirects, proxies or stored URLs.
    try:
        with closing(http.client.HTTPConnection(HOST, port, timeout=1)) as conn:
            conn.request("GET", "/health")
            response = conn.getresponse()
            if response.status != 200:
                return None
            health = json.loads(response.read(4096))
        if (isinstance(health, dict) and health.get("app") == info["app"]
                and health.get("instance") == info["instance"] and health.get("session")):
            data = (str(board.folder), port, pid, health["session"])
            return hashlib.sha256(json.dumps(data).encode()).hexdigest()
    except (socket.timeout, TimeoutError):
        raise Problem("工作台健康检查超时，请稍后重试。") from None
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        pass
    return None


def read_state(path):
    if path.is_symlink():
        raise Problem("运行记录不能是链接。")
    try:
        with path.open("rb") as file:
            data = json.loads(file.read(4096))
    except FileNotFoundError:
        return None
    if (not isinstance(data, dict) or type(data.get("port")) is not int or not 0 < data["port"] < 65536
            or type(data.get("pid")) is not int or data["pid"] < 1 or not data.get("fingerprint")):
        raise Problem("运行记录格式异常，请检查待办库目录下的 launcher.json。")
    return data


def state_path(board):
    path = board.folder / "launcher.json"
    # A v0.1 worker watches its own lease. Do not stop it or route a new UI to its old API.
    alternate = board.folder / "launcher-v2.json"
    if alternate.exists() or alternate.is_symlink():
        return alternate
    state = read_state(path)
    return alternate if state and "workspace" not in state else path


def serve(board, info, path, previous_port=0):
    hub = info["app"] == "handoffdeck-hub"
    endpoint = handler(board, hub=hub)
    try:
        server = WorkspaceServer((HOST, previous_port), endpoint)
    except OSError:
        if not previous_port:
            raise
        server = WorkspaceServer((HOST, 0), endpoint)
    with server:
        thread = threading.Thread(target=server.serve_forever, args=(0.15,), daemon=True)
        thread.start()
        monitor = reviewer = None
        try:
            port, pid = server.server_port, os.getpid()
            key = fingerprint(board, info, port, pid)
            if not key:
                raise Problem("启动后未能验证工作台。")
            state = dict(port=port, pid=pid, fingerprint=key, workspace=64)
            # Publish only a complete record. In a race only one worker can claim it.
            with tempfile.NamedTemporaryFile("w", dir=board.folder, delete=False) as tmp:
                json.dump(state, tmp)
            try:
                os.link(tmp.name, path)
            finally:
                os.unlink(tmp.name)
            if hub:
                from scripts import relay
                from scripts.pulse import background_sync
                monitor = relay.Monitor(board)
                monitor.start()
                from scripts import owner_review
                reviewer = threading.Thread(target=owner_review.watch, args=(board, monitor.cancel), daemon=True)
                reviewer.start()
                threading.Thread(target=background_sync, args=(board,), daemon=True).start()
            # Stop cooperatively when this project's record is withdrawn or replaced.
            while read_state(path) == state:
                time.sleep(0.2)
        finally:
            if monitor:
                monitor.stop()
            if reviewer and reviewer.is_alive():
                reviewer.join(timeout=2)
            server.shutdown()


def launch(board, info, stop=False):
    path = state_path(board)

    def matches(state):
        return state and fingerprint(board, info, state["port"], state["pid"]) == state["fingerprint"]

    state = read_state(path)
    reused = bool(matches(state))
    # Only retire a verified older worker for this exact project or hub.
    upgrade = reused and state.get("workspace") in range(2, 64)
    if stop or upgrade:
        if not reused:
            return dict(**info, stopped=False)
        if read_state(path) != state:
            raise Problem("运行记录已变化，请重试。")
        path.unlink()
        deadline = time.monotonic() + 5
        while matches(state):
            if time.monotonic() >= deadline:
                raise Problem("尚未确认工作台已停止。")
            time.sleep(0.05)
    if not stop and (not reused or upgrade):
        if state and not upgrade and read_state(path) == state:
            path.unlink()
        target = ["--hub"] if info["app"] == "handoffdeck-hub" else ["--project", str(board.folder.parent)]
        command = [sys.executable, "-I", "-B", str(SCRIPT), *target,
                   "--expect-instance", info["instance"], "--worker"]
        if upgrade:
            command.extend(["--previous-port", str(state["port"])])
        child = subprocess.Popen(command, cwd=SCRIPT.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.monotonic() + 8
        while True:
            state = read_state(path)
            if matches(state):
                reused = state["pid"] != child.pid
                break
            if child.poll() is not None or time.monotonic() >= deadline:
                raise Problem("无法启动或验证本项目工作台。")
            time.sleep(0.05)
    return dict(**info, url=f"http://{HOST}:{state['port']}/", pid=state["pid"], reused=reused, stopped=stop)


def open_hub(board):
    from scripts.hub import Hub
    board, info = prepare(board.folder.parent, False, board.expect_instance)
    hub = Hub()
    if not info["demo"]:
        hub.remember(board, info)
    return dict(url=launch(hub, hub.info())["url"])


def main():
    from scripts.hub import Hub
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--project", help="Open one project directory")
    target.add_argument("--hub", action="store_true", help="Open the multi-project hub")
    parser.add_argument("--expect-instance", help="Require a specific existing project instance")
    parser.add_argument("--init", action="store_true", help="Initialize a missing board")
    parser.add_argument("--open", action="store_true", help="Open the verified URL in a browser")
    parser.add_argument("--lang", choices=("en", "zh"), help="Interface language for the returned address")
    parser.add_argument("--stop", action="store_true", help="Stop only the selected launcher-managed server")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--previous-port", type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.previous_port and (not args.worker or not 0 < args.previous_port < 65536):
        parser.error("previous port is only for a worker")
    if args.stop and (args.init or args.open or args.worker):
        parser.error("--stop cannot be combined with other actions")
    if args.init and args.expect_instance is not None:
        parser.error("--expect-instance requires an existing board")
    if args.hub:
        if args.init:
            parser.error("--init requires --project")
        board = Hub()
        info = board.info()
        if args.expect_instance is not None and args.expect_instance != info["instance"]:
            raise Problem("总览数据库已更换，请重新打开。", 409, code="project_mismatch")
    else:
        if not args.project.strip():
            raise Problem("请明确指定项目目录。")
        project = Path(args.project)
        try:
            board, info = prepare(project, args.init, args.expect_instance)
        except (Problem, sqlite3.OperationalError):
            if not args.init or not Board(project).folder.is_dir():
                raise
            # Simultaneous first launch: retry only the read, never the initialization.
            time.sleep(0.2)
            board, info = prepare(project, False, None)
    if args.worker:
        return serve(board, info, state_path(board), args.previous_port)
    result = launch(board, info, args.stop)
    if not args.stop and not args.hub and not info["demo"]:
        try:
            Hub().remember(board, info)
        except (Problem, sqlite3.Error, OSError, ValueError, RuntimeError):
            result["hub_warning"] = "项目已打开，未能接入总览，请检查项目路径和总览数据库。"
    if args.lang and not args.stop:
        result["url"] += "?lang=" + args.lang
    if args.open:
        result["opened"] = webbrowser.open(result["url"])
    emit(result)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Problem as error:
        emit(error.body)
        sys.exit(1)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        emit({"error": "请检查项目待办库和运行记录的格式、完整性与权限。"})
        sys.exit(1)
