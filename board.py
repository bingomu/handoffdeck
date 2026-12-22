#!/usr/bin/env python3
"""HandoffDeck: one local project store for the browser and command line."""
import argparse
import json
import os
import re
import sqlite3
import sys
import uuid
import webbrowser
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

WEB = Path(__file__).resolve().parent / "web"
if __name__ == "__main__":
    sys.path.insert(0, str(WEB.parent))
from scripts import creation
ASSETS = {"index.html", "archive.js", "library.js", "library.css", "archive-pdf.js", "archive.css", "board.css", "board.js", "roadmap.js", "roadmap.css",
          "channels.js", "launch-plan.js", "i18n.js", "workspace.js", "workspace.css", "note-reader.js", "note-target.js",
          "hub.html", "hub.js", "hub.portfolio.js", "hub.connect.js", "hub.css", "common.js",
          "updates.js", "updates.css", "diagram.js", "business.js", "pathway.js", "journey.js", "journey.css",
          "development.js", "backlog.js", "backlog.css", "today.js", "today.css", "collaboration.js", "collaboration.css", "hub.overview.js", "ledger.js", "ledger.css", "studio.css",
          "theme.js", "theme.css", "shell.js", "shell.css", "interaction.css", "pulse.js", "pulse.css", "value.js", "value.css", "investment.js", "plot.js", "plot.css", "sources.js", "mind.css", "mind.js", "whiteboard.js", "economics.js", "economics.css", "analytics.js", "analytics.css", "hub.analytics.js", "hub.decisions.js", "hub.returns.js", "hub.visual.css", "showcase.html", "showcase.css", "showcase.js", "showcase.data.js", "tools.js", "tools.css", "growth.js", "growth.css", "strategy.js", "strategy.css", "viability.js", "viability.css", "canvas.js", "canvas.css", "canvas.view.js", "canvas.export.js", "canvas.files.js", "canvas.draw.js", "canvas.text.js", "canvas.reading.js", "lean.js", "targets.export.js", "canvas.report.js", "targets.js", "targets.css",
          "history.js", "history.css",
          "insights.js", "insights.css", "ingest.js", "ingest.css"}
MIME = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
MODULES = {"product": "需求与体验", "ui": "界面", "core": "核心功能", "data": "数据",
           "quality": "测试与验收", "release": "交付", "unassigned": "待归类"}
STAGES = {
    "define": dict(order="01", title="确定范围", outcome="约定本次要解决的问题和验收标准", branch="备选需求"),
    "build": dict(order="02", title="实现功能", outcome="让核心操作可以使用", branch="体验改进"),
    "verify": dict(order="03", title="测试验收", outcome="验证实际结果和失败后的恢复", branch="补充测试"),
    "ship": dict(order="04", title="版本交付", outcome="提供可使用、可回退的版本", branch="后续版本"),
}
DEFAULTS = dict(title="", module="unassigned", owner="unassigned", human_step="", status="todo",
                note="", starts="", ends="", priority="", track="unassigned", stage="")
CHOICES = {"module": MODULES, "stage": ("", *STAGES), "track": ("main", "branch", "unassigned"),
           "owner": ("ai", "human", "joint", "unassigned"), "status": ("todo", "active", "later", "done"),
           "priority": ("", "P0", "P1", "P2", "暂缓")}
NOTE_KINDS = ("idea", "improvement", "thought")
# Match the editor's alternating warm and cool papers for uncolored notes.
NOTE_COLORS = ("#ffcf5c", "#79bcf5", "#e995c2", "#64d5b6", "#ffa66b", "#c6a1e4", "#f48f96", "#afcf77")
NOTE_EXTRAS = {"color", "tags"}
# Rank notes before filtering by ID so a single edit sees the same fallback as the
# list. All notes retain their slot, even after pinning, archiving or recoloring.
NOTE_QUERY = """SELECT n.id, n.data, x.data, n.slot FROM
                (SELECT id,data,ROW_NUMBER() OVER (ORDER BY rowid)-1 AS slot
                 FROM workspace WHERE id LIKE 'N-%') n
                LEFT JOIN workspace x ON x.id='paper:'||n.id"""
UUID_PATTERN = r"[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}"


class Problem(Exception):
    def __init__(self, message, status=400, **fields):
        super().__init__(message)
        self.status = status
        self.body = {"error": message, **fields}


def stored_task(raw):
    # Imported boards may use "doing". Adapt on read without rewriting another project's database.
    task = json.loads(raw)
    if isinstance(task, dict) and task.get("status") == "doing":
        task["status"] = "active"
    return task


def check(task):
    if any(not isinstance(task[k], str) for k in DEFAULTS):
        raise Problem("待办字段须为文字。")
    for k, choices in CHOICES.items():
        if task[k] not in choices:
            raise Problem(f"请检查 {k} 的取值。")
    task["title"] = task["title"].strip()
    if not 1 <= len(task["title"]) <= 170:
        raise Problem("标题须为 1 至 170 字。")
    if len(task["note"]) > 12000 or len(task["human_step"]) > 400:
        raise Problem("备注最多 12000 字，下一步最多 400 字。")
    if task["owner"] == "joint" and not task["human_step"].strip():
        raise Problem("共同办理需要写明人的下一步。")
    if task["track"] != "unassigned" and not task["stage"]:
        raise Problem("请为主干或分支选择阶段。")
    start, end = task["starts"], task["ends"]
    if start or end:
        try:
            if not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s) for s in (start, end)):
                raise ValueError
            if date.fromisoformat(start) > date.fromisoformat(end):
                raise Problem("结束日期不能早于开始日期。")
        except ValueError:
            raise Problem("起止日期请同时留空或填写 YYYY-MM-DD 日期。") from None
    return task


BUSINESS_TEXT = {"aliases": 240, "channels": 240, "pricing": 600, "period": 80}
AMOUNTS = ("price", "target", "current", "cost")
EXTENSIONS = {"business", "draft"}


def empty_business():
    return dict.fromkeys((*BUSINESS_TEXT, *AMOUNTS, "currency"), "") | {"milestones": []}


def empty_profile():
    return dict(version=0, summary="", mission="", vision="", draft=False, business=empty_business(),
                metric=dict(name="", current="", target="", unit=""), okrs=[])


