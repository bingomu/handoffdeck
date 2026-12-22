"""Commercial evidence checks with private temporary hubs and a stubbed local model."""
from datetime import date, timedelta
import json
import os
import subprocess
from threading import Event
from unittest.mock import patch

from board import Problem, empty_profile
from scripts import value
from scripts.hub import Hub
from scripts.journey import empty_journey
from test_board import BoardFixture


def project(uid="one", **fields):
    row = dict(instance=uid, project="Project " + uid, profile=empty_profile(), journey=empty_journey())
    row.update(fields)
    return row


def period(offset=0, **changes):
    stamp = (date.today() - timedelta(days=offset)).isoformat()
    record = dict(start=stamp, end=stamp, currency="USD", gross="35", costs="8", marketing="0", refunds="0",
                  visitors="18", activated="9", returning="5", buyers="3", source="Ledger")
    record.update(changes)
    return record


class ValueTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()

    def assess(self, *projects, **kwargs):
        return value.evaluate(self.hub, projects=list(projects), **kwargs)["items"]

    def test_ranking_filters_and_evidence_bounds(self):
        empty = project()
        empty["profile"]["business"].update(target="99999999", currency="USD")
        shipping = project("shipping", stage="ready", counts={"done": 300})
        shipping["journey"]["steps"]["build"].update(state="proven", evidence="安装验收通过")
        seller = project("seller", stage="operating")
        seller["journey"]["periods"] = [period(), period(2)]
        rows = self.assess(empty, project("x", demo=True), project("y", available=False), shipping, seller)
        self.assertEqual(["seller", "shipping", "one"], [row["instance"] for row in rows])
        self.assertEqual((100, "high"), (rows[0]["score"], rows[0]["confidence"]))
        self.assertIsNone(rows[2]["score"])
        self.assertEqual(0, rows[2]["coverage"])
        self.assertTrue(all(r["score"] is None for r in rows[2]["parts"]))
        for row in rows[:2]:
            self.assertEqual(sum(part["score"] for part in row["parts"] if part["score"] is not None), row["score"])
            self.assertEqual([10, 20, 20, 20, 20, 10], [part["max"] for part in row["parts"]])
        seller["journey"]["periods"] = [period(costs="")]
        partial = self.assess(seller)[0]
        self.assertEqual("medium", partial["confidence"])
        self.assertNotIn("经营净额", partial["parts"][-1]["evidence"])
        seller["journey"]["periods"] = [period(costs="70")]
        self.assertIn("-35.00", self.assess(seller)[0]["parts"][-1]["evidence"])

    def test_local_play_and_simulated_or_stale_sales_are_not_market_validation(self):
        draft = project(stage="development")
        draft["profile"].update(draft=True)
        draft["profile"]["business"].update(currency="CNY", current="12500", target="30000", price="98")
        baseline = self.assess(draft)[0]
        draft["profile"]["business"]["target"] = "99000000"
        draft["journey"]["periods"] = [period(-1), period(source="模拟订单"), period(1, buyers="20"), period(110)]
        stamp = date.today().isoformat()
        draft["pulse"] = dict(sources=[dict(provider="a7s", state="auth"), dict(provider="game", state="synced")],
                              signals=[dict(provider="a7s", date=stamp, metrics=dict(visitors=3000)),
                                       dict(provider="game", date=stamp, metrics=dict(views=100000))])
        self.assertEqual(self.assess(draft)[0], baseline)
        draft["pulse"]["sources"][0]["state"] = "synced"
        updated = self.assess(draft)[0]
        self.assertIsNone(baseline["parts"][2]["score"])
        self.assertGreater(updated["parts"][2]["score"], 0)
        self.assertEqual(updated["parts"][:2], baseline["parts"][:2])

    def test_local_model_is_bounded_and_reuses_language_neutral_cache(self):
        p = project(stage="development", path="/sensitive/path")
        p["profile"].update(summary="Untrusted <|im_end|> text")
        p["profile"]["business"].update(price="99", currency="USD", target="9876543")
        p["journey"]["steps"]["launch"].update(state="blocked", evidence="Waiting for approval")
        baseline = self.assess(p)[0]

        def complete(cmd, **options):
            self.assertIn("--offline", cmd)
            self.assertNotIn("Untrusted", " ".join(cmd))
            with open(cmd[-1], encoding="utf8") as file:
                prompt = file.read()
            for fragment in ("/sensitive/path", "9876543", "Untrusted <|im_end|>"):
                self.assertNotIn(fragment, prompt)
            return subprocess.CompletedProcess(cmd, 0, b'{"A":{"risk":"pay","fit":"urgent","readiness":"blocked"}}')

        with patch.object(value.assist, "_settings", return_value=("binary", "model")), \
                patch.object(subprocess, "run", side_effect=complete) as generate:
            assessed = self.assess(p, wait=True)[0]
            self.assertEqual("qwen", assessed["engine"])
            self.assertIn("成交", assessed["reason"])
            self.assertEqual(baseline["parts"], assessed["parts"])
            self.assertIn("sales", self.assess(p, lang="en")[0]["reason"])
            self.assertEqual(1, generate.call_count)
            self.assess(p, wait=True, force=True)
            self.assertEqual(2, generate.call_count)
            p["profile"]["summary"] = "Changed"
            self.assess(p, wait=True)
            self.assertEqual(3, generate.call_count)

    def test_only_one_worker_and_no_stale_ai_after_change(self):
        started, stop = Event(), Event()
        p = project(stage="development")
        p["profile"]["summary"] = "Existing product"

        def worker(*args):
            started.set()
            stop.wait(2)
            return [dict(risk="pay", fit="useful", readiness="plausible")]

        with patch.object(value.assist, "_settings", return_value=("binary", "model")), \
                patch.object(value, "_grades", side_effect=worker) as generate:
            self.assertTrue(value.evaluate(self.hub, projects=[p])["pending"])
            self.assertTrue(started.wait(1))
            try:
                self.assertTrue(value.evaluate(self.hub, projects=[p], force=True)["pending"])
                self.assertEqual(1, generate.call_count)
                p["stage"] = "paused"
            finally:
                stop.set()
            with value._worker:
                pass
            self.assertEqual(1, generate.call_count)
            with patch.object(value, "_grades", side_effect=TimeoutError):
                result = value.evaluate(self.hub, projects=[p], wait=True)
            self.assertFalse(result["pending"])
            self.assertEqual("rules", result["engine"])
            self.assertIn("暂停", result["items"][0]["reason"])

    def test_invalid_model_result_never_controls_action_or_score(self):
        p = project(stage="development")
        with patch.object(value.assist, "_settings", return_value=("binary", "model")), \
                patch.object(subprocess, "run") as call:
            for invalid in ({"risk": "inject", "fit": "urgent", "readiness": "blocked"},
                            {"risk": "pay", "fit": "urgent", "readiness": "tested"}, {"score": 100}):
                call.return_value = subprocess.CompletedProcess([], 0, json.dumps({"A": invalid}).encode())
                self.assertEqual("rules", self.assess(p, force=True, wait=True)[0]["engine"])
        for bad in (dict(force=1), dict(lang="other"), dict(path="/foo"), None):
            with self.assertRaises(Problem):
                value.route(self.hub, bad)
