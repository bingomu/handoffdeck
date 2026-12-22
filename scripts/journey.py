"""Validate the independent business journey without deriving facts from tasks or project stage."""
from datetime import date
import re

from board import Problem, UUID_PATTERN

STEPS = ("idea", "validate", "build", "launch", "attract", "pay", "retain", "profit")
STATES = ("unknown", "active", "proven", "blocked", "skip")
COUNTS = ("visitors", "activated", "buyers", "returning")
AMOUNTS = ("gross", "refunds", "marketing", "costs")
PERIOD_FIELDS = {"start", "end", "currency", "source", *COUNTS, *AMOUNTS}
STEP_FIELDS = {"state", "evidence", "action", "owner", "due", "task_id"}


def empty_journey():
    steps = {key: dict(state="unknown", evidence="", action="", owner="ai", due="", task_id="") for key in STEPS}
    return dict(version=0, draft=False, steps=steps, periods=[])


def invalid(message):
    raise Problem(message, code="journey_invalid")


def check_date(value):
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            date.fromisoformat(value)
            return
        except ValueError:
            pass
    invalid("请填写有效日期，格式为 YYYY-MM-DD。")


def text_record(record, fields):
    return (isinstance(record, dict) and record.keys() == fields
            and all(isinstance(value, str) for value in record.values()))


def check_periods(periods):
    if not isinstance(periods, list) or len(periods) > 120:
        invalid("最多可填写 120 条经营记录。")
    for record in periods:
        if not text_record(record, PERIOD_FIELDS):
            invalid("请检查经营记录字段，数值需要以字符串提供。")
        check_date(record["start"])
        check_date(record["end"])
        if record["start"] > record["end"]:
            invalid("经营记录的结束日期不能早于开始日期。")
        if not re.fullmatch(r"[A-Z]{3}", record["currency"]) or len(record["source"]) > 300:
            invalid("请使用三位大写币种代码，来源说明不得超过 300 字。")
        if not any(record[k] for k in COUNTS + AMOUNTS):
            invalid("每条经营记录至少填写一项数据，未知值请留空。")
        for key in COUNTS:
            if record[key] and not re.fullmatch(r"[0-9]{1,12}", record[key]):
                invalid("人数请填写不超过 12 位的非负整数，未知值请留空。")
        for key in AMOUNTS:
            if record[key] and not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", record[key]):
                invalid("金额请填写非负数，最多 12 位整数、2 位小数。")
    ordered = sorted(periods, key=lambda p: p["start"], reverse=True)
    if any(older["end"] >= newer["start"] for newer, older in zip(ordered, ordered[1:])):
        raise Problem("经营记录的起止日期均计入周期，不同周期不能重叠。", code="journey_overlap")
    return ordered


def check_journey(data):
    if (not isinstance(data, dict) or data.keys() != {"version", "draft", "steps", "periods"}
            or type(data["version"]) is not int or data["version"] < 0 or type(data["draft"]) is not bool
            or not isinstance(data["steps"], dict) or data["steps"].keys() != set(STEPS)):
        invalid("请提供完整的商业进度和原版本号。")
    steps = {}
    linked = set()
    for key in STEPS:
        step = data["steps"][key]
        if (not text_record(step, STEP_FIELDS) or step["state"] not in STATES
                or step["owner"] not in ("human", "ai")):
            invalid("请核对商业进度、行动和办理人。")
        if len(step["evidence"]) > 800 or len(step["action"]) > 170:
            invalid("依据最多 800 字，下一步行动最多 170 字。")
        if step["state"] in ("proven", "blocked", "skip") and not step["evidence"].strip():
            invalid("标记已验证、受阻或跳过时请填写依据。")
        if step["due"]:
            check_date(step["due"])
        task_id = step["task_id"]
        if task_id:
            if task_id in linked or not re.fullmatch("U-" + UUID_PATTERN, task_id, re.ASCII):
                invalid("请核对关联的待办编号。")
            linked.add(task_id)
        steps[key] = dict(step)
    return dict(data, steps=steps, periods=check_periods(data["periods"]))


def require_version(data, old):
    if data["version"] != old["version"]:
        raise Problem("商业进度已更改，请核对后重试。", 409, code="journey_conflict", journey=old)


def changes(data, old):
    journey = check_journey(data)
    require_version(journey, old)
    for key, step in journey["steps"].items():
        previous = old["steps"][key]
        changed = step["action"] != previous["action"]
        if step["task_id"] != previous["task_id"] and not (changed and not step["task_id"]):
            invalid("关联待办只能由创建待办操作设置。")
        if changed:
            # Keep the original task unchanged, even if the new action is empty.
            step["task_id"] = ""
    return journey


def task_data(step):
    if not step["action"].strip():
        invalid("请先填写下一步行动。")
    note = [step["evidence"].strip()] if step["evidence"].strip() else []
    if step["due"]:
        note.append("复查 / Review · " + step["due"])
    return dict(title=step["action"], owner=step["owner"], note="\n".join(note))
