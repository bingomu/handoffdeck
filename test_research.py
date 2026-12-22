"""Market studies use temporary hubs, synthetic reports and loopback HTTP only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
import os
from unittest.mock import patch
import uuid

from board import Board, CANVAS_KEYS, Problem
from scripts import decisions, research, value
from scripts.hub import Hub
from test_board import BoardFixture
import test_ideas
from test_value import period


def report(ratings=(9, 8, 6, 7, 5)):
    factors = {key: dict(rating=n, why="依据或估算", refs=refs) for key, n, refs in zip(
        ("size", "demand", "edge", "money", "cost"), ratings, ([1], [2], [2, 3], [3], []))}
    sources = [dict(title="来源", fact="示例", url=f"https://example.org/{i}") for i in range(3)]
    return dict(audience="旅客", thesis="离线旅行手账", test="试用", stop="无人使用", factors=factors, sources=sources)


class ResearchTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a), HANDOFFDECK_QWEN="",
                         HANDOFFDECK_ARCHIFY="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        self.idea = dict(id=str(uuid.uuid4()), name="足迹", idea="离线旅行手账", lang="zh")
        project = self.hub.create_idea(self.idea)
        self.uid = project["instance"]
        self.board = Board(project["path"], self.uid)
        self.key = research.inbox(self.hub)["jobs"][0]["fingerprint"]

    def rows(self):
        return value.evaluate(self.hub)["items"]

    def test_noncanonical_in_progress_task_does_not_hide_idea_or_change_source(self):
        from contextlib import closing
        raw = json.dumps(dict(self.board.add({"title": "Pilot"}), status="doing"))
        with closing(self.board.connect()) as db:
            db.execute("UPDATE items SET task=?", (raw,))
            db.commit()
            self.assertEqual(self.rows()[0]["instance"], self.uid)
            self.assertEqual(self.board.items()[0]["status"], "active")
            self.assertEqual(self.board.show(json.loads(raw)["id"])["status"], "active")
            self.assertEqual(db.execute("SELECT task FROM items").fetchone()[0], raw)

    def test_idea_and_sales_are_independent(self):
        job, = research.inbox(self.hub)["jobs"]
        self.assertEqual((job["brief"], job["status"]), (self.idea["idea"], "pending"))
        self.assertIsNone(self.rows()[0]["market"]["score"])
        research.save(self.hub, self.uid, self.key, json.dumps(report()))
        row, = self.rows()
        self.assertEqual((row["market"]["score"], row["verification"]), (71.5, None))
        self.hub.stage(self.uid, dict(stage="operating", stage_version=1), partial=True)
        self.board.append_periods(dict(instance=self.uid, version=self.board.journey()["version"],
                                       periods=[period(), period(1)], commit=True))
        seller, = self.rows()
        self.assertEqual(seller["market"], row["market"])
        self.assertEqual(seller["verification"], 100)
        research.save(self.hub, self.uid, seller["market"]["fingerprint"], json.dumps(report([0] * 5)))
        revised, = self.rows()
        self.assertEqual((revised["market"]["score"], revised["verification"]), (0, 100))
        self.hub.create_idea(dict(self.idea, id=str(uuid.uuid4()), idea="行程分享"))
        job, = research.inbox(self.hub)["jobs"]
        research.save(self.hub, job["instance"], job["fingerprint"], json.dumps(report()))
        self.assertEqual([r["instance"] for r in self.rows()], [job["instance"], self.uid])

    def test_missing_brief_and_same_name_do_not_inherit_scores(self):
        self.b.mkdir()
        self.hub.connect(dict(path=str(self.b), name=self.idea["name"], create=True))
        twin = self.hub.create_idea(dict(self.idea, id=str(uuid.uuid4())))
        with self.assertRaises(Problem):
            research.save(self.hub, twin["instance"], self.key, json.dumps(report()))
        research.save(self.hub, self.uid, self.key, json.dumps(report([0] * 5)))
        self.assertEqual([r["market"]["status"] for r in self.rows()], ["ready", "pending", "incomplete"])
        remaining, = research.inbox(self.hub)["jobs"]
        self.assertEqual(remaining["instance"], twin["instance"])

    def test_canvas_draft_belongs_to_one_study_and_preserves_manual_entries(self):
        def insights(board):
            return decisions.project_insights(self.hub.folder, board, board.board(), {})

        entries = {key: "调研初稿 " + key for key in CANVAS_KEYS}
        raw = json.dumps(entries)
        manual = dict(text="线下签约", status="verified", evidence="试点合同")
        saved = self.board.update_canvas(dict(version=0, entries={"channels": manual}))
        with self.assertRaises(Problem) as pending:
            decisions.save_canvas_draft(self.hub, self.uid, self.key, raw)
        self.assertEqual(pending.exception.body["code"], "research_conflict")
        research.save(self.hub, self.uid, self.key, json.dumps(report()))
        key = self.rows()[0]["market"]["fingerprint"]
        for bad in ("{", "{}", json.dumps(dict(entries, extra="未知栏")),
                    *(json.dumps(dict(entries, value=v)) for v in (" ", "x" * 401, "a\nb", 42))):
            with self.subTest(raw=bad), self.assertRaises(Problem) as caught:
                decisions.save_canvas_draft(self.hub, self.uid, key, bad)
            self.assertEqual(caught.exception.body["code"], "canvas_invalid")
        self.assertNotIn("canvasDraft", insights(self.board))
        result = decisions.save_canvas_draft(self.hub, self.uid, key, raw)
        self.assertEqual(result, dict(instance=self.uid, count=13))
        self.assertEqual(insights(self.board)["canvasDraft"]["entries"], entries)
        self.assertEqual(self.board.canvas(), saved)

        twin = self.hub.create_idea(dict(self.idea, id=str(uuid.uuid4())))
        job, = research.inbox(self.hub)["jobs"]
        research.save(self.hub, twin["instance"], job["fingerprint"], json.dumps(report()))
        with self.assertRaises(Problem) as mismatch:
            decisions.save_canvas_draft(self.hub, twin["instance"], key, raw)
        self.assertEqual(mismatch.exception.status, 409)
        other = insights(Board(twin["path"], twin["instance"]))
        self.assertEqual(other["market"]["status"], "ready")
        self.assertNotIn("canvasDraft", other)

        research.save(self.hub, self.uid, key, json.dumps(report([0] * 5)))
        refreshed = insights(self.board)
        self.assertEqual(refreshed["market"]["report"], report([0] * 5))
        self.assertNotIn("canvasDraft", refreshed)
        with self.assertRaises(Problem) as stale:
            decisions.save_canvas_draft(self.hub, self.uid, key, raw)
        self.assertEqual(stale.exception.body["code"], "research_conflict")
        self.assertEqual(self.board.canvas(), saved)

    def test_expiry_preserves_report_but_removes_score_and_requeues(self):
        research.save(self.hub, self.uid, self.key, json.dumps(report()))
        market = self.rows()[0]["market"]
        reviewed = date.fromisoformat(market["reviewed"])
        with patch.object(research, "date", wraps=date) as clock:
            clock.today.return_value = reviewed + timedelta(days=29)
            self.assertFalse(research.inbox(self.hub)["jobs"])
            clock.today.return_value += timedelta(days=1)
            job, = research.inbox(self.hub)["jobs"]
            self.assertEqual(job["status"], "expired")
            expired = research.markets(self.hub, self.hub.projects(), clock.today())[self.uid]
            self.assertIsNone(expired["score"])
            self.assertEqual(expired["report"], report())

    def test_only_one_writer_then_human_edit_invalidates_stale_work(self):
        def save(_):
            try:
                return research.save(self.hub, self.uid, self.key, json.dumps(report()))["status"]
            except Problem as exc:
                return exc.body["code"]

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(list(pool.map(save, range(2))), ["ready", "research_conflict"])
        self.board.update_profile(dict(self.board.profile(), draft=True, summary="自动生成草稿"))
        old = self.rows()[0]["market"]
        self.assertEqual(old["status"], "ready")
        self.board.update_profile(dict(self.board.profile(), draft=False, summary="改为团队差旅报销"))
        changed = self.rows()[0]["market"]
        self.assertEqual((changed["status"], changed["score"]), ("changed", None))
        self.assertNotIn("report", changed)
        with self.assertRaises(Problem) as caught:
            research.save(self.hub, self.uid, old["fingerprint"], json.dumps(report()))
        self.assertEqual(caught.exception.status, 409)

    def test_http_can_queue_refresh_but_never_assign_a_score(self):
        research.save(self.hub, self.uid, self.key, json.dumps(report()))
        data = dict(instance=self.uid, fingerprint=self.rows()[0]["market"]["fingerprint"])
        with test_ideas.IdeaTest.service(self) as port:
            for extra in (dict(score=100), dict(report=report()), dict(raw=json.dumps(report()))):
                self.api(port, "POST", "/api/research", dict(data, **extra), 400)
            self.assertFalse(research.inbox(self.hub)["jobs"])
            queued = self.api(port, "POST", "/api/research", data)
            self.assertEqual((queued["status"], queued["score"]), ("queued", 71.5))
        self.assertEqual(research.inbox(self.hub)["jobs"][0]["status"], "queued")
        research.save(self.hub, raw=json.dumps(report([10] * 5)), **data)
        self.assertFalse(research.inbox(self.hub)["jobs"])

    def test_invalid_input_never_persists(self):
        for link in ("http://example.org", "javascript:alert(1)", "https://127.0.0.1/", "https://[::1]/",
                     "https://x.local", "https://user@example.org", "https://example.org/1#duplicate"):
            doc = report()
            doc["sources"][0]["url"] = link
            with self.subTest(url=link), self.assertRaises(Problem):
                research.validate(doc)
        for updates in (dict(rating=True), dict(rating=11), dict(refs=[]), dict(refs=[4]), dict(refs=[1, 1])):
            doc = report()
            doc["factors"]["size"].update(updates)
            with self.subTest(updates=updates), self.assertRaises(Problem):
                research.validate(doc)
        for raw in ("{", "[]", json.dumps(report([8] * 4)), json.dumps(dict(report(), score=100))):
            with self.assertRaises(Problem):
                research.save(self.hub, self.uid, self.key, raw)
        self.assertIsNone(self.rows()[0]["market"]["score"])
