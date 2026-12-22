"""Integration tests with private projects, private registry and loopback-only workers."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from board import Board
from scripts.launch import fingerprint
from test_board import BoardFixture

SCRIPTS = Path(__file__).resolve().parent / "scripts"
PROJECTS = "/api/projects"


class HubTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.home = self.a.parent / "总览"
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.home),
                         HANDOFFDECK_SEARCH_ROOTS=str(self.a.parent), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)

    def script(self, name, *args, expect=0):
        proc = subprocess.run([sys.executable, "-B", str(SCRIPTS / (name + ".py")), *args],
                              capture_output=True, timeout=12, cwd=self.a.parent)
        self.assertEqual(proc.returncode, expect, proc.stdout + proc.stderr)
        self.assertNotIn(b"session", proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def launch(self, *args):
        info = self.script("launch", *args)
        self.addCleanup(self.script, "launch", *args, "--expect-instance", info["instance"], "--stop")
        port = urlsplit(info["url"]).port
        self.sessions[port] = self.api(port, path="/health")["session"]
        return port

    def test_development_requires_origin_and_session_and_cannot_run_while_disabled(self):
        port = self.launch("--hub")
        route = "/api/development"
        origin = f"http://127.0.0.1:{port}"
        self.api(port, "POST", route, dict(action="list"), 403)
        self.api(port, "POST", route, dict(action="list"), 403, Origin=origin,
                 **{"Sec-Fetch-Site": "cross-site"})
        listing = self.api(port, "POST", route, dict(action="list"), Origin=origin)
        self.assertFalse(listing["online"])
        self.assertFalse(listing["jobs"])
        self.api(port, "POST", route, dict(action="start", items=[], token="", instance=""),
                 409, Origin=origin)

    def test_project_launcher_aggregation_and_read_only_cli(self):
        info = self.run_cli("init", "--name", "同名")
        self.run_cli("init", "--name", "同名", project=self.b)
        self.assertFalse(self.home.exists())
        with ThreadPoolExecutor(2) as pool:
            # Both processes create/use the same registry, even across simultaneous first launches.
            workers = list(pool.map(lambda p: self.script("launch", "--project", p), [self.a, self.b]))
        for project in (self.a, self.b):
            self.addCleanup(self.script, "launch", "--project", project, "--stop")
        self.assertFalse(any("hub_warning" in result for result in workers))
        port = self.launch("--hub")
        self.assertEqual(len(self.api(port, path=PROJECTS)["projects"]), 2)
        self.assertEqual(self.script("hub", "list", "--mine"), {"projects": []})
        first = self.run_cli("add", "确认", "--owner", "joint", "--human-step", "验收",
                             "--note", "private-note-body", "--status", "active")
        self.run_cli("add", "AI", "--owner", "ai")
        self.run_cli("add", "以后", "--owner", "human", "--status", "later")
        self.run_cli("add", "已完成", "--owner", "human", "--status", "done")
        board = Board(self.a)
        profile = board.update_profile(dict(board.profile(), summary="记录"))
        board.add_note(dict(body="private-note-body"))
        archived = board.add_note(dict(body="归档"))
        board.update_note(archived["id"], dict(version=0, changes=dict(archived=True)))
        response = self.api(port, path=PROJECTS)
        self.assertEqual(response["session"], self.sessions[port])
        self.assertNotIn("private-note-body", json.dumps(response))
        a, = self.script("hub", "list", "--mine")["projects"]
        self.assertIn(a, response["projects"])
        self.assertEqual(a["instance"], info["instance"])
        self.assertEqual(a["profile"], profile)
        self.assertEqual((a["ready"], a["notes"]), (1, 1))
        self.assertEqual(a["counts"], dict(todo=1, active=1, later=1, done=1))
        self.assertEqual(a["mine"], [{k: first[k] for k in ("id", "title", "human_step", "status", "priority", "owner", "ends")}])
        self.assertEqual([row["title"] for row in a["ai"]], ["AI"])

    def test_create_open_and_remove_validate_session_and_preserve_project(self):
        port = self.launch("--hub")
        self.api(port, path="/api/board", status=404)
        self.api(port, path="/projects.sqlite3", status=404)
        self.api(port, path=PROJECTS, status=403, Host="foreign.invalid")
        create = dict(path=str(self.a), name="手记", create=True)
        self.api(port, "POST", PROJECTS, create, 403, Origin="https://foreign.invalid")
        for session in (None, "stale"):
            self.api(port, "POST", PROJECTS, create, 409, session=session)
        self.assertEqual(self.api(port, "POST", PROJECTS, create, 400)["code"], "invalid_path")
        self.assertFalse(self.a.exists())
        self.a.mkdir()
        for invalid in ("", ".", 1, [], "bad\0path"):
            self.assertEqual(self.api(port, "POST", PROJECTS, dict(create, path=invalid), 400)["code"], "invalid_path")
        existing = dict(path=str(self.a))
        self.assertEqual(self.api(port, "POST", PROJECTS, existing, 400)["code"], "missing_board")
        self.assertFalse(list(self.a.iterdir()))
        record = self.api(port, "POST", PROJECTS, create, 201)
        self.assertEqual(record["project"], "手记")
        self.assertEqual(self.api(port, "POST", PROJECTS, existing, 201), record)
        self.api(port, "POST", PROJECTS, create, 409)
        identity = record["instance"]
        base = PROJECTS + "/" + identity
        self.addCleanup(self.script, "launch", "--project", self.a, "--expect-instance", identity, "--stop")
        url = urlsplit(self.api(port, "POST", base + "/open", {})["url"])
        self.assertEqual(url.hostname, "127.0.0.1")
        self.assertEqual(url.query, "instance=" + identity)
        self.assertEqual(self.api(url.port)["instance"], identity)
        self.api(url.port, path=PROJECTS, status=404)
        self.api(url.port, path="/hub.js", status=404)
        self.api(url.port, "POST", "/api/items", {"title": "跨项目"}, 409, session=self.sessions[port])
        self.run_cli("add", "保留")
        before = Board(self.a).path.read_bytes()
        self.api(port, "POST", base + "/remove", {}, 409, session="stale")
        self.assertTrue(self.api(port, "POST", base + "/remove", {})["removed"])
        self.assertEqual(self.api(port, path=PROJECTS)["projects"], [])
        self.api(port, "POST", base + "/open", {}, 404)
        self.assertEqual(Board(self.a).path.read_bytes(), before)
        self.assertEqual(self.api(url.port)["items"][0]["title"], "保留")

    def test_missing_replaced_copied_and_corrupt_boards(self):
        info = self.run_cli("init")
        other = self.run_cli("init", "--name", "other", project=self.b)
        self.script("hub", "connect", self.a)
        self.script("hub", "connect", self.b)
        port = self.launch("--hub")
        original = self.a.parent / "original"
        copy = self.a.parent / "copy"
        shutil.copytree(self.a, copy)
        self.assertEqual(self.script("hub", "connect", copy, expect=1)["code"], "duplicate_instance")
        self.a.rename(original)
        self.assertFalse(self.api(port, path=PROJECTS)["projects"][0]["available"])
        self.assertFalse(self.a.exists())
        self.run_cli("init", "--name", "replacement")
        self.assertEqual(self.script("hub", "connect", self.a, expect=1)["code"], "path_conflict")
        self.api(port, "POST", PROJECTS + "/" + info["instance"] + "/open", {}, 409)
        self.assertFalse((self.a / ".handoffdeck/launcher.json").exists())
        def check_unavailable():
            a, b = self.api(port, path=PROJECTS)["projects"]
            self.assertFalse(a["available"])
            self.assertEqual(a["project"], info["project"])
            self.assertEqual(b["instance"], other["instance"])
            self.assertTrue(b["available"])
        check_unavailable()
        Board(self.a).path.write_bytes(b"corrupt")
        check_unavailable()
        self.script("hub", "disconnect", info["instance"])
        self.assertEqual(self.script("hub", "connect", original)["instance"], info["instance"])

    def test_project_bridge_and_no_automatic_demo_enrollment(self):
        info = self.run_cli("init")
        self.run_cli("init", "--demo", project=self.b)
        self.launch("--project", self.b)
        self.assertFalse(self.home.exists())
        with self.server() as port:
            self.api(port, "POST", "/api/hub", {}, 409, session=None)
            self.assertFalse(self.home.exists())
            bridge = self.api(port, "POST", "/api/hub", {})
            hub = self.launch("--hub")
            self.assertEqual(urlsplit(bridge["url"]).port, hub)
            project, = self.api(hub, path=PROJECTS)["projects"]
            self.assertEqual(project["instance"], info["instance"])

    def test_discovery_from_cli_and_web_only_suggests_candidates(self):
        folder = self.a.parent / "访谈笔记"
        folder.mkdir()
        (folder / "README.md").write_text("# 访谈笔记", encoding="utf-8")
        query = "帮我接入 访谈笔记"
        port = self.launch("--hub")
        self.api(port, "POST", "/api/discover", dict(query=query), 409, session=None)
        result = self.api(port, "POST", "/api/discover", dict(query=query))
        self.assertEqual(result, self.script("hub", "discover", query))
        self.assertFalse(self.api(port, path=PROJECTS)["local_ai"])
        self.api(port, "POST", "/api/assist", dict(query=query), 409, session=None)
        self.assertEqual(self.api(port, "POST", "/api/assist", dict(query=query)),
                         dict(result, engine="local", recognized=[]))
        candidate, = result["candidates"]
        self.assertEqual(candidate["path"], str(folder.resolve()))
        self.assertFalse(candidate["connected"])
        self.assertFalse(candidate["has_board"])
        self.assertEqual(self.api(port, path=PROJECTS)["projects"], [])
        self.assertEqual(list(folder.iterdir()), [folder / "README.md"])
        self.script("hub", "connect", folder, "--create")
        found, = self.api(port, "POST", "/api/discover", dict(query=query))["candidates"]
        self.assertTrue(found["connected"])
        self.assertTrue(found["has_board"])

    def test_stage_upgrade_and_reconnection_follow_instance_not_name_or_path(self):
        info = self.run_cli("init", "--name", "同名")
        before = Board(self.a).path.read_bytes()
        self.home.mkdir()
        # Pre-stage registry fixture, created before starting the current launcher.
        with closing(sqlite3.connect(self.home / "projects.sqlite3")) as db, db:
            db.execute("CREATE TABLE projects (instance TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, "
                       "name TEXT NOT NULL, demo INTEGER NOT NULL)")
            db.execute("INSERT INTO projects VALUES (?, ?, ?, 0)",
                       (info["instance"], str(self.a.resolve()), info["project"]))
        port = self.launch("--hub")
        identity = info["instance"]
        endpoint = PROJECTS + "/" + identity + "/stage"
        original = dict(stage="unknown", revenue="unknown", stage_note="", stage_version=0)
        project, = self.api(port, path=PROJECTS)["projects"]
        self.assertEqual({k: project[k] for k in original}, original)
        self.assertEqual(self.script("hub", "stage", identity), dict(instance=identity, **original))
        data = dict(original, stage="released", revenue="none", stage_note="等第一笔收入")
        saved = self.api(port, "POST", endpoint, data)
        self.assertEqual(saved, dict(data, instance=identity, stage_version=1))
        self.assertEqual(self.api(port, "POST", endpoint, dict(data, stage_version=1)), saved)
        self.assertEqual(Board(self.a).path.read_bytes(), before)
        self.a.rename(self.b)
        updated = self.script("hub", "stage", identity, "--version", "1", "--revenue", "earning")
        self.assertEqual(updated, dict(saved, stage_version=2, revenue="earning"))
        missing, = self.api(port, path=PROJECTS)["projects"]
        self.assertFalse(missing["available"])
        self.assertEqual({k: missing[k] for k in updated}, updated)
        self.script("hub", "disconnect", identity)
        self.assertEqual(self.api(port, "POST", endpoint, data, 404)["code"], "not_connected")
        self.a.mkdir()
        fresh = self.script("hub", "connect", self.a, "--create", "--name", "同名")
        self.assertEqual(fresh["project"], info["project"])
        self.assertNotEqual(fresh["instance"], identity)
        self.assertEqual({k: fresh[k] for k in original}, original)
        restored = self.script("hub", "connect", self.b)
        self.assertEqual({k: restored[k] for k in updated}, updated)
        self.assertEqual(Board(self.b).path.read_bytes(), before)

    def test_stage_accepts_only_matching_versions_and_valid_fields(self):
        port = self.launch("--hub")
        self.a.mkdir()
        identity = self.script("hub", "connect", self.a, "--create")["instance"]
        endpoint = PROJECTS + "/" + identity + "/stage"
        data = dict(stage="development", revenue="unknown", stage_note="验" * 500, stage_version=0)
        self.api(port, "POST", endpoint, data, 409, session=None)
        self.api(port, "POST", endpoint, data, 403, Origin="https://foreign.invalid")
        for bad in [dict(stage="invalid"), dict(revenue="yes"), dict(stage_note="验" * 501),
                    dict(stage_note=None), dict(stage_version=False), dict(stage_version=-1), dict(extra="")]:
            self.assertEqual(self.api(port, "POST", endpoint, dict(data, **bad), 400)["code"], "invalid_stage")
        self.api(port, "POST", endpoint, {"stage": "ready"}, 400)
        cli = ("hub", "stage", identity)
        self.assertEqual(self.script(*cli, "--stage", "planning", expect=1)["code"], "invalid_stage")
        saved = self.api(port, "POST", endpoint, data)
        self.assertEqual(saved["stage_version"], 1)
        stale = self.script(*cli, "--version", "0", "--note", "过期", expect=1)
        self.assertEqual(stale["code"], "stage_conflict")
        self.assertEqual(stale["current"], saved)
        self.assertEqual(self.api(port, "POST", endpoint, dict(data, stage="paused"), 409), stale)
        self.assertEqual(self.script(*cli), saved)

    def test_legacy_worker_keeps_its_lease_and_gets_no_new_project_requests(self):
        info = self.run_cli("init")
        with self.server() as legacy:
            board = Board(self.a)
            key = fingerprint(board, info, legacy, 123)
            lease = board.folder / "launcher.json"
            previous = json.dumps(dict(port=legacy, pid=123, fingerprint=key))
            lease.write_text(previous)
            current = self.launch("--project", self.a)
            self.assertNotEqual(current, legacy)
            self.assertEqual(urlsplit(self.script("launch", "--project", self.a)["url"]).port, current)
            self.assertTrue(self.script("launch", "--project", self.a, "--stop")["stopped"])
            self.assertEqual(lease.read_text(), previous)
            self.assertEqual(self.api(legacy)["instance"], info["instance"])
