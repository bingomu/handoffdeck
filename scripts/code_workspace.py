"""Bounded source copies for approved local Codex jobs. Never run project commands here."""
from contextlib import contextmanager
import difflib
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import unicodedata


class WorkspaceError(Exception):
    """A safe explanation for the manager. No paths, contents or subprocess output."""


_DRIFT = "项目或文件已变化，未覆盖原项目，请重新核对。"
_UNSAFE = "隔离目录含链接、敏感内容或不支持的变更，未写回项目。"
_LIMIT = "代码或改动超出自动核对范围，需拆成更小的任务。"
_FILE_LIMIT = 2 * 1024 * 1024
_SOURCES = set("""
.py .pyi .js .mjs .cjs .jsx .ts .mts .cts .tsx .html .htm .css .scss .sass .less .vue .svelte .astro
.swift .m .mm .h .hpp .c .cpp .cc .rs .go .kt .kts .java .rb .php .dart .cs .lua .gd .scala .sh
""".split())
_MANIFESTS = set("""
package.json tsconfig.json jsconfig.json requirements.txt pyproject.toml cargo.toml go.mod
package.swift makefile cmakelists.txt pubspec.yaml pom.xml project.godot
""".split())
# Non-Git projects lack a tracked-files boundary. Only visit conventional source roots.
_DIRS = set("""
src sources source app apps lib libs core modules web static public frontend backend api server client
components scripts tools tests test __tests__ spec ui js css styles pages packages routes game internal
cmd include views shared utils models controllers templates
""".split())
_CACHE = set("""
__pycache__ .pytest_cache .ruff_cache .mypy_cache .build .swiftpm .next .cache
node_modules build dist out coverage deriveddata target test-results
""".split())
_EXCLUDE = _CACHE | set("""
vendor venv env data db logs archives backups assets uploads export exports cache artifacts
output outputs tmp temp releases documents desktop downloads pods third_party snapshots work
""".split())
_PRIVATE = re.compile(
    r"secret|token|private|password|credential|api[-_]?key|cookie|sessionstorage|keychain|keyring|"
    r"service[-_]?account|firebase-admin|(?:^|[._ -])(?:backup|bak|config\.local|prod|production|"
    r"secrets?|local|env|secrets?file|id_rsa|id_ed25519|credentials?)(?:$|[._ -])|\.min\.|"
    r"密码|密钥|秘钥|凭据|私钥|备份", re.I)
_SECRET = re.compile(
    rb"-----BEGIN [^\n]{0,50}PRIVATE KEY|\b(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-)[\w-]{12,}|"
    rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bAIza[\w-]{30,}|\bBearer\s+[\w.+/-]{12,}|"
    rb"\b\w+://[^\s\x22'/:]+:[^\s\x22'/]+@|"
    rb"(?:password|passwd|token|secret|api[_-]?key|auth[_-]?key)[\x22']?\s*[:=]\s*"
    rb"(?:[\x22'\x60][^\x22'\x60\r\n]+[\x22'\x60]|[\w+/=-]{16,})", re.I)


def _guard(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            raise WorkspaceError("无法安全读取或写入代码副本，请检查项目和本机权限。") from exc
    return checked


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _git(root):
    """Read the index, not the contents of HEAD. Work should see saved local edits."""
    marker = root / ".git"
    if marker.is_symlink():
        raise WorkspaceError(_DRIFT)
    if not marker.exists():
        return None
    if not (marker.is_dir() or marker.is_file()):
        raise WorkspaceError(_DRIFT)
    # No shell, hooks, user aliases, index refresh, optional writes or network.
    env = dict(PATH="/usr/bin:/bin", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
    result = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                             "ls-files", "--cached", "--stage", "-z"], env=env, cwd=root,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            check=True, timeout=10)
    files = {}
    for line in result.stdout.split(b"\0"):
        if not line:
            continue
        info, name = line.split(b"\t", 1)
        if not info.endswith(b" 0"):
            raise WorkspaceError("项目有未解决的 Git 冲突，自动开发已暂停。")
        if info.startswith(b"100"):
            files[unicodedata.normalize("NFC", os.fsdecode(name))] = info.decode("ascii")
    return files