def check_business(plan):
    if not isinstance(plan, dict) or plan.keys() != empty_business().keys():
        raise Problem("请提交完整的发布与营收资料。")
    for key, limit in BUSINESS_TEXT.items():
        if not isinstance(plan[key], str) or len(plan[key]) > limit:
            raise Problem("发布资料过长或格式不正确。")
    # Use decimal strings so a reported zero remains distinct from unknown revenue.
    for key in AMOUNTS:
        value = plan[key]
        if not isinstance(value, str) or (value and not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", value)):
            raise Problem("金额请填写非负数，最多 12 位整数、2 位小数。")
    currency = plan["currency"]
    if (not isinstance(currency, str) or ((currency or any(plan[k] for k in AMOUNTS))
                                       and not re.fullmatch(r"[A-Z]{3}", currency))):
        raise Problem("填写金额时请选择币种。")
    rows = plan["milestones"]
    if not isinstance(rows, list) or len(rows) > 16:
        raise Problem("最多可填写 16 个里程碑。")
    for row in rows:
        if (not isinstance(row, dict) or row.keys() != {"when", "goal"}
                or any(not isinstance(row[k], str) or not row[k].strip() or len(row[k]) > n
                       for k, n in (("when", 80), ("goal", 500)))):
            raise Problem("请填写里程碑时间和目标，分别不超过 80 和 500 字。")


def check_version(data):
    if type(data.get("version")) is not int or data["version"] < 0:
        raise Problem("请提供已读取的版本号。")


def check_metric(metric, result=False):
    label = "title" if result else "name"
    if (not isinstance(metric, dict) or metric.keys() != {label, "current", "target", "unit"}
            or any(not isinstance(v, str) for v in metric.values())):
        raise Problem("请检查指标字段。")
    if len(metric[label]) > (400 if result else 170) or len(metric["unit"]) > 32:
        raise Problem("指标名称或单位过长。")
    if (result or any(metric.values())) and not metric[label].strip():
        raise Problem("请填写关键结果或指标名称。")
    for value in (metric["current"], metric["target"]):
        if value and (len(value) > 32 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value)):
            raise Problem("当前值与目标值请留空或填写数字，单位单独填写。")


def check_profile(data):
    if not isinstance(data, dict) or data.keys() != empty_profile().keys():
        raise Problem("请提交完整的项目资料。")
    check_version(data)
    if type(data["draft"]) is not bool:
        raise Problem("请核对方案确认状态。")
    check_business(data["business"])
    for field in ("summary", "mission", "vision"):
        if not isinstance(data[field], str) or len(data[field]) > 2000:
            raise Problem("简介、使命和愿景各最多 2000 字。")
    check_metric(data["metric"])
    if not isinstance(data["okrs"], list) or len(data["okrs"]) > 20:
        raise Problem("最多可填写 20 项目标。")
    for okr in data["okrs"]:
        if (not isinstance(okr, dict) or okr.keys() != {"objective", "results"}
                or not isinstance(okr["objective"], str) or not okr["objective"].strip()
                or len(okr["objective"]) > 400):
            raise Problem("目标须为 1 至 400 字。")
        if not isinstance(okr["results"], list) or len(okr["results"]) > 20:
            raise Problem("每项目标最多可填写 20 条关键结果。")
        for result in okr["results"]:
            check_metric(result, result=True)


CANVAS_KEYS = {"partners", "activities", "resources", "value", "relationships", "channels",
               "customers", "costs", "revenue", "strengths", "weaknesses", "opportunities", "threats"}
# Manual lean hypotheses have their own keys. Reviews and model drafts keep the
# original 13-key contract so existing assessments and clients remain readable.
LEAN_KEYS = {"leanProblem", "leanSolution", "leanMetrics", "leanValue", "leanAdvantage",
             "leanChannels", "leanCustomers", "leanCosts", "leanRevenue"}
CANVAS_LIMIT = 480_000  # 22 × 1700 characters, including escaped surrogate pairs.


def check_canvas(data):
    if (not isinstance(data, dict) or data.keys() != {"version", "entries"}
            or not isinstance(data["entries"], dict) or data["entries"].keys() - (CANVAS_KEYS | LEAN_KEYS)):
        raise Problem("请核对商业画布字段。", code="canvas_invalid")
    check_version(data)
    for entry in data["entries"].values():
        if (not isinstance(entry, dict) or entry.keys() != {"text", "status", "evidence"}
                or entry["status"] not in ("hypothesis", "verified")):
            raise Problem("请核对画布内容和验证状态。", code="canvas_invalid")
        text, evidence = entry["text"], entry["evidence"]
        if not isinstance(text, str) or not text.strip() or len(text) > 1200:
            raise Problem("画布内容须为 1 至 1200 字。", code="canvas_invalid")
        if not isinstance(evidence, str) or len(evidence) > 500:
            raise Problem("证据说明最多 500 字。", code="canvas_invalid")
        if entry["status"] == "verified" and not evidence.strip():
            raise Problem("标为已验证时，请填写证据说明。", code="canvas_invalid")
    return data


def note_tags(values):
    if not isinstance(values, list) or len(values) > 12:
        raise Problem("每条笔记最多 12 个标签。")
    result = {}
    for value in values:
        if not isinstance(value, str):
            raise Problem("标签须为 1 至 24 字的单行文字。")
        tag = value.strip().lstrip("#＃").strip()
        if not 1 <= len(tag) <= 24 or not tag.isprintable():
            raise Problem("标签须为 1 至 24 字的单行文字。")
        result.setdefault(tag.casefold(), tag)
    return list(result.values())


def check_note(note, key):
    fields = {"id", "version", "body", "kind", "pinned", "archived", "task_id", "updated_at"}
    if (not isinstance(note, dict) or note.keys() - NOTE_EXTRAS != fields or note["id"] != key
            or not isinstance(key, str) or not re.fullmatch("N-" + UUID_PATTERN, key, re.ASCII)):
        raise Problem("笔记格式或编号不正确。")
    check_version(note)
    task = note["task_id"]
    if task != "" and (not isinstance(task, str) or not re.fullmatch("U-" + UUID_PATTERN, task, re.ASCII)):
        raise Problem("笔记关联的待办编号不正确。")
    try:
        if datetime.fromisoformat(note["updated_at"]).tzinfo is None:
            raise ValueError
    except (TypeError, ValueError):
        raise Problem("笔记更新时间不正确。") from None
    if not isinstance(note["body"], str) or not note["body"].strip() or len(note["body"]) > 12000:
        raise Problem("笔记内容须为 1 至 12000 字。")
    if note["kind"] not in NOTE_KINDS:
        raise Problem("请检查笔记类别。")
    if type(note["pinned"]) is not bool or type(note["archived"]) is not bool:
        raise Problem("请检查置顶和归档状态。")
    # UUIDs give each new note a random swatch that also survives retries and legacy reads.
    color = note.get("color", NOTE_COLORS[int(key[-8:], 16) % len(NOTE_COLORS)])
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise Problem("笔记颜色须为六位十六进制色值。")
    note["color"] = color.lower()
    note["tags"] = note_tags(note.get("tags", []))
    return note


def stored_note(key, raw, extras, slot):
    note = json.loads(raw)
    if extras is not None:
        metadata = json.loads(extras)
        if not isinstance(note, dict) or not isinstance(metadata, dict) or metadata.keys() != NOTE_EXTRAS:
            raise Problem("请核对笔记颜色和标签。")
        note.update(metadata)
    elif isinstance(note, dict):
        note.setdefault("color", NOTE_COLORS[slot % len(NOTE_COLORS)])
    return check_note(note, key)


