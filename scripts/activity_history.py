"""Read-only local activity estimates. No message, filename or command is exported."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time as clock
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import unquote

from scripts.note_threads import _ID, _local_index_uri

# A day is a local calendar day, including on clock-change weekends.
def _midnight(day):
    return int(datetime.combine(day, time.min).timestamp())


def _day(t):
    return date.fromtimestamp(t)


def _git(path, start, stop):
    """Current checkout history only. No inherited repo, hooks, pager, network or patch generation."""
    if not (path / '.git').exists() or (path / '.git').is_symlink():
        return 'missing', []
    env = {'PATH': os.defpath, 'GIT_NO_LAZY_FETCH': '1', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': '',
           'GIT_OPTIONAL_LOCKS': '0', 'LC_ALL': 'C', 'GIT_CEILING_DIRECTORIES': str(path.parent)}
    git = shutil.which('git', path=os.defpath + ':/opt/homebrew/bin:/usr/local/bin')
    if not git:
        return 'missing', []
    cmd = [git, '--no-pager', '--no-replace-objects', '-c', 'core.hooksPath=' + os.devnull,
           '-c', 'core.fsmonitor=false', '-c', 'log.showSignature=false', '-C', str(path),
           'log', '--no-show-signature', '--no-notes', '--format=%ct', 'HEAD', '--']
    try:
        p = subprocess.run(cmd, env=env, timeout=20, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode:
            if b'Permission denied' in p.stderr or b'dubious ownership' in p.stderr:
                return 'denied', []
            if b'bad revision' in p.stderr or b'does not have any commits' in p.stderr:
                return 'missing', []
            return 'error', []
        return 'ok', [int(v) for v in p.stdout.splitlines() if v.isdigit() and start <= int(v) < stop]
    except PermissionError:
        return 'denied', []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 'error', []


def _roots(projects):
    roots = {str(path): uid for uid, path in projects.items()}
    # A registered linked worktree may have moved between previous Codex threads.
    # Accept only paths explicitly paired by Git's reciprocal pointers.
    aliases = defaultdict(set)
    for uid, path in projects.items():
        marker = path / '.git'
        try:
            if not marker.is_file() or marker.is_symlink():
                continue
            link = marker.read_text().strip()
            if not link.startswith('gitdir: '):
                continue
            meta = (path / link[8:]).resolve()
            common = meta.parent.parent
            if meta.parent.name != 'worktrees' or common.name != '.git' or (
                    Path((meta / 'gitdir').read_text().strip()).resolve() != marker):
                continue
            aliases[str(common.parent)].add(uid)
            for entry in meta.parent.iterdir():
                if entry.is_symlink() or not entry.is_dir():
                    continue
                peer = Path((entry / 'gitdir').read_text().strip())
                if peer.is_absolute() and peer.name == '.git' and not peer.is_symlink() and peer.is_file():
                    if peer.read_text().strip() == 'gitdir: ' + str(entry):
                        aliases[str(peer.parent)].add(uid)
        except (OSError, UnicodeError, RuntimeError):
            continue
    for root, owners in aliases.items():
        if len(owners) == 1:
            roots.setdefault(root, next(iter(owners)))
    return roots


def _owner(value, roots):
    if not isinstance(value, str):
        return None
    if value.startswith('file:///'):
        value = unquote(value[7:])
    if not os.path.isabs(value):
        return None
    path = os.path.normpath(value)
    while path != os.path.dirname(path):
        if path in roots:
            return roots[path]
        path = os.path.dirname(path)
    return None


def _threads(db, start, stop):
    db.execute('PRAGMA query_only=ON')
    db.execute('BEGIN')
    columns = {x[1] for x in db.execute('PRAGMA table_info(threads)')}
    filters = ["source IN ('cli', 'vscode')"]
    params = []
    if 'thread_source' in columns:
        filters.append("(thread_source IN ('user','agent_created_thread') OR thread_source IS NULL)")
    for key in ('agent_path', 'agent_role', 'agent_nickname'):
        if key in columns:
            filters.append(f"NULLIF({key}, '') IS NULL")
    if 'created_at' in columns and 'updated_at' in columns:
        filters.extend(['created_at < ?', 'updated_at >= ?'])
        params.extend([stop, start])
    for key in ('creator_account_id', 'creator_user_id'):
        # Older records can have no owner. Do not combine accounts on a shared machine.
        if key in columns and db.execute(f'SELECT COUNT(DISTINCT {key}) FROM threads').fetchone()[0] > 1:
            anchor = os.environ.get('CODEX_THREAD_ID', '')
            if not _ID.fullmatch(anchor) or not db.execute(
                    f'SELECT 1 FROM threads WHERE id=? AND {key} IS NOT NULL', (anchor,)).fetchone():
                raise PermissionError
            filters.append(f'{key}=(SELECT {key} FROM threads WHERE id=?)')
            params.append(anchor)
    return db.execute('SELECT id, cwd, rollout_path FROM threads WHERE ' + ' AND '.join(filters), params).fetchall()


def _rollout(home, thread, name):
    if not isinstance(thread, str) or not _ID.fullmatch(thread) or not isinstance(name, str):
        raise ValueError
    path = Path(name)
    if path.suffix == '.jsonl' and not path.exists():
        path = Path(name + '.zst')
    if path.is_symlink() or not re.search(thread + r'(?:_[a-f0-9-]{36})?\.jsonl(?:\.zst)?$', path.name):
        raise ValueError
    if not any((home / d) in path.resolve().parents for d in ('sessions', 'archived_sessions')):
        raise ValueError
    if not path.is_file():
        raise FileNotFoundError
    return path


@contextmanager
def _open(path):
    if path.suffix != '.zst':
        with path.open('rb') as source:
            yield source
        return
    binary = shutil.which('zstd', path=os.defpath + ':/opt/homebrew/bin:/usr/local/bin')
    if not binary:
        raise FileNotFoundError
    with subprocess.Popen([binary, '-dcq', '--', str(path)], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={'PATH': os.defpath}) as p:
        with p.stdout as source:
            yield source
        if p.wait(timeout=5) != 0:
            raise OSError


# Only inspect record headers, timestamps and structured filesystem fields. In
# particular a project path in a prompt, search, summary or tool output is not evidence.
_TIME = re.compile(br'"timestamp"\s*:\s*"([0-9T+.:Z-]+)"')
_TRIGGER = re.compile(br'"turn_trigger"\s*:\s*"([^"]+)"')
_EVENT = re.compile(br'"payload"\s*:\s*\{\s*"type"\s*:\s*"(\w+)"')
_ITEM = re.compile(br'"item"\s*:\s*\{\s*"type"\s*:\s*"(\w+)"')
_CWD = re.compile(br'(?<!\\)"cwd"\s*:\s*("(?:[^"\\]|\\.)*")')
_TID = re.compile(br'"thread_id"\s*:\s*"([a-f0-9-]+)"')


_CD = re.compile(r"""^\s*cd\s+(?:--\s+)?(?:'([^']+)'|"([^"]+)"|([^\s;&|]+))\s*(?:[;&\n]|$)""")


