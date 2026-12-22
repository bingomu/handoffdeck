"""Versioned project-local planning records. No changes to analytics, approvals or dispatch."""
from contextlib import closing
from datetime import date
import json
import uuid

from board import Problem

SCHEMA = {
    "marketing": "title step1 step2 step3 step4 reach converted aim source next",
    "calendar": "title date status channel action body result",
    "flywheel": "title step1 step2 step3 step4 n1 n2 n3 n4 source next",
    "experiments": "title stage decision hypothesis method criteria stop result",
    "personas": "title when job outcome alternative evidence",
    "positioning": "title role x y reason",
    "retrospective": "title date goal result keep change next",
    "unit": "currency price refund fee delivery acquire fixed volume",
    "cashflow": "currency start opening " + " ".join(f"{k}{i}" for k in ("in", "out") for i in range(6)),
    "readiness": "slot title note state",
}
ENUMS = {"role": ("own", "other"), "state": ("pending", "blocked", "pass", "skip"),
         "slot": ("", "product", "channel", "access", "rights", "support"),
         "status": ("draft", "ready", "published"), "stage": ("idea", "running", "reviewed"),
         "decision": ("pending", "keep", "change", "stop")}


def valid(tool, item):
    if not item or item.keys()-{"id"} != set(SCHEMA[tool].split()):
        return False
    for k, v in item.items():
        if k in ("x", "y"):
            if type(v) not in (int, float) or not 0 <= v <= 100:
                return False
        elif not isinstance(v, str) or len(v) > 3000 or "\0" in v:
            return False
        elif k in ENUMS and v not in ENUMS[k]:
            return False
    if "title" in item and not item["title"].strip():
        return False
    if "date" in item:
        try:
            if date.fromisoformat(item["date"]).isoformat() != item["date"]:
                return False
        except ValueError:
            return False
    if tool == "readiness" and item["state"] != "pending" and not item["note"].strip():
        return False
    if tool == "experiments" and (item["stage"] == "reviewed" and not item["result"].strip()
                                  or item["stage"] != "reviewed" and item["decision"] != "pending"):
        return False
    return True


def handle(board, data):
    tool = data.get("tool")
    if tool == "analysis" and set(data) == {"tool","action","lang"} and data["action"]=="suggest":
        from scripts.tool_suggestions import standalone_analysis
        return standalone_analysis(board, data["lang"])
    if not isinstance(tool, str) or tool not in SCHEMA:
        raise Problem("未找到该商业工具。")
    if data.get("action") == "suggest":
        from scripts.tool_suggestions import suggest
        if set(data) - {"tool", "action", "feedback", "lang"}:
            raise Problem("请核对整理参数。")
        return suggest(board, tool, data.get("feedback", ""), data.get("lang","zh"))
    writing = set(data) != {"tool"}
    key = "tool-"+tool
    with closing(board.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
        row = (db.execute("SELECT data FROM workspace WHERE id=?", (key,)).fetchone()
               if board._has_workspace(db) else None)
        current = json.loads(row[0]) if row else dict(version=0, records=[])
        if not writing:
            if board._has_workspace(db):
                saved = db.execute("SELECT data FROM workspace WHERE id=?", ("tool-draft-"+tool,)).fetchone()
                if saved:
                    current["draft"] = json.loads(saved[0])
            return current
        if type(data.get("version")) is not int or data["version"] != current["version"]:
            raise Problem("此工具已在别处更新，请保留改动并重新打开核对。", 409, code="tool_conflict")
        records = current["records"]
        item = data.get("item")
        deleting = set(data) == {"tool", "version", "remove"}
        adding = set(data) == {"tool", "version", "add"}
        if not deleting and not adding and (set(data) != {"tool", "version", "item"} or not isinstance(item, dict)
                             or not valid(tool, item)):
            raise Problem("请检查商业工具的记录内容。", code="tool_invalid")
        if adding:
            from scripts.tool_suggestions import draft
            proposed = draft(tool, data["add"], "user", "rules")
            if tool in ("unit", "cashflow"):
                raise Problem("请在试算页确认。")
            records[:0] = [dict(r, id=str(uuid.uuid4())) for r in proposed["records"]]
        elif deleting or "id" in item:
            uid = data["remove"] if deleting else item.get("id")
            index = next((i for i, r in enumerate(records) if r["id"] == uid), None)
            if index is None:
                raise Problem("没有找到这条记录。", 404)
            if deleting:
                records.pop(index)
            else:
                records[index] = item
        else:
            if records and tool in ("unit", "cashflow"):
                raise Problem("已有试算，请打开最新记录。", 409)
            records.insert(0, dict(item, id=str(uuid.uuid4())))
        if tool == "readiness":
            slots = [r["slot"] for r in records if r["slot"]]
            if len(set(slots)) != len(slots):
                raise Problem("该项已核对。", 409)
        result = dict(version=current["version"]+1, records=records)
        if len(records) > 300 or len(json.dumps(result)) > 8_000_000:
            raise Problem("本工具记录过多，请精简后保存。")
        board._store(db, key, result)
        return result
