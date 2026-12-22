"""Read a project's GitHub origin, repository traffic and release package totals."""
import json
import os
import re
import stat
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

_SCOPE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9_.-]{1,100}")
_ORIGIN = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com(?::22)?/)([^/]+/[^/]+)/?", re.I)
_CLI = ("/opt/homebrew/bin/gh", "/usr/local/bin/gh", "/usr/bin/gh")
_METADATA = "{full_name,fork,created_at,permissions:{push:.permissions.push,admin:.permissions.admin}}"
# Have gh reduce uploaded packages to a single number. GitHub's own source
# archives are outside .assets. Unlabelled ZIPs can also be source bundles.
_RELEASE = r"""
def package:
    .state == "uploaded" and (.name | type) == "string" and
    (.name | test("(^|[-._ ])(source|sources|src|sha[0-9]+|checksum[s]?|symbols|debug|pdb)([-._ ]|$)";"i") | not) and
    ((.name | test("\\.(dmg|pkg|exe|msi|appimage|deb|rpm|apk|vsix)$";"i")) or
      ((.name | test("\\.(zip|tar\\.gz|tar\\.xz|tgz)$";"i")) and
       (.name | test("(^|[-._ ])(skill[s]?|plugin|portable|standalone|setup|installer|binary|darwin|macos|linux|windows|win32|win64|arm64|x64|x86_64)([-._ ]|$)";"i"))));
[.assets[] | select(package) | .download_count] as $n |
{html_url,tag_name,draft,prerelease,
 valid: ((.assets | type) == "array" and all($n[]; type=="number" and .>=0 and .==floor)),
 packages: ($n | length), downloads: ($n | add)}
"""


def _valid(scope):
    return (isinstance(scope, str) and _SCOPE.fullmatch(scope)
            and scope.split("/")[1] not in (".", "..") and not scope.lower().endswith(".git"))