def _command_owner(line, roots):
    loc = _CWD.search(line)
    if not loc:
        return None
    cwd = json.loads(loc[1])
    if cwd.startswith('file:///'):
        cwd = unquote(cwd[7:])
    # Some shells are launched in the generated chat directory, then immediately
    # cd into the actual checkout. Never evaluate the shell or scan other arguments.
    if b'cd ' in line[:2048] and line.endswith(b'\n'):
        item = json.loads(line)['payload']['item']
        command = item.get('command')
        if isinstance(command, list) and command and isinstance(command[-1], str):
            match = _CD.match(command[-1])
            if match:
                return _owner(os.path.join(cwd, next(s for s in match.groups() if s)), roots)
    return _owner(cwd, roots)


def _entries(source):
    # Oversized tool output may contain base64 media. Never buffer a whole rollout.
    limit = 256 * 1024
    while True:
        line = source.readline(limit)
        if not line:
            return
        if not line.endswith(b'\n'):
            while True:
                tail = source.readline(limit)
                if not tail or tail.endswith(b'\n'):
                    break
        head = line[:1024]
        if b'event_msg' not in head[:160] and b'turn_context' not in head[:160]:
            continue
        stamp = _TIME.search(head)
        if not stamp:
            continue
        try:
            t = int(datetime.fromisoformat(stamp[1].decode().replace('Z', '+00:00')).timestamp())
            if b'turn_context' in head[:160] and b'event_msg' not in head[:160]:
                yield t, b'context', line
            else:
                kind = _EVENT.search(head)
                if kind:
                    yield t, kind[1], line
        except (ValueError, OverflowError, OSError):
            continue


