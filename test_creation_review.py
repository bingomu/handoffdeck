"""Review happens entirely inside one disposable board."""
from unittest.mock import patch
from board import Board, Problem
from scripts import creation, creation_review as review
from test_board import BoardFixture


class ReviewTest(BoardFixture):
    def setUp(self):
        super().setUp()
        self.a.mkdir()
        self.uid = Board(self.a).init()["instance"]
        self.b = Board(self.a, self.uid)
        def event(t, n, user, text):
            return dict(thread=t, segment=t, id=t+":"+str(n), line=n, at="2026-12-18T16:00:00Z",
                        role="user" if user else "assistant", text=text, hash=creation.digest(text))
        self.data = dict(coverage={}, notes=[], commits=[
            dict(id="abd1234"+"1"*33, text="change toolbar", at="2026-12-18T17:00:00Z"),
            dict(id="d86e45b"+"3"*33, text="add menu", at="2026-12-18T17:00:01Z")],
            messages=[event("a", 1, True, "希望把工具合并。"), event("b", 1, False, "其他对话"),
                      event("a", 2, False, "本轮提交 abd1234，已合并。")])
        mock = patch.object(review.creation_sources, "collect", return_value=self.data)
        mock.start()
        self.addCleanup(mock.stop)
        mock = patch.object(review.assist, "_settings", return_value=None)
        mock.start()
        self.addCleanup(mock.stop)

    def drafts(self):
        return creation.archive(self.b)["review"]["drafts"]

    def test_daily_only_new_no_model_duplicate_or_reconnect(self):
        import os
        from datetime import datetime, timedelta
        from scripts import creation_daily as daily
        from scripts.hub import Hub, summary
        with patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "registry")):
            hub = Hub()
            hub.remember(self.b, self.b.info())
            review.organize(self.b, {"lang":"zh"})
            daily.enable(hub, self.b)
            self.assertEqual(summary(self.b)["new_creation"], 0)
            # An answer arriving after a previous review must not cause a second decision.
            self.data["messages"].append(dict(self.data["messages"][0], text="需要增加新功能", id="a:5", line=5))
            when = datetime.fromisoformat(daily.due_day(datetime.now())) + timedelta(days=1, hours=9, minutes=15)
            with patch.object(review, "_classify", side_effect=AssertionError):
                self.assertEqual(daily.tick(hub, when - timedelta(minutes=1))["checked"], 0)
                self.assertEqual(daily.tick(hub, when)["added"], 1)
                self.assertEqual(daily.tick(hub, when)["checked"], 0)
                self.data["messages"].append(dict(self.data["messages"][2], id="a:6", line=6))
                self.assertEqual(daily.tick(hub, when + timedelta(days=1))["added"], 0)
            self.assertEqual(summary(self.b)["new_creation"], 1)
            fresh = [d for d in self.drafts() if d.get("unseen")]
            self.assertEqual(len(fresh), 1)
            review.select_drafts(self.b, dict(ids=[fresh[0]["id"]]), confirm=False)
            self.assertEqual(summary(self.b)["new_creation"], 0)
            self.assertFalse(creation.archive(self.b)["statements"])
            hub.disconnect(self.uid)
            hub.remember(self.b, self.b.info())
            self.assertEqual(daily.tick(hub, when + timedelta(days=2))["checked"], 0)

    def test_batch_checks_the_whole_selection_and_keeps_excerpts_private(self):
        review.organize(self.b, {"lang":"zh"})
        ids = [d["id"] for d in self.drafts()]
        for bad in ([], ids * 2, ids + ["stale"]):
            with self.assertRaises(Problem):
                review.select_drafts(self.b, dict(ids=bad, confirmed=True), confirm=True)
        self.assertFalse(creation.archive(self.b)["statements"])
        with self.assertRaises(Problem):
            review.select_drafts(self.b, dict(ids=ids, confirmed=1), confirm=True)
        result = review.select_drafts(self.b, dict(ids=ids, confirmed=True), confirm=True)
        self.assertEqual(result, {"saved": 2})
        with self.assertRaises(Problem):
            review.select_drafts(self.b, dict(ids=ids, confirmed=True), confirm=True)
        rows = creation.archive(self.b)["statements"]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertTrue(row["links"])
            self.assertNotIn("text", row["links"][0])

    def test_only_explicit_review_promotes_with_private_excerpt_and_public_reference(self):
        self.assertEqual(review.organize(self.b, {"lang":"zh"}), {"added":2})
        d, git = self.drafts()
        self.assertEqual([e["type"] for e in d["evidence"]], ["user", "assistant", "git"])
        self.assertNotIn("其他对话", str(d))
        self.assertEqual(git["kind"], "待归属")
        self.assertEqual(creation.archive(self.b)["statements"], [])
        self.assertNotIn("creation-review", str(self.b.board()))
        review.change(self.b, dict(id=d["id"], status="excluded"))
        review.organize(self.b, {"lang":"zh"})
        self.assertEqual(len(self.drafts()), 2)
        fields = {k:d[k] for k in creation.LIMITS}
        form = dict(fields, confirmed=True, ref={}, corrects=0, draft=d["id"])
        with self.assertRaises(Problem):
            creation.statement(self.b, form)
        review.change(self.b, dict(id=d["id"], status="pending"))
        with self.assertRaises(Problem):
            creation.statement(self.b, dict(form,confirmed=False))
        creation.statement(self.b, dict(form,human="核对后调整"))
        with self.assertRaises(Problem):
            creation.statement(self.b, form)
        stmt, = creation.archive(self.b)["statements"]
        self.assertEqual(self.drafts()[0]["seq"],stmt["seq"])
        self.assertEqual(stmt["human"],"核对后调整")
        self.assertNotIn("text",stmt["links"][0])
        self.assertEqual(stmt["links"][0]["hash"], self.data["messages"][0]["hash"])
        creation.statement(self.b,dict(fields, confirmed=True, ref={}, corrects=stmt["seq"]))
        self.assertEqual(creation.archive(self.b)["statements"][0]["links"],stmt["links"])
        self.assertEqual(review.organize(self.b, {"lang":"zh"})["added"],0)

    def test_agent_import_checks_target_source_role_and_excerpt(self):
        entry = dict.fromkeys(creation.LIMITS,"建议核对")
        e = review._ref(self.data["messages"][0])
        entry.update(kind="需求", evidence=[e])
        history = dict(entries=[entry],instance=self.uid)
        with self.assertRaises(Problem):
            review.install_curated(self.b, dict(history,instance="other"))
        for change in [dict(text="虚构的要求"),dict(type="assistant"),dict(line=100),dict(hash="0"*64)]:
            with self.assertRaises(Problem):
                review.install_curated(self.b,dict(history,entries=[dict(entry,evidence=[dict(e,**change)])]))
        self.assertEqual(self.drafts(), [])
        self.assertEqual(review.install_curated(self.b,history)["added"],1)
        self.assertEqual(review.organize(self.b,{"lang":"zh"})["added"],0)
        self.assertEqual(self.drafts()[0]["status"],"pending")
        self.data["notes"]=[dict(id="N-test",at=e["at"],text="原始记录",hash="x",version=1)]
        self.assertEqual(review.organize(self.b,{"lang":"zh"})["added"],1)
        self.assertEqual(self.drafts()[-1]["kind"],"待归属")

    def test_close_reading_replaces_unreviewed_extract_only(self):
        review.organize(self.b, {"lang":"zh"})
        draft, other = self.drafts()
        entry = dict.fromkeys(creation.LIMITS,"精读建议")
        entry.update(kind="需求", evidence=draft["evidence"])
        history = dict(entries=[entry],instance=self.uid)
        self.assertEqual(review.install_curated(self.b,history)["added"],1)
        self.assertEqual([d["title"] for d in self.drafts()], [other["title"],"精读建议"])
        self.assertEqual(review.install_curated(self.b,history)["added"],0)
        review.change(self.b, dict(id=other["id"],status="excluded"))
        entry.update(kind="待归属", evidence=other["evidence"])
        self.assertEqual(review.install_curated(self.b,history)["added"],0)

    def test_explicit_intent_is_not_reclassified_by_model(self):
        for text, kind in [("我有个创意，按照片中的天气生成登山日记。","创意"),
                           ("发布先暂停，按第二种方案做本地相册。","决策"),
                           ("希望支持编辑封面。","需求"), ("修改一下文字颜色，太浅看不到。","修改意见")]:
            self.assertEqual(review._explicit(text), kind)
        self.data["messages"][0]["text"] = "希望支持编辑封面。"
        with patch.object(review,"_classify",return_value={"a:1":"修改意见"}) as classify:
            review.organize(self.b,{"lang":"zh"})
        classify.assert_called_once_with([])
        self.assertEqual(self.drafts()[0]["kind"], "需求")

    def test_model_cannot_manufacture_text_or_approve(self):
        with patch.object(review.assist,"_settings",return_value=True), \
             patch.object(review.assist,"_infer_json",return_value=[{"kind":"决策", "confirmed":True}]):
            review.organize(self.b,{"lang":"zh"})
        self.assertEqual(self.drafts()[0]["kind"],"需求")
        self.assertEqual(creation.archive(self.b)["statements"],[])