def _read(fd, name):
    before = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > _FILE_LIMIT:
        return None
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as file:
        data = file.read(_FILE_LIMIT + 1)
        after = os.fstat(file.fileno())
        if not os.path.samestat(before, after) or after.st_nlink != 1 or len(data) != before.st_size:
            raise WorkspaceError(_DRIFT)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if b"\0" in data or _SECRET.search(data) or stat.S_IMODE(after.st_mode) > 0o777:
            return None
        return data, stat.S_IMODE(after.st_mode)


def _safe_name(name):
    return (name.isprintable() and not name.startswith((".", "-")) and name.strip() == name
            and "\\" not in name and ":" not in name and not _PRIVATE.search(name))


def _fail(exc):
    raise exc


def _scan(root, *, original=False, tracked=None, accepted=None):
    """Only include regular UTF-8 code and build manifests. Don't descend into linked folders."""
    if root.is_symlink() or not root.is_dir() or not hasattr(os, "fwalk"):
        raise WorkspaceError(_UNSAFE)
    files = {}
    size = entries = 0
    for path, dirs, names, fd in os.fwalk(root, onerror=_fail):
        rel = Path(path).relative_to(root)
        entries += 1 + len(names) + len(dirs)
        if entries > 50000 or len(rel.parts) > 24:
            raise WorkspaceError(_LIMIT)
        if original and rel.parts and {".git", ".handoffdeck", ".relayboard"}.intersection(dirs + names):
            dirs.clear()
            continue
        for name in dirs[:]:
            key = name.casefold()
            linked = not stat.S_ISDIR(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode)
            if (linked or not _safe_name(name) or key in _EXCLUDE or
                    (original and not rel.parts and tracked is None and key not in _DIRS)):
                if not original and (linked or key not in _CACHE):
                    raise WorkspaceError(_UNSAFE)
                dirs.remove(name)
        for name in names:
            key, file = name.casefold(), (rel / name).as_posix()
            if key in {".ds_store", ".coverage"} or key.endswith((".pyc", ".tsbuildinfo")):
                continue
            untracked = tracked is not None and unicodedata.normalize("NFC", file) not in tracked
            if untracked and file not in accepted:
                continue
            if _safe_name(name) and (Path(key).suffix in _SOURCES or key in _MANIFESTS):
                item = _read(fd, name)
                if item is not None:
                    if untracked and _hash(item[0]) not in accepted[file]:
                        continue
                    size += len(item[0])
                    if len(files) >= 4000 or size > 32 * 1024 * 1024:
                        raise WorkspaceError(_LIMIT)
                    files[file] = item
                    continue
            if not original:
                raise WorkspaceError(_UNSAFE)
    return files


def _identity(path):
    metadata = path.stat()
    return _hash(json.dumps([str(path.resolve()), metadata.st_dev, metadata.st_ino]).encode())


def _receipts(folder, project):
    # A previous accepted job can have added tests or modules. Don't stage them in Git
    # or take unrelated untracked files along. Only reuse the exact approved bytes.
    result = {}
    if folder.parent.is_dir():
        for sibling in folder.parent.iterdir():
            if sibling == folder or sibling.is_symlink() or not sibling.is_dir():
                continue
            path = sibling / ("accepted-" + project)
            if path.is_file() and not path.is_symlink() and path.stat().st_size < 131072:
                if _stamp(sibling)[:64] != project:
                    raise WorkspaceError(_DRIFT)
                for name, digest in _receipt(path).items():
                    result.setdefault(name, set()).add(digest)
    return result


def _receipt(path):
    if (path.is_symlink() or not path.is_file() or path.stat().st_size > 131072
            or path.stat().st_nlink != 1):
        raise WorkspaceError(_UNSAFE)
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                                             for v in data.values()):
        raise WorkspaceError(_UNSAFE)
    return data


def _baseline(root, folder):
    if root.is_symlink() or not root.is_dir() or root.resolve() in (Path.home(), Path("/")):
        raise WorkspaceError(_DRIFT)
    root = root.resolve()
    project = _identity(root)
    tracked = _git(root)
    accepted = _receipts(folder, project) if tracked is not None else {}
    files = _scan(root, original=True, tracked=tracked, accepted=accepted)
    if not any(Path(name).suffix.lower() in _SOURCES for name in files):
        raise WorkspaceError("没有可安全复制的项目源码，未开始开发。")
    return project + _hash(json.dumps(tracked, sort_keys=True).encode()), files


