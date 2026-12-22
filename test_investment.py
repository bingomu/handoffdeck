"""Private allocation decisions over synthetic market studies, without network or model calls."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
import os
from unittest.mock import patch
import uuid

from board import Board, Problem
from scripts import investment, research, value
from scripts.hub import Hub
from test_board import BoardFixture
import test_ideas
from test_research import report
from test_value import period


REVIEW = dict(resources="常用旅行笔记", goal="节省整理时间", move="用两份旧行程对比", risk="整理更慢就暂停",
              limits="仅有同类产品资料", fit=9, payoff=6, ease=7,
              coverage=dict(size=3, demand=3, edge=4, money=2, cost=1))


class InvestmentTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a), HANDOFFDECK_QWEN="",
                         HANDOFFDECK_ARCHIFY="", HANDOFFDECK_UPDATE_CHECK_DISABLED="1")
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        p = self.hub.create_idea(dict(id=str(uuid.uuid4()), name="足迹", idea="离线旅行手账", lang="zh"))
        self.uid = p["instance"]
        self.board = Board(p["path"], self.uid)

    def row(self):
        return value.evaluate(self.hub)["items"][0]

    def study(self, rating=6):
        job, = research.inbox(self.hub, self.uid)["jobs"]
        research.save(self.hub, self.uid, job["fingerprint"], json.dumps(report([rating] * 5)))
        job, = investment.inbox(self.hub)["jobs"]
        return job["fingerprint"]

    def test_dated_facts_requeue_priority_without_replacing_market_or_accepting_drafts(self):
        from scripts import evidence
        investment.save(self.hub, self.uid, self.study(), raw=json.dumps(REVIEW))
        prior = self.row()
        fingerprint = evidence.inbox(self.hub)["jobs"][0]["fingerprint"]
        record = dict(date=str(date.today()), level="accepted", source="Local installer audit")
        for wrong in (dict(kind="desktop", facts={"return": record}),
                      dict(kind="game", facts={"product": dict(record, source="")}),
                      dict(kind="game", facts={"product": dict(record, score=99)})):
            with self.assertRaises(Problem):
                evidence.save(self.hub, self.uid, fingerprint, json.dumps(wrong))
        doc = json.dumps(dict(kind="desktop", facts=dict(product=record)))
        evidence.save(self.hub, self.uid, fingerprint, doc)
        with self.assertRaises(Problem):
            evidence.save(self.hub, self.uid, fingerprint, doc)
        job, = investment.inbox(self.hub)["jobs"]
        self.assertEqual(job["evidence"]["verification"], 16)
        self.assertEqual(self.row()["market"], prior["market"])
        self.assertIsNone(self.row()["investment"]["score"])
        self.assertNotIn("observations", self.hub.projects(for_today=True)[0])
        with self.assertRaises(Problem):
            investment.save(self.hub, self.uid, prior["investment"]["fingerprint"], raw=json.dumps(REVIEW))
        investment.save(self.hub, self.uid, job["fingerprint"], raw=json.dumps(REVIEW))
        self.assertEqual(self.hub.projects(for_today=True)[0]["investment"]["score"], 71)

    def test_quadrants_include_both_thresholds_and_exclude_missing_studies(self):
        self.assertIsNone(self.row()["quadrant"])
        self.assertFalse(investment.inbox(self.hub)["jobs"])
        self.study(5)
        self.assertIsNone(self.row()["quadrant"])
        self.board.append_periods(dict(instance=self.uid, version=self.board.journey()["version"], commit=True,
                                       periods=[period(2, gross="", buyers="", costs="", activated="1", returning="")]))
        self.assertEqual(self.row()["quadrant"], "watch")
        self.study()
        self.assertEqual(self.row()["quadrant"], "test")
        self.board.append_periods(dict(instance=self.uid, version=self.board.journey()["version"], commit=True,
                                       periods=[period(gross="", buyers="", costs="", returning="", activated="3")]))
        self.hub.stage(self.uid, dict(revenue="earning", stage_version=1), partial=True)
        r = self.row()
        self.assertEqual((r["market"]["score"], r["verification"], r["quadrant"]), (60, 40, "invest"))
        self.study(5)
        self.assertEqual(self.row()["quadrant"], "maintain")

    def test_weighting_shared_across_planner_and_hub_without_leaking_notes(self):
        key = self.study()
        for extra in (dict(score=100), dict(fit=True), dict(coverage=dict(REVIEW["coverage"], size=5))):
            with self.assertRaises(Problem):
                investment.save(self.hub, self.uid, key, raw=json.dumps(dict(REVIEW, **extra)))
        self.assertIsNone(self.hub.projects(for_today=True)[0]["investment"]["score"])
        investment.save(self.hub, self.uid, key, raw=json.dumps(REVIEW))
        info = self.row()["investment"]
        self.assertEqual(info["parts"], dict(market=60, fit=90, payoff=60, ease=70))
        self.assertEqual((info["score"], info["reliability"]), (71, 65))
        self.assertEqual(self.hub.projects()[0]["investment"]["score"], 71)
        self.assertEqual(self.hub.projects(for_today=True)[0]["investment"], dict(score=71))
        self.hub.stage(self.uid, dict(stage="paused", stage_version=1), partial=True)
        job, = investment.inbox(self.hub)["jobs"]
        investment.save(self.hub, self.uid, job["fingerprint"], raw=json.dumps(REVIEW))
        self.assertEqual(self.row()["investment"]["parts"], info["parts"])
        for today in (True, False):
            self.assertEqual(self.hub.projects(for_today=today)[0]["investment"]["score"], 0)

    def test_http_accepts_owner_note_only_and_preserves_market_evidence(self):
        investment.save(self.hub, self.uid, self.study(), raw=json.dumps(REVIEW))
        before = self.row()
        key = before["investment"]["fingerprint"]
        payload = dict(instance=self.uid, fingerprint=key, note="每周只可投入两小时")
        with test_ideas.IdeaTest.service(self) as port:
            for extra in (dict(score=100), dict(reliability=100), dict(raw=json.dumps(REVIEW)), dict(fit=10)):
                self.api(port, "POST", "/api/investment-note", dict(payload, **extra), 400)
            self.api(port, "POST", "/api/value", dict(verification=100), 400)
            self.api(port, "POST", "/api/research", dict(payload, score=100), 400)
            self.api(port, "POST", "/api/investment-note", payload)
            self.api(port, "POST", "/api/investment-note", payload, 409)
        updated = self.row()
        self.assertEqual(updated["market"], before["market"])
        self.assertEqual(updated["verification"], before["verification"])
        info = updated["investment"]
        self.assertEqual((info["status"], info["score"], info["reliability"]), ("changed", None, 65))
        job, = investment.inbox(self.hub)["jobs"]
        self.assertEqual(job["context"]["owner_note"], payload["note"])
        for public in (research.inbox(self.hub, self.uid), self.hub.projects(for_today=True), self.hub.projects()):
            self.assertNotIn(payload["note"], json.dumps(public, ensure_ascii=False))

    def test_north_star_change_requeues_only_personal_review(self):
        investment.save(self.hub, self.uid, self.study(), raw=json.dumps(REVIEW))
        self.board.add(dict(title="检查排版"))
        self.assertFalse(investment.inbox(self.hub)["jobs"])
        profile = self.board.profile()
        profile["metric"].update(name="每周节省时间", target="60", unit="分钟")
        self.board.update_profile(profile)
        self.assertEqual(self.row()["investment"]["status"], "changed")
        self.assertFalse(research.inbox(self.hub)["jobs"])

    def test_review_tracks_okr_targets_but_ignores_routine_progress(self):
        profile = self.board.profile()
        profile["okrs"] = [dict(objective="提高复购", results=[
            dict(title="再次购买的用户数", current="2", target="10", unit="人")])]
        self.board.update_profile(profile)
        investment.save(self.hub, self.uid, self.study(), raw=json.dumps(REVIEW))
        profile = self.board.profile()
        profile["okrs"][0]["results"][0]["current"] = "3"
        self.board.update_profile(profile)
        self.assertFalse(investment.inbox(self.hub)["jobs"])
        profile = self.board.profile()
        profile["okrs"][0]["results"][0]["target"] = "30"
        self.board.update_profile(profile)
        job, = investment.inbox(self.hub)["jobs"]
        self.assertEqual(job["context"]["okrs"][0]["results"][0]["target"], "30")
        self.assertEqual(self.row()["investment"]["status"], "changed")

    def test_concurrent_edits_and_replaced_or_expired_study_disallow_stale_ranks(self):
        key = self.study()

        def save(_):
            try:
                return investment.save(self.hub, self.uid, key, raw=json.dumps(REVIEW))["status"]
            except Problem as exc:
                return exc.body["code"]

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(list(pool.map(save, range(2))), ["ready", "investment_conflict"])
        old = self.row()["investment"]["fingerprint"]
        fresh = self.study()
        self.assertIsNone(self.row()["investment"]["reliability"])
        with self.assertRaises(Problem):
            investment.save(self.hub, self.uid, old, raw=json.dumps(REVIEW))
        saved = investment.save(self.hub, self.uid, fresh, raw=json.dumps(REVIEW))
        expiry = date.fromisoformat(self.row()["market"]["reviewed"]) + timedelta(days=30)
        with patch.object(investment, "date", wraps=date) as clock, patch.object(value, "date", wraps=date) as day:
            day.today.return_value = clock.today.return_value = expiry
            self.assertIsNone(self.row()["investment"]["score"])
            self.assertFalse(investment.inbox(self.hub)["jobs"])
            self.assertNotIn("investment", self.hub.projects(for_today=True)[0])
            with self.assertRaises(Problem):
                investment.save(self.hub, self.uid, saved["fingerprint"], raw=json.dumps(REVIEW))