def _scan(source, thread, owner, roots, *, bound=False, agent=False):
    """Keep model work separate from the user's turns and estimated hands-on time."""
    from scripts import usage
    meter = usage.Meter()
    grouped = defaultdict(list)
    points, evidence, active = [], set(), False
    current, trigger, start, last = owner, None, None, None

    def flush():
        if start is None:
            meter.pending.clear()
            return
        uid = next(iter(evidence), current) if len(evidence) <= 1 else None
        if current and current != uid:
            uid = None
        # For a verified project conversation, inspecting a different checkout is
        # not itself a transfer of ownership. A changed turn context still wins.
        if owner and current == owner:
            uid = owner
        meter.finish(uid, trigger, start, last, agent)
        if not uid or agent or not active or not points:
            return
        spans = []
        for t in sorted(points):
            if spans and 0 <= t - spans[-1][1] <= 300 and _day(t) == _day(spans[-1][1]):
                spans[-1][1] = t
                spans[-1][2] += 1
            else:
                if spans and 0 < t - spans[-1][1] <= 300:
                    midnight = _midnight(_day(t))
                    spans[-1][1] = midnight
                    spans.append([midnight, t, 1])
                else:
                    spans.append([t, t, 1])
        grouped[uid].extend(spans)

    for t, kind, line in _entries(source):
        if kind == b'task_started':
            flush()
            match = _TRIGGER.search(line[:2048])
            trigger = match[1].decode("ascii", "replace") if match else None
            active = trigger in usage.INTERACTIVE
            start = last = t
            points, evidence, current = [t], set(), owner
            continue
        if kind == b'token_count':
            meter.observe(line)
            if start is None:
                # Standalone announcements must establish the baseline, not leak into the next turn.
                meter.pending.clear()
            continue
        if start is None:
            continue
        last = t
        if agent:
            if kind in (b'task_complete', b'turn_aborted'):
                flush()
                start = None
            continue
        if kind == b'context':
            loc = _CWD.search(line)
            if loc:
                path = json.loads(loc[1])
                generated = re.fullmatch(re.escape(str(Path.home() / "Documents/Codex")) +
                                         r"/\d{4}-\d\d-\d\d/new-chat(?:-\d+)?", path)
                current = _owner(path, roots) or (owner if bound or generated else None)
            continue
        if kind == b'item_completed':
            tid = _TID.search(line[:256])
            if tid and tid[1] != thread.encode():
                continue
            item = _ITEM.search(line[:1024])
            if not item:
                continue
            if item[1] == b'CommandExecution':
                evidence.add(_command_owner(line, roots))
            elif item[1] == b'FileChange' and line.endswith(b'\n'):
                files = json.loads(line)['payload']['item'].get('changes', {})
                if isinstance(files, dict):
                    evidence.update(_owner(f, roots) for f in files)
            elif item[1] not in (b'AgentMessage', b'UserMessage', b'Reasoning'):
                continue
            evidence.discard(None)
        elif kind not in (b'task_complete', b'turn_aborted', b'user_message', b'agent_message',
                          b'agent_reasoning', b'exec_command_end'):
            continue
        points.append(t)
        if kind in (b'task_complete', b'turn_aborted'):
            flush()
            start = None
    flush()
    result = {}
    for uid, counts in meter.owners.items():
        if meter.partial or (agent and not counts["tokens"]):
            counts["partial"] = 1
        result[uid] = dict(spans=grouped[uid], usage=dict(counts), windows=meter.windows[uid])
    return result