def demo_workspace(language):
    def text(zh, en):
        return en if language == "en" else zh

    profile = dict(
        version=0,
        summary=text("一本离线旅行手记。用照片和文字，记下每次出发。",
                     "A private travel journal for saving photos and stories offline."),
        mission=text("让旅行者在没有信号的路上也能随手记录。", "Make it easy to write on the trail, even without a signal."),
        vision=text("每次旅行都能留下一本可以随时翻阅的手记。", "Give every trip a journal worth revisiting."),
        metric=dict(name=text("每周保存的旅行手记", "Journal entries saved per week"),
                    current="36", target="60", unit=text("篇", "entries")),
        okrs=[dict(objective=text("让首批用户放心在离线时创作", "Build confidence in offline writing"),
                   results=[
                       dict(title=text("完成一次离线记录的试用者", "Testers who saved an entry offline"),
                            current="12", target="20", unit=text("人", "people")),
                       dict(title=text("重启后成功恢复草稿的比例", "Draft recovery rate after restart"),
                            current="95", target="100", unit="%"),
                   ])],
    )
    notes = [
        dict(kind="idea", body=text("下山后能否把一天的手记拼成一张长图？",
                                    "Could a day of journal entries become a single photo strip?")),
        dict(kind="improvement", pinned=True,
             body=text("飞行模式下，保存成功后直接提示「已存到本机」，减少反复确认。",
                       "Show “Saved on this device” in airplane mode so there’s no need to double-check.")),
        dict(kind="thought", body=text("回看一次旅行时，最先想翻的是照片还是当时写的那句话？",
                                       "Which brings back a trip first, the photo or the line I wrote?")),
    ]
    return profile, notes


def demo_items(language="zh"):
    def day(offset):
        return (date.today() + timedelta(days=offset)).isoformat()

    if language == "en":
        return [
            dict(title="Keep journals offline by default", module="product", stage="define",
                 owner="human", track="main", status="done", starts=day(-3), ends=day(-2)),
            dict(title="Save a draft in airplane mode", module="core", stage="build",
                 owner="ai", track="main", status="done", starts=day(-2), ends=day(-1)),
            dict(title="Restore drafts after a restart", module="data", stage="build",
                 owner="ai", track="main", status="active", starts=day(-1), ends=day(1),
                 note="Keep the original photo and the last saved caption."),
            dict(title="Choose a cover photo ratio", module="ui", stage="build", owner="human",
                 human_step="Choose a square or landscape crop.", track="main", priority="P1"),
            dict(title="Verify the offline export", module="quality", stage="verify",
                 owner="joint", track="main", status="active", starts=day(0), ends=day(2),
                 human_step="Open the exported journal on your phone.",
                 note="Include saved walks only. Exclude drafts and deleted entries."),
            dict(title="Write the first-run guide", module="release", stage="ship", owner="ai",
                 track="main", starts=day(3), ends=day(4)),
            dict(title="Show photo locations on a map", module="core", stage="build",
                 owner="ai", track="branch", status="later"),
            dict(title="Export trips in bulk", module="data", stage="ship", owner="joint",
                 track="branch", status="later", human_step="Pick the first file format to support."),
        ]

    return [
        dict(title="确定首版只支持离线记录", module="product", stage="define", owner="human",
             track="main", status="done", starts=day(-2), ends=day(-2), note="暂不做账号和云同步。"),
        dict(title="断网时也能保存文字与照片", module="core", stage="build", owner="ai",
             track="main", status="done", starts=day(-1), ends=day(0)),
        dict(title="重启后恢复未写完的手记", module="data", stage="build", owner="ai",
             track="main", status="active", starts=day(0), ends=day(1), note="在飞行模式下退出应用再打开，核对草稿。"),
        dict(title="选定手记封面的照片比例", module="ui", stage="build", owner="human", track="main",
             human_step="对比横版和方形封面，选出默认比例。", priority="P1"),
        dict(title="在手机上走一遍离线记录流程", module="quality", stage="verify", owner="joint",
             track="main", human_step="开启飞行模式，拍照并保存一篇手记，记录重启后的结果。",
             note="AI 准备样例并核对反馈。", starts=day(2), ends=day(3)),
        dict(title="整理试用包和安装说明", module="release", stage="ship", owner="ai",
             track="main", starts=day(4), ends=day(4)),
        dict(title="按拍摄地点在地图上查看手记", module="core", stage="build", owner="ai",
             track="branch", status="later"),
        dict(title="为长途旅行增加批量导出", module="data", stage="ship", owner="joint",
             track="branch", status="later", human_step="选择首个支持的导出格式。"),
    ]


