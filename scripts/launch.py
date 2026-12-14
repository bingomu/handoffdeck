#!/usr/bin/env python3
"""Open or stop a project-specific Relayboard server without trusting saved PIDs."""
import argparse
import hashlib
import http.client
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve()
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPT.parents[1]))
from board import Board, Problem, check, emit, handler

HOST = "127.0.0.1"


def prepare(project, init, expected):
    if not project.is_dir() or project.is_symlink():
        raise Problem("请指定已存在、非符号链接的项目目录。")
    board = Board(project, expected)
    if board.folder.is_symlink():
        raise Problem("不支持链接的待办目录。")
    if not board.folder.exists():
        if not init:
            raise Problem("项目还没有待办库。确认要创建时请加 --init。")
        board.init()
    for path in [board.path, *board.folder.glob("tasks.sqlite3-*"), board.folder / "launcher.json"]:
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
            raise Problem("不支持链接或非普通文件。")
    with closing(board.connect()) as db:
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise Problem("待办库未通过完整性检查，请从备份恢复。")
    info = board.info()
    if str(uuid.UUID(info["instance"])) != info["instance"] or not info["project"]:
        raise Problem("待办库缺少项目信息。")
    for task in board.items():
        check(task)
    return board, info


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
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if (not isinstance(data, dict) or type(data.get("port")) is not int or not 0 < data["port"] < 65536
            or type(data.get("pid")) is not int or data["pid"] < 1 or not data.get("fingerprint")):
        raise Problem("运行记录格式异常，请检查 .relayboard/launcher.json。")
    return data


def serve(board, info, path):
    with ThreadingHTTPServer((HOST, 0), handler(board)) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.15,), daemon=True)
        thread.start()
        try:
            port, pid = server.server_port, os.getpid()
            key = fingerprint(board, info, port, pid)
            if not key:
                raise Problem("启动后未能验证工作台。")
            state = dict(port=port, pid=pid, fingerprint=key)
            # Publish only a complete record. In a race only one worker can claim it.
            with tempfile.NamedTemporaryFile("w", dir=board.folder, delete=False) as tmp:
                json.dump(state, tmp)
            try:
                os.link(tmp.name, path)
            finally:
                os.unlink(tmp.name)
            # Stop cooperatively when this project's record is withdrawn or replaced.
            while read_state(path) == state:
                time.sleep(0.2)
        finally:
            server.shutdown()


def launch(board, info, path, stop):
    def matches(state):
        return state and fingerprint(board, info, state["port"], state["pid"]) == state["fingerprint"]

    state = read_state(path)
    reused = bool(matches(state))
    if stop:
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
    elif not reused:
        if state and read_state(path) == state:
            path.unlink()
        command = [sys.executable, "-I", "-B", str(SCRIPT), "--project", str(board.folder.parent),
                   "--expect-instance", info["instance"], "--worker"]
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


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--project", required=True)
    parser.add_argument("--expect-instance", help="Require a specific existing project instance")
    parser.add_argument("--init", action="store_true", help="Initialize a missing board")
    parser.add_argument("--open", action="store_true", help="Open the verified URL in a browser")
    parser.add_argument("--stop", action="store_true", help="Stop only this project's launcher-managed server")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.project.strip():
        raise Problem("请明确指定项目目录。")
    args.project = Path(args.project)
    if args.stop and (args.init or args.open or args.worker):
        parser.error("--stop cannot be combined with other actions")
    if args.init and args.expect_instance is not None:
        parser.error("--expect-instance requires an existing board")
    try:
        board, info = prepare(args.project, args.init, args.expect_instance)
    except (Problem, sqlite3.OperationalError):
        if not args.init or not (args.project / ".relayboard").is_dir():
            raise
        # Simultaneous first launch: allow the creator to finish its transaction.
        # Retry only the read, never the initialization.
        time.sleep(0.2)
        board, info = prepare(args.project, False, None)
    path = board.folder / "launcher.json"
    if args.worker:
        return serve(board, info, path)
    result = launch(board, info, path, args.stop)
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
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        emit({"error": "请检查项目待办库和运行记录的格式、完整性与权限。"})
        sys.exit(1)
