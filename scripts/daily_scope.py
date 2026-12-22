"""The manager's local shortlist. Membership never grants work or changes project stage."""
import json

from board import Problem


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS daily_scope (
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, members TEXT NOT NULL)""")


def selected(db):
    # No preference preserves the old behavior. An explicit empty selection means no projects.
    row = db.execute("SELECT members FROM daily_scope WHERE id=1").fetchone()
    if row is None:
        return None
    members = json.loads(row[0])
    if not isinstance(members, dict):
        raise Problem("请核对每日同步范围。")
    return {uid for uid, path in db.execute("SELECT instance,path FROM projects WHERE demo=0")
            if members.get(uid) == path}


def read(db):
    rev = db.execute("SELECT revision FROM daily_scope WHERE id=1").fetchone()
    ids = selected(db)
    if ids is None:
        ids = {uid for uid, in db.execute("SELECT instance FROM projects WHERE demo=0")}
    return dict(revision=rev[0] if rev else 0, instances=sorted(ids))


def save(db, data):
    if (not isinstance(data, dict) or set(data) != {"revision", "instances"}
            or type(data["revision"]) is not int or not isinstance(data["instances"], list)
            or not all(isinstance(uid, str) for uid in data["instances"])):
        raise Problem("请核对每日同步范围。", code="invalid_scope")
    previous = read(db)
    if previous["revision"] != data["revision"]:
        raise Problem("同步范围已在另一窗口更新，请刷新后再试。", 409, code="scope_conflict")
    paths = dict(db.execute("SELECT instance,path FROM projects WHERE demo=0"))
    ids = set(data["instances"])
    if not ids <= paths.keys() or len(ids) != len(data["instances"]):
        raise Problem("仅能选择已接入的正式项目。", code="invalid_scope")
    members = {uid: paths[uid] for uid in ids}
    db.execute("INSERT OR REPLACE INTO daily_scope VALUES (1,?,?)",
               (previous["revision"] + 1, json.dumps(members)))
    return read(db)


def forget(db, uid):
    scope = read(db)
    if scope["revision"] and uid in scope["instances"]:
        scope["instances"].remove(uid)
        save(db, scope)