class Board:
    def __init__(self, project, expect_instance=None):
        root = Path(project).resolve()
        self.folder = root / ".handoffdeck"
        # Reuse a preview database in place. Never split tasks across two stores.
        legacy = root / ".relayboard"
        if legacy.exists() or legacy.is_symlink():
            if self.folder.exists() or self.folder.is_symlink():
                raise Problem("同一项目下存在新旧两个待办目录，请先核对备份和要使用的目录。", 409,
                              code="ambiguous_store")
            self.folder = legacy
        self.path = self.folder / "tasks.sqlite3"
        self.expect_instance = expect_instance

    def init(self, name=None, demo=False, language="zh"):
        if name is None:
            name = ("Field Notes" if language == "en" else "山野手记") if demo else self.folder.parent.name
        name = name.strip()
        if not 1 <= len(name) <= 120:
            raise Problem("项目名称须为 1 至 120 字。")
        try:
            self.folder.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            raise Problem("该目录已有待办库，未覆盖。请选择其他目录或直接打开。") from None
        (self.folder / ".gitignore").write_text("*\n", encoding="utf-8")
        self.path.touch(mode=0o600, exist_ok=False)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE project (name TEXT, demo INTEGER, instance TEXT)")
            db.execute("INSERT INTO project VALUES (?, ?, ?)", (name, int(demo), str(uuid.uuid4())))
            db.execute("CREATE TABLE items (id TEXT PRIMARY KEY, task TEXT NOT NULL)")
            if demo:
                for item in demo_items(language):
                    self.insert(db, item)
                profile, notes = demo_workspace(language)
                self._store(db, "profile", profile)
                for note in notes:
                    self._insert_note(db, note)
        return self.info()

    def connect(self):
        if not self.path.is_file() or self.path.resolve() != self.path:
            raise Problem("未找到本项目的待办库，请先在项目目录运行 init。")
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=5)
        if self.expect_instance is not None:
            try:
                if db.execute("SELECT instance FROM project").fetchone() != (self.expect_instance,):
                    raise Problem("交接任务属于其他项目，请核对工作目录。", 409, code="project_mismatch")
            except Exception:
                db.close()
                raise
        return db

    @staticmethod
    def _info(db):
        name, demo, instance = db.execute("SELECT name, demo, instance FROM project").fetchone()
        return dict(app="handoffdeck", project=name, demo=bool(demo), instance=instance)

    def info(self):
        with closing(self.connect()) as db:
            return self._info(db)

    @staticmethod
    def _items(db):
        return [stored_task(row[0]) for row in db.execute("SELECT task FROM items ORDER BY rowid")]

    def items(self):
        with closing(self.connect()) as db:
            return self._items(db)

    def board(self, *, for_decisions=False):
        # Read task links and their source records from the same snapshot.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            result = dict(**self._info(db), items=self._items(db), profile=self._profile(db),
                        notes=self._notes(db), journey=self._journey(db), modules=MODULES, roadmap={"stages": STAGES},
                        canvas=self._canvas(db), handoff_layout=self.handoff_layout())
            if for_decisions:
                from scripts import decision_check
                result["_owner"] = decision_check.board_context(self, db, result["items"], journey=result["journey"])
            return result

    @staticmethod
    def _has_workspace(db):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workspace'").fetchone()

    def _store(self, db, key, value):
        if key in creation.FIELDS:
            creation.prepare(self, db)
            creation.record(self, db, key, value)
        # Old boards need no migration or write until the first saved workspace record.
        db.execute("CREATE TABLE IF NOT EXISTS workspace (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        db.execute("INSERT INTO workspace VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                   (key, json.dumps(value)))

    def _profile(self, db):
        if self._has_workspace(db):
            row = db.execute("SELECT data FROM workspace WHERE id='profile'").fetchone()
            if row:
                profile = json.loads(row[0])
                # Keep the original record readable by existing CLI installations.
                extra = db.execute("SELECT data FROM workspace WHERE id='profile-plan'").fetchone()
                fields = json.loads(extra[0]) if extra else dict(draft=False, business=empty_business())
                if not isinstance(fields, dict) or fields.keys() != EXTENSIONS or not isinstance(profile, dict):
                    raise Problem("请核对项目资料。")
                profile.update(fields)
                check_profile(profile)
                return profile
        return empty_profile()

    def profile(self):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            return self._profile(db)

    def update_profile(self, data):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self._profile(db)
            if isinstance(data, dict) and data.keys() == old.keys() - EXTENSIONS:
                data = dict(data, **{k: old[k] for k in EXTENSIONS})
            check_profile(data)
            if data["version"] != old["version"]:
                raise Problem("项目资料已更改，请核对后再保存。", 409, code="profile_conflict", profile=old)
            if old == data:
                return old
            profile = dict(data, version=old["version"] + 1)
            self._store(db, "profile", {k: v for k, v in profile.items() if k not in EXTENSIONS})
            self._store(db, "profile-plan", {k: profile[k] for k in EXTENSIONS})
            return profile

    def _canvas(self, db):
        # Only persist manual overrides. Missing fields follow the latest project data.
        if self._has_workspace(db):
            row = db.execute("SELECT data FROM workspace WHERE id='canvas'").fetchone()
            if row:
                try:
                    data = check_canvas(json.loads(row[0]))
                    lean = db.execute("SELECT data FROM workspace WHERE id='canvas-lean'").fetchone()
                    if lean:
                        entries = json.loads(lean[0])
                        if not isinstance(entries, dict) or entries.keys() - LEAN_KEYS:
                            raise Problem("请核对精益画布记录。", code="canvas_invalid")
                        data["entries"].update(entries)
                        check_canvas(data)
                    return data
                except (ValueError, TypeError, RecursionError):
                    raise Problem("请核对商业画布记录。", code="canvas_invalid") from None
        return dict(version=0, entries={})

    def canvas(self):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            return self._canvas(db)

    def update_canvas(self, data):
        check_canvas(data)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self._canvas(db)
            if data["version"] != old["version"]:
                raise Problem("商业画布已更新，请核对后再保存。", 409, code="canvas_conflict", canvas=old)
            if data == old:
                return old
            saved = dict(data, version=old["version"] + 1)
            # Keep old installations able to open and edit their original 13
            # cells. Both records use the same optimistic version and transaction.
            model = {k: v for k, v in saved["entries"].items() if k in CANVAS_KEYS}
            lean = {k: v for k, v in saved["entries"].items() if k in LEAN_KEYS}
            self._store(db, "canvas", dict(saved, entries=model))
            if lean or old["entries"].keys() & LEAN_KEYS:
                self._store(db, "canvas-lean", lean)
            return saved

    def _journey(self, db):
        from scripts.journey import check_journey, empty_journey
        if self._has_workspace(db):
            row = db.execute("SELECT data FROM workspace WHERE id='journey'").fetchone()
            if row:
                try:
                    return check_journey(json.loads(row[0]))
                except (ValueError, TypeError, RecursionError):
                    raise Problem("请核对商业进度记录。", code="journey_invalid") from None
        return empty_journey()

    def journey(self):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            return self._journey(db)

    def update_journey(self, data):
        from scripts.journey import changes
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self._journey(db)
            journey = changes(data, old)
            if old != journey:
                journey["version"] += 1
                self._store(db, "journey", journey)
            return journey

    def append_periods(self, data):
        """Append a validated batch without granting adapters write access to other journey fields."""
        from scripts.journey import check_periods, invalid
        if (not isinstance(data, dict) or data.keys() != {"instance", "version", "periods", "commit"}
                or type(data["commit"]) is not bool or type(data["version"]) is not int or data["version"] < 0
                or not isinstance(data["periods"], list) or not data["periods"]):
            invalid("请核对项目标识、版本、提交选项和经营记录。")
        commit = data["commit"]
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if commit else "BEGIN")
            if data["instance"] != self._info(db)["instance"]:
                raise Problem("经营记录属于其他项目，请核对原项目。", 409, code="project_mismatch")
            journey = self._journey(db)
            if data["version"] != journey["version"]:
                raise Problem("经营记录已更新，请核对最新版本。", 409, code="journey_conflict",
                              version=journey["version"])
            periods = check_periods(journey["periods"] + data["periods"])
            if commit:
                journey.update(version=journey["version"] + 1, periods=periods)
                self._store(db, "journey", journey)
            return dict(version=journey["version"], added=len(data["periods"]), total=len(periods), committed=commit)

    def journey_task(self, data):
        from scripts.journey import STEPS, invalid, require_version, task_data
        if (not isinstance(data, dict) or data.keys() != {"version", "step"} or data["step"] not in STEPS
                or type(data["version"]) is not int or data["version"] < 0):
            invalid("请指定商业进度环节和原版本号。")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            journey = self._journey(db)
            step = journey["steps"][data["step"]]
            if step["task_id"] and data["version"] in (journey["version"], journey["version"] - 1):
                # Accept an immediate retry. An older request may refer to a different action.
                return dict(journey=journey, item=self.read(db, step["task_id"]))
            require_version(data, journey)
            item = self.insert(db, task_data(step), allow_existing=False)
            step["task_id"] = item["id"]
            journey["version"] += 1
            self._store(db, "journey", journey)
            return dict(journey=journey, item=item)

    def _notes(self, db):
        if not self._has_workspace(db):
            return []
        rows = db.execute(NOTE_QUERY + " ORDER BY n.slot DESC")
        return sorted((stored_note(*row) for row in rows),
                      key=lambda n: (n["pinned"], n["updated_at"]), reverse=True)

    def notes(self):
        with closing(self.connect()) as db:
            return self._notes(db)

    def _note(self, db, key):
        if not isinstance(key, str) or not re.fullmatch("N-" + UUID_PATTERN, key, re.ASCII):
            raise Problem("笔记编号须为 N- 加 UUID。")
        if self._has_workspace(db):
            row = db.execute(NOTE_QUERY + " WHERE n.id=?", (key,)).fetchone()
            if row:
                return stored_note(*row)
        return None

    def _store_note(self, db, note):
        creation.prepare(self, db)
        creation.record(self, db, note["id"], note)
        # Older clients validate an exact field set. Save both records in the same transaction.
        self._store(db, note["id"], {k: v for k, v in note.items() if k not in NOTE_EXTRAS})
        self._store(db, "paper:" + note["id"], {k: note[k] for k in NOTE_EXTRAS})

    def _insert_note(self, db, data):
        if data.keys() - {"id", "body", "kind", "pinned"} - NOTE_EXTRAS:
            raise Problem("包含未知的笔记字段。")
        key = data.get("id", "N-" + str(uuid.uuid4()))
        old = self._note(db, key)
        note = dict(id=key, version=0, body=data.get("body"), kind=data.get("kind", "thought"),
                    pinned=data.get("pinned", False), archived=False, task_id="",
                    updated_at=datetime.now(timezone.utc).isoformat())
        note.update({k: data[k] for k in data.keys() & NOTE_EXTRAS})
        if old:
            # A retry without an explicit color may span a palette update.
            note.setdefault("color", old["color"])
        check_note(note, key)
        if old:
            if dict(note, updated_at=old["updated_at"]) == old:
                return old
            raise Problem("已有同编号的笔记，请刷新。", 409, code="note_conflict", note=old)
        self._store_note(db, note)
        return note

    def add_note(self, data):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self._insert_note(db, data)

    def _change_note(self, db, old, changes):
        note = {**old, **changes}
        check_note(note, old["id"])
        if note != old:
            note["version"] += 1
            note["updated_at"] = datetime.now(timezone.utc).isoformat()
            creation.observe(self, db, old)
            self._store_note(db, note)
        return note

    def update_note(self, key, data):
        check_version(data)
        changes = data.get("changes")
        if (data.keys() != {"version", "changes"} or not isinstance(changes, dict)
                or not changes or changes.keys() - {"body", "kind", "pinned", "archived"} - NOTE_EXTRAS):
            raise Problem("请提供有效的笔记变更字段。")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self._note(db, key)
            if not old:
                raise Problem("找不到这条笔记。", 404)
            if data["version"] != old["version"]:
                raise Problem("笔记已更改，请核对后再保存。", 409, code="note_conflict", note=old)
            return self._change_note(db, old, changes)

    def convert_note(self, key, data):
        check_version(data)
        task = data.get("task")
        if (data.keys() != {"version", "task"} or not isinstance(task, dict)
                or task.keys() - {"title", "module", "owner", "human_step", "track", "stage", "id"}):
            raise Problem("请检查转为待办的字段。")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self._note(db, key)
            if not old:
                raise Problem("找不到这条笔记。", 404)
            if old["task_id"]:
                # An earlier attempt may have committed before its response arrived.
                return dict(note=old, item=self.read(db, old["task_id"]))
            if data["version"] != old["version"]:
                raise Problem("笔记已更改，请核对后再转为待办。", 409, code="note_conflict", note=old)
            title = old["body"].strip().splitlines()[0][:170]
            item = self.insert(db, {"title": title, **task, "note": old["body"]}, allow_existing=False, from_note=key)
            note = self._change_note(db, old, {"task_id": item["id"]})
            return dict(note=note, item=item)

    def handoff_layout(self):
        # Only send a known layout, never a local path or a shell fragment.
        root = self.folder.parent
        app = WEB.parent
        if root == app / "demo":
            return "demo"
        if app == root:
            return "root"
        if app == root / "tools" / "handoffdeck":
            return "tools"
        if app == root / ".agents" / "skills" / "handoffdeck":
            return "project-skill"
        if app == root / ".claude" / "skills" / "handoffdeck":
            return "project-claude"
        for folder, label in ((".agents", "user-skill"), (".claude", "user-claude")):
            if app == Path.home() / folder / "skills" / "handoffdeck":
                return label
        return "external"

    @staticmethod
    def read(db, key):
        row = db.execute("SELECT task FROM items WHERE id=?", (key,)).fetchone()
        if not row:
            raise Problem("找不到这项待办。", 404)
        return stored_task(row[0])

    def show(self, key):
        with closing(self.connect()) as db:
            return self.read(db, key)

    def insert(self, db, data, allow_existing=True, *, from_note=""):
        if data.keys() - DEFAULTS.keys() - {"id"}:
            raise Problem("包含未知字段。")
        key = data.get("id", "U-" + str(uuid.uuid4()))
        if not isinstance(key, str) or not re.fullmatch("U-" + UUID_PATTERN, key, re.ASCII):
            raise Problem("待办编号须为 U- 加 UUID。")
        task = check({**DEFAULTS, **data, "group": "custom", "id": key, "version": 0})
        if "priority" not in data:
            task["priority"] = {"main": "P0", "branch": "P2"}.get(task["track"], "")
        creation.prepare(self, db)
        try:
            db.execute("INSERT INTO items VALUES (?, ?)", (key, json.dumps(task)))
        except sqlite3.IntegrityError:
            old = self.read(db, key)
            if allow_existing and task == old:
                return old
            raise Problem("已有同编号的待办，请刷新。", 409, item=old) from None
        creation.record(self, db, key, task, source="conversion" if from_note else None, link=from_note)
        return task

    def add(self, data):
        with closing(self.connect()) as db, db:
            return self.insert(db, data)

    def update(self, key, data, append_note=None, *, before_commit=None, on_change=None):
        changes, previous = data.get("changes"), data.get("previous")
        if not isinstance(changes, dict) or (not changes and append_note is None) or changes.keys() - DEFAULTS.keys():
            raise Problem("请提供有效的变更字段。")
        if append_note is not None and not append_note.strip():
            raise Problem("请填写要追加的备注。")
        if "version" in data:
            if type(data["version"]) is not int:
                raise Problem("版本号须为整数。")
        elif not isinstance(previous, dict) or changes.keys() - previous.keys():
            raise Problem("更新时请提供原版本号或字段旧值。")
        with closing(self.connect()) as db, db:
            # Keep the read, stale-write check and update in a single writer transaction.
            db.execute("BEGIN IMMEDIATE")
            old = self.read(db, key)
            if "version" in data:
                stale = data["version"] != old["version"]
            else:
                stale = any(old[k] not in (previous[k], v) for k, v in changes.items())
            if stale:
                raise Problem("待办已更改，请核对最新内容后重试。", 409, code="field_conflict", item=old)
            if append_note is not None:
                changes["note"] = old["note"] + ("\n" if old["note"] else "") + append_note
            task = check({**old, **changes})
            if task != old:
                creation.observe(self, db, old)
                task["version"] += 1
                db.execute("UPDATE items SET task=? WHERE id=?", (json.dumps(task), key))
                creation.record(self, db, key, task)
                if on_change is not None:
                    on_change(db, task)
                if before_commit is not None:
                    before_commit()
            return task


