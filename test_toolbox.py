"""Only temporary boards. Check isolation, conflicts, selection and invalid records."""
from test_board import BoardFixture


class BusinessToolTest(BoardFixture):
    def test_conflicting_edits_project_boundary_and_deletion(self):
        self.run_cli("init")
        self.run_cli("init", project=self.b)
        with self.server() as a, self.server(self.b) as b:
            def request(port=a, tool="calendar", status=200, **more):
                return self.api(port, "POST", "/api/tools", dict(tool=tool, **more), status)

            empty = {"version": 0, "records": []}
            self.assertEqual(request(), empty)
            entry = dict(title="一条内容", date="2026-12-18", status="draft", channel="",
                         action="", body="未发布", result="")
            request(status=400, version=0, item=dict(entry, date="2026-02-30"))
            request(status=400, tool="profile", version=0, item=entry)
            result = request(version=0, item=entry)
            self.assertEqual(request(b), empty)
            self.assertEqual(request(tool="unit"), empty)
            saved = result["records"][0]
            request(status=409, version=0, item=saved)
            request(b, status=404, version=0, remove=saved["id"])
            self.assertEqual(request(), result)
            request(version=1, item=dict(saved, title="已改"))
            request(status=409, version=1, remove=saved["id"])
            self.assertEqual(request()["records"][0]["title"], "已改")
            self.assertEqual(request(version=2, remove=saved["id"]), dict(version=3, records=[]))
            self.assertEqual(self.api(a)["items"], [])
            self.api(a, "POST", "/api/tools", dict(tool="unit"), 409, session=None)

    def test_on_demand_suggestions_do_not_mutate_tasks_or_claim_outcomes(self):
        from scripts.toolbox import SCHEMA, valid
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, HANDOFFDECK_QWEN="", HANDOFFDECK_HOME=str(self.b)):
            self.run_cli("init", "--name", "小熊相册")
            self.run_cli("add", "离线保存")
            with self.server() as port:
                def call(tool, status=200, **fields):
                    return self.api(port, "POST", "/api/tools", dict(tool=tool, **fields), status)
                analysis = call("analysis", action="suggest", lang="zh")
                self.assertEqual(analysis["total"], 13)
                for tool in SCHEMA:
                    draft = call(tool, action="suggest", feedback="优先试用")
                    self.assertEqual(draft["source"], "rules")
                    self.assertTrue(draft["records"])
                    self.assertTrue(all(valid(tool, row) for row in draft["records"]))
                    self.assertEqual(call(tool), dict(version=0, records=[]))
                checks = call("readiness", action="suggest")["records"]
                self.assertEqual(checks[0]["note"], "离线保存")
                self.assertTrue(all(r["state"] == "pending" for r in checks))
                call("readiness", 400, version=0, add=[dict(checks[0],state="pass")])
                call("readiness", 409, version=0, add=checks+checks)
                call("readiness", version=0, add=checks)
                call("readiness", 409, version=0, add=checks)
                call("calendar", 400, action="suggest", feedback="x"*401)
                self.assertEqual(len(self.api(port)["items"]), 1)

    def test_codex_import_preserves_manual_records_and_rejects_false_claims(self):
        from scripts.tool_suggestions import store_codex_drafts
        from scripts.toolbox import handle
        from board import Board, Problem
        info = self.run_cli("init")
        board = Board(self.a, info["instance"])
        sample = dict(title="初稿", status="draft", date="2026-12-16")
        with self.assertRaises(Problem):
            store_codex_drafts(board, {"calendar":dict(records=[dict(sample, status="published")],basis="声称已发")})
        store_codex_drafts(board, {"calendar":dict(records=[sample], basis="渠道待定")})
        state = handle(board, dict(tool="calendar"))
        self.assertEqual(state["records"], [])
        row = state["draft"]["records"][0]
        handle(board, dict(tool="calendar",version=0,item=dict(row,title="手工记录")))
        store_codex_drafts(board, {"calendar":dict(records=[dict(sample,title="新提议")],basis="新计划")})
        self.assertEqual(handle(board, dict(tool="calendar"))["records"][0]["title"],"手工记录")

    def test_finance_keeps_unknowns_and_currency_separate(self):
        from scripts.tool_suggestions import financial
        from datetime import date
        plan = dict(currency="CNY", price="19")
        p = dict(start="2026-11-01",end="2026-11-30",currency="CNY",buyers="10",gross="200",
                 refunds="0",marketing="25",costs="")
        def proposal(tool):
            return financial(tool, plan, [dict(p,currency="USD",marketing="1000"),p],
                             date(2026,12,1),lambda zh,en:zh)[0][0]
        self.assertEqual(proposal("unit"), dict(currency="CNY",price="19.00",refund="0.00",acquire="2.50",volume="10"))
        cash = proposal("cashflow")
        self.assertEqual(cash["in5"],"200.00")
        self.assertNotIn("opening",cash)
        self.assertNotIn("out5",cash)
