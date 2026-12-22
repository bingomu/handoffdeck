"""Isolated checks. No real accounts, prompts, browser login or external traffic."""
from datetime import date, timedelta
import json
import os
from subprocess import CompletedProcess
from unittest.mock import patch

from board import Board, Problem
from scripts import continuity, decision_check as dc, decisions, owner_sources as sources
from scripts.hub import Hub
from test_board import BoardFixture


class CheckSources(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a = self.a.resolve()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent/"hub"), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)
        self.h = Hub()
        board = Board(self.a)
        info = board.init("产品")
        self.h.remember(board, info)
        self.uid = info["instance"]
        self.h.set_daily_scope(dict(revision=0, instances=[self.uid]))
        self.file = self.a / "source"
        self.profiles = self.a / "named", self.a / "original"
        self.profiles[1].touch()
        paths = patch.object(sources, "_files", side_effect=lambda c: {
            sources._profile(c): self.profiles[0], "default": self.profiles[1]})
        paths.start()
        self.addCleanup(paths.stop)

    def bind(self, kind, **config):
        self.config = dict(config, record=self.file.name, digest=sources._sha(self.file.read_bytes()))
        with self.h.registry(write=True) as db:
            sources.bind(db,self.uid,self.a,kind,self.config)

    def cf(self):
        clause = "请恢复 Cloudflare 登录"
        self.handoff(needs=clause+"。正式定价以后再议。", next="恢复 Cloudflare 授权，核对测试库存。")
        self.file.write_text(json.dumps(dict(account_id="a"*32)))
        self.bind("cloudflare", clause=dc.digest(clause), label="预发布")

    def handoff(self, **data):
        cur = continuity.run(self.a, self.uid)
        continuity.run(self.a, self.uid, update=dict(revision=cur["revision"],**data))

    def match(self):
        rows = decisions.attention(self.h)["checks"]
        result = continuity.run(self.a, self.uid)
        self.assertEqual([{k:v for k,v in r.items() if k not in ("project","instance")} for r in rows],result["checks"])
        return rows, result

    def action(self, row, action="check"):
        data = dict(instance=self.uid, revision=row["revision"], action=action)
        with patch.object(sources.threading.Thread, "start", lambda t:t.run()):
            return sources.start(self.h, data)

    @staticmethod
    def identity(account="a", scope="workers:write"):
        payload = dict(loggedIn=True, accounts=[dict(id=account*32)], tokenPermissions=[scope], email="private")
        return CompletedProcess([],0,json.dumps(payload).encode(),b"")

    def test_existing_session_reused_and_scope_revocation_not_hidden(self):
        self.cf()
        row = self.match()[0][0]
        self.assertTrue(row["due_check"])
        with patch.object(sources,"_wrangler",return_value=self.identity()) as cli:
            self.action(row)
            rows, result = self.match()
            self.assertEqual(rows[0]["state"], "scope")
            self.assertEqual(result["needs"],"正式定价以后再议。")
            self.assertEqual(result["next"],"核对测试库存。")
            self.assertNotIn("private", json.dumps(result))
            sources.refresh_due(self.h,dict(checks=rows))
            cli.assert_called_once()
            with self.assertRaises(Problem):
                self.action(row, "login")
            self.profiles[1].unlink()
            self.assertTrue(self.match()[0][0]["due_check"])
            self.action(rows[0])
            self.assertIn("登录",self.match()[1]["needs"])
            self.assertTrue(self.match()[0][0]["connect"])

    def test_expiry_explicit_login_recheck_named_profile_only(self):
        self.cf()
        expired = CompletedProcess([],1,b"",b"Expired")
        def mock(c,args,**kwargs):
            if args[0] == "auth":
                self.assertTrue(kwargs.get("login"))
                self.assertEqual(args[1], "create")
                self.profiles[0].touch()
                return CompletedProcess([],0,b"",b"")
            return self.identity() if "--profile" in args else expired
        with patch.object(sources,"_wrangler",side_effect=mock) as cli:
            self.action(self.match()[0][0])
            row = self.match()[0][0]
            self.assertTrue(row["connect"])
            self.action(row,"login")
            result = self.match()[0][0]
            self.assertEqual(result["state"],"scope")
            self.assertEqual(result["profile"],sources._profile(self.config))
            self.assertEqual([c.args[1][0] for c in cli.call_args_list],["whoami","whoami","auth","whoami"])

    def test_wrong_account_scope_loss_offline_and_stale_consent(self):
        self.cf()
        for response, msg in [(self.identity("b"),"目标站点"),(self.identity(scope="user:read"),"缺少"),
                              (CompletedProcess([],1,b"",b"fetch failed"),"网络")]:
            with patch.object(sources,"_wrangler",return_value=response):
                self.action(self.match()[0][0])
            row = self.match()[0][0]
            self.assertIn(msg, row["summary"])
            self.assertNotEqual(row["state"],"scope")
        with self.assertRaises(Problem):
            self.action(row,"login")
        self.handoff(needs="以后不再授权。")
        with self.assertRaises(Problem):
            self.action(row)
        self.assertNotIn("provider",self.match()[0][0])

    def test_recheck_before_opening_browser_and_remove_from_daily(self):
        self.cf()
        with patch.object(sources,"_wrangler",return_value=self.identity("b")):
            self.action(self.match()[0][0])
        with patch.object(sources,"_wrangler",return_value=self.identity()) as cli:
            self.action(self.match()[0][0],"login")
            cli.assert_called_once()
            self.assertEqual(cli.call_args.args[1][0],"whoami")
            row=self.match()[0][0]
            self.h.set_daily_scope(dict(revision=1,instances=[]))
            with self.assertRaises(Problem):
                self.action(row)
            self.assertFalse(decisions.attention(self.h).get("checks"))
            self.assertNotIn("provider",continuity.run(self.a,self.uid)["checks"][0])

    def budgets(self, cap="2"):
        today = date.today()
        def budget(limit):
            return dict(kind="budget",subject="预算",summary="待核对",source="账单",currency="USD",
                        spent=None,committed=None,forecast=None,as_of=str(today),limit=limit)
        changes = dict(month=budget("10"), total=budget("11"))
        dc.review(self.h,self.uid,dict(token=dc.review(self.h,self.uid)["token"], changes=changes))
        with self.h.registry() as db:
            facts = dc.read(db,self.uid,self.a)[1]
        self.file.write_text("| 实测 | 图片 | 逐笔实扣 |\n| 试用 | 0 | $0.25 |\n\n| 试算 | 0 | $100.00 |")
        self.bind("billing", monthly="month", facts={k:dc.digest(v) for k,v in facts.items()}, profile=str(self.a/"empty"),
                  minimum="0.25", paid="42", cny="7", usd="1", cap=cap, day=str(today), until=str(today+timedelta(days=30)))

    def test_costs_are_not_double_counted_and_only_verified_balances_survive(self):
        self.budgets()
        with patch.object(sources,"_usage",return_value=dict(status="ok",used="0.25",remaining="1.75")) as api:
            row = self.match()[0][0]
            with self.assertRaises(Problem):
                self.action(row,"login")
            self.action(row)
            rows = {r["id"]:r for r in self.match()[0]}
            self.assertEqual(rows["month"]["state"],"watch")
            self.assertIn("$6.00 / $10", rows["month"]["detail"])
            self.assertIn("$6.25 / $11", rows["total"]["detail"])
            self.assertIn("$8.00", rows["total"]["summary"])
            api.return_value = dict(status="ok",used="0.24",remaining="1.76")
            self.action(rows["total"])
            rows = {r["id"]:r for r in self.match()[0]}
            self.assertEqual(rows["total"]["state"],"changed")
            self.assertNotIn("预计余",rows["total"]["summary"])
            self.file.write_text("账单已变化")
            self.assertEqual([r["state"] for r in self.match()[0]],["changed","changed"])

    def test_cap_warning_even_if_paid_is_low_and_lost_api_only_affects_total(self):
        self.budgets("3")
        for result, state in [(dict(status="ok",used="0.25",remaining="2.75"),"near"),
                              (OSError("private"),"changed")]:
            with patch.object(sources,"_usage",side_effect=[result]):
                self.action(self.match()[0][0])
            rows = {r["id"]:r for r in self.match()[0]}
            self.assertEqual(rows["total"]["state"],state)
            self.assertEqual(rows["month"]["state"],"watch")
            self.assertNotIn("private",json.dumps(rows))

    def test_release_signing_is_local_only_and_old_login_button_is_invalid(self):
        clause="正式 DMG 需要 Developer ID Application 证书及公证授权"
        self.handoff(needs=clause+"。")
        self.file.write_text("release")
        self.bind("signing", clause=dc.digest(clause))
        with patch.object(sources,"_signing",return_value=dict(status="absent")) as check:
            self.action(self.match()[0][0])
            row=self.match()[0][0]
            self.assertTrue(row["open_xcode"])
            with self.assertRaises(Problem):
                self.action(row,"login")
            with patch("subprocess.run") as launch:
                self.action(row,"xcode")
                self.assertEqual(launch.call_args.args[0],["/usr/bin/open","/Applications/Xcode.app"])
            check.return_value = dict(status="present")
            self.action(row)
            rows,result=self.match()
            self.assertEqual(rows[0]["state"],"manual")
            self.assertIn("公证授权",result["needs"])
            self.assertNotIn("open_xcode",rows[0])

    def test_no_browser_when_login_is_satisfied_in_another_conversation(self):
        self.cf()
        with patch.object(sources, "_wrangler",return_value=self.identity("b")) as cli:
            self.action(self.match()[0][0])
            row = self.match()[0][0]
            self.handoff(progress="预发布验收完成", needs="正式发行另需证书授权。")
            with self.assertRaises(Problem):
                self.action(row,"login")
            cli.assert_called_once()
            self.assertNotIn("connect",self.match()[0][0])