def detect(root: Path) -> str:
    """Read one literal origin. Do not resolve gitdir pointers, includes, aliases or URL rewrites."""
    try:
        config = root.absolute() / ".git" / "config"
        info = config.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 128_000
                or config.resolve(strict=True) != config):
            return ""
        origin = False
        found = ""
        with config.open(encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line or line.startswith(("#", ";")):
                    continue
                if line.endswith("\\"):
                    return ""
                if line.startswith("["):
                    origin = bool(re.fullmatch(r'\[(?i:remote)\s+"origin"\]', line))
                    continue
                key, sep, value = line.partition("=")
                if not origin or key.strip().lower() != "url":
                    continue
                if found or not sep:
                    return ""
                value = value.strip()
                if len(value) > 1 and value.startswith('"') and value.endswith('"'):
                    value = value[1:-1]
                match = _ORIGIN.fullmatch(value)
                if not match:
                    return ""
                found = re.sub(r"\.git$", "", match.group(1), flags=re.I)
                if not _valid(found):
                    return ""
        return found
    except (OSError, RuntimeError, ValueError):
        return ""


def _binary():
    # Never search the current project, shell aliases or an inherited PATH.
    for location in _CLI:
        file = Path(location)
        try:
            target = file.resolve(strict=True)
            info = target.stat()
            if (stat.S_ISREG(info.st_mode) and os.access(target, os.X_OK)
                    and info.st_uid in (0, os.getuid()) and not info.st_mode & 0o022):
                return str(target)
        except (OSError, RuntimeError):
            continue
    raise OSError("GitHub CLI is unavailable")


def _api(endpoint, *, metadata=False, release=False):
    cmd = [_binary(), "api", "--hostname", "github.com", "--method", "GET",
           "-H", "Accept: application/vnd.github+json", endpoint]
    if metadata:
        cmd.extend(["--jq", _METADATA])
    elif release:
        cmd.extend(["--jq", _RELEASE])
    # Use the account already signed in through gh. Never pass a token, debug
    # configuration, Git environment or a project-selected API host to the child.
    env = dict(HOME=str(Path.home()), PATH="/usr/bin:/bin", GH_PROMPT_DISABLED="1",
               GH_NO_UPDATE_NOTIFIER="1", GH_NO_EXTENSION_UPDATE_NOTIFIER="1", GH_TELEMETRY="0")
    try:
        proc = subprocess.run(cmd, cwd="/", env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=8)
    except (subprocess.TimeoutExpired, OSError):
        raise OSError("GitHub request failed") from None
    if proc.returncode:
        error = proc.stderr.lower()
        if release and re.search(rb"\bhttp 404\b", error):
            return {}  # No visible stable release for this verified repository.
        if (b"rate limit" not in error and (proc.returncode == 4 or b"gh auth login" in error
                or re.search(rb"\bhttp (401|403)\b", error))):
            raise PermissionError("GitHub traffic access required")
        raise OSError("GitHub request failed")
    try:
        result = json.loads(proc.stdout)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (ValueError, RecursionError):
        raise OSError("Invalid GitHub response") from None


def latest_package(scope: str):
    """Only after report() has verified this repository and the signed-in user's rights."""
    if not _valid(scope):
        raise PermissionError("Invalid GitHub origin")
    data = _api(f"repos/{scope}/releases/latest", release=True)
    if not data:
        return None
    tag, url = data.get("tag_name"), data.get("html_url")
    packages, downloads = data.get("packages"), data.get("downloads")
    if (data.get("valid") is not True or data.get("draft") is not False or data.get("prerelease") is not False
            or not isinstance(tag, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", tag)
            or not isinstance(url, str) or url.casefold() != f"https://github.com/{scope}/releases/tag/{tag}".casefold()
            or type(packages) is not int or packages < 0):
        raise OSError("Unverified GitHub release")
    if not packages:
        return None
    if type(downloads) is not int or not 0 <= downloads <= 10**12:
        raise OSError("Invalid GitHub release downloads")
    return tag, downloads


def _utc_date(timestamp, midnight=False):
    if (not isinstance(timestamp, str) or not timestamp.endswith("Z")
            or midnight and not timestamp.endswith("T00:00:00Z")):
        raise OSError("Invalid GitHub timestamp")
    try:
        return datetime.fromisoformat(timestamp[:-1] + "+00:00").date()
    except ValueError:
        raise OSError("Invalid GitHub timestamp") from None


def report(scope: str, day: date) -> list[dict]:
    """Collect only supplied daily UTC counts. GitHub exposes a rolling 14-day window."""
    if not _valid(scope):
        raise PermissionError("Invalid GitHub origin")
    repo = "repos/" + scope
    info = _api(repo, metadata=True)
    rights = info.get("permissions")
    if (str(info.get("full_name")).casefold() != scope.casefold() or info.get("fork") is not False
            or not isinstance(rights, dict)):
        raise OSError("Unverified repository")
    if not (rights.get("admin") is True or rights.get("push") is True):
        raise PermissionError("GitHub repository identity or access changed")
    first = max(_utc_date(info.get("created_at")), day - timedelta(days=13))
    if day < first:
        return []
    rows = {}
    for kind, distinct in (("views", "visitors"), ("clones", "cloners")):
        entries = _api(f"{repo}/traffic/{kind}?per=day").get(kind)
        if not isinstance(entries, list):
            raise OSError("Invalid GitHub traffic")
        seen = set()
        for item in entries:
            if not isinstance(item, dict):
                raise OSError("Invalid GitHub traffic")
            stamp = _utc_date(item.get("timestamp"), midnight=True)
            if not first <= stamp <= day:
                continue
            if stamp in seen:
                raise OSError("Ambiguous GitHub traffic")
            seen.add(stamp)
            for key, metric in (("count", kind), ("uniques", distinct)):
                number = item.get(key)
                if number is None:
                    continue
                if type(number) is not int or not 0 <= number < 10**15:
                    raise OSError("Invalid GitHub traffic count")
                rows.setdefault(stamp, {})[metric] = number
    return [{"date": stamp.isoformat(), "metrics": rows[stamp]} for stamp in sorted(rows)]
