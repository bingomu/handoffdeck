"""Disposable project boards only. Never start a model, spend quota or notify the desktop."""
import json
import os
import subprocess
import sys
import time
from unittest.mock import patch

from board import Board, Problem
from scripts import backlog, codex_runner as runner, development as dev, dispatch, relay
from scripts.hub import Hub
from test_board import BoardFixture


def result(verdict="pass", feedback=""):
    return dict(verdict=verdict, feedback=feedback, summary="折叠后焦点保持在按钮上", tests="unittest · 1 OK")


class QueueTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.patch(patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "index"),
                              HANDOFFDECK_QWEN="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1"))
        self.notify = self.patch(patch("scripts.relay._notice"))
        self.run_task = self.patch(patch.object(runner, "run", return_value=result()))
        self.ready = dict(state="ready", reset=0, note="ok")
        self.quota = self.patch(patch.object(runner, "quota", return_value=self.ready))
        self.hub = Hub()
        self.board, self.uid = self.connect(self.a)
        self.mon = relay.Monitor(self.hub)
        self.worker = self.mon.developer
        self.mon._health()

    def patch(self, p):
        value = p.start()
        self.addCleanup(p.stop)
        return value

    def connect(self, root):
        board = Board(root)
        uid = board.init()["instance"]
        (root / "example.py").write_text("x = 0\n")
        self.hub.connect(dict(path=str(root)))
        relay.enable(self.hub, [uid])
        return board, uid

    def api(self, action="list", **params):
        return dev.route(self.hub, dict(action=action, **params), "local")

    def items(self):
        return {j["title"]: j for j in self.api()["jobs"]}

    def batch(self, *tasks, uid=None):
        project = next(p for p in self.api()["projects"] if p["instance"] == (uid or self.uid))
        return dict(instance=project["instance"], token=project["token"], items=[
            dict(id=t["id"], version=t["version"], criteria="焦点应保持在折叠按钮上") for t in tasks])

    def add(self, title="修复折叠焦点", board=None, **params):
        return (board or self.board).add(dict({"title": title, "owner": "ai"}, **params))

    def test_only_ticked_current_tasks_in_exact_project_once(self):
        yes = self.add()
        self.add("收款方案", owner="human")
        self.add("修复区域", status="active")
        self.add("修改草稿", priority="暂缓")
        self.add("测试面板", note="先别执行")
        self.add("部署到云")
        self.add("在 Windows 环境验证安装")
        self.assertEqual({x["reason"] for x in self.api()["projects"][0]["excluded"]},
                         {"approval", "device", "waiting", "busy", "deferred"})
        self.assertEqual([t["id"] for t in self.api()["projects"][0]["tasks"]], [yes["id"]])
        req = self.batch(yes)
        for bad in (dict(items=[]), dict(token="fake"), dict(items=req["items"]*2),
                    dict(items=[dict(title="使用付费 API", criteria="测试")])):
            with self.assertRaises(Problem):
                self.api("start", **dict(req, **bad))
        self.assertFalse(self.worker.tick())
        self.assertFalse(self.api()["jobs"])
        self.run_task.assert_not_called()
        self.add("整理文档")
        with self.assertRaises(Problem):
            self.api("start", **req)
        req = self.batch(yes)
        with self.assertRaises(Problem):
            dev.route(self.hub, dict(action="start", **req), "different-session")
        self.api("start", **req)
        with self.assertRaises(Problem):
            self.api("start", **req)
        self.assertEqual(len(self.items()), 1)
        self.assertFalse(any(i["key"] == yes["id"] for group in dispatch.work(self.hub)["jobs"]
                             for i in group["items"]))

    def test_reject_fix_review_apply_then_next_using_real_fixture_tests(self):
        first, second, other = self.add(), self.add("实现第二步"), self.add("不在范围内")
        (self.a / "test_case.py").write_text("import unittest, example\nclass T(unittest.TestCase):\n"
                                             "    def test_value(self): self.assertGreater(example.x, 0)\n")
        self.api("start", **self.batch(first, second))
        seen = []

        def execute(folder, role, task, *, previous, cancel):
            title = json.loads(task)["title"]
            self.assertFalse(cancel.is_set())
            seen.append((title, role))
            self.assertEqual((self.a / "example.py").read_text(), "x = 0\n" if len(seen) <= 4 else "x = 2\n")
            if len(seen) == 3:
                self.assertIn("只处理了一半", previous)
            if len(seen) == 5:
                self.assertEqual(self.board.show(first["id"])["status"], "done")
            self.assertNotEqual(folder, self.a)
            if role == "develop":
                (folder / "example.py").write_text(f"x = {len(seen)//2+1}\n")
            else:
                self.assertIn("example.py", json.loads(previous)["diff"])
            test = subprocess.run([sys.executable, "-I", "-B", "-m", "unittest", "discover"],
                                  cwd=folder, capture_output=True, timeout=10)
            self.assertEqual(test.returncode, 0, test.stderr)
            self.assertIn(b"Ran 1 test", test.stderr)
            return result("fix", "只处理了一半") if len(seen) == 2 else result()

        self.run_task.side_effect = execute
        for i in range(8):
            self.assertTrue(self.worker.tick(), self.items())
        self.assertFalse(self.worker.tick())
        self.assertEqual([role for _, role in seen], ["develop", "review"]*3)
        self.assertEqual([title for title, _ in seen], [first["title"]]*4+[second["title"]]*2)
        jobs = self.items()
        self.assertEqual(jobs[first["title"]]["attempt"], 2)
        self.assertEqual(jobs[second["title"]]["state"], "done")
        self.assertEqual(jobs[first["title"]]["files"], ["example.py"])
        self.assertIn("验收通过", self.board.show(second["id"])["note"])
        self.assertEqual(self.board.show(other["id"])["status"], "todo")
        self.assertEqual((self.a / "example.py").read_text(), "x = 3\n")
        folder = dev._folder(self.hub, jobs[first["title"]]["job"])
        self.assertTrue((folder / "backup/example.py").is_file())
        self.assertFalse((folder / "src").exists())

    def test_recheck_quota_and_resume_review_in_new_worker(self):
        first = self.add()
        self.api("start", **self.batch(first))
        now = int(time.time())
        self.quota.return_value = dict(state="quota", note="周额度不足", reset=now+10)
        self.worker.tick()
        self.assertEqual(self.items()[first["title"]]["state"], "quota")
        self.assertFalse(self.worker.tick())
        self.run_task.assert_not_called()

        def process(folder, role, task, **kwargs):
            if role == "develop":
                (folder / "example.py").write_text("x = 1\n")
            elif self.run_task.call_count == 2:
                raise runner.Unavailable("quota", "等待恢复", now+30, started=True)
            return result()

        self.run_task.side_effect = process
        with patch("scripts.development.time.time", return_value=now+12):
            self.worker.tick()
            self.run_task.assert_not_called()
        self.quota.return_value = self.ready
        with patch("scripts.development.time.time", return_value=now+315):
            self.worker.tick()
            self.worker.tick()
            self.assertEqual((self.a / "example.py").read_text(), "x = 0\n")
            self.assertFalse(self.worker.tick())
        worker = relay.Monitor(self.hub).developer
        with patch("scripts.development.time.time", return_value=now+620):
            worker.tick()
            worker.tick()
        self.assertEqual(self.items()[first["title"]]["state"], "done")
        self.assertEqual([call[0][1] for call in self.run_task.call_args_list], ["develop", "review", "review"])

    def test_no_fake_completion_bounded_retries_and_independent_project(self):
        head, following = self.add(), self.add("仅测试本项目下一项")
        other, uid = self.connect(self.b)
        task = self.add("仅测试：折叠按钮", board=other)
        self.api("start", **self.batch(head, following))
        self.api("start", **self.batch(task, uid=uid))
        for i in range(3):
            self.worker.tick()
        self.mon._tick()
        self.notify.assert_called_once()
        self.assertEqual(self.items()[head["title"]]["state"], "decision")
        self.assertEqual(self.items()[following["title"]]["state"], "queued")
        for i in range(6):
            self.worker.tick()
        self.assertEqual(self.run_task.call_count, 7)
        self.assertEqual(self.board.show(following["id"])["status"], "done")
        self.assertEqual(self.board.show(head["id"])["status"], "todo")
        self.assertEqual(other.show(task["id"])["status"], "done")
        self.assertFalse(self.worker.tick())
        self.mon._tick()
        self.notify.assert_called_once()

    def test_cancelled_during_execution_and_no_replay_on_resume(self):
        self.api("start", **dict(self.batch(), items=[dict(title="修复文字间距", criteria="没有遮挡")]))
        job, = self.api()["jobs"]
        relay.pause(self.hub, True)
        self.assertFalse(self.worker.tick())
        relay.pause(self.hub, False)

        def cancel_during(folder, role, task, **kwargs):
            (folder / "example.py").write_text("x = 7\n")
            self.api("cancel", job=job["job"])
            return result()

        self.run_task.side_effect = cancel_during
        self.worker.tick()
        self.assertFalse(self.worker.tick())
        self.assertEqual(self.api()["jobs"][0]["state"], "cancelled")
        self.assertEqual((self.a / "example.py").read_text(), "x = 0\n")
        self.assertEqual(self.board.items()[0]["status"], "todo")

    def test_pause_project_revokes_disconnect_and_no_reactivation(self):
        item = self.add()
        req = self.batch(item)
        self.api("start", **req)
        self.hub.stage(self.uid, dict(stage="paused", stage_version=0), partial=True)
        self.assertFalse(self.api()["projects"])
        self.assertEqual(self.api()["jobs"][0]["state"], "cancelled")
        self.hub.stage(self.uid, dict(stage="development", stage_version=1), partial=True)
        self.assertFalse(self.worker.tick())
        self.api("start", **self.batch(item))
        self.hub.disconnect(self.uid)
        self.assertFalse(self.worker.tick())
        self.hub.connect(dict(path=str(self.a)))
        self.assertFalse(self.worker.tick())
        self.run_task.assert_not_called()

    def test_original_edit_between_review_and_apply_cannot_be_overwritten(self):
        item = self.add()
        self.api("start", **self.batch(item))

        def execute(folder, role, *args, **kwargs):
            if role == "develop":
                (folder / "example.py").write_text("x = 4\n")
            return result()

        self.run_task.side_effect = execute
        self.worker.tick()
        self.worker.tick()
        (self.a / "example.py").write_text("x = 3\n")
        self.worker.tick()
        self.assertEqual(self.items()[item["title"]]["state"], "blocked")
        self.assertEqual((self.a / "example.py").read_text(), "x = 3\n")
        self.assertEqual(self.board.show(item["id"])["status"], "todo")

    def test_modified_todo_fails_closed_without_canceling_independent_work(self):
        first, second = self.add(), self.add("修复查找栏")
        self.api("start", **self.batch(first, second))
        self.board.update(first["id"], dict(version=0, changes=dict(title="已由人工接手")))
        self.worker.tick()
        self.run_task.assert_not_called()
        self.assertEqual(self.items()[first["title"]]["state"], "blocked")
        self.assertEqual(self.items()[second["title"]]["state"], "queued")
        self.assertTrue(self.worker.tick())
        self.assertEqual(json.loads(self.run_task.call_args.args[2])["title"], second["title"])

    def test_test_only_never_writes_source(self):
        task = self.add("仅测试：简体中文")
        self.api("start", **self.batch(task))

        def edit(folder, *args, **kwargs):
            (folder / "example.py").write_text("x = 1\n")
            return result()

        self.run_task.side_effect = edit
        self.worker.tick()
        self.assertEqual(self.api()["jobs"][0]["state"], "blocked")
        self.assertEqual(self.board.show(task["id"])["status"], "todo")
        self.assertEqual((self.a / "example.py").read_text(), "x = 0\n")

    def test_service_interrupted_in_flight_never_replays_work(self):
        first, second = self.add(), self.add("修复查找栏")
        self.api("start", **self.batch(first, second))
        self.worker._reserve(self.worker._next())
        self.assertTrue(relay.Monitor(self.hub).developer.tick())
        self.assertEqual(self.items()[first["title"]]["state"], "blocked")
        self.run_task.assert_called_once()
        self.assertEqual(json.loads(self.run_task.call_args.args[2])["title"], second["title"])

    def test_upgrade_carries_project_list_without_leaving_legacy_draft_access(self):
        self.add()
        with self.hub.registry(write=True) as db:
            db.execute("ALTER TABLE relay_projects RENAME TO relay_scope")
        hub = Hub()
        with hub.registry() as db:
            self.assertIn(self.uid, relay._scope(db))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM relay_scope").fetchone(), (0,))
        self.assertFalse(relay.Monitor(hub).developer.tick())
        self.run_task.assert_not_called()

    def test_save_only_never_dispatches_and_preserves_criteria_for_later_selection(self):
        for name in ("修复搜索", "开发筛选"):
            req = dict(self.batch(), items=[dict(title=name, criteria="输入为空时显示全部")])
            saved = self.api("save", **req)
            self.assertFalse(saved["jobs"])
            with self.assertRaises(Problem):
                self.api("save", **req)
        tasks = self.api()["projects"][0]["tasks"]
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0]["criteria"], "输入为空时显示全部")
        with self.assertRaises(Problem):
            self.api("save", **self.batch(*tasks))
        self.mon._tick()
        self.assertFalse(self.worker.tick())
        self.run_task.assert_not_called()
        self.quota.assert_not_called()
        self.api("start", **self.batch(tasks[1]))
        self.assertEqual(len(self.items()), 1)

    def step(self, key, *parents, impact=4, owner="ai", **updates):
        title = ("仅测试界面 " if owner == "ai" else "选择方案 ") + key
        return dict(dict(key=key, phase="product", owner=owner, depends_on=list(parents),
                         title=title, criteria="示例可用", reason="保证可以使用", outcome="experience",
                         kind="improve", focus="build", impact=impact, urgency=3, effort=3), **updates)

    def roadmap(self, *rows):
        before = backlog.inbox(self.hub, include_all=True)["jobs"][0]
        doc = dict(items=rows, gaps=dict(launch="核对候选", revenue="待验证"), decision="")
        backlog.save(self.hub, self.uid, before["fingerprint"], json.dumps(doc))
        return {i["key"]: i for i in self.api("backlog")["items"]}

    def select(self, *choices):
        return self.api("approve", ids=[i["id"] for i in choices], token=self.api("backlog")["token"])

    def test_select_whole_roadmap_unlock_by_acceptance_only_and_reprioritize(self):
        rows = [self.step("start"), self.step("finish", "start", impact=5)]
        rows.extend(self.step("side" + str(i), impact=1) for i in range(12))
        items = self.roadmap(*rows)
        response = self.select(*reversed(list(items.values())))
        self.assertEqual(len(response["jobs"]), 14)
        self.assertEqual(response["jobs"][-1]["state"], "waiting")
        self.assertFalse(self.board.items())
        self.assertTrue(self.worker.tick())
        self.assertEqual(self.items()[rows[1]["title"]]["state"], "waiting")
        self.assertTrue(self.worker.tick())
        self.assertEqual(self.items()[rows[1]["title"]]["state"], "waiting")
        self.assertTrue(self.worker.tick())  # apply successful review
        resumed = relay.Monitor(self.hub).developer
        self.assertTrue(resumed.tick())
        self.assertEqual([json.loads(c.args[2])["title"] for c in self.run_task.call_args_list],
                         [rows[0]["title"], rows[0]["title"], rows[1]["title"]])
        self.assertTrue(resumed.tick())
        self.assertTrue(resumed.tick())
        self.assertEqual(self.items()[rows[1]["title"]]["state"], "done")
        self.assertEqual(len(self.board.items()), 2)

    def test_manual_frontier_prompts_once_and_unblocks_without_fresh_approval(self):
        items = self.roadmap(self.step("terms", owner="human"), self.step("one", "terms"),
                             self.step("two", "terms"), self.step("later", "two", owner="joint"))
        response = self.select(items["one"], items["two"])
        self.assertEqual({j["state"] for j in response["jobs"]}, {"waiting"})
        self.assertFalse(self.worker.tick())
        self.mon._tick()
        self.mon._tick()
        self.notify.assert_called_once()
        question, = relay.status(self.hub)["decisions"]
        self.assertEqual(question["ref"], self.uid + ":roadmap:" + items["terms"]["id"])
        self.assertFalse(self.worker.tick())
        self.quota.assert_not_called()
        self.assertEqual(self.board.items(), [])
        self.assertTrue(self.api("milestone", id=items["terms"]["id"], evidence="已选第一种",
                                 token=self.api("backlog")["token"])["ok"])
        self.mon._tick()
        self.assertFalse(relay.status(self.hub)["decisions"])
        for _ in range(6):
            self.assertTrue(self.worker.tick())
        self.assertFalse(self.worker.tick())
        self.assertEqual({j["state"] for j in self.items().values()}, {"done"})

    def test_manual_prompt_waits_for_approval_of_the_intervening_task(self):
        items = self.roadmap(self.step("terms", owner="human"), self.step("one", "terms"),
                             self.step("two", "one"))
        self.select(items["two"])
        self.mon._tick()
        self.notify.assert_not_called()
        self.select(items["one"])
        self.mon._tick()
        self.notify.assert_called_once()
        self.quota.assert_not_called()

    def test_skipped_predecessor_is_not_approved_and_cancelled_waiter_never_runs(self):
        items = self.roadmap(self.step("a"), self.step("b", "a"), self.step("c", "b"))
        response = self.select(items["b"], items["c"])
        self.assertEqual([j["state"] for j in response["jobs"]], ["waiting", "waiting"])
        self.assertFalse(self.worker.tick())
        self.run_task.assert_not_called()
        self.quota.assert_not_called()
        self.api("cancel", job=self.items()[items["c"]["title"]]["job"])
        self.select(items["a"])
        for _ in range(6):
            self.assertTrue(self.worker.tick())
        self.assertFalse(self.worker.tick())
        self.assertEqual(self.items()[items["c"]["title"]]["state"], "cancelled")
        self.assertEqual(len(self.board.items()), 2)

    def test_decision_blocks_only_descendants_and_preserves_reapproval_path(self):
        rows = [self.step("first", impact=5), self.step("dependent", "first"), self.step("other")]
        items = self.roadmap(*rows)
        self.select(*items.values())
        self.run_task.side_effect = [result("decision", "请选择方案"), result(), result()]
        for _ in range(4):
            self.assertTrue(self.worker.tick())
        self.assertFalse(self.worker.tick())
        self.assertEqual([self.items()[r["title"]]["state"] for r in rows], ["decision", "waiting", "done"])
        self.run_task.side_effect = None
        choices = self.roadmap(*rows)
        self.assertTrue(choices["first"]["selectable"])
        self.select(choices["first"])
        for _ in range(6):
            self.assertTrue(self.worker.tick())
        self.assertEqual(self.items()[rows[1]["title"]]["state"], "done")
        self.assertEqual(len(self.board.items()), 3)

    def test_condition_changes_dont_shrink_approved_scope_or_unlock_stale_work(self):
        gate = self.step("consent", owner="joint")
        item = self.step("after", "consent")
        items = self.roadmap(gate, item)
        self.select(items["after"])
        with self.assertRaises(Problem):
            self.roadmap(gate)
        self.roadmap(gate, dict(item, depends_on=[]))
        self.assertFalse(self.worker.tick())
        self.run_task.assert_not_called()
        self.quota.assert_not_called()
        self.assertEqual(self.items()[item["title"]]["state"], "blocked")

    def test_bulk_single_board_more_than_ten_in_priority_order(self):
        tasks = [self.add("测试分支 " + str(n), priority="P2") for n in range(11)]
        tasks.append(self.add("首要任务", priority="P0"))
        self.api("start", **self.batch(*tasks))
        self.assertEqual(len(self.items()), 12)
        self.assertEqual(self.worker._next()["task"], tasks[-1]["id"])

    def test_approved_dependency_relocks_during_quota_and_resumes_on_board_receipt(self):
        manual = self.add("选定方案", owner="human")
        items = self.roadmap(self.step("choose", owner="human", task_id=manual["id"]), self.step("x", "choose"))
        self.select(items["x"])
        self.assertFalse(self.worker.tick())
        self.quota.assert_not_called()
        def update(status):
            self.board.update(manual["id"], dict(version=self.board.show(manual["id"])["version"],
                                                  changes=dict(status=status)))
        update("done")
        self.quota.return_value = dict(state="quota", reset=0, note="等待额度")
        self.assertTrue(self.worker.tick())
        self.assertEqual(self.items()[items["x"]["title"]]["state"], "quota")
        self.assertFalse(self.worker.tick())
        with patch.object(backlog, "schedule", side_effect=AssertionError("idle quota rescan")):
            self.assertFalse(self.worker.tick())
        update("todo")
        self.assertFalse(self.worker.tick())
        self.assertEqual(self.items()[items["x"]["title"]]["state"], "waiting")
        self.quota.return_value = self.ready
        update("done")
        for _ in range(3):
            self.assertTrue(self.worker.tick())
        self.assertEqual(self.items()[items["x"]["title"]]["state"], "done")

    def test_unrelated_done_title_cannot_satisfy_prerequisite(self):
        rows = self.roadmap(self.step("gate"), self.step("child", "gate"))
        self.select(rows["child"])
        self.add(rows["gate"]["title"], status="done")
        self.assertFalse(self.worker.tick())
        self.quota.assert_not_called()
        self.assertEqual(self.items()[rows["child"]["title"]]["state"], "waiting")

    def test_approved_priorities_can_change_without_reauthorizing_scope(self):
        a, b = self.step("high", impact=5), self.step("low", impact=3)
        rows = self.roadmap(a, b)
        self.select(rows["high"], rows["low"])
        self.roadmap(dict(a, impact=1), b)
        self.assertEqual(self.worker._next()["title"], b["title"])
