import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
import uuid
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from scripts import activity_history as history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve()
        env = patch.dict(os.environ, {'CODEX_HOME': str(self.home), 'CODEX_THREAD_ID': ''})
        env.start()
        self.addCleanup(env.stop)
        (self.home / 'sessions').mkdir()
        self.base = int(datetime(2024, 3, 15, 12).timestamp())
        self.app = self.home / 'App One'
        self.app.mkdir()
        self.other = self.home / 'App One Copy'
        self.other.mkdir()
        self.chat = self.home / 'Codex/2024-03-15/new-chat'
        self.projects = [dict(instance='one', path=self.app), dict(instance='two', path=self.other)]
        self.db = sqlite3.connect(self.home / 'state_1.sqlite')
        self.db.execute('CREATE TABLE threads(id, cwd, rollout_path, source, thread_source, creator_account_id)')
        self.addCleanup(self.db.close)

    def add(self, cwd, events, source='user', owner='a'):
        thread = str(uuid.uuid4())
        path = self.home / 'sessions' / ('rollout-' + thread + '.jsonl')
        path.write_text(''.join(self.entry(*e) for e in events))
        self.db.execute("INSERT INTO threads VALUES (?,?,?,'vscode',?,?)",
                        (thread, str(cwd), str(path), source, owner))
        self.db.commit()
        return path

    def entry(self, offset, event, **fields):
        data = dict(timestamp=datetime.fromtimestamp(self.base+offset).astimezone().isoformat(),
                    type='event_msg', payload=dict(type=event, **fields))
        return json.dumps(data) + '\n'

    def scan(self, previous=None):
        return history.collect(self.projects, '2024-03-15', '2024-03-16', previous)

    def test_independent_turns_no_downtime_or_duplicate_estimates(self):
        self.add(self.app, [(0, 'task_started'), (220, 'task_complete'), (360, 'task_started'),
                            (460, 'agent_message'), (1460, 'task_complete')])
        self.add(self.app, [(50, 'task_started'), (260, 'task_complete')])
        commits = [self.base+n for n in (220, 3000, 3040)]
        with patch.object(history, '_git', return_value=('ok', commits)):
            row = self.scan()['one']['days'][0]
        self.assertEqual((row['threads'], row['commits']), (2, 3))
        self.assertEqual((row['codexSeconds'], row['gitSeconds'], row['seconds']), (360, 640, 1000))

    def test_scoped_history_opens_only_board_and_explicitly_bound_chats(self):
        events = [(0, 'task_started'), (30, 'task_complete')]
        direct = self.add(self.app, events)
        bound = self.add(self.chat, events)
        self.add(self.chat, events)
        self.add(self.other, events)
        board = dict(self.projects[0], links=[[str(self.chat), bound.stem[-36:], '']])
        with patch.object(history, '_open', wraps=history._open) as reader:
            history.collect([board], '2024-03-15', '2024-03-16', scoped=True)
        self.assertEqual({call.args[0] for call in reader.call_args_list}, {direct, bound})

    def test_projectless_attribution_privacy_and_cache(self):
        path = self.add(self.chat, [])
        path.write_text(
            self.entry(0, 'task_started') +
            self.entry(5, 'item_completed', item=dict(type='CommandExecution', cwd=self.app.as_uri(),
                                                     command=['pwd'], aggregated_output=str(self.other))) +
            self.entry(80, 'task_complete', last_agent_message='sensitive') +
            self.entry(90, 'task_started') +
            self.entry(100, 'item_completed', item=dict(type='CommandExecution', cwd=self.chat.as_uri(),
                                                      command=['sh', '-c', f'cd "{self.other}" && pwd'])) +
            self.entry(120, 'task_complete') +
            self.entry(150, 'task_started') +
            self.entry(160, 'item_completed', item=dict(type='CommandExecution', cwd=self.chat.as_uri(),
                                                      command=['sh', '-c', f'ls "{self.app}"'])) +
            self.entry(180, 'task_complete', last_agent_message=str(self.app)) +
            self.entry(200, 'task_started', turn_attribution={'turn_trigger': 'automation_heartbeat'}) +
            self.entry(210, 'item_completed', item=dict(type='FileChange', changes={str(self.app): {}})) +
            self.entry(240, 'task_complete') +
            self.entry(300, 'task_started') +
            self.entry(330, 'item_completed', item=dict(type='FileChange',
                                                       changes={str(self.app): {}, str(self.other): {}})) +
            self.entry(350, 'task_complete'))
        self.add(self.app, [(0, 'task_started'), (240, 'task_complete')], source='subagent')
        results = self.scan()
        self.assertEqual(results['one']['days'][0]['seconds'], 80)
        self.assertEqual(results['two']['days'][0]['seconds'], 30)
        for text in [str(self.app), 'sensitive', path.name, 'pwd']:
            self.assertNotIn(text, json.dumps(results))
        with patch.object(history, '_open', side_effect=AssertionError):
            self.assertEqual(self.scan(results), results)
        with path.open('a') as f:
            f.write(self.entry(500, 'task_started') +
                    self.entry(520, 'item_completed', item=dict(type='FileChange', changes={str(self.app): {}})) +
                    self.entry(560, 'task_complete'))
        self.assertEqual(self.scan(results)['one']['days'][0]['seconds'], 140)

    def test_midnight_and_account_boundary(self):
        self.add(self.app, [(43150, 'task_started'), (43250, 'task_complete')])
        self.assertEqual([d['seconds'] for d in self.scan()['one']['days']], [50, 50])
        self.add(self.app, [(100, 'task_started'), (130, 'task_complete')], owner='b')
        denied = self.scan()['one']
        self.assertEqual((denied['codex'], denied['days']), ('denied', []))

    def test_git_scoped_to_checked_out_repo_and_cache_on_failure(self):
        (self.app / '.git').mkdir()
        text = f'{self.base}\n{self.base-86400}\n'.encode()
        with patch.object(history.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, text)) as cli:
            result = self.scan()
        cli.assert_called_once()
        self.assertIn('HEAD', cli.call_args.args[0])
        self.assertEqual(cli.call_args.kwargs['env']['GIT_ALLOW_PROTOCOL'], '')
        self.assertEqual(result['two']['git'], 'missing')
        self.assertEqual(result['one']['days'][0]['commits'], 1)
        with patch.object(history.subprocess, 'run', side_effect=PermissionError):
            stale = self.scan(result)['one']
        self.assertEqual(stale['git'], 'denied')
        self.assertEqual(stale['days'], result['one']['days'])

    def test_missing_history_and_bad_links_do_not_read_outside_home(self):
        row = self.add(self.app, [(0, 'task_started'), (150, 'task_complete')])
        before = self.scan()
        outside = self.home / row.name
        row.rename(outside)
        row.symlink_to(outside)
        self.assertEqual(self.scan()['one']['days'], [])
        prior = self.scan(before)['one']
        self.assertEqual((prior['codex'], prior['days']), ('partial', before['one']['days']))

    def tick(self, offset, total, last):
        return self.entry(offset, 'token_count', info={
            'total_token_usage': {'total_tokens': total},
            'last_token_usage': {'total_tokens': last}})

    def test_consumption_excludes_inherited_counts_and_repeated_snapshots(self):
        parent = self.add(self.app, [])
        parent.write_text(self.entry(0, 'task_started', turn_trigger='composer') +
                          self.tick(1, 1020, 20) + self.tick(2, 1020, 20) + self.tick(3, 1030, 10) +
                          self.entry(120, 'task_complete') +
                          self.entry(210, 'task_started', turn_trigger='heartbeat') +
                          self.tick(211, 1035, 5) + self.entry(220, 'task_complete'))
        child = self.add(self.other, [], source='subagent')
        child.write_text(self.entry(5, 'task_started') + self.tick(6, 2009, 9) +
                         self.entry(100, 'task_complete'))
        self.db.execute("ALTER TABLE threads ADD COLUMN created_at INTEGER")
        self.db.execute("UPDATE threads SET created_at=?", (self.base+5,))
        self.db.execute("CREATE TABLE thread_spawn_edges(parent_thread_id,child_thread_id)")
        self.db.execute("INSERT INTO thread_spawn_edges VALUES(?,?)", (parent.stem[8:], child.stem[8:]))
        self.db.commit()
        before = self.scan()
        self.assertEqual(before, self.scan(before))
        report = before['one']['usage']
        self.assertEqual([report[k] for k in ('turns','measured','threads','tokens','automationTokens','agentTokens')],
                         [1,1,1,44,5,9])
        self.assertEqual(before['one']['lifetime'][0]['seconds'], 120)
        self.assertFalse(before['two']['usage'].get('tokens'))
        parent.unlink()
        prior = self.scan(before)['one']
        self.assertEqual((prior['codex'], prior['usage']), ('partial', report))

    def test_time_and_unmetered_turns_are_independent_of_heatmap_range(self):
        from scripts import usage
        self.add(self.app, [(-86400, 'task_started'), (-86340, 'task_complete'),
                            (50, 'task_started'), (260, 'task_complete')])
        result = self.scan()['one']
        self.assertEqual(len(result['days']), 1)
        totals = usage.report(result, {'2024-03-15': 20}, '2024-03-16')
        self.assertEqual((totals['first'], totals['last'], totals['firstSource'], totals['elapsedDays']),
                         ('2024-03-14', '2024-03-15', 'codex', 3))
        self.assertEqual((totals['active'], totals['seconds'], totals['timed'], totals['estimate']), (2,80,20,60))
        self.assertEqual((totals['turns'], totals['tokens'], totals['partial']), (2,None,True))

    def test_explicit_segments_keep_costs_separate(self):
        first = self.add(self.chat, [])
        folder = first.parent / "2024/03/15"
        folder.mkdir(parents=True)
        first = first.rename(folder / first.name)
        next_id = str(uuid.uuid4())
        second = first.with_name(first.stem + '_' + next_id + '.jsonl')
        thread = first.stem[8:]
        self.db.execute('UPDATE threads SET rollout_path=? WHERE id=?', (str(second), thread))
        self.db.commit()
        for p, segment, file, amount in zip(self.projects, (thread,next_id), (first,second), (20,30)):
            p['links'] = [[str(self.chat), thread, segment]]
            file.write_text(self.entry(0, 'task_started') + self.tick(2, 800 + amount, amount) +
                            self.entry(4, 'task_complete'))
        result = self.scan()
        self.assertEqual([row['usage']['tokens'] for row in result.values()], [20,30])