def _codex(projects, start, stop, previous, links, scoped):
    from scripts import creation_sources, usage
    grouped = {uid: {} for uid in projects}
    status = dict.fromkeys(projects, 'ok')
    try:
        uri = _local_index_uri()
        if not uri:
            return grouped, dict.fromkeys(projects, 'missing')
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            rows = _threads(db, start, stop)
            children = usage.children(db)
        home = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex').expanduser().resolve()
        roots = _roots(projects)
        aliases = defaultdict(set)
        for uid, refs in links.items():
            if uid in projects:
                for directory, thread, segment in refs:
                    aliases[directory, thread, segment].add(uid)
        # With a shortlist, do not open unrelated general chats to look for incidental activity.
        bound_threads = {(cwd, thread) for cwd, thread, _ in aliases}
        selected = [(t,c,n) for t,c,n in rows if _owner(c,roots) or (c,t) in bound_threads
                    or (not scoped and c and re.search(r'/Codex/\d{4}-\d\d-\d\d/[^/]+/?$', c))]
        paths = creation_sources._segments(home, [(t,n) for t,c,n in selected], {"errors":0})
        stamp = hashlib.sha256(json.dumps([6, roots, links, clock.tzname, clock.timezone], sort_keys=True).encode())
        visited = set()

        def read(thread, parts, targets, identity, agent=False):
            # One anonymous cache slot per conversation, including every rotated segment.
            # Reuse unchanged source files even when other projects gain new turns.
            key = stamp.copy()
            key.update(repr((thread,identity,agent)).encode())
            prefix = key.hexdigest()[:24] + '.'
            try:
                if not parts:
                    raise FileNotFoundError
                seen = set()
                inputs = []
                for path in sorted(parts):
                    segment = path.name.split('.jsonl')[0][-36:]
                    if segment in seen:
                        continue
                    seen.add(segment)
                    owner, bound = targets(segment)
                    if scoped and not owner:
                        continue
                    st = path.stat()
                    key.update(repr((segment, owner, bound, st.st_size, st.st_mtime_ns)).encode())
                    inputs.append((path, owner, bound))
                digest = prefix + key.hexdigest()[:24]
                if all(digest in previous.get(uid, {}).get('_cache', {}) for uid in projects):
                    data = {uid: previous[uid]['_cache'][digest] for uid in projects}
                else:
                    data = {}
                    for path, owner, bound in inputs:
                        with _open(path) as src:
                            result = _scan(src, thread, owner, roots, bound=bound, agent=agent)
                        for uid, info in result.items():
                            if not owner and not bound:
                                if links.get(uid):
                                    continue
                                # An isolated command in a general chat is useful in the old
                                # activity overlay but does not establish ownership of its cost.
                                info.update(incidental=True, usage={}, windows=[])
                            if uid not in data:
                                data[uid] = info
                            else:
                                data[uid]["spans"].extend(info["spans"])
                                data[uid]["windows"].extend(info["windows"])
                                counts = data[uid]["usage"]
                                for k,v in info["usage"].items():
                                    counts[k] = counts.get(k,0) + v
                for uid in projects:
                    grouped[uid][digest] = data.get(uid, {})
                return {uid: v["windows"] for uid,v in data.items() if v and v["windows"]}
            except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError,
                    subprocess.SubprocessError) as exc:
                stale = {}
                for uid in projects:
                    known = {k:v for k,v in previous.get(uid,{}).get('_cache',{}).items()
                             if k.startswith(prefix) and v}
                    if known or uid == targets('')[0]:
                        if status[uid] != 'denied':
                            status[uid] = 'denied' if isinstance(exc, PermissionError) else 'partial'
                        grouped[uid].update(known)
                        for item in known.values():
                            if item.get("windows"):
                                stale[uid] = item["windows"]
                return stale

        def agents(parent, windows):
            # Spawn timestamps give an unambiguous parent turn even when one
            # conversation served two projects. Never count these as user chats.
            for child, name, created in children.get(parent, []):
                if child in visited:
                    continue
                owners = [uid for uid,ranges in windows.items()
                          if any(a-1 <= created <= b+1 for a,b in ranges)]
                if len(owners) != 1:
                    for uid in windows:
                        status[uid] = 'partial'
                    continue
                uid = owners[0]
                visited.add(child)
                parts = creation_sources._segments(home, [(child,name)], {"errors":0})
                read(child, parts.get(child), lambda _: (uid, True), uid, agent=True)
                agents(child, {uid: [(0,stop)]})

        for thread, cwd, _ in selected:
            def targets(segment):
                refs = aliases.get((cwd,thread,segment)) or aliases.get((cwd,thread,''))
                if refs:
                    return (next(iter(refs)), True) if len(refs) == 1 else (None, False)
                return _owner(cwd,roots), False
            windows = read(thread, paths.get(thread), targets, cwd)
            if windows and (_owner(cwd,roots) or (cwd,thread) in bound_threads):
                agents(thread, windows)
        return grouped, status
    except PermissionError:
        return grouped, dict.fromkeys(projects, 'denied')
    except (OSError, ValueError, sqlite3.Error):
        return grouped, dict.fromkeys(projects, 'error')



