"""A Codex summary must never register a board or change the daily selection."""
import os
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from board import Problem
from scripts import chat_shelf, shelf_review
from scripts.hub import Hub


class ChatShelfTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.ids = [str(uuid.uuid4()) for _ in range(5)]
        env = patch.dict(os.environ, CODEX_HOME=str(root), CODEX_THREAD_ID=self.ids[0],
                         HANDOFFDECK_HOME=str(root / 'hub'))
        env.start()
        self.addCleanup(env.stop)
        self.index = root / 'state_5.sqlite'
        with sqlite3.connect(self.index) as db:
            db.execute("CREATE TABLE threads(id, source, archived, creator_account_id, updated_at, thread_source)")
            for i, uid in enumerate(self.ids):
                db.execute("INSERT INTO threads VALUES(?,?,?,?,?,?)",
                           (uid, 'vscode', i == 2, 'other' if i == 3 else 'owner', 1700010000 + i,
                            'subagent' if i == 4 else 'user'))
        self.hub = Hub()

    def item(self, name, index, *aliases):
        return dict(name=name, group='web', stage='prototype', summary='按场景选工具', progress='可预览',
                    aliases=list(aliases), threads=[dict(id=self.ids[index], title='原型与进展')])

    def read(self):
        with self.hub.registry() as db:
            return chat_shelf.read(db)

    def test_archive_follows_renamed_chat_even_when_newest_thread_changes(self):
        chat_shelf.save(self.hub, dict(revision=0, items=[self.item('Tiny Deck', 0)]))
        change = dict(key='c-' + self.ids[0], status='pass', revision=0, scope_revision=0, shelf_revision=1)
        with self.hub.registry(write=True) as db:
            shelf_review.save_archive(db, change)
        chat_shelf.save(self.hub, dict(revision=1, items=[self.item('小卡片', 1, 'Tiny Deck')]))
        latest = 'c-' + self.ids[1]
        self.index.unlink()
        with self.hub.registry(write=True) as db:
            shelf = chat_shelf.read(db)
            self.assertEqual(shelf_review.collection(db)['archive']['entries'], {latest:'pass'})
            with self.assertRaises(Problem):
                shelf_review.save_archive(db, dict(change, revision=1, status='restore'))
            restore = dict(change, key=latest, revision=1, shelf_revision=2, status='restore')
            self.assertEqual(shelf_review.save_archive(db, restore)['entries'], {})
            self.assertEqual(shelf_review.collection(db)['archive']['entries'], {})
            self.assertEqual(chat_shelf.read(db), shelf)

    def test_one_off_merge_and_later_registration(self):
        before = self.hub.daily_scope()
        a = self.item('Tiny Deck', 0)
        b = self.item('小卡片', 1, 'tiny-deck')
        self.assertEqual(chat_shelf.save(self.hub, dict(revision=0, items=[a, b])),
                         dict(revision=1, count=1))
        self.assertEqual(chat_shelf.save(self.hub, dict(revision=1, items=[b]))['revision'], 1)
        self.index.unlink()
        data = self.read()
        self.assertEqual([t['id'] for t in data['items'][0]['threads']], self.ids[1::-1])
        self.assertEqual(self.hub.daily_scope(), before)
        with self.hub.registry(write=True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM projects").fetchone()[0], 0)
            self.assertEqual(chat_shelf.read(db, overview=True), dict(count=1, revision=1))
            db.execute("INSERT INTO projects VALUES('one','/test','TINYDECK',0)")
        self.assertEqual(self.read()['items'], [])
        with self.hub.registry(write=True) as db:
            db.execute("DELETE FROM projects WHERE instance='one'")
        self.assertEqual(self.read(), data)

    def test_reject_unsafe_ambiguous_or_stale_without_partial_write(self):
        a, b = self.item('灯', 0), self.item('手册', 1)
        for bad in (self.item('灯', 2), self.item('灯', 3), self.item('灯', 4),
                    self.item('灯', 0, 'https://example.org'), self.item('别的业务', 0),
                    dict(b, threads=[dict(id='elsewhere', title='浏览')]),
                    dict(b, progress='/' + 'local-path'), dict(b, group='unlisted')):
            with self.subTest(bad=bad), self.assertRaises(Problem):
                chat_shelf.save(self.hub, dict(revision=0, items=[a, bad]))
            self.assertEqual(self.read()['count'], 0)
        chat_shelf.save(self.hub, dict(revision=0, items=[a,b]))
        with self.assertRaises(Problem):
            chat_shelf.save(self.hub, dict(revision=0, items=[a]))
        with self.assertRaises(Problem):
            chat_shelf.save(self.hub, dict(revision=1, items=[self.item('灯', 1)]))
        self.assertEqual(self.read()['count'], 2)
