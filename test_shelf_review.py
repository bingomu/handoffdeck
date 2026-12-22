"""The collection forecast is a private, explicit snapshot, never a trigger for another board."""
import os
from datetime import date
from unittest.mock import patch

from board import Problem
from scripts import chat_shelf, shelf_review
from scripts.hub import Hub
from test_board import BoardFixture


class ShelfReviewTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / 'hub'),
                         HANDOFFDECK_QWEN='', HANDOFFDECK_UPDATE_CHECK_DISABLED='1')
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        for folder in (self.a, self.b):
            folder.mkdir()
        self.one, self.two = [self.hub.connect(dict(path=str(p), create=True, name='应用'))['instance']
                              for p in (self.a, self.b)]
        self.scope = self.hub.set_daily_scope(dict(revision=0, instances=[self.one]))
        self.key = 'b-' + self.two
        self.rating = dict(market=[7, 8, 6, 8, 7], cash=8, access=8, fit=9, days=3, route='product',
                           reason='有可交付的样品', trial='试卖一份，至少两人付款再继续', refs=[])
        self.request = dict(revision=1, shelf_revision=0, scope_revision=1)

    def seed(self):
        inbox = shelf_review.inbox(self.hub)
        self.assertEqual([p['key'] for p in inbox['items']], [self.key])
        return shelf_review.update(self.hub, dict(token=inbox['token'], ratings={self.key:self.rating}),
                                   curated=True)

    def read(self):
        with self.hub.registry() as db:
            return shelf_review.view(db, chat_shelf.read(db))

    def test_archive_is_local_to_saved_projects_and_independent_of_scores_or_stage(self):
        before = self.seed()
        change = dict(key=self.key, status='pending', revision=0, scope_revision=1, shelf_revision=0)
        def move(**fields):
            with self.hub.registry(write=True) as db:
                return shelf_review.save_archive(db, dict(change, **fields))

        for invalid in (dict(key='b-' + self.one), dict(key='c-unknown'), dict(status='delete'),
                        dict(scope_revision=0), dict(shelf_revision=2), dict(revision=False)):
            with self.assertRaises(Problem):
                move(**invalid)
        with patch.object(self.hub, 'projects', side_effect=AssertionError('unexpected board scan')):
            self.assertEqual(move(), dict(revision=1, entries={self.key:'pending'}))
            with self.assertRaises(Problem):
                move(status='restore')
            self.assertEqual(move(status='pass', revision=1)['entries'], {self.key:'pass'})
        self.assertEqual(shelf_review.inbox(self.hub)['items'][0]['archive'], 'pass')
        self.assertEqual(self.read(), before)
        self.assertEqual(self.hub.daily_scope(), self.scope)
        self.hub.set_daily_scope(dict(revision=1, instances=[self.one, self.two]))
        with self.hub.registry() as db:
            self.assertEqual(shelf_review.collection(db)['archive']['entries'], {})
        self.hub.set_daily_scope(dict(revision=2, instances=[self.one]))
        self.assertEqual(move(status='restore', revision=2, scope_revision=3)['entries'], {})
        self.assertEqual(self.read(), before)

    def test_batch_archive_fails_as_a_unit_and_writes_one_revision(self):
        folder = self.a.parent / 'third'
        folder.mkdir()
        other = 'b-' + self.hub.connect(dict(path=str(folder), create=True, name='工具'))['instance']
        keys = [self.key, other]
        request = dict(keys=keys, status='pending', revision=0, scope_revision=1, shelf_revision=0)
        def move(**fields):
            with self.hub.registry(write=True) as db:
                return shelf_review.save_archive(db, dict(request, **fields))

        for invalid in ([], keys[0], [None], [keys[0]] * 2, keys + ['unknown'], keys + ['b-' + self.one]):
            with self.assertRaises(Problem):
                move(keys=invalid)
        with self.assertRaises(Problem):
            move(key=self.key)
        self.assertEqual(move(), dict(revision=1, entries=dict.fromkeys(keys, 'pending')))
        with self.assertRaises(Problem):
            move(status='restore')
        self.assertEqual(move(revision=1, status='pass', keys=[other])['entries'],
                         {self.key:'pending', other:'pass'})
        self.assertEqual(move(revision=2, status='restore'), dict(revision=3, entries={}))
        self.assertEqual(self.hub.daily_scope(), self.scope)
        self.assertEqual(self.read()['revision'], 0)

    def test_only_manual_update_changes_rank_and_preserves_potential_on_hold(self):
        with patch.object(self.hub, 'projects', wraps=self.hub.projects) as fetch:
            ranked = self.seed()
            fetch.assert_called_once_with(instances=[self.two])
        row = ranked['rows'][self.key]
        self.assertEqual(row['potential'], 72.5)
        self.assertGreater(row['priority'], 70)
        self.hub.stage(self.two, dict(stage='paused', stage_version=self.hub.stage(self.two)['stage_version']), partial=True)
        before = self.read()
        self.assertTrue(before['rows'][self.key]['changed'])
        self.assertEqual(before['rows'][self.key]['priority'], row['priority'])
        self.assertEqual(before['revision'], 1)
        new = shelf_review.update(self.hub, self.request)
        self.assertEqual(new['rows'][self.key]['priority'], 0)
        self.assertEqual(new['rows'][self.key]['potential'], 72.5)
        self.assertEqual(self.hub.daily_scope(), self.scope)
        with self.assertRaises(Problem):
            shelf_review.update(self.hub, self.request)
        self.assertEqual(self.read(), new)

    def test_scope_changes_and_invalid_ratings_cannot_replace_results(self):
        snapshot = self.seed()
        for bad in (dict(cash=True), dict(market=[8]*4), dict(days=6),
                    dict(refs=[dict(title='来源',url='http://localhost/')])):
            with self.assertRaises(Problem):
                shelf_review.update(self.hub, dict(token=shelf_review.inbox(self.hub)['token'],
                                    ratings={self.key:dict(self.rating, **bad)}), curated=True)
        self.assertEqual(self.read(), snapshot)
        self.hub.set_daily_scope(dict(revision=1, instances=[self.two]))
        with self.assertRaises(Problem):
            shelf_review.update(self.hub, self.request)
        self.assertEqual(self.read()['rows'], {})
        self.assertEqual(self.read()['revision'], 1)

    def test_recent_sales_change_payment_not_market_and_exclude_demo_and_refunds(self):
        self.seed()
        period = dict(end=str(date.today()), buyers='2', gross='32', source='客户订单')
        real = self.hub.projects(instances=[self.two])[0]
        for i, change in enumerate((dict(source='模拟'),dict(refunds='32'),dict(buyers='0'),{}),1):
            sample = dict(real, journey=dict(draft=False, periods=[dict(period, **change)]))
            with patch.object(self.hub,'projects',return_value=[sample]):
                reviewed = shelf_review.update(self.hub, dict(self.request, revision=i))
            row = reviewed['rows'][self.key]
            self.assertEqual(row['cash'], 8 if change else 10)
            self.assertEqual(row['potential'], 72.5)
