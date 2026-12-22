"""Real recommendations and approval receipts on disposable project boards only."""
from datetime import date
import json
import os
from unittest.mock import patch

from board import Board, Problem
from scripts import backlog, development, relay
from scripts.hub import Hub
from test_board import BoardFixture


class BacklogTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "index"),
                         HANDOFFDECK_QWEN="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        self.board = Board(self.a)
        self.uid = self.board.init()["instance"]
        self.board.update_profile(dict(self.board.profile(), summary="帮助用户定位笔记"))
        self.hub.connect(dict(path=str(self.a)))
        relay.enable(self.hub, [self.uid])
        relay.Monitor(self.hub)._health()
        self.row = dict(title="展示搜索结果上下文", reason="定位原文更快", criteria="使用样例核对首尾行",
                        focus="build", impact=5, urgency=5, effort=1, kind="feature")

    def route(self, **options):
        return development.route(self.hub, {"action": "approve" if options else "backlog", **options}, "session")

    def inbox(self):
        return backlog.inbox(self.hub)["jobs"]

    def record(self, *rows):
        backlog.save(self.hub, self.uid, self.inbox()[0]["fingerprint"], json.dumps(rows))

    def test_manager_and_tasks_only_dispatch_selected_ids(self):
        self.assertEqual("rule", self.route()["items"][0]["source"])
        other = Board(self.b)
        second = other.init()["instance"]
        self.hub.connect(dict(path=str(self.b)))
        relay.enable(self.hub, [second])
        task = other.add(dict(owner="ai", title="优化图片查看", priority="P2"))
        other.add(dict(owner="ai", title="优化图片查看。", priority="P2"))
        other.add(dict(owner="human", title="检查展示"))
        self.record(self.row, dict(self.row, title="调整颜色", impact=1, urgency=1, effort=5))
        data = self.route()
        self.assertEqual([i["source"] for i in data["items"]], ["manager", "task", "manager"])
        self.assertEqual(data["items"][1]["task_id"], task["id"])
        self.assertEqual(self.board.items(), [])
        ids = [i["id"] for i in data["items"][:2]]
        result = self.route(ids=ids[::-1], token=data["token"])
        self.assertEqual([j["instance"] for j in result["jobs"]], [self.uid, second])
        self.assertEqual([i["title"] for i in result["items"]], ["调整颜色"])
        self.assertEqual(self.board.items(), [])
        self.assertEqual(len(other.items()), 3)
        with self.assertRaises(Problem):
            self.route(ids=ids, token=data["token"])

    def test_evidence_refresh_and_pause_invalidate_approval(self):
        rev = self.inbox()[0]["fingerprint"]
        self.record(self.row)
        self.assertEqual(self.inbox(), [])
        with self.assertRaises(Problem):
            backlog.save(self.hub, self.uid, rev, json.dumps([self.row]))
        data = self.route()
        self.board.add(dict(title="补充搜索快捷键", owner="ai"))
        self.assertEqual(self.inbox()[0]["previous"], [self.row])
        self.assertTrue(self.route()["items"][0]["outdated"])
        with self.assertRaises(Problem):
            self.route(ids=[data["items"][0]["id"]], token=data["token"])
        self.hub.stage(self.uid, dict(stage_version=0, stage="paused"), partial=True)
        data = self.route()
        self.assertEqual((data["items"], data["jobs"], self.inbox()), ([], [], []))
        self.assertEqual(self.uid, data["held"][0]["instance"])

    def test_no_recommendation_can_relabel_completed_work_or_request_remote_execution(self):
        self.board.add(dict(owner="ai", title=self.row["title"], status="done"))
        for changes in (dict(title=self.row["title"]+"！"), dict(title="部署到云端"), dict(impact=True),
                        dict(criteria="请在真机验收"), dict(reason="token=example"), dict(kind="unknown")):
            with self.assertRaises(Problem):
                self.record(dict(self.row, **changes))
        self.assertFalse(self.inbox()[0]["previous"])
        self.assertNotIn(self.row["title"], [i["title"] for i in self.route()["items"]])

    def test_real_signals_only_and_unknown_not_zero(self):
        day = date.today()
        row = dict(start=str(day), end=str(day), source="模拟", currency="CNY",
                   visitors="100", activated="12", buyers="0", returning="2",
                   gross="0", refunds="0", marketing="10", costs="10")
        project = dict(journey=dict(periods=[row]), signals=[])
        self.assertEqual(backlog._observations(project, day), ([], False))
        row["source"] = "本地报表"
        facts, alert = backlog._observations(project, day)
        self.assertTrue(alert)
        self.assertIn("付费人数 0", " ".join(facts))
        task = dict(self.row, focus="profit", urgency=3)
        project.update(alert=alert, investment=None, journey=dict(steps={"profit": dict(state="blocked", due="")}))
        score = backlog._rank(project, task, day)[0]
        project.update(alert=False)
        project["journey"]["steps"]["profit"]["state"] = "unknown"
        self.assertLess(backlog._rank(project, task, day)[0], score)

    def review(self, items, decision="选择正式价格"):
        plan = dict(gaps=dict(launch="还需桌面验收", revenue="试用结束后可以继续查看"), decision=decision, items=items)
        backlog.save(self.hub, self.uid, self.inbox()[0]["fingerprint"], json.dumps(plan))

    def test_outcomes_outweigh_instrumentation_even_with_optimistic_labels(self):
        self.board.add(dict(owner="ai", title="统计用户每周使用天数", priority="P0"))
        rows = [dict(self.row, outcome="revenue", title="在试用期按周统计主动编辑便签的天数"),
                dict(self.row, outcome="launch", title="整理上线检查清单"),
                dict(self.row, outcome="launch", title="修好新用户无法完成首次安装", effort=3),
                dict(self.row, outcome="experience", title="让新用户可直接打开原件", reason="访问统计缺少样本")]
        self.review(rows)
        data = self.route()
        self.assertEqual(self.inbox(), [])
        self.assertEqual([t["outcome"] for t in data["items"]],
                         ["experience", "launch", "support", "measurement", "measurement"])
        for t in data["items"]:
            self.assertEqual(t["decision"], "选择正式价格")
            self.assertEqual(t["gaps"]["launch"], "还需桌面验收")
            self.assertNotIn(t["decision"], t["criteria"])
            if t["outcome"] in ("measurement", "support"):
                self.assertLessEqual(t["score"], 39 if t["outcome"] == "measurement" else 59)
        result = self.route(token=data["token"], ids=[data["items"][0]["id"]])
        self.assertEqual([j["title"] for j in result["jobs"]], [rows[-1]["title"]])
        self.assertNotIn("选择正式价格", str(result["jobs"]))
        self.assertEqual(len(self.board.items()), 1)

    def test_external_only_keeps_human_decision_and_suppresses_guessed_tasks(self):
        self.review([], decision="核对发行主体与商用范围")
        data = self.route()
        self.assertEqual((data["items"], data["jobs"], self.inbox()), ([], [], []))
        self.assertEqual(data["held"][0]["decision"], "核对发行主体与商用范围")
        self.assertNotIn("measurement", [backlog._outcome(dict(title=t, focus=k)) for k, t, _ in backlog._RULES.values()])

    def test_gaps_validation_and_legacy_history(self):
        for value in ("token=example", "https://example.org/private", "n"*161):
            with self.assertRaises(Problem):
                self.review([], value)
        with self.assertRaises(Problem):
            self.review([dict(self.row, outcome="impossible")])
        self.record(dict(self.row, title="统计整场结束后主动再玩的比例"))
        self.assertLessEqual(self.route()["items"][0]["score"], 39)
        self.board.add(dict(owner="human", title="确定开放时间"))
        self.review([dict(self.row, outcome="delivery")])
        with self.hub.registry() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM backlog_reviews").fetchone()[0], 2)

    def test_external_payment_blocker_is_not_engineering_urgency(self):
        row = dict(self.row, outcome="revenue", focus="pay")
        step = dict(state="blocked", owner="ai", due="")
        p = dict(alert=True, investment=80, journey=dict(steps={"pay": step}))
        ready = backlog._rank(p, row, date.today())[0]
        p["decision"] = "商户资质待本人核对"
        self.assertLess(backlog._rank(p, row, date.today())[0], ready)
        for title in ("区分踢完杯赛后主动再开一轮和中途重试", "增加转化漏斗", "Track user conversions"):
            self.assertEqual(backlog._outcome(dict(row, title=title)), "measurement")
        self.assertEqual(backlog._outcome(dict(row, kind="fix", title="修复统计页崩溃")), "experience")

    def node(self, key, *deps, **extra):
        return dict(dict(self.row, key=key, title="处理步骤 " + key, owner="ai", outcome="experience",
                         phase="product", depends_on=list(deps)), **extra)

    def test_complete_long_unsorted_path_and_invalid_edges(self):
        # Above both the former four-item limit and the former stdin character limit.
        rows = [self.node(str(i), *([str(i-1)] if i else [])) for i in range(1040)]
        a, b = rows[:2]
        for bad in ([b], [a, a], [dict(a, depends_on=["0"])], [dict(a, depends_on=["1"]), b],
                    [a, dict(b, depends_on=["0", "0"])], [dict(a, task_id="another-project")],
                    [dict(a, owner="invalid")], [dict(a, criteria="部署到云端")]):
            with self.assertRaises(Problem):
                self.review(bad)
        self.review(rows[::-1])
        items = self.route()["items"]
        self.assertEqual([i["key"] for i in items], [r["key"] for r in rows])
        self.assertEqual(sum(i["dispatchable"] for i in items), 1)
        self.assertEqual(items[-1]["order"], len(rows))

    def test_home_decision_keeps_unrelated_live_gates_without_refreshing_authorizations(self):
        from scripts import choices, decisions
        first, second = [self.board.add(dict(owner="human", priority="P0", title=title))
                         for title in ("收款主体", "测试设备")]
        self.review([self.node("terms", owner="human", task_id=first["id"]),
                     self.node("device", owner="human", task_id=second["id"]),
                     self.node("check", "terms"), self.node("trial", "device")])
        self.assertEqual(len(decisions.attention(self.hub)["actions"]), 2)
        brief = dict(question="选哪条路径？", options=[dict(label="个人", reason="简单"),
                     dict(label="公司", reason="统一管理")], recommended=0, checked=str(date.today()),
                     effect="advance", next="待核实", delay="无截止日", refs=[],
                     evidence=[dict(source="记录", fact="未决定")])
        choices.prepare(self.hub, self.uid, first["id"], 0, json.dumps(brief))
        a = decisions.attention(self.hub)["actions"][0]
        choices.confirm(self.hub, dict(instance=self.uid, task=first["id"], version=0,
                                       token=a["brief"]["token"], index=0))
        other, = decisions.attention(self.hub)["actions"]
        self.assertEqual(other["key"], second["id"])
        self.assertTrue(all(row["outdated"] for row in self.route()["items"]))
        self.board.update(second["id"], dict(version=0, changes=dict(note="其他变更")))
        self.assertFalse(decisions.attention(self.hub)["actions"])

    def test_attention_includes_only_ready_manual_gates_for_approved_work(self):
        from scripts.decisions import attention
        self.review([self.node("terms", owner="human"), self.node("check", "terms", owner="human"),
                     self.node("finish", "check")])
        listing = self.route()
        first, middle, last = listing["items"]
        self.assertFalse(attention(self.hub)["actions"])
        self.route(ids=[last["id"]], token=listing["token"])
        gate, = attention(self.hub)["actions"]
        self.assertEqual((gate["key"], gate["reason"], gate["next"]),
                         (first["id"], "waiting", [middle["title"]]))

    def test_manual_gate_requires_explicit_evidence_without_dispatch_and_persists(self):
        plan = [self.node("close", "terms"), self.node("terms", owner="human", criteria="本人确认售价")]
        self.review(plan)
        data = self.route()
        gate, successor = data["items"]
        self.assertTrue(gate["can_check"])
        self.assertEqual(successor["requires"][0]["id"], gate["id"])
        def confirm(item, evidence, session="session"):
            return development.route(self.hub, dict(action="milestone", id=item["id"],
                                                     token=data["token"], evidence=evidence), session)
        for target, text, session in [(gate, "", "session"), (gate, "token=example", "session"),
                                      (gate, "已决定", "other"), (successor, "好了", "session")]:
            with self.assertRaises(Problem):
                confirm(target, text, session)
        self.assertFalse(gate["selectable"])
        self.assertTrue(successor["selectable"])
        with self.assertRaises(Problem):
            self.route(ids=[gate["id"], successor["id"]], token=data["token"])
        self.assertTrue(confirm(gate, "已确定首发价")["ok"])
        with self.assertRaises(Problem):
            confirm(gate, "重复")
        self.assertEqual(self.inbox()[0]["progress_by_key"], {"terms": "done", "close": "ready"})
        self.review(plan)
        live = self.route()
        self.assertFalse(live["jobs"] or self.board.items())
        self.assertIn("已确定首发价", str(live["items"][0]["evidence"]))
        self.assertEqual([i["state"] for i in live["items"]], ["done", "ready"])
        with self.assertRaises(Problem):
            self.route(ids=[successor["id"]], token=data["token"])
        self.board.add(dict(title="业务有所变化", owner="human"))
        self.review([plan[0], dict(plan[1], criteria="本人确认新版价格")])
        self.assertEqual([i["state"] for i in self.route()["items"]], ["manual", "waiting"])

    def test_waits_for_all_receipts_even_on_retry_and_cannot_bypass_via_single_project(self):
        linked = self.board.add(dict(title="优化确认界面", owner="ai"))
        manual = self.board.add(dict(title="确认经营主体", owner="human"))
        self.review([self.node("finish", "offer", "preview", task_id=linked["id"]),
                     self.node("offer", owner="joint", task_id=manual["id"]), self.node("preview", impact=1)])
        listing = self.route()
        preview, offer, pay = listing["items"]
        self.assertFalse(offer["can_check"])
        self.assertEqual(pay["state"], "waiting")
        self.assertGreater(pay["score"], preview["score"])
        with self.assertRaises(Problem):
            self.route(ids=[preview["id"], pay["id"], offer["id"]], token=listing["token"])
        single = development.route(self.hub, {"action": "list"}, "session")["projects"][0]
        self.assertEqual(single["tasks"], [])
        with self.assertRaises(Problem):
            development.route(self.hub, dict(action="start", instance=self.uid, token=single["token"],
                                             items=[dict(id=linked["id"], version=linked["version"],
                                                         criteria="本地样例验收")]), "session")
        self.assertEqual(self.route()["jobs"], [])
        selected = self.route(ids=[preview["id"]], token=listing["token"])
        self.assertEqual(len(selected["jobs"]), 1)
        self.board.update(manual["id"], dict(version=manual["version"], changes=dict(status="done")))
        for state in ("quota", "fixing", "reviewing", "done"):
            with self.hub.registry(write=True) as db:
                db.execute("UPDATE development SET state=?", (state,))
            after = self.route()
            last = next(t for t in after["items"] if t["key"] == "finish")
            self.assertEqual(last["dispatchable"], state == "done")
            self.assertEqual(len(after["jobs"]), 1)
        self.assertEqual(last["title"], linked["title"])
        self.assertEqual(len(self.board.items()), 2)

    def test_reopening_a_prerequisite_relocks_descendants_even_if_middle_was_done(self):
        a = self.board.add(dict(title="试用期决定", owner="human"))
        b = self.board.add(dict(title="折扣决定", owner="human"))
        self.review([self.node("a", owner="human", task_id=a["id"]),
                     self.node("b", "a", owner="human", task_id=b["id"]), self.node("c", "b")])
        for t in (a, b):
            self.board.update(t["id"], dict(version=t["version"], changes=dict(status="done")))
        items = self.route()["items"]
        self.assertTrue(items[-1]["dispatchable"])
        self.board.update(a["id"], dict(version=a["version"]+1, changes=dict(status="todo")))
        self.assertEqual([t["state"] for t in self.route()["items"]], ["manual", "waiting", "waiting"])
