"""Decisions never grant authority. Replay only isolated project sources."""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
import os
from unittest.mock import patch

from board import Board, Problem
from scripts import choices, continuity, decision_check as check, decisions, owner_review
from scripts.hub import Hub
from test_board import BoardFixture


class DecisionCheckTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a = self.a.resolve()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent/"hub"), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)
        self.h = Hub()
        self.board = Board(self.a)
        info = self.board.init("产品")
        self.uid = info["instance"]
        self.h.remember(self.board, info)
        self.task = self.board.add(dict(title="请选择主机", owner="human"))
        self.key = self.task["id"]
        self.choice = dict(kind="settled", subject="审核主机", summary="已选甲", source="本人确认", key=self.key)

    def save(self, **changes):
        current = check.review(self.h, self.uid)
        return check.review(self.h, self.uid, dict(token=current["token"], changes=changes))

    def handoff(self, **fields):
        old = continuity.run(self.a, self.uid)
        continuity.run(self.a, self.uid, update=dict(revision=old["revision"], **fields))

    def match(self):
        scan = decisions.attention(self.h)
        result = continuity.run(self.a, self.uid)
        rows = [{k:v for k,v in r.items() if k not in ("instance","project")} for r in scan.get("checks",())]
        self.assertEqual(rows, result.get("checks", []))
        return {r["id"]:r["state"] for r in rows}

    def test_choice_survives_note_but_not_a_new_constraint_or_returned_evidence(self):
        ref = self.board.add(dict(title="来源确认", owner="ai"))
        self.save(host=dict(self.choice, refs=[ref["id"]]))
        self.assertEqual(self.board.show(self.key), self.task)
        self.board.update(self.key, dict(version=0, changes=dict(note="附上进度")))
        self.assertEqual(self.match()["host"], "settled")
        self.assertFalse(decisions.attention(self.h)["actions"])
        self.assertFalse(choices.inbox(self.h)["items"])
        self.assertNotIn("human", continuity.run(self.a, self.uid))
        self.board.update(ref["id"], dict(version=0, changes=dict(status="done")))
        self.assertEqual(self.match()["host"], "recheck")
        self.assertTrue(decisions.attention(self.h)["actions"][0]["recheck"])
        self.save(host=self.choice)
        self.handoff(decisions=["主机授权已撤回"])
        self.assertEqual(self.match()["host"], "recheck")
        self.assertIn("changed", self.match().values())

    def test_checkpoint_detects_access_but_not_sandbox_boundary(self):
        self.handoff(needs="开发授权止于本地试玩")
        self.assertNotIn("access", self.match().values())
        self.handoff(needs="请本人恢复预发布登录授权。正式定价以后再议。")
        self.assertIn("access", self.match().values())
        self.assertNotIn("定价", decisions.attention(self.h)["checks"][0]["summary"])
        scope = dict(kind="authority",subject="店铺",source="本人确认",summary="仅测试",changed=False)
        self.save(auth=scope)
        self.assertEqual(self.match()["auth"], "scope")
        self.save(auth=dict(scope, summary="已收回测试权限"))
        self.assertEqual(self.match()["auth"], "changed")

    def test_unchanged_scope_and_revocation_in_the_same_checkpoint(self):
        self.save(host=self.choice)
        for message in ("本轮无需新增授权。", "主机授权范围未变更。", "不用申请新权限。"):
            self.handoff(needs=message)
            self.assertEqual(self.match(), {"host":"settled"})
        self.handoff(needs="本轮无需新增授权，但主机测试权限已撤销。")
        self.assertIn("changed", self.match().values())
        self.assertEqual(self.match()["host"], "recheck")
        self.assertNotIn("access", self.match().values())

    def test_limit_boundaries_do_not_reopen_host_or_force_payment(self):
        cost = dict(kind="budget",subject="月成本",source="账单",summary="同币种",currency="USD",
                    spent="7.99",committed="0",forecast=None,limit="10",as_of=str(date.today()))
        self.save(host=self.choice, monthly=cost, total=dict(cost, limit="11", committed=None))
        self.assertEqual(self.match(), {"host":"settled", "monthly":"watch", "total":"unknown"})
        self.save(monthly=dict(cost, committed="0.01"))
        self.assertEqual(self.match()["monthly"],"near")
        self.save(monthly=dict(cost, forecast="10.01"))
        self.assertEqual(self.match()["monthly"],"limit")
        self.assertFalse(decisions.attention(self.h)["actions"])
        with self.assertRaises(Problem):
            self.save(monthly=dict(cost, spent="39 CNY"))
        self.assertEqual(self.match()["monthly"],"limit")

    def test_deadline_in_another_zone_and_tomorrow_without_any_sync(self):
        due = datetime.fromisoformat("2030-03-08T16:54:00+08:00")
        access = dict(kind="deadline",subject="测试账号",source="本人确认",summary="不自动延长",hours=24,at=due.isoformat())
        self.save(host=self.choice, expires=access)
        with self.h.registry() as db:
            _, facts = check.read(db, self.uid, self.a)
        with closing(self.board.connect()) as db:
            ctx = check.board_context(self.board, db, self.board._items(db))
        for seconds, level in [(86401,"watch"), (86400,"soon"), (1,"soon"), (0,"expired")]:
            now = due.astimezone(timezone.utc) - timedelta(seconds=seconds)
            self.assertEqual(check.evaluate(ctx, facts, "ready", now)[1]["state"], level)
        with self.assertRaises(Problem):
            self.save(expires=dict(access, at="2030-03-08"))
        task = self.board.add(dict(title="核验",owner="human",starts=str(date.today()),
                                   ends=str(date.today()+timedelta(days=1))))
        self.assertEqual(self.match()["due-"+task["id"]], "soon")

    def test_wrong_topic_rejected_before_preparation_and_at_confirm(self):
        t = self.board.add(dict(title="核准模板可售用途",owner="human"))
        self.handoff(decisions=["主机改用乙，保留免费服务器。"])
        with closing(self.board.connect()) as db:
            context = owner_review._context(self.board,db,self.uid,t["id"],t["title"],"",[])
        self.assertNotIn("服务器", str(context))
        brief = dict(question="主机改用乙吗？",checked=str(date.today()),effect="advance",
                     options=[dict(label="甲", reason="已试用"),dict(label="乙", reason="方便")],recommended=0,
                     delay="待排期",next="待核验",refs=[],evidence=[dict(source="本人确认",fact="主机首选乙")])
        with self.assertRaises(Problem):
            choices.prepare(self.h,self.uid,t["id"],0,json.dumps(brief))
        choices.prepare(self.h,self.uid,self.key,0,json.dumps(brief))
        a = next(r for r in decisions.attention(self.h)["actions"] if r["key"] == self.key)
        self.save(host=self.choice)
        with patch.object(choices, "date", wraps=date) as clock:
            clock.today.return_value = date.today()+timedelta(days=91)
            self.assertNotIn(self.key, [r["key"] for r in decisions.attention(self.h)["actions"]])
        with self.assertRaises(Problem):
            choices.confirm(self.h,dict(instance=self.uid,task=self.key,version=0,token=a["brief"]["token"],index=0))
        self.assertEqual(self.board.show(self.key),self.task)

    def test_deferred_gate_and_revision_scope(self):
        stale = check.review(self.h,self.uid)["token"]
        self.save(host=dict(self.choice,kind="later",until_stage="released"))
        self.assertEqual(self.match()["host"],"later")
        with self.assertRaises(Problem):
            check.review(self.h,self.uid,dict(token=stale,changes={"host":None}))
        self.h.stage(self.uid,dict(stage="operating",stage_version=0),partial=True)
        self.assertEqual(self.match()["host"],"recheck")
        self.h.set_daily_scope(dict(revision=0,instances=[]))
        with self.assertRaises(Problem):
            self.save(host=self.choice)
        self.assertEqual(decisions.attention(self.h)["checked"],0)
