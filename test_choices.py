"""Only the chosen, current source can change, and only once."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
import os
from unittest.mock import patch

from board import Board, Problem
from scripts import choices, decisions
from scripts.hub import Hub
from test_board import BoardFixture


class ChoiceTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / "hub"), HANDOFFDECK_QWEN="")
        env.start()
        self.addCleanup(env.stop)
        self.h = Hub()
        self.source = Board(self.a)
        info = self.source.init("同名")
        self.h.remember(self.source, info)
        self.uid = info["instance"]
        self.task = self.source.add(dict(owner="human", title="请确认发行方式", note="原始记录"))
        self.ref = self.source.add(dict(owner="human", title="银行答复"))
        self.key = self.task["id"]
        self.brief = dict(question="先核实哪个方案？", checked=date.today().isoformat(),
                          options=[dict(label="甲", reason="成本低"), dict(label="乙", reason="便于维护")],
                          recommended=0, effect="advance", delay="尚未排期。", next="等回复后复核。",
                          refs=[dict(name="银行", id=self.ref["id"], version=0)],
                          evidence=[dict(source="资料", fact="未收到回复", url="https://example.org/")])

    def propose(self, **edits):
        choices.prepare(self.h, self.uid, self.key, 0, json.dumps(dict(self.brief, **edits)))
        a = next(a for a in decisions.attention(self.h)["actions"] if a["key"] == self.key)
        return dict(instance=self.uid, task=self.key, version=0, token=a["brief"]["token"], index=1)

    def test_nonrecommended_choice_is_atomic_and_does_not_complete_external_work(self):
        self.assertEqual(choices.inbox(self.h)["items"][0]["task"], self.key)
        body = self.propose()
        self.assertEqual(self.source.show(self.key), self.task)
        self.assertFalse(choices.inbox(self.h)["items"])

        def attempt(index):
            try:
                return choices.confirm(self.h, dict(body, index=index))
            except Problem as e:
                return e.status

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(attempt, [1, 1]))
        self.assertEqual(results.count(409), 1)
        b = self.source.show(self.key)
        self.assertEqual((b["version"], b["status"]), (1, "active"))
        self.assertTrue(b["note"].startswith("原始记录\n"))
        self.assertEqual(b["note"].count("本人选择「乙」"), 1)
        self.assertEqual(self.source.show(self.ref["id"]), self.ref)
        scan = decisions.attention(Hub())
        self.assertFalse(scan["actions"])
        self.assertEqual(scan["receipts"][0]["label"], "乙")
        self.source.update(self.ref["id"], dict(version=0, changes={"note": "已答复"}))
        again, = decisions.attention(self.h)["actions"]
        self.assertNotIn("brief", again)
        self.assertTrue(again["recheck"])

    def test_drift_during_commit_rolls_back_note_and_status(self):
        body = self.propose()
        update = Board.update

        def changed(board, *args, **kwargs):
            update(self.source, self.ref["id"], dict(version=0, changes={"note": "刚到的回复"}))
            return update(board, *args, **kwargs)

        with patch.object(Board, "update", changed), self.assertRaises(Problem):
            choices.confirm(self.h, body)
        self.assertEqual(self.source.show(self.key), self.task)
        self.assertNotIn("receipts", decisions.attention(self.h))
        with self.assertRaises(Problem):
            choices.confirm(self.h, body)

    def test_no_untrusted_fields_paused_swapped_or_stale_decisions(self):
        other = Board(self.b)
        info = other.init("同名")
        self.h.remember(other, info)
        other.add(dict(id=self.key, title=self.task["title"], owner="human"))
        old = self.propose()
        body = self.propose(recommended=1)
        for payload in [old, dict(body, instance=info["instance"]), dict(body, index=True), dict(body, status="done"),
                        dict(body, index=-1), dict(body, index=2), dict(body, version=1), dict(body, note="授权")]:
            with self.assertRaises(Problem):
                choices.confirm(self.h, payload)
        self.h.stage(self.uid, dict(stage="paused", stage_version=0), partial=True)
        with self.assertRaises(Problem):
            choices.confirm(self.h, body)
        self.h.disconnect(self.uid)
        self.h.remember(self.source, self.source.info())
        with self.assertRaises(Problem):
            choices.confirm(self.h, body)
        self.assertEqual(self.source.show(self.key), self.task)
        self.assertEqual(other.show(self.key)["version"], 0)

    def test_only_resolved_decisions_can_close(self):
        for bad in [dict(effect="complete"), dict(options=[]), dict(recommended=True),
                    dict(checked=str(date.today() - timedelta(days=31))),
                    dict(evidence=[dict(source="资料", fact="未知", url="javascript:alert(1)")])]:
            with self.assertRaises(Problem):
                self.propose(**bad)
        body = self.propose(effect="complete", refs=[], next="已确定首选方案。")
        choices.confirm(self.h, body)
        self.assertEqual(self.source.show(self.key)["status"], "done")
        self.assertFalse(decisions.attention(self.h)["actions"])
        self.source.update(self.key, dict(version=1, changes=dict(status="todo")))
        with self.assertRaises(Problem):
            choices.confirm(self.h, body)
        self.assertTrue(choices.inbox(self.h)["items"])