def _signature(files):
    values = {key: (_hash(data), mode) for key, (data, mode) in files.items()}
    return _hash(json.dumps(values, sort_keys=True).encode())


def _stamp(folder):
    if folder.is_symlink() or folder.stat().st_mode & 0o077 or folder.stat().st_uid != os.getuid():
        raise WorkspaceError(_UNSAFE)
    path = folder / "snapshot"
    if path.is_symlink() or not path.is_file() or path.stat().st_size != 256:
        raise WorkspaceError(_UNSAFE)
    stamp = path.read_text(encoding="ascii")
    if not re.fullmatch("[0-9a-f]{256}", stamp) or stamp[:64] != _identity(folder):
        raise WorkspaceError(_UNSAFE)
    return stamp[64:]


def _copy(target, files):
    for name, (data, mode) in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)


@_guard
def prepare(root, folder):
    """Create a private job directory once. Only 'src' is a writable agent workspace."""
    root, folder = Path(root), Path(folder)
    if folder.is_symlink() or root.resolve() in folder.resolve().parents or folder.resolve() == root.resolve():
        raise WorkspaceError(_UNSAFE)
    identity, files = _baseline(root, folder)
    folder.mkdir(mode=0o700, parents=True)
    (folder / "snapshot").write_text(_identity(folder) + identity + _signature(files), encoding="ascii")
    for branch in ("backup", "src"):
        _copy(folder / branch, files)
    return folder / "src"


@_guard
def verify(root, folder):
    """Revalidate *all* original inputs, including unchanged tests and local edits."""
    folder = Path(folder)
    identity, files = _baseline(Path(root), folder)
    if identity + _signature(files) != _stamp(folder):
        raise WorkspaceError(_DRIFT)
    if (folder / "src").is_symlink() or not (folder / "src").is_dir():
        raise WorkspaceError(_UNSAFE)


@_guard
def _plan(folder):
    stamp = _stamp(folder)
    before = _scan(folder / "backup")
    if stamp[128:] != _signature(before):
        raise WorkspaceError(_DRIFT)
    after = _scan(folder / "src")
    if before.keys() - after.keys():
        raise WorkspaceError("自动开发不删除或重命名原文件，已保留副本。")
    edits, lines = {}, []
    roots = {Path(name).parts[0] for name in before}
    for name in sorted(after):
        new, mode = after[name]
        old, prior = before.get(name, (b"", None))
        if prior == mode and old == new:
            continue
        first = Path(name).parts[0]
        if "/" in name and first not in roots and first.casefold() not in _DIRS:
            raise WorkspaceError(_UNSAFE)
        if prior != mode and (prior is not None or mode & 0o111):
            raise WorkspaceError("自动开发不能修改现有权限或新增可执行文件。")
        if len(edits) >= 32 or not new.strip():
            raise WorkspaceError("改动文件过多或内容被清空，请检查隔离副本。")
        edits[name] = before.get(name), after[name]
        # Bind approval to full bytes even when the visible diff contains only context lines.
        lines.append(f"diff {name} {_hash(old)} {_hash(new)} {mode:o}\n")
        patch = difflib.unified_diff(old.decode().splitlines(True), new.decode().splitlines(True),
                                     "a/" + name if prior is not None else "/dev/null", "b/" + name)
        for line in patch:
            lines.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    diff = "".join(lines)
    if len(diff.encode()) > 48 * 1024:
        raise WorkspaceError(_LIMIT)
    return diff, edits, after


def changes(folder):
    """Return exactly what a reviewer is asked to accept, or '' for a test-only run."""
    return _plan(Path(folder))[0]


@contextmanager
def review_copy(folder, reviewed=None):
    """Rebuild from the exact files in the reviewed plan. Never reuse a worker's test caches."""
    folder = Path(folder)
    diff, _, files = _plan(folder)
    if reviewed is not None and reviewed != diff:
        raise WorkspaceError(_DRIFT)
    target = folder / "review"
    target.mkdir(mode=0o700)
    try:
        _copy(target, files)
        yield target
        if _scan(target) != files:
            raise WorkspaceError("验收副本有变化，未写回项目。")
    finally:
        shutil.rmtree(target)


