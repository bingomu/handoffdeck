"""Explicitly bound owner evidence. No discovery, project commands, model calls or votes."""
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request

from board import Problem
from scripts import daily_scope, decision_check

_API = "https://openrouter.ai/api/v1"
_LOCK = threading.Lock()
_RUNNING = set()
_LOGIN = {"expired", "account", "permission", "cancelled"}
_SCOPES = ("account:read", "user:read", "workers:write")


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS owner_sources (
        instance TEXT NOT NULL, path TEXT NOT NULL, kind TEXT NOT NULL,
        binding TEXT NOT NULL, result TEXT NOT NULL, checked TEXT NOT NULL, PRIMARY KEY(instance,kind))""")


def _file(path, limit=262144):
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Source unavailable")
    return path.read_bytes()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _eligible(db, uid, path):
    return (uid in (daily_scope.selected(db) or ()) and db.execute(
        """SELECT 1 FROM projects LEFT JOIN project_stage USING(instance)
           WHERE instance=? AND path=? AND demo=0 AND COALESCE(stage,'')!='paused'""",
        (uid, str(path))).fetchone() is not None)


def bind(db, uid, path, kind, config):
    """Trusted local setup only. Never accept bindings or credential selectors via HTTP."""
    if kind not in ("cloudflare", "billing", "signing") or not _eligible(db, uid, path):
        raise Problem("仅核对已选中的日常项目。")
    _validate_source(path, kind, config)
    db.execute("INSERT INTO owner_sources VALUES(?,?,?,?,'{}','')",
               (uid, str(path), kind, json.dumps(config, sort_keys=True)))


def read(db, uid, path):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='owner_sources' AND type='table'").fetchone():
        return []
    rows = db.execute("SELECT kind,binding,result,checked FROM owner_sources WHERE instance=? AND path=?",
                      (uid, str(path))).fetchall()
    if not rows or not _eligible(db, uid, path):
        return []
    with _LOCK:
        return [dict(kind=kind, config=json.loads(binding), result=json.loads(result), checked=checked,
                     path=str(path), busy=(uid,kind) in _RUNNING,
                     revision=decision_check.digest([uid, str(path), kind, binding, result, checked]))
                for kind, binding, result, checked in rows]


def _profile(c):
    return "handoff-" + c["clause"][:12]


def _files(c):
    home = Path.home()
    base = home / ".wrangler"
    if not base.is_dir():
        base = home / "Library/Preferences/.wrangler"
    return {name: base / "config" / (name + ".toml") for name in (_profile(c), "default")}


def _stamp(kind, c):
    if kind == "signing":
        return c["digest"]
    paths = _files(c).values() if kind == "cloudflare" else [Path(c["profile"])]
    return decision_check.digest([p.stat().st_mtime_ns if p.is_file() else None for p in paths])


def _validate_source(path, kind, c):
    target = Path(path) / c["record"]
    if Path(path) not in target.parents:
        raise ValueError
    raw = _file(target)
    if _sha(raw) != c["digest"]:
        raise ValueError
    if kind == "signing":
        return
    if kind == "cloudflare":
        account = json.loads(raw)["account_id"]
        if not re.fullmatch("[0-9a-f]{32}", account):
            raise ValueError
        return account
    if not (date.fromisoformat(c["day"]) < date.fromisoformat(c["until"])
            and all(Decimal(c[k]).is_finite() and Decimal(c[k]) > 0 for k in ("paid","usd","cny","cap"))):
        raise ValueError
    # Compare the line items with the independent cumulative minimum before using either.
    table = raw.partition("逐笔实扣".encode())[2].partition(b"\n\n")[0]
    amounts = re.findall(rb"^\|[^|]*\|[^|]*\|\s*\$([0-9]+\.[0-9]+)\s*\|", table, re.M)
    if not amounts or sum(Decimal(v.decode()) for v in amounts) != Decimal(c["minimum"]):
        raise ValueError


def _wrangler(c, args, *, login=False, named=False):
    # Never launch a project-local executable or let it load project code / .env files.
    if _sha(_file(c["cli"], 64 << 20)) != c["cli_sha"] or Path(c["node"]).resolve() != Path(c["node"]):
        raise ValueError
    env = {k:v for k,v in os.environ.items() if k.lower() in {
        "home","tmpdir","lang","http_proxy","https_proxy","all_proxy","no_proxy","__cf_user_text_encoding"}}
    with tempfile.TemporaryDirectory() as temp:
        env.update(PATH="/usr/bin:/bin:/usr/sbin:/sbin", WRANGLER_SEND_METRICS="false",
                   WRANGLER_LOG_PATH=temp + "/check.log", WRANGLER_CHECK_LATEST_VERSION="false", NO_COLOR="1")
        if not login:
            env["CI"] = "1"
        if named or login:
            env["CLOUDFLARE_AUTH_USE_KEYRING"] = "true"
        return subprocess.run([c["node"], c["cli"], *args], cwd=temp, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=155 if login else 25)


def _identity(c, account, profile):
    named = profile != "default"
    args = ["whoami", "--json", "--account", account]
    if named:
        args.extend(["--profile", profile])
    proc = _wrangler(c, args, named=named)
    message = (proc.stdout + proc.stderr).lower()
    if any(t in message for t in (b"fetch failed", b"unreachable", b"timed out", b"econnreset", b"enotfound")):
        return "offline"
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        out = {}
    if proc.returncode or out.get("loggedIn") is not True:
        if out.get("loggedIn") is False or any(t in message for t in (
                b"expired", b"invalid_grant", b"not logged in", b"not authenticated")):
            return "expired"
        return "offline"
    if not any(a.get("id") == account for a in out["accounts"]):
        return "account"
    scopes = out.get("tokenPermissions")
    if not isinstance(scopes, list):
        return "offline"
    return "ok" if "workers:write" in scopes else "permission"


def _cloudflare(c, account):
    results = []
    for profile, file in _files(c).items():
        if file.is_file() and not file.is_symlink():
            status = _identity(c, account, profile)
            if status == "ok":
                return dict(status=status, profile=profile)
            results.append(status)
    return dict(status=next((s for s in ("offline","permission","account") if s in results), "expired"))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _usage(c, now):
    meta = json.loads(_file(c["profile"]))
    if (meta["baseUrl"] != _API or meta["fingerprint"] != c["fingerprint"]
            or meta["expiresAt"] <= now.timestamp()*1000):
        return dict(status="credential")
    proc = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", c["service"],
                           "-a", c["user"], "-w"], capture_output=True, timeout=7)
    secret = proc.stdout.strip()
    if (proc.returncode or not re.fullmatch(b"sk-or-v1-[A-Za-z0-9_-]{32,256}", secret)
            or _sha(secret) != c["fingerprint"]):
        return dict(status="credential")
    url = _API + "/key"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + secret.decode("ascii"),
                                               "Accept": "application/json"})
    try:
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=14) as res:
            if res.url != url or res.status != 200:
                return dict(status="offline")
            data = json.loads(res.read(32768), parse_float=Decimal)["data"]
    except urllib.error.HTTPError as exc:
        return dict(status="credential" if exc.code in (401,403) else "offline")
    if (data.get("disabled") or data.get("is_management_key") is not False
            or data.get("limit_reset") is not None or data.get("byok_usage") != 0):
        return dict(status="mismatch")
    values = [data[k] for k in ("usage", "limit", "limit_remaining")]
    if any(type(x) not in (Decimal,int) or not Decimal(x).is_finite() or not 0 <= x <= 10**9 for x in values):
        return dict(status="mismatch")
    used, limit, remaining = map(Decimal, values)
    if (limit != Decimal(c["cap"]) or used < Decimal(c["minimum"])
            or abs(max(Decimal(0), limit-used)-remaining) > Decimal("0.00000001")):
        return dict(status="mismatch")
    return dict(status="ok", used=str(used), remaining=str(remaining))


def _fresh(source, now):
    if not source["checked"]:
        return False
    age = (now - datetime.fromisoformat(source["checked"])).total_seconds()
    result = source["result"]
    ttl = 900 if result.get("status") == "offline" else 86400
    if "stamp" not in result:
        return 0 <= age < 900
    try:
        return 0 <= age < ttl and result.get("stamp") == _stamp(source["kind"], source["config"])
    except OSError:
        return False


def _bound(source, facts):
    c = source["config"]
    return source["kind"] != "billing" or all(
        decision_check.digest(facts.get(k)) == ref for k,ref in c["facts"].items())


def _snapshot(db, uid, revision):
    row = db.execute("SELECT path FROM projects WHERE instance=?", (uid,)).fetchone()
    source = next((r for r in read(db, uid, row[0]) if r["revision"] == revision), None) if row else None
    if not source or not _bound(source, decision_check.read(db, uid, row[0])[1]):
        raise Problem("核对依据已变化，请刷新首页。", 409)
    return source


def _guard(hub, uid, revision):
    from scripts.continuity import readonly
    from scripts.launch import project_board
    with hub.registry() as db:
        source = _snapshot(db, uid, revision)
    board = project_board(Path(source["path"]), uid)
    with readonly(board.path) as db:
        info = board._info(db)
        if info["demo"] or info["instance"] != uid:
            raise Problem("项目已变化。", 409)
        if source["kind"] in ("cloudflare","signing"):
            from scripts.continuity import read_saved
            needs = read_saved(board, db, uid)["needs"]
            if source["config"]["clause"] not in _clauses(needs):
                raise Problem("原授权事项已变化，请刷新首页。", 409)
    return source


def _signing():
    # Only count valid identities. Do not persist certificate names, team IDs, or keychain data.
    proc = subprocess.run(["/usr/bin/security","find-identity","-v","-p","codesigning"],
                          capture_output=True,timeout=8)
    if proc.returncode:
        return dict(status="offline")
    present = re.search(rb'^\s*\d+\) [A-Fa-f0-9]+ "Developer ID Application:', proc.stdout, re.M)
    return dict(status="present" if present else "absent")


def _probe(hub, uid, source, login):
    c, kind = source["config"], source["kind"]
    try:
        account = _validate_source(source["path"], kind, c)
    except (OSError, ValueError, KeyError, ArithmeticError):
        return dict(status="source")
    if kind == "signing":
        return _signing()
    if kind == "billing":
        return _usage(c, datetime.now(timezone.utc))
    result = _cloudflare(c, account)
    if login and result["status"] in _LOGIN:
        _guard(hub, uid, source["revision"])
        if _validate_source(source["path"], kind, c) != account:
            return dict(status="source")
        try:
            _wrangler(c, ["auth", "create", _profile(c), "--browser", "--scopes", *_SCOPES], login=True)
        except subprocess.TimeoutExpired:
            pass
        result = _cloudflare(c, account)
        if result["status"] == "expired":
            result["status"] = "cancelled"
    return result


def _run(hub, uid, source, login):
    try:
        try:
            previous = _stamp(source["kind"], source["config"])
            result = _probe(hub, uid, source, login)
            old = source["result"]
            if (source["kind"] == "billing" and result["status"] == "ok"
                    and Decimal(result["used"]) < Decimal(old.get("high_water", "0"))):
                result = dict(status="mismatch")
            result["stamp"] = _stamp(source["kind"], source["config"])
            if source["kind"] == "billing" and previous != result["stamp"]:
                result = dict(status="credential", stamp=previous)
        except Exception:
            # Never put raw provider output, exceptions or credentials in the inbox or logs.
            result = dict(status="offline")
        if source["kind"] == "billing":
            result["high_water"] = result.get("used", source["result"].get("high_water", source["config"]["minimum"]))
        with hub.registry(write=True) as db:
            _snapshot(db, uid, source["revision"])
            db.execute("UPDATE owner_sources SET result=?, checked=? WHERE instance=? AND kind=?",
                       (json.dumps(result), datetime.now(timezone.utc).isoformat(), uid, source["kind"]))
    except Problem:
        pass  # Unlinked or replaced while the request was in flight.
    finally:
        with _LOCK:
            _RUNNING.discard((uid, source["kind"]))


def start(hub, data, *, automatic=False):
    if (not isinstance(data, dict) or set(data) != {"instance","revision","action"} or not all(isinstance(s,str) for s in data.values())
            or data["action"] not in ("check","login","xcode")):
        raise Problem("请核对来源。")
    uid = data["instance"]
    login = data["action"] == "login"
    source = _guard(hub, uid, data["revision"])
    if login and (automatic or source["kind"] != "cloudflare" or source["result"].get("status") not in _LOGIN):
        raise Problem("请先重新核对已有授权。", 409)
    if data["action"] == "xcode":
        if automatic or source["kind"] != "signing" or source["result"].get("status") != "absent":
            raise Problem("请先重新核对签名身份。", 409)
        try:
            _validate_source(source["path"], "signing", source["config"])
            subprocess.run(["/usr/bin/open", "/Applications/Xcode.app"], capture_output=True, check=True, timeout=8)
        except (ValueError,OSError,subprocess.SubprocessError):
            raise Problem("请在本机打开 Xcode 设置。") from None
        return dict(started=True)
    if automatic and _fresh(source, datetime.now(timezone.utc)):
        return dict(started=False)
    with _LOCK:
        if (uid, source["kind"]) in _RUNNING:
            return dict(started=False)
        _RUNNING.add((uid, source["kind"]))
    try:
        threading.Thread(target=_run, args=(hub, uid, source, login), daemon=True).start()
    except RuntimeError:
        with _LOCK:
            _RUNNING.discard((uid, source["kind"]))
        raise Problem("暂时无法复核，请稍后重试。") from None
    return dict(started=True)


def refresh_due(hub, scan):
    # Use only sources already returned by this homepage pass. No timer or portfolio scan.
    for uid, revision in {(r["instance"],r["revision"]) for r in scan.get("checks",()) if r.get("due_check")}:
        try:
            start(hub, dict(instance=uid, revision=revision, action="check"), automatic=True)
        except (Problem, OSError):
            pass


def _clauses(text):
    return {decision_check.digest(s) for s in re.split(r"[。！？；，,]", text) if s}


def reconcile(items, facts, sources, now=None):
    for source in sources or ():
        _overlay(items, facts, source, now)
    return items


def _overlay(items, facts, source, now):
    """Overlay read-only observations on the exact owner evidence, preserving other warnings."""
    if not source or not _bound(source, facts):
        return items
    now = now or datetime.now(timezone.utc)
    c, kind, result = source["config"], source["kind"], source["result"]
    if kind != "billing" and not any(r["id"] == c["clause"] and r["state"] == "access" for r in items):
        return items
    fresh = _fresh(source, now)
    status = result.get("status") if fresh else "pending"
    try:
        _validate_source(source["path"], kind, c)
    except (ValueError, OSError, KeyError, ArithmeticError):
        status = "source"
    info = dict(provider=kind, revision=source["revision"], busy=source["busy"],
                due_check=not (fresh or source["busy"] or status == "source"))
    if source["checked"]:
        info["as_of"] = datetime.fromisoformat(source["checked"]).astimezone().strftime("%m-%d %H:%M")
    if kind == "signing":
        item = next(r for r in items if r["id"] == c["clause"])
        item.update(info, can_check=True, source="本机签名身份 · 仅检查，不签名或上传",
                    subject="正式发行前，配置 Mac 签名")
        if status == "present":
            item.update(state="manual", summary="已找到 Developer ID Application。正式发行前仍需核对团队和公证授权。")
        elif status == "absent":
            item.update(open_xcode=True, summary="本机没有有效的 Developer ID Application。打开 Xcode → 设置 → Apple 账户 → 管理证书。已有身份可导入备份。首次配置由账户持有人点「+」选择该证书。返回后自动复核。")
        else:
            item.update(state="changed", summary="发布要求有变化，请先核对原记录。" if status == "source"
                        else "暂未确认签名身份。请在本机解锁钥匙串后重试。" if status == "offline" else "正在核对本机签名身份。")
        return items
    if kind == "cloudflare":
        for item in items:
            if item["id"] != c["clause"] or item["state"] != "access":
                continue
            item.update(info, can_check=True, source="Wrangler · 预发布领码服务", subject="恢复 Cloudflare 授权")
            if status == "ok":
                item.update(state="scope", subject="Cloudflare 授权已核对", profile=result["profile"],
                            summary="目标账号匹配，已核对 Workers 写入权限范围。未部署，未授权发布。")
            elif source["busy"]:
                item.update(summary="正在核对已有登录。如已打开授权页，请在浏览器完成授权，返回后会自动复核。")
            elif status in _LOGIN:
                reason = {"expired":"本机登录已过期或缺失。", "account":"当前账号不含目标站点。",
                          "permission":"当前登录缺少 Workers 写入权限。","cancelled":"上次授权未完成。"}[status]
                item.update(connect=True, summary=reason + "选择管理 " + c["label"] +
                            " 的账号，核对账号读取和 Workers 写入权限后点「允许」。回来后自动复核，不会部署。")
            else:
                item.update(state="changed", subject="核对 Cloudflare 授权", summary={
                    "source":"预发布配置已变，已暂停使用旧授权依据。请确认目标账号后再核对。",
                    "pending":"正在复查本机登录和目标账号，无需重复授权。",
                    "offline":"暂时无法验证登录。请检查网络，接力板会自动重试。"
                }.get(status, "暂时无法核对权限。"))
        return items

    for item in items:
        key = item["id"]
        if key not in c["facts"] or item["category"] != "budget":
            continue
        fact = facts[key]
        if fact["currency"] != "USD" or item["state"] in ("near","limit"):
            continue
        monthly = key == c["monthly"]
        today = now.astimezone().date().isoformat()
        item.update(info, can_check=not monthly)
        if status == "source" or not c["day"] <= today < c["until"]:
            item.update(state="changed", summary="付款记录已变化或本期已结束，旧金额不再作为当前余额。请核对新一期订单。",
                        source="主机付款记录")
            continue
        paid = Decimal(c["paid"]) * Decimal(c["usd"]) / Decimal(c["cny"])
        used = Decimal(result.get("high_water", c["minimum"]))
        spent = paid if monthly else paid + used
        reserve = Decimal(0) if monthly or status != "ok" else Decimal(result["remaining"])
        limit = Decimal(fact["limit"])
        risk, _ = decision_check._risk(dict(fact, spent=str(spent), committed="0", forecast=str(spent+reserve),
                                           as_of=today), now)
        item.update(state=risk, detail=f"约 ${spent:.2f} / ${limit:f} · {spent/limit:.0%}",
                    source=f'{c["day"]} 付款记录 · 欧洲央行当日参考汇率', percent=float(round(spent/limit*100, 2)))
        if monthly:
            if risk == "watch" and (date.fromisoformat(c["until"])-now.astimezone().date()).days <= 1:
                item["state"] = "soon"
            item.update(summary=f'实付 ¥{c["paid"]}，快照免费，未自动续费。{c["until"]} 到期。')
        elif status == "ok":
            balance = limit-spent
            left = f"预计余 ${balance:.2f}" if balance >= 0 else f"预计超出 ${-balance:.2f}"
            item.update(summary=f'含主机和模型累计 ${used:f}，{left}。'
                        f'若用完模型余量，合计约 ${spent+reserve:.2f}。', source=item["source"]+" · OpenRouter 实扣")
        else:
            item.update(state=risk if risk in ("near","limit") else "changed",
                        detail="上次核实 · " + item["detail"],
                        summary={"offline":"账单接口暂时不可用，将自动重试。", "pending":"正在核对最新扣费。",
                                 "credential":"请在本机恢复原审核密钥的钥匙串访问，再点「重新核对」。",
                                 "mismatch":"累计扣费或限额与原账不符，请核对专用额度。已暂停计算余额。"}.get(
                                     status,"暂时无法核实余额。"))
    return items


def apply_resume(current, checks):
    for row in checks:
        if row.get("provider") != "cloudflare" or row["state"] != "scope":
            continue
        # Preserve adjacent, unrelated owner decisions. Never rewrite the saved checkpoint.
        text = current.get("needs","")
        for part in re.split(r"[。！？；，,]",text):
            if decision_check.digest(part) == row["id"]:
                text = text.replace(part,"",1).lstrip("。！？；，, ")
                break
        if text:
            current["needs"] = text
        else:
            current.pop("needs",None)
        if "next" in current:
            current["next"] = re.sub(r"^恢复[^，。]{0,50}Cloudflare[^，。]*授权[，。]", "", current["next"])
