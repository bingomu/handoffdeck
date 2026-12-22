"""Daily sync is opt-in per board once the owner has made a selection."""
import os
from unittest.mock import patch

from board import Problem
from scripts import backlog, creation_daily, daily, decisions, evidence, history, pulse, research, version_history
from scripts.hub import Hub
from test_board import BoardFixture


class DailyScopeTest(BoardFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HANDOFFDECK_HOME=str(self.a.parent / 'hub'), HANDOFFDECK_QWEN='',
                         HANDOFFDECK_ARCHIFY='', HANDOFFDECK_UPDATE_CHECK_DISABLED='1')
        env.start()
        self.addCleanup(env.stop)
        self.hub = Hub()
        for folder in (self.a, self.b):
            folder.mkdir(exist_ok=True)
        self.one, self.two = [self.hub.connect(dict(path=str(p), create=True, name='同名'))['instance']
                              for p in (self.a, self.b)]

    def choose(self, *ids, revision=0):
        return self.hub.set_daily_scope(dict(revision=revision, instances=list(ids)))

    def test_daily_sync_filters_before_discovery_and_keeps_manual_exception(self):
        pulse.bind(self.hub, self.two, dict(provider='search_console', scope='second.example'))
        self.assertEqual(set(self.hub.daily_scope()['instances']), {self.one, self.two})
        self.choose(self.one)
        with patch('scripts.pulse.detect', return_value=set()) as detect:
            result = pulse.synchronize(self.hub, daily=True)
            self.assertEqual([p['instance'] for p in result['projects']], [self.one])
            self.assertEqual(result['browser_jobs'], [])
            detect.assert_called_once_with(self.a.resolve())
        self.assertEqual([j['instance'] for j in pulse.synchronize(self.hub,[self.two])['browser_jobs']], [self.two])
        self.assertEqual([p['instance'] for p in pulse.synchronize(self.hub,daily=True,background=True)['projects']], [self.one])
        self.assertEqual(self.hub.daily_scope()['instances'], [self.one])
        self.assertEqual(len(self.hub.projects()), 2)

    def test_scope_is_persistent_and_empty_is_not_all(self):
        self.choose()
        with self.assertRaises(Problem):
            self.choose(self.two)
        with self.assertRaises(Problem):
            self.choose('unknown', revision=1)
        self.assertEqual(Hub().daily_scope()['instances'], [])
        self.assertEqual(pulse.synchronize(Hub(),daily=True)['projects'], [])
        self.assertEqual(decisions.attention(self.hub)['checked'], 0)
        self.choose(self.one,revision=1)
        self.hub.disconnect(self.one)
        self.hub.connect(dict(path=str(self.a)))
        self.assertEqual(self.hub.daily_scope()['instances'], [])

    def test_daily_review_excludes_other_board_before_reading_its_contents(self):
        self.choose(self.one)
        limited = Hub(daily_only=True)
        self.assertEqual([p['instance'] for p in limited.projects()], [self.one])
        self.assertEqual([p['instance'] for p in evidence.inbox(limited)['jobs']], [self.one])
        self.assertTrue(all(p['instance']==self.one for p in research.inbox(limited)['jobs']))
        self.assertEqual([p['instance'] for p in backlog.inbox(limited)['held']], [self.one])
        self.assertEqual([p['instance'] for p in daily._snapshot(self.hub)[1]], [self.one])
        self.assertEqual(decisions.attention(self.hub)['checked'], 1)
        self.assertEqual(self.hub.stage(self.two)['stage'], 'unknown')

    def test_opted_in_history_and_watchers_skip_shelved_projects(self):
        self.choose(self.one)
        with self.hub.registry(write=True) as db:
            for uid, path in ((self.one, self.a), (self.two, self.b)):
                db.execute("INSERT INTO creation_watch(instance,path,links,day) VALUES(?,?,'[]','')", (uid,str(path.resolve())))
                db.execute("INSERT INTO version_watch(instance,path,enabled,day) VALUES(?,?,1,'')", (uid,str(path.resolve())))
        with patch('scripts.creation_daily.project_board', side_effect=ValueError) as read, \
             patch('scripts.launch.project_board', side_effect=ValueError) as open_board:
            creation_daily.tick(self.hub)
            version_history.tick(self.hub)
            read.assert_called_once_with(self.a.resolve(), self.one)
            open_board.assert_called_once_with(self.a.resolve(), self.one)
        with patch('scripts.activity_history.collect', return_value={}) as collect, \
             patch('scripts.operating_history.collect', return_value={}):
            history.refresh(self.hub, 'enable')
            self.assertEqual([p['instance'] for p in collect.call_args.args[0]], [self.one])
