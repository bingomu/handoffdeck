"""Opt-in launch decisions for saved projects. Never a market job, daily feed or dispatch."""
import json
from datetime import date, datetime
from decimal import Decimal

from board import Problem
from scripts import chat_shelf, daily_scope, evidence, research


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS shelf_reviews (
        id INTEGER PRIMARY KEY, reviewed TEXT NOT NULL, results TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS shelf_archive (
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, entries TEXT NOT NULL)""")


def revision(db):
    return db.execute("SELECT COALESCE(MAX(id),0) FROM shelf_reviews").fetchone()[0]


def _latest(db):
    row = db.execute("SELECT id,reviewed,results FROM shelf_reviews ORDER BY id DESC LIMIT 1").fetchone()
    return (row[0], row[1], json.loads(row[2])) if row else (0, None, {})


def _targets(db, shelf):
    """Stable across added chats and renames. Never apply a rating to a replacement board."""
    active = set(daily_scope.read(db)['instances'])
    targets = {}
    for uid, path, name, stage, version in db.execute(
            "SELECT instance,path,name,stage,stage_version FROM projects LEFT JOIN project_stage USING(instance) WHERE demo=0"):
        if uid not in active:
            targets['b-' + uid] = dict(identity=research._hash(uid, path), name=name, stage=stage or 'unknown',
                                       version=version, group='connected')
    for item in shelf['items']:
        labels = sorted(chat_shelf._ids(item))
        targets['c-' + item['threads'][0]['id']] = dict(identity=labels, name=item['name'], stage=item['stage'],
                                                        group=item['group'], version=research._hash(item))
    return targets


def _match(targets, saved):
    boards = {r['identity']: r for r in saved.values() if isinstance(r['identity'], str)}
    chats = {uid: key for key, r in saved.items() if isinstance(r['identity'], list) for uid in r['identity']}
    for key, target in targets.items():
        identity = target['identity']
        if isinstance(identity, str):
            old = boards.get(identity)
        else:
            hits = {chats[uid] for uid in identity if uid in chats}
            old = saved[next(iter(hits))] if len(hits) == 1 else None
        yield key, target, old


def archive_revision(db):
    row = db.execute("SELECT revision FROM shelf_archive WHERE id=1").fetchone()
    return row[0] if row else 0


def _saved_archive(db):
    row = db.execute("SELECT revision,entries FROM shelf_archive WHERE id=1").fetchone()
    return (row[0], json.loads(row[1])) if row else (0, {})


def _archive_view(targets, rev, saved):
    entries = {key: choice['status'] for key, _, choice in _match(targets, saved) if choice}
    return dict(revision=rev, entries=entries)


def save_archive(db, change):
    """Check the whole selection before updating the archive once, including legacy single moves."""
    fields = {'status', 'revision', 'shelf_revision', 'scope_revision'}
    if (not isinstance(change, dict) or set(change) not in (fields | {'key'}, fields | {'keys'})
            or change['status'] not in ('pending', 'pass', 'restore')
            or any(type(change[k]) is not int for k in ('revision', 'shelf_revision', 'scope_revision'))):
        raise Problem("请选择项目和收纳方式。")
    keys = [change['key']] if 'key' in change else change['keys']
    if (not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k for k in keys)
            or len(set(keys)) != len(keys)):
        raise Problem("请选择要处理的项目。")
    rev, saved = _saved_archive(db)
    shelf = chat_shelf.read(db)
    targets = _targets(db, shelf)
    conflict = Problem("合集已变化，请核对后重试。", 409, code="archive_conflict")
    if (rev != change['revision'] or change['shelf_revision'] != shelf['revision']
            or change['scope_revision'] != daily_scope.read(db)['revision'] or not set(keys) <= targets.keys()):
        raise conflict
    # The newest conversation can change. Reuse the same identity matching as the review.
    batch = list(_match({key: targets[key] for key in keys}, saved))
    if change['status'] == 'restore' and any(not previous for _, _, previous in batch):
        raise conflict
    for key, target, previous in batch:
        if previous:
            del saved[previous['key']]
        if change['status'] != 'restore':
            saved[key] = dict(key=key, identity=target['identity'], status=change['status'])
    db.execute("INSERT OR REPLACE INTO shelf_archive VALUES (1,?,?)", (rev+1, json.dumps(saved)))
    return _archive_view(targets, rev+1, saved)


def collection(db):
    shelf = chat_shelf.read(db)
    targets = _targets(db, shelf)
    return dict(shelf, review=_scores(db, targets), archive=_archive_view(targets, *_saved_archive(db)))


def view(db, shelf):
    return _scores(db, _targets(db, shelf))


def _scores(db, targets):
    rev, reviewed, saved = _latest(db)
    rows = {}
    if rev:
        for key, target, result in _match(targets, saved):
            if result:
                rows[key] = dict(result['scores'], changed=target['version'] != result['version'])
    return dict(revision=rev, reviewed=reviewed, rows=rows)


def _state(db):
    shelf = chat_shelf.read(db)
    targets = _targets(db, shelf)
    token = research._hash(revision(db), shelf['revision'], daily_scope.read(db), targets)
    return token, targets


def inbox(hub):
    with hub.registry() as db:
        token, targets = _state(db)
        choices = _archive_view(targets, *_saved_archive(db))['entries']
        return dict(token=token, items=[dict(key=k, name=r['name'], stage=r['stage'], group=r['group'],
                                             archive=choices.get(k))
                                        for k, r in targets.items()])


# A trial window is an estimate of time to offer a chargeable test, not a promised sale.
SPEED = {3: 10, 7: 8, 14: 6, 30: 3, 60: 1, 0: 0}
READY = dict(planning=2, prototype=4, development=5, local=7, ready=8, released=9, operating=10)
ROUTES = ('product', 'service', 'game', 'channel', 'internal')
KEYS = ('cash', 'access', 'fit')


def _rating(data):
    invalid = Problem("请核对合集的商业评估依据。")
    if (not isinstance(data, dict) or set(data) != {'market', *KEYS, 'days', 'route', 'reason', 'trial', 'refs'}
            or not isinstance(data['market'], list) or len(data['market']) != len(research.WEIGHTS)
            or any(type(x) is not int or not 0 <= x <= 10 for x in [*data['market'], *(data[k] for k in KEYS)])
            or type(data['days']) is not int or data['days'] not in SPEED or data['route'] not in ROUTES
            or not isinstance(data['refs'], list) or len(data['refs']) > 4):
        raise invalid
    refs = []
    for ref in data['refs']:
        if (not isinstance(ref, dict) or set(ref) != {'title','url'} or not research._public_link(ref['url'])
                or '?' in ref['url'] or '#' in ref['url']):
            raise invalid
        refs.append(dict(title=chat_shelf._text(ref['title'], 90), url=ref['url']))
    return dict(data, reason=chat_shelf._text(data['reason'], 145), trial=chat_shelf._text(data['trial'], 185),
                refs=refs)


def _signals(db, project):
    """Use attributed reports only. A milestone, draft, usage or savings is not a purchase."""
    if not project or not project['available']:
        return {}
    day = date.today()
    market = research._read(db, project, day)[2]
    signals = {}
    if market['score'] is not None:
        report = market['report']
        signals.update(market=[report['factors'][key]['rating'] for key in research.WEIGHTS],
                       refs=[r for r in report['sources'] if research._public_link(r['url'])],
                       study=market['reviewed'])
    journey = project.get('journey') or {}
    periods = evidence.periods(journey, day) if not journey.get('draft') else []
    if periods:
        last = periods[0]
        if (int(last.get('buyers') or 0) > 0 and Decimal(last.get('gross') or 0) > 0
                and Decimal(last['gross']) > Decimal(last.get('refunds') or 0)):
            signals['buyers'] = last['end']
    return signals


def score(target, rating, signals):
    # Same market rubric as research._read. No maturity, platform status or historical sales in it.
    factors = signals.get('market', rating.get('market'))
    if not factors:
        return dict(potential=None, priority=None)
    potential = sum(v*w for v, w in zip(factors, research.WEIGHTS.values())) / 10
    stage = target['stage']
    cash = 10 if signals.get('buyers') else rating['cash']
    speed = SPEED[rating['days']]
    ready = READY.get(stage, 5)
    # 25% opportunity, 30% path to payment, 20% launch (15% trial window + 5% readiness),
    # 15% low external friction, 10% fit with the owner's existing resources.
    points = (potential * 25 + cash * 300 + speed * 150 + ready * 50 +
              rating['access'] * 150 + rating['fit'] * 100)
    return dict(rating, stage=stage, market=factors, cash=cash, speed=speed, ready=ready, potential=potential,
                priority=0 if stage == 'paused' else int(points / 100 + .5), paused=stage == 'paused',
                study=signals.get('study'), buyers=signals.get('buyers'), refs=signals.get('refs', rating['refs']))


def update(hub, data, *, curated=False):
    fields = {'token', 'ratings'} if curated else {'revision', 'shelf_revision', 'scope_revision'}
    if not isinstance(data, dict) or set(data) != fields:
        raise Problem("请从项目合集重新评估。")
    conflict = Problem("合集已变化，请刷新后重试。", 409)
    with hub.registry() as db:
        token, targets = _state(db)
        rev, _, old = _latest(db)
        if curated:
            if (data['token'] != token or not isinstance(data['ratings'], dict)
                    or data['ratings'].keys() != targets.keys()):
                raise conflict
        elif (any(type(v) is not int for v in data.values()) or data['revision'] != rev
              or data['shelf_revision'] != chat_shelf.read(db, overview=True)['revision']
              or data['scope_revision'] != daily_scope.read(db)['revision']):
            raise conflict
    if not targets:
        raise Problem("暂无仅收录的项目。")
    # This is the only board read for a review. No inference, account calls or transcript access.
    ids = [k[2:] for k in targets if k.startswith('b-')]
    projects = {p['instance']: p for p in hub.projects(instances=ids)} if ids else {}
    results = {}
    with hub.registry(write=True) as db:
        if token != _state(db)[0]:
            raise conflict
        for key, target, previous in _match(targets, old):
            project = projects.get(key[2:]) if key.startswith('b-') else None
            if key.startswith('b-') and (not project or not project['available']):
                raise Problem("有已接入项目无法读取，保留上次评估。")
            signals = _signals(db, project)
            if curated:
                rating = _rating(data['ratings'][key])
            elif previous and previous['rating']:
                rating = previous['rating']
            else:
                rating = {}
            # Keep the provenance of the last local market study after its freshness window.
            if not curated and previous and previous['scores'].get('study') and not signals.get('study'):
                signals.update({k: previous['scores'][k] for k in ('market','refs','study')})
            scores = score(target, rating, signals) if rating else dict(potential=None, priority=None)
            results[key] = dict(identity=target['identity'], version=target['version'],
                                rating=rating, scores=scores)
        now = datetime.now().astimezone().isoformat(timespec='seconds')
        db.execute("INSERT INTO shelf_reviews (reviewed,results) VALUES(?,?)",
                   (now, json.dumps(results, ensure_ascii=False)))
        return view(db, chat_shelf.read(db))
