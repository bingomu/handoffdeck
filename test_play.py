"""Playtest builds and counts stay isolated by board. No browser or user files involved."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from http.client import HTTPConnection
import json
import os
from unittest.mock import patch
from urllib.parse import urlsplit
import uuid
from zipfile import ZipFile

from board import Board, Problem
from scripts import play, pulse
from scripts.hub import Hub
from test_board import BoardFixture


class PlayTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a), HANDOFFDECK_QWEN="",
                         HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        self.b.mkdir()
        self.root = self.b.resolve()
        self.uid = self.hub.connect(dict(path=str(self.root), create=True))["instance"]
        self.file = self.root / "test.zip"

    def build(self, *, name="events.js", version="1"):
        with ZipFile(self.file, "w") as archive:
            archive.writestr("index.html", "<html><body>Play</body></html>")
            archive.writestr(name, "window.handoffPlay('start')")
        play.install(self.hub, self.uid, self.file, "match", version)
        pulse.synchronize(self.hub, [self.uid])

    def request(self, url, data=None, origin=None, resource=""):
        parts = urlsplit(url)
        with closing(HTTPConnection(parts.hostname, parts.port, timeout=5)) as client:
            if data is None:
                client.request("GET", parts.path + resource)
            else:
                headers = {"Content-Type": "application/json", "Origin": origin or "http://" + parts.netloc}
                client.request("POST", parts.path + "_event", body=json.dumps(data), headers=headers)
            r = client.getresponse()
            return r.status, r.read()

    def test_no_unbound_access_links_or_traversal(self):
        with self.assertRaises(Problem):
            play.launch(self.hub, dict(instance=self.uid))
        with self.assertRaises(Problem):
            self.build(name="../events.js")
        self.build()
        other = self.root / "second"
        other.mkdir()
        second = self.hub.connect(dict(path=str(other), create=True))
        with self.assertRaises(Problem):
            play.launch(self.hub, dict(instance=self.uid), Board(other, second["instance"]))
        with self.assertRaises(Problem):
            play.launch(self.hub, dict(instance=second["instance"]))
        with self.hub.registry() as db:
            name = play.binding(db, self.uid, str(self.root))[2]
        (self.hub.folder / "playtests" / (name + ".zip")).write_bytes(b"changed")
        with self.assertRaises(Problem):
            play.launch(self.hub, dict(instance=self.uid))

    def test_retry_and_refresh_preserve_counts_and_separate_releases(self):
        self.build()
        summary = self.hub.projects()[0]["pulse"]
        self.assertEqual(summary["sources"][0]["state"], "ready")
        self.assertEqual(summary["signals"], [])
        url = play.launch(self.hub, dict(instance=self.uid))["url"]
        self.addCleanup(self.expire)
        self.assertIn(b"_counter.js", self.request(url)[1])
        self.assertEqual(self.request(url, resource="../projects.sqlite3")[0], 404)
        event = dict(event="start", id=str(uuid.uuid4()), seq=1)
        self.assertEqual(self.request(url, event, "https://other.invalid")[0], 403)
        self.assertEqual(self.request(url, dict(event, user="do not store"))[0], 400)
        self.assertEqual(self.request(url, dict(event, event="sale"))[0], 400)
        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual([204] * 3, list(pool.map(lambda _: self.request(url, event)[0], range(3))))
        for i, kind in enumerate(["finish", "start", "again"], 2):
            self.assertEqual(self.request(url, dict(event, seq=i, event=kind))[0], 204)
        self.build(version="2")
        self.assertEqual(self.request(url, dict(event, seq=5))[0], 409)
        result = self.hub.projects()[0]["pulse"]
        self.assertEqual(result["signals"], [dict(date=str(date.today()), provider="play",
                                                  metrics=dict(start=2, finish=1, again=1))])
        self.assertNotIn(event["id"], json.dumps(result))

    def expire(self):
        with play._LOCK:
            for key, server in play._SERVERS.items():
                if key[0] == self.hub.instance:
                    server.last = 0

    def test_recommendations_are_not_assumed_installs(self):
        for summary, expected in [("独立游戏", "game"), ("macOS App", "app"), ("预告网页", "web"), ("", "unknown")]:
            project = {"profile": {"summary": summary}}
            self.assertEqual(pulse.recommendation(project, self.root), expected)
        result = pulse.synchronize(self.hub)
        self.assertEqual(result["projects"][0]["sources"], [])
        self.assertEqual(result["projects"][0]["recommend"], "unknown")