def _duration(spans):
    total, last = 0, 0
    for start, stop in sorted(spans):
        total += max(0, stop - max(start, last))
        last = max(stop, last)
    return total


def _daily(cache, commits, start, stop):
    days = defaultdict(lambda: {'threads': set(), 'events': 0, 'commits': 0, 'spans': [], 'git': []})
    for thread, spans in cache.items():
        if isinstance(spans, dict):
            spans = spans.get("spans", [])
        for a, b, n in spans:
            if start <= a < stop:
                day = days[_day(a)]
                day['threads'].add(thread)
                day['events'] += n
                day['spans'].append((a, min(stop, b)))
    for t in commits:
        day = days[_day(t)]
        day['commits'] += 1
        if not any(a - 600 <= t <= b + 600 for a, b in day['spans']):
            day['git'].append((max(_midnight(_day(t)), t - 600), t))
    result = []
    for d, row in sorted(days.items()):
        codex = _duration(row['spans'])
        seconds = _duration(row['spans'] + row['git'])
        result.append(dict(date=d.isoformat(), threads=len(row['threads']), events=row['events'],
                           commits=row['commits'], seconds=seconds, codexSeconds=codex, gitSeconds=seconds-codex))
    return result


def collect(projects, since, until, previous=None, scoped=False):
    """Inclusive local dates. The optional private cache only contains anonymous numeric intervals."""
    start = _midnight(date.fromisoformat(since))
    stop = min(int(datetime.now().timestamp()) + 1, _midnight(date.fromisoformat(until) + timedelta(days=1)))
    paths = {p['instance']: Path(p['path']).resolve() for p in projects}
    if not paths:
        return {}
    previous = previous or {}
    from scripts import usage
    links = {p["instance"]: p.get("links", []) for p in projects}
    cache, statuses = _codex(paths, 0, stop, previous, links, scoped)
    result = {}
    for uid, path in paths.items():
        prior = previous.get(uid, {})
        if statuses[uid] in ('missing', 'error', 'denied') and not cache[uid]:
            cache[uid] = prior.get('_cache', {})
        git, commits = _git(path, 0, stop)
        if git != 'ok':
            commits = [t for t in prior.get('_commits', []) if 0 <= t < stop]
        attributed = {k:v for k,v in cache[uid].items() if isinstance(v,dict) and not v.get("incidental")}
        lifetime = _daily(attributed, commits, 0, stop)
        days = _daily(cache[uid], [t for t in commits if t >= start], start, stop)
        result[uid] = dict(days=days, codex=statuses[uid],
                           lifetime=[{k:r[k] for k in ("date","seconds","commits","events")} for r in lifetime],
                           usage=usage.combine(cache[uid]),
                           git=git, _cache=cache[uid], _commits=commits)
    return result
