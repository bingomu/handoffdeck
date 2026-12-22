"""Project logos stay in a temporary local registry, separate from work and scoring data."""
import http.client
import os
import struct
import zlib
from contextlib import closing
from unittest.mock import patch

import test_hub
import test_ideas
from board import Board, Problem
from scripts.hub import Hub, LOGO_LIMIT
from test_board import BoardFixture


def png(width=1, height=1, pixel=b"\x80"):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(b"\x00" + pixel)) + chunk(b"IEND", b""))


class LogoTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a), HANDOFFDECK_QWEN="",
                         HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        self.b.mkdir()
        self.uid = self.hub.connect(dict(path=str(self.b.resolve()), create=True))["instance"]
        self.file = self.a / "icon.png"
        self.file.write_bytes(png())

    def test_cli_and_loopback_only_image(self):
        board = Board(self.b)
        before = board.path.read_bytes()
        with test_ideas.IdeaTest.service(self) as port:
            self.assertNotIn("logo", self.api(port, path="/api/projects")["projects"][0])
            result = test_hub.HubTest.script(self, "hub", "record-logo", "--instance", self.uid, "--file", self.file)
            self.assertEqual(result, dict(instance=self.uid, width=1, height=1))
            self.file.unlink()
            url = self.api(port, path="/api/projects")["projects"][0]["logo"]
            self.assertRegex(url, r"^/api/logo/[a-f0-9]{32}\.png$")
            self.assertNotIn("logo", self.hub.projects()[0])
            self.assertNotIn("logo", self.hub.projects(for_today=True, with_logos=True)[0])
            with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=5)) as conn:
                conn.request("GET", url, headers={"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "image"})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers.get_content_type(), "image/png")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(response.read(), png())
            for headers in ({"Origin": "https://other.invalid"}, {"Sec-Fetch-Site": "cross-site"},
                            {"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Dest": "iframe"}):
                self.api(port, path=url, status=403, **headers)
            self.api(port, "POST", url, {"file": str(self.file)}, 404)
            self.api(port, path="/api/logo/../../icon.png", status=404)
            self.api(port, path="/api/logo/" + self.uid + ".png", status=404)
            self.file.write_bytes(png(pixel=b"\x40"))
            self.hub.record_logo(self.uid, self.file)
            self.api(port, path=url, status=404)
            self.assertEqual(before, board.path.read_bytes())

    def test_invalid_png_bounds_and_links_preserve_current_logo(self):
        self.hub.record_logo(self.uid, self.file)
        prior = self.hub.projects(with_logos=True)[0]["logo"]
        for data in (b"<svg/>", b"\x89PNG\r\n\x1a\n", png(0), png(1025), png(height=1025),
                     png()[:-1], png()+b"html", png(pixel=b"x"*50000), b"x"*(LOGO_LIMIT+1)):
            self.file.write_bytes(data)
            with self.assertRaises(Problem):
                self.hub.record_logo(self.uid, self.file)
        self.file.unlink()
        target = self.a / "other.png"
        target.write_bytes(png())
        self.file.symlink_to(target)
        with self.assertRaises(Problem):
            self.hub.record_logo(self.uid, self.file)
        self.assertEqual(prior, self.hub.projects(with_logos=True)[0]["logo"])

    def test_identity_path_and_demo_are_checked_on_read_and_write(self):
        self.hub.record_logo(self.uid, self.file)
        with test_ideas.IdeaTest.service(self) as port:
            url = self.api(port, path="/api/projects")["projects"][0]["logo"]
            original = self.b.resolve()
            moved = original.with_name("moved")
            original.rename(moved)
            Board(original).init("演示", demo=True)
            self.api(port, path=url, status=404)
            self.assertNotIn("logo", self.api(port, path="/api/projects")["projects"][0])
            with self.assertRaises(Problem):
                self.hub.record_logo(self.uid, self.file)
            self.hub.disconnect(self.uid)
            self.api(port, path=url, status=404)
            self.hub.connect(dict(path=str(moved)))
            demo = self.hub.connect(dict(path=str(original)))
            with self.assertRaises(Problem):
                self.hub.record_logo(demo["instance"], self.file)
            self.api(port, path=url, status=404)
            self.assertTrue(all("logo" not in p for p in self.api(port, path="/api/projects")["projects"]))