class WorkspaceServer(ThreadingHTTPServer):
    # Multiple module scripts and stylesheets start fetching together on first load.
    request_queue_size = 32


def handler(board, hub=False):
    # A tab can outlive the process and its port can later serve another project.
    session = str(uuid.uuid4())

    # Installers replace the web directory while project workers may still be alive.
    # Pin the allowlisted UI to this API process, including later module requests.
    names = board.assets if hub else {name for name in ASSETS if not name.startswith("hub.") or name in {
        "hub.returns.js", "hub.decisions.js", "hub.visual.css"}}
    assets = {}
    for name in names:
        file = WEB / name
        if file.resolve() == file and file.is_file():
            assets[name] = file.read_bytes(), MIME[file.suffix]

    diagram = WEB.parent / "scripts" / "architecture.html"
    if diagram.is_file() and diagram.resolve() == diagram:
        assets["showcase.diagram.html"] = diagram.read_bytes(), MIME[".html"]

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, content, mime="application/json"):
            raw = content if isinstance(content, bytes) else json.dumps(content).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            if self.command == "POST" and mime == "text/html":
                self.send_header("Content-Security-Policy", "sandbox allow-scripts allow-downloads")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)

        def route(self):
            host = self.headers.get("Host")
            port = self.server.server_port
            if (host not in {f"127.0.0.1:{port}", f"localhost:{port}"}
                    or self.headers.get("Origin") not in (None, "http://" + host)):
                raise Problem("仅支持本机访问。", 403)
            path = urlsplit(self.path).path
            if self.command in ("GET", "HEAD"):
                if path == "/health":
                    return self.send(200, dict(board.info(), session=session))
                name = ("hub.html" if hub else "index.html") if path == "/" else path[1:]
                if name in assets:
                    return self.send(200, *assets[name])
                if hub:
                    return board.route(self, path, session, None)
                if path == "/api/board":
                    from scripts.versions import archify_version
                    from scripts.assist import available
                    from scripts.hub import data_folder
                    from scripts.pulse import on_board
                    from scripts.decisions import project_insights
                    snapshot = board.board()
                    folder = data_folder()
                    pulse = on_board(folder, board, snapshot)
                    return self.send(200, dict(snapshot, session=session, archify=archify_version(),
                                               pulse=pulse, local_ai=available(folder),
                                               **project_insights(folder, board, snapshot, pulse)))
                raise Problem("找不到该资源。", 404)
            if self.headers.get_all("X-HandoffDeck-Session") != [session]:
                raise Problem("工作台已重启或切换项目，请重新打开对应项目。", 409, code="session_changed")
            size = int(self.headers.get("Content-Length", 0))
            limit = 100_000
            if path == "/api/profile":
                limit = 3_000_000  # Includes up to 400 key results in escaped JSON.
            elif path in ("/api/creation/batch", "/api/creation/seen"):
                limit = 8_000_000
            elif path == "/api/tools":
                limit = 500_000
            elif path == "/api/canvas":
                limit = CANVAS_LIMIT
            elif path in ("/api/journey", "/api/periods"):
                limit = 650_000  # Up to 120 periods with escaped Unicode source notes and eight steps.
            elif path == "/api/development":
                limit = 8_000_000  # Bulk approval ids or single-project tasks with acceptance text.
            elif path.startswith("/api/notes"):
                limit = 200_000
            if not 0 < size <= limit or self.headers.get_content_type() != "application/json":
                raise Problem("请检查 JSON 格式和内容长度。")
            data = json.loads(self.rfile.read(size).decode())
            if not isinstance(data, dict):
                raise Problem("请提交 JSON 对象。")
            if self.command == "POST" and path == "/api/versions":
                from scripts.hub import data_folder
                from scripts.versions import versions
                if data.keys() - {"refresh"} or type(data.get("refresh", False)) is not bool:
                    raise Problem("检查更新参数无效。")
                return self.send(200, versions(data_folder(), refresh=data.get("refresh", False)))
            if hub:
                return board.route(self, path, session, data)
            if self.command == "POST" and path == "/api/diagram":
                from scripts.diagrams import render
                from scripts.hub import data_folder
                from scripts.versions import archify_root
                if data.keys() != {"kind", "lang"}:
                    raise Problem("图表参数无效。", code="diagram_invalid")
                home = data_folder()
                if home.is_symlink():
                    raise Problem("请检查本机图表缓存目录。", 503, code="diagram_failed")
                home.mkdir(mode=0o700, parents=True, exist_ok=True)
                result = render(board.board(), data["kind"], data["lang"],
                                archify_root() if data["kind"] == "workflow" else None,
                                home / "diagrams", root=board.folder.parent)
                return self.send(200, result, "text/html")
            if self.command == "POST" and path == "/api/hub":
                if not (WEB.parent / "scripts" / "launch.py").is_file():
                    raise Problem("请使用包含启动器的完整版本打开项目总览。", 503)
                from scripts.launch import open_hub
                return self.send(200, open_hub(board))
            if self.command == "POST" and path == "/api/profile/draft":
                from scripts.proposals import proposal
                from scripts.hub import data_folder
                return self.send(200, proposal(board, data_folder(), data))
            if self.command == "PATCH" and path == "/api/profile":
                return self.send(200, board.update_profile(data))
            if self.command == "POST" and path == "/api/notes/threads":
                from scripts.note_threads import list_threads
                if data:
                    raise Problem("请直接从这块接力板选择对话。")
                info = board.info()
                return self.send(200, dict(list_threads(board), project=info["project"]))
            if self.command == "POST" and path == "/api/notes/chat":
                from scripts.note_chat import open_draft
                return self.send(200, open_draft(board, data))
            if self.command == "POST" and path == "/api/play":
                from scripts.hub import Hub
                from scripts.play import launch as open_play
                return self.send(200, open_play(Hub(), data, board))
            if self.command == "POST" and path == "/api/pulse":
                from scripts.hub import Hub
                from scripts.pulse import run_http
                return self.send(200, run_http(Hub(), data, board))
            if self.command == "POST" and path == "/api/periods/map":
                from scripts.assist import map_headers
                from scripts.hub import data_folder
                return self.send(200, map_headers(data, data_folder()))
            if self.command == "POST" and path == "/api/periods":
                return self.send(200, board.append_periods(data))
            if self.command == "POST" and path == "/api/tools":
                from scripts.toolbox import handle
                return self.send(200, handle(board, data))
            if self.command == "POST" and path == "/api/canvas/review":
                from scripts.canvas_review import execute
                from scripts.hub import Hub
                return self.send(200, execute(Hub(), board, data))
            if self.command == "PATCH" and path == "/api/canvas":
                return self.send(200, board.update_canvas(data))
            if self.command == "PATCH" and path == "/api/journey":
                return self.send(200, board.update_journey(data))
            if self.command == "POST" and path == "/api/journey/task":
                return self.send(200, board.journey_task(data))
            if self.command == "POST" and path == "/api/notes":
                return self.send(201, board.add_note(data))
            if self.command == "POST" and path == "/api/notes/suggest-tags":
                from scripts.assist import suggest_tags
                from scripts.hub import data_folder
                return self.send(200, suggest_tags(data, data_folder()))
            if self.command == "POST" and path == "/api/notes/polish":
                from scripts.assist import polish_note
                from scripts.hub import data_folder
                ref = data.pop("saved_note", None)
                result = polish_note(data, data_folder())
                if ref:
                    creation.draft(board, ref, data, result)
                return self.send(200, result)
            if self.command == "POST" and path == "/api/library":
                if self.headers.get("Origin") != "http://" + host or self.headers.get("Sec-Fetch-Site") not in (None, "same-origin"):
                    raise Problem("请从本机项目页面查看版本与交付物。", 403)
                from scripts import project_library
                return self.send(200, project_library.request(board, data))
            if self.command == "POST" and path == "/api/creation/archive" and not data:
                return self.send(200, creation.archive(board))
            if self.command == "POST" and path in ("/api/creation/batch", "/api/creation/seen"):
                from scripts.creation_review import select_drafts
                return self.send(200, select_drafts(board, data, confirm=path.endswith("/batch")))
            if self.command == "POST" and path == "/api/creation/organize":
                from scripts.creation_review import organize
                return self.send(200, organize(board, data))
            if self.command == "POST" and path == "/api/creation/draft":
                from scripts.creation_review import change
                return self.send(200, change(board, data))
            if self.command == "POST" and path == "/api/creation/statement":
                return self.send(201, creation.statement(board, data))
            if self.command == "POST" and path == "/api/creation" and data.keys()=={"id"}:
                return self.send(200, creation.view(board, data["id"]))
            if self.command == "PATCH" and re.fullmatch(r"/api/notes/[^/]+", path):
                return self.send(200, board.update_note(path.split("/")[-1], data))
            if self.command == "POST" and re.fullmatch(r"/api/notes/[^/]+/convert", path):
                return self.send(200, board.convert_note(path.split("/")[-2], data))
            if self.command == "POST" and path == "/api/items":
                return self.send(201, board.add(data))
            if self.command == "PATCH" and re.fullmatch(r"/api/items/[^/]+", path):
                return self.send(200, board.update(path.split("/")[-1], data))
            raise Problem("找不到该操作。", 404)

        def dispatch(self):
            via = self.headers.get("X-HandoffDeck-Entry")
            token = creation.channel.set(via if via in ("web", "typed", "paste") else "api")
            try:
                self.route()
            except Problem as error:
                self.send(error.status, error.body)
            except (ValueError, RecursionError):
                self.send(400, {"error": "请检查请求格式。"})
            except (sqlite3.Error, OSError):
                self.send(503, {"error": "暂时无法读写，请刷新核对。"})
            finally:
                creation.channel.reset(token)
        do_GET = do_HEAD = do_POST = do_PATCH = dispatch

    return Handler


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description="HandoffDeck（接力板）本地项目工作台")
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="项目目录，默认当前目录")
    parser.add_argument("--expect-instance", help="仅操作交接语指定的项目库")
    commands = parser.add_subparsers(dest="command", required=True)
    resume = commands.add_parser("resume", help="只读接续当前项目，不启动服务或派工")
    context = resume.add_mutually_exclusive_group()
    context.add_argument("--recent", action="store_true", help="补看该项目最近一次主对话的有限片段，仅作线索")
    context.add_argument("--last", action="store_true", help="在独立项目经理中只读最近留有接续点的已接入项目")
    commands.add_parser("checkpoint", help="按接续版本从标准输入保存进展和已决定的边界")
    commands.add_parser("archive-creation", help="在指定项目内补录现有记录并校验创作历史")
    commands.add_parser("creation-history", help="只读查看一项的修改来源与任务关系").add_argument("key")
    init = commands.add_parser("init", help="创建本地待办库")
    init.add_argument("--name")
    init.add_argument("--demo", action="store_true")
    init.add_argument("--lang", choices=("en", "zh"), default="zh", help="Language of the sample tasks")
    serve = commands.add_parser("serve", help="在本机打开工作台")
    serve.add_argument("--port", type=int, default=0)
    serve.add_argument("--open", action="store_true")
    serve.add_argument("--lang", choices=("en", "zh"), help="Open the board in English or Chinese")
    filters = commands.add_parser("list", help="列出待办").add_mutually_exclusive_group()
    filters.add_argument("--mine", action="store_true", help="本人或共同办理的未完成、未暂缓待办")
    filters.add_argument("--ready", action="store_true", help="AI 办理的待处理及进行中待办")
    periods = commands.add_parser("periods", help="校验或追加经营记录，不改动旧记录")
    periods.add_argument("--append", required=True, metavar="JSON", help="原版本号及新记录，传 - 从标准输入读取")
    periods.add_argument("--commit", action="store_true", help="通过校验后保存，默认只预览")
    canvas = commands.add_parser("canvas", help="读取或保存商业画布和 SWOT 的手动标注")
    canvas.add_argument("--set", metavar="JSON", help="全部手动标注及原版本号，需 --expect-instance，传 - 从标准输入读取")
    journey = commands.add_parser("journey", help="读取或保存商业进度和经营记录")
    journey.add_argument("--set", metavar="JSON", help="完整商业进度及原版本号，传 - 从标准输入读取")
    profile = commands.add_parser("profile", help="读取或保存项目资料和 OKR")
    profile.add_argument("--set", metavar="JSON", help="完整资料及原版本号，传 - 从标准输入读取")
    commands.add_parser("notes", help="列出全部笔记，包含已归档笔记")
    add_note = commands.add_parser("add-note", help="记录一条独立笔记")
    add_note.add_argument("body")
    add_note.add_argument("--kind", choices=NOTE_KINDS, default="thought")
    add_note.add_argument("--pinned", action="store_true")
    edit_note = commands.add_parser("update-note", help="按已读版本编辑、置顶或归档笔记")
    edit_note.add_argument("id")
    edit_note.add_argument("--version", required=True, type=int)
    edit_note.add_argument("--body")
    edit_note.add_argument("--kind", choices=NOTE_KINDS)
    edit_note.add_argument("--pinned", action=argparse.BooleanOptionalAction)
    edit_note.add_argument("--archived", action=argparse.BooleanOptionalAction)
    for command in (add_note, edit_note):
        command.add_argument("--color", help="笔记颜色，例如 '#ffcf5c'")
        tags = command.add_mutually_exclusive_group()
        tags.add_argument("--tag", action="append", dest="tags", help="可重复传入，编辑时替换整组标签")
        if command is edit_note:
            tags.add_argument("--clear-tags", dest="tags", action="store_const", const=[], help="清空标签")
    convert = commands.add_parser("convert-note", help="保留笔记并转为待办")
    convert.add_argument("id")
    convert.add_argument("--version", required=True, type=int)
    for field in ("title", "module", "owner", "human_step", "track", "stage"):
        convert.add_argument("--" + field.replace("_", "-"), choices=CHOICES.get(field))
    commands.add_parser("show", help="查看详情").add_argument("id")
    add = commands.add_parser("add", help="创建待办")
    add.add_argument("title")
    update = commands.add_parser("update", help="按已读版本更新待办")
    update.add_argument("id")
    update.add_argument("--version", required=True, type=int)
    note = update.add_mutually_exclusive_group()
    note.add_argument("--append-note", help="在原备注后另起一行追加记录")
    for command in (add, update):
        for field in DEFAULTS:
            if command is add and field == "title":
                continue
            target = note if command is update and field == "note" else command
            target.add_argument("--" + field.replace("_", "-"), choices=CHOICES.get(field))
    args = parser.parse_args()
    if args.expect_instance is not None and args.command == "init":
        raise Problem("交接任务不能初始化新的待办库。", 409, code="project_mismatch")
    creation.channel.set("codex" if os.getenv("CODEX_THREAD_ID") else "cli")
    if args.command in ("resume", "checkpoint"):
        from scripts.continuity import run
        if args.command == "resume":
            emit(run(args.project, args.expect_instance, include_recent=args.recent, last=args.last))
        else:
            raw = sys.stdin.buffer.read(16385)
            try:
                update = json.loads(raw) if len(raw) <= 16384 else None
            except (ValueError, RecursionError):
                update = None
            if not isinstance(update, dict):
                raise Problem("请从标准输入提供简短的接续 JSON 对象。")
            emit(run(args.project, args.expect_instance, update=update))
        return
    board = Board(args.project, args.expect_instance)
    fields = {k: v for k, v in vars(args).items() if k in DEFAULTS and v is not None}
    if args.command == "init":
        emit(board.init(args.name, args.demo, args.lang))
    elif args.command == "archive-creation":
        emit(creation.checkpoint(board))
    elif args.command == "creation-history":
        emit(creation.view(board, args.key))
    elif args.command == "serve":
        info = board.info()
        board.expect_instance = info["instance"]
        if not 0 <= args.port <= 65535:
            raise Problem("端口须在 0 至 65535 之间。")
        with WorkspaceServer(("127.0.0.1", args.port), handler(board)) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            if args.lang:
                url += "?lang=" + args.lang
            emit(dict(**info, url=url))
            if args.open:
                webbrowser.open(url)
            server.serve_forever()
    elif args.command == "periods":
        if not args.expect_instance:
            raise Problem("追加经营记录需要 --expect-instance。", code="project_mismatch")
        try:
            data = json.loads(sys.stdin.read() if args.append == "-" else args.append)
        except (ValueError, RecursionError):
            raise Problem("请提供经营记录 JSON。") from None
        if not isinstance(data, dict) or data.keys() != {"version", "periods"}:
            raise Problem("仅支持版本号与待追加的经营记录。", code="journey_invalid")
        emit(board.append_periods(dict(data, instance=args.expect_instance, commit=args.commit)))
    elif args.command in ("profile", "journey", "canvas"):
        read, write = {"profile": (board.profile, board.update_profile),
                       "journey": (board.journey, board.update_journey),
                       "canvas": (board.canvas, board.update_canvas)}[args.command]
        if args.set is None:
            emit(read())
        else:
            if args.command == "canvas":
                if not args.expect_instance:
                    raise Problem("保存商业画布需要 --expect-instance。", code="project_mismatch")
                raw = sys.stdin.read(CANVAS_LIMIT + 1) if args.set == "-" else args.set
                if len(raw.encode()) > CANVAS_LIMIT:
                    raise Problem("商业画布内容过长。", code="canvas_invalid")
            else:
                raw = sys.stdin.read() if args.set == "-" else args.set
            try:
                data = json.loads(raw)
            except (ValueError, RecursionError):
                raise Problem("请提供有效的项目资料 JSON。") from None
            emit(write(data))
    elif args.command == "notes":
        emit(board.notes())
    elif args.command in ("add-note", "update-note"):
        keys = {"body", "kind", "pinned", "archived"} | NOTE_EXTRAS
        changes = {k: v for k, v in vars(args).items() if k in keys and v is not None}
        if args.command == "add-note":
            emit(board.add_note(changes))
        else:
            emit(board.update_note(args.id, dict(version=args.version, changes=changes)))
    elif args.command == "convert-note":
        emit(board.convert_note(args.id, dict(version=args.version, task=fields)))
    elif args.command == "show":
        emit(board.show(args.id))
    elif args.command == "add":
        emit(board.add(fields))
    elif args.command == "update":
        emit(board.update(args.id, {"version": args.version, "changes": fields}, args.append_note))
    elif args.command == "list":
        items = board.items()
        if args.mine or args.ready:
            owners = {"human", "joint"} if args.mine else {"ai"}
            items = [t for t in items if t["owner"] in owners and t["status"] in {"todo", "active"}]
        emit(items)


if __name__ == "__main__":
    os.umask(0o077)
    # The launcher imports Board and Problem. Share their identity when run as a script.
    sys.modules.setdefault("board", sys.modules[__name__])
    sys.path.insert(0, str(WEB.parent))
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Problem as error:
        emit(error.body)
        sys.exit(1)
    except (OSError, sqlite3.Error) as error:
        emit({"error": str(error)})
        sys.exit(1)