@contextmanager
def _parent(root, path):
    """Pin the parent by descriptor. Refuse symlinks at every level, including new folders."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        for part in Path(path).parts[:-1]:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                os.mkdir(part, mode=0o755, dir_fd=fd)
                child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            for marker in (".git", ".handoffdeck", ".relayboard"):
                try:
                    os.stat(marker, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                raise WorkspaceError(_UNSAFE)
        yield fd
    finally:
        os.close(fd)


def _put(fd, name, expected, replacement):
    if replacement is None:  # Only undo a new file installed by this attempt.
        if _read(fd, name) != expected:
            raise WorkspaceError(_DRIFT)
        os.unlink(name, dir_fd=fd)
        return
    data, mode = replacement
    temp = ".handoff-" + os.urandom(12).hex()
    with os.fdopen(os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd), "wb") as f:
        try:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            if expected is None:
                # Atomic no-clobber even when a previously untracked file appears.
                os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            else:
                if _read(fd, name) != expected:
                    raise WorkspaceError(_DRIFT)
                os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
        finally:
            try:
                os.unlink(temp, dir_fd=fd)
            except FileNotFoundError:
                pass


@_guard
def apply(root, folder, reviewed):
    """Apply only the approved patch to this originally bound tree."""
    root, folder = Path(root), Path(folder)
    diff, edits, _ = _plan(folder)
    if reviewed != diff:
        raise WorkspaceError("验收后代码已变化，未写回。")
    verify(root, folder)
    for name, (old, _) in edits.items():
        if old is None and os.path.lexists(root / name):
            raise WorkspaceError(_DRIFT)
    if not edits:
        return []
    # Persist a recovery notice before changing any project bytes. It also prevents
    # retries and cancellation cleanup from erasing backups after a power loss.
    notice = folder / "pending"
    receipt = folder / ("accepted-" + _stamp(folder)[:64])
    if os.path.lexists(receipt):
        raise WorkspaceError(_DRIFT)
    with notice.open("x", encoding="utf-8") as stream:
        json.dump({name: _hash(new[0]) for name, (_, new) in edits.items()}, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    installed = []
    try:
        for name, (old, new) in edits.items():
            with _parent(root, name) as fd:
                _put(fd, Path(name).name, old, new)
            installed.append(name)
        notice.rename(receipt)
    except (OSError, WorkspaceError):
        failed = False
        for name in reversed(installed):
            old, new = edits[name]
            try:
                with _parent(root, name) as fd:
                    _put(fd, Path(name).name, new, old)
            except (OSError, WorkspaceError):
                failed = True
        if failed:
            raise WorkspaceError("写回冲突，部分文件需对照保留的原件备份恢复。")
        notice.unlink()
        raise
    return installed


@_guard
def cleanup(folder, files):
    """Retire a private job. Preserve every changed original and any interrupted writes."""
    folder = Path(folder)
    if not os.path.lexists(folder):
        return
    project = _stamp(folder)[:64]
    receipt = folder / ("accepted-" + project)
    if not shutil.rmtree.avoids_symlink_attacks or os.path.lexists(folder / "pending"):
        raise WorkspaceError("写回事务待核对，保留备份。")
    keep = set(_receipt(receipt)) if os.path.lexists(receipt) else set()
    if keep != set(files):
        raise WorkspaceError("回执与交付范围不同，保留备份。")
    backup = folder / "backup"
    for source in (folder / "src", folder / "review"):
        if os.path.lexists(source):
            shutil.rmtree(source)
    if keep:
        # Paths come from rescanning the local copy, never from caller-supplied text.
        for name in _scan(backup).keys() - keep:
            with _parent(backup, name) as fd:
                os.unlink(Path(name).name, dir_fd=fd)
    else:
        if os.path.lexists(backup):
            shutil.rmtree(backup)
        if set(folder.iterdir()) == {folder / "snapshot"}:
            (folder / "snapshot").unlink()
            folder.rmdir()
