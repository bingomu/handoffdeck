"""Isolated CLI, HTTP and hub checks for business progress and operating records."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from datetime import date, timedelta
import json
import os
import subprocess
from unittest.mock import patch
import uuid

from board import Board, Problem
from scripts.hub import Hub
from scripts.journey import STEPS
from test_board import BoardFixture


def period(start="2026-10-01", end="2026-10-31", **values):
    record = dict(start=start, end=end, currency="CNY", source="", visitors="", activated="", buyers="0",
                  returning="", gross="", refunds="", marketing="", costs="")
    return dict(record, **values)


class JourneyTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "registry"),
                         HANDOFFDECK_QWEN="", HANDOFFDECK_ARCHIFY="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.board = Board(self.a)
        self.info = self.board.init()
        self.guard = ("--expect-instance", self.info["instance"])

    def test_legacy_board_passive_read_and_guarded_cli_save_preserve_profile_and_notes(self):
        task = self.board.add(dict(title="已交付", status="done", stage="ship"))
        before = self.board.path.read_bytes()
        journey = self.run_cli(*self.guard, "journey")
        self.assertEqual(list(journey["steps"]), list(STEPS))
        self.assertTrue(all(step["state"] == "unknown" for step in journey["steps"].values()))
        self.assertEqual(before, self.board.path.read_bytes())
        profile = self.board.profile()
        profile["business"].update(current="700.00", target="1500", currency="USD")
        profile = self.board.update_profile(profile)
        note = self.board.add_note(dict(body="独立保存"))
        older = period(gross="0.00", marketing="45.40", source="首月")
        newer = period("2026-11-01", "2026-11-01", buyers="", gross="999999999999.99")
        data = dict(journey, draft=True, periods=[older, newer])
        proc = subprocess.run(self.command(*self.guard, "journey", "--set", "-"),
                              input=json.dumps(data), text=True, capture_output=True, timeout=5, check=True)
        saved = json.loads(proc.stdout)
        self.assertEqual(saved, dict(data, version=1, periods=[newer, older]))
        self.assertEqual(self.run_cli(*self.guard, "journey", "--set", json.dumps(saved)), saved)
        stale = self.run_cli(*self.guard, "journey", "--set", json.dumps(data), expect=1)
        self.assertEqual((stale["code"], stale["journey"]), ("journey_conflict", saved))
        self.run_cli("init", project=self.b)
        self.run_cli(*self.guard, "journey", "--set", json.dumps(data), project=self.b, expect=1)
        snapshot = self.board.board()
        self.assertEqual(snapshot["journey"], saved)
        self.assertEqual((snapshot["profile"], snapshot["notes"], snapshot["items"]), (profile, [note], [task]))

    def test_rejects_invalid_steps_and_periods_without_writing(self):
        old = self.board.journey()
        with self.server() as port:
            def invalid(data):
                self.api(port, "PATCH", "/api/journey", data, 400)

            invalid(dict(old, draft=1))
            invalid(dict(old, version=False))
            invalid(dict(old, steps={}))
            for change in (dict(state="done"), dict(owner="joint"), dict(state="proven"), dict(state="blocked"),
                           dict(state="skip", evidence=" "), dict(evidence="a" * 801), dict(action="a" * 171),
                           dict(task_id="U-" + str(uuid.uuid4())), dict(due="2026-02-29"), dict(due="20261001")):
                with self.subTest(step=change):
                    data = deepcopy(old)
                    data["steps"]["validate"].update(change)
                    invalid(data)
            for change in (dict(currency="usd"), dict(source="x"*301), dict(end="2026-09-30"), dict(start=""),
                           dict(buyers=""), dict(buyers=0), dict(activated="-1"), dict(visitors="1.0"),
                           dict(returning="1e3"), dict(gross="1000000000000"), dict(marketing="0.001"),
                           dict(refunds="-1"), dict(costs="NaN"), dict(net="5")):
                with self.subTest(period=change):
                    invalid(dict(old, periods=[period(**change)]))
            overlap = dict(old, periods=[period(), period("2026-10-31", "2026-11-30", currency="USD")])
            self.assertEqual(self.api(port, "PATCH", "/api/journey", overlap, 400)["code"], "journey_overlap")
            self.api(port, "POST", "/api/journey/task", dict(step="pay", version=0), 400)
            self.assertEqual(self.api(port)["journey"], old)
            self.assertEqual(self.board.items(), [])

    def test_large_full_period_history_survives_unicode_and_inclusive_dates(self):
        data = self.board.journey()
        for index in range(121):
            day = (date(2026, 1, 1) + timedelta(days=index)).isoformat()
            data["periods"].append(period(day, day, source="📈"*300))
        with self.server() as port:
            self.api(port, "PATCH", "/api/journey", data, 400)
            data["periods"].pop()
            saved = self.api(port, "PATCH", "/api/journey", data)
            self.assertEqual(saved["periods"], data["periods"][::-1])

    def test_atomic_retry_unlink_and_reassign_without_rewriting_old_task(self):
        data = self.board.journey()
        data["steps"]["validate"].update(state="blocked", evidence="未完成回访", action="整理访谈",
                                         owner="human", due="2027-01-02")
        task_path = "/api/journey/task"
        with self.server() as port:
            self.api(port, "PATCH", "/api/journey", data, 409, session=None)
            saved = self.api(port, "PATCH", "/api/journey", data)
            request = dict(version=saved["version"], step="validate")
            self.api(port, "POST", task_path, request, 409, session="stale")
            self.api(port, "POST", task_path, dict(request, owner="ai"), 400)
            self.api(port, "POST", task_path, dict(request, version=0), 409)
            with patch.object(self.board, "_store", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    self.board.journey_task(request)
            self.assertEqual(self.board.items(), [])
            with ThreadPoolExecutor(3) as pool:
                replies = list(pool.map(lambda _: self.api(port, "POST", task_path, request), range(3)))
            self.assertEqual(replies, [replies[0]] * 3)
            task, linked = replies[0]["item"], replies[0]["journey"]
            self.assertEqual((task["title"], task["owner"], task["ends"]), ("整理访谈", "human", ""))
            self.assertIn("未完成回访", task["note"])
            self.assertIn("2027-01-02", task["note"])
            self.assertEqual(linked["steps"]["validate"]["task_id"], task["id"])
            self.assertEqual(self.api(port, "PATCH", "/api/journey", saved, 409)["journey"], linked)
            linked["steps"]["validate"].update(owner="ai", due="")
            edited = self.api(port, "PATCH", "/api/journey", linked)
            self.assertEqual(edited["steps"]["validate"]["task_id"], task["id"])
            edited["steps"]["validate"]["action"] = "重新邀请体验"
            changed = self.api(port, "PATCH", "/api/journey", edited)
            self.assertEqual(changed["steps"]["validate"]["task_id"], "")
            self.api(port, "POST", task_path, request, 409)
            new = self.api(port, "POST", task_path, dict(request, version=changed["version"]))["item"]
            self.assertEqual((new["owner"], new["title"]), ("ai", "重新邀请体验"))
            self.api(port, "POST", task_path, request, 409)
            self.assertEqual(self.board.items(), [task, new])

    def test_hub_retains_progress_without_inference_and_isolates_unreadable_records(self):
        hub = Hub()
        a = hub.connect(dict(path=str(self.a)))
        other = Board(self.b)
        other.init()
        hub.connect(dict(path=str(self.b)))
        hub.stage(a["instance"], dict(stage="operating", revenue="earning", stage_note="", stage_version=0))
        record = self.board.update_journey(dict(a["journey"], periods=[period(gross="0")]))
        self.assertEqual(hub.projects()[0]["journey"], record)
        self.assertEqual(record["steps"]["pay"]["state"], "unknown")
        with closing(self.board.connect()) as db, db:
            db.execute("UPDATE workspace SET data='{}' WHERE id='journey'")
        with self.assertRaises(Problem):
            self.board.update_journey(record)
        missing, available = hub.projects()
        self.assertFalse(missing["available"])
        self.assertEqual(missing["journey"], {})
        self.assertTrue(available["available"])
        self.assertEqual(available["journey"], other.journey())

    def test_period_api_preview_scope_and_atomic_append(self):
        initial = self.board.journey()
        initial["steps"]["pay"]["action"] = "核对首单"
        saved = self.board.update_journey(dict(initial, periods=[period()]))
        data = dict(version=saved["version"], instance=self.info["instance"], commit=False,
                    periods=[period("2026-11-01", "2026-11-07", visitors="33", gross="0")])
        with self.server() as port:
            def post(body, status=200, **headers):
                return self.api(port, "POST", "/api/periods", body, status, **headers)
            before = self.board.path.read_bytes()
            self.assertEqual(post(data), dict(version=1, added=1, total=2, committed=False))
            post(data, 409, session=None)
            post(data, 403, Origin="https://example.org")
            post(dict(data, instance=str(uuid.uuid4())), 409)
            post(dict(data, commit="false"), 400)
            post(dict(data, version=True), 400)
            post(dict(data, steps={}), 400)
            post(dict(data, commit=True, periods=data["periods"] + [period()]), 400)
            self.assertEqual(before, self.board.path.read_bytes())
            receipt = post(dict(data, commit=True))
            self.assertEqual(receipt, dict(version=2, added=1, total=2, committed=True))
            post(dict(data, commit=True), 409)
            self.assertEqual(self.board.journey(), dict(saved, version=2, periods=data["periods"] + saved["periods"]))

    def test_period_cli_requires_project_guard_and_explicit_commit(self):
        payload = json.dumps(dict(version=0, periods=[period(visitors="32", gross="23.99")]))
        argv = ("periods", "--append", payload)
        self.run_cli(*argv, "--commit", expect=1)
        self.run_cli("--expect-instance", str(uuid.uuid4()), *argv, "--commit", expect=1)
        self.assertFalse(self.run_cli(*self.guard, *argv)["committed"])
        self.assertFalse(self.board.journey()["periods"])
        self.assertTrue(self.run_cli(*self.guard, *argv, "--commit")["committed"])
        self.run_cli(*self.guard, *argv, "--commit", expect=1)
        self.assertEqual(self.board.journey()["periods"][0]["gross"], "23.99")

    def test_ai_map_is_only_for_headers_and_cannot_modify_the_board(self):
        from scripts.assist import map_headers
        headers = ["周期起日", "截止日期", "结算货币", "独立访客数"]
        data = {"headers": headers}
        with self.server() as port:
            before = self.board.path.read_bytes()
            self.api(port, "POST", "/api/periods/map", dict(data, periods=[period()]), 400)
            self.api(port, "POST", "/api/periods/map", data, 503)
            self.assertEqual(self.board.path.read_bytes(), before)
        with patch("scripts.assist._settings", return_value=("local", "model")), patch("scripts.assist.subprocess.run") as run:
            run.return_value.stdout = b'["start","end","currency","visitors"]'
            self.assertEqual(map_headers(data, None)["keys"], ["start", "end", "currency", "visitors"])
            self.assertIn("--offline", run.call_args.args[0])
            self.assertNotIn("周期起日", str(run.call_args.args))
            for output in (b'["start"]', b'["start","end","currency","typo"]'):
                run.return_value.stdout = output
                with self.assertRaises(Problem):
                    map_headers(data, None)
