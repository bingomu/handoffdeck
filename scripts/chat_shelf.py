"""One-off, reviewed Codex project summaries. No boards, workspace paths or recurring jobs."""
import json
import os
import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import datetime, timezone

from board import Problem
from scripts import history
from scripts.agent import _PRIVATE
from scripts.note_threads import _ID, _local_index_uri

GROUPS = ('web', 'extension', 'app', 'game', 'creative', 'content', 'skill')
STAGES = ('planning', 'prototype', 'development', 'local', 'released', 'operating', 'paused')


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS chat_shelf (
        id INTEGER PRIMARY KEY CHECK (id=1), revision INTEGER NOT NULL, items TEXT NOT NULL)""")


def _key(name):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', name).casefold())


def _names(item):
    return {_key(name) for name in [item['name'], *item['aliases']]}


def _ids(item):
    return {t['id'] for t in item['threads']}


def _saved(db):
    row = db.execute("SELECT revision,items FROM chat_shelf WHERE id=1").fetchone()
    return (row[0], json.loads(row[1])) if row else (0, [])


def _connected(db):
    names, threads = set(), set()
    for uid, path, name in db.execute("SELECT instance,path,name FROM projects WHERE demo=0"):
        names.add(_key(name))
        for _, thread, part in history.bindings(db, dict(instance=uid, path=path)):
            if not part:
                threads.add(thread)
    return names, threads


def read(db, *, overview=False):
    # Respect later registrations without deleting the conversation snapshot on registration.
    revision, items = _saved(db)
    if items:
        names, ids = _connected(db)
        items = [p for p in items if not (_names(p) & names or _ids(p) & ids)]
    result = dict(revision=revision, count=len(items))
    if not overview:
        result['items'] = items
    return result


def _text(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable()
            or _PRIVATE.search(value) or '://' in value or value.startswith('/')):
        raise Problem("项目合集只保存简短介绍与进展，请去掉原文、凭据、网址和路径。")
    return value.strip()


def _dates(ids):
    """Check exact supplied links once. Never read transcript files or index other chat titles."""
    uri = _local_index_uri()
    if not uri:
        raise Problem("未找到本机 Codex 对话索引。")
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        columns = {c[1] for c in db.execute("PRAGMA table_info(threads)")}
        filters = ["archived=0", "source IN ('vscode','cli')"]
        if 'thread_source' in columns:
            filters.append("(thread_source IS NULL OR thread_source IN ('user','agent_created_thread'))")
        for key in ('agent_role', 'agent_path', 'agent_nickname'):
            if key in columns:
                filters.append(f"NULLIF({key},'') IS NULL")
        args = []
        for key in ('creator_account_id', 'creator_user_id'):
            if key not in columns:
                continue
            anchor = os.environ.get('CODEX_THREAD_ID', '')
            owner = db.execute(f"SELECT NULLIF({key},'') FROM threads WHERE id=?", (anchor,)).fetchone()
            # Old single-owner indexes may contain chats that predate account metadata.
            if db.execute(f"SELECT count(DISTINCT NULLIF({key},'')) FROM threads").fetchone()[0] > 1:
                if not owner or not owner[0]:
                    raise Problem("无法核对当前 Codex 账号。")
                filters.append(f"{key}=?")
                args.append(owner[0])
            elif owner and owner[0]:
                filters.append(f"(NULLIF({key},'') IS NULL OR {key}=?)")
                args.append(owner[0])
        sql = "SELECT updated_at FROM threads WHERE id=? AND " + " AND ".join(filters)
        dates = {}
        for uid in ids:
            row = db.execute(sql, (uid, *args)).fetchone()
            if not row or type(row[0]) not in (int, float) or not 0 < row[0] < 253402300800:
                raise Problem("有原对话不可用、已归档或归属不符，未写入本次整理。")
            dates[uid] = datetime.fromtimestamp(row[0], timezone.utc).isoformat()
        return dates


def _validate(item):
    if (not isinstance(item, dict) or set(item) != {'name','aliases','group','stage','summary','progress','threads'}
            or item['group'] not in GROUPS or item['stage'] not in STAGES
            or not isinstance(item['aliases'], list) or not isinstance(item['threads'], list) or not item['threads']):
        raise Problem("请核对分类、阶段和原对话。")
    item = dict(item, name=_text(item['name'], 64), summary=_text(item['summary'], 125),
                progress=_text(item['progress'], 160), aliases=[_text(a, 64) for a in item['aliases']])
    if '' in _names(item):
        raise Problem("项目名或别名无效。")
    threads = {}
    for t in item['threads']:
        if (not isinstance(t, dict) or set(t) != {'id','title'} or not isinstance(t['id'], str)
                or not _ID.fullmatch(t['id'])):
            raise Problem("请核对原对话编号。")
        threads[t['id']] = dict(id=t['id'], title=_text(t['title'], 70))
    return dict(item, threads=list(threads.values()))


def save(hub, payload):
    """CLI only. Keep previous records on update, reject ambiguous merges and stale writes."""
    if (not isinstance(payload, dict) or set(payload) != {'revision','items'}
            or type(payload['revision']) is not int or not isinstance(payload['items'], list)
            or not payload['items']):
        raise Problem("请输入核对过的对话项目。")
    batch = [_validate(p) for p in payload['items']]
    dates = _dates(set().union(*map(_ids, batch)))
    with hub.registry(write=True) as db:
        rev, items = _saved(db)
        if rev != payload['revision']:
            raise Problem("合集已变化，请重新核对。", 409)
        registered, linked = _connected(db)
        for p in batch:
            names, ids = _names(p), _ids(p)
            if names & registered or ids & linked:
                raise Problem("项目已经接入，请勿重复收录。")
            matches = [i for i, old in enumerate(items) if names & _names(old) or ids & _ids(old)]
            if len(matches) > 1 or (matches and not names & _names(items[matches[0]])):
                raise Problem("名称和对话指向了不同项目，请先核对别名。")
            for t in p['threads']:
                t['updated_at'] = dates[t['id']]
            if matches:
                old = items.pop(matches[0])
                names = dict.fromkeys([*p['aliases'], old['name'], *old['aliases']])
                p['aliases'] = [a for a in names if a != p['name']]
                threads = {t['id']: t for t in old['threads'] + p['threads']}
                p['threads'] = list(threads.values())
            p['threads'].sort(key=lambda t: t['updated_at'], reverse=True)
            items.append(p)
        items.sort(key=lambda p: (p['threads'][0]['updated_at'], p['name']), reverse=True)
        if items != _saved(db)[1]:
            db.execute("INSERT OR REPLACE INTO chat_shelf VALUES (1,?,?)", (rev+1, json.dumps(items, ensure_ascii=False)))
        return read(db, overview=True)
