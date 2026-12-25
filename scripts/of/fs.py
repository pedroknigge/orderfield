"""Durable file writes, no-follow path checks, and cross-platform locks (L0)."""
from __future__ import annotations

import errno
import json
import os
import stat
import sys
import time
from pathlib import Path

from of.errors import die

try:
    import fcntl
except ImportError:  # Windows has no fcntl
    fcntl = None
    import msvcrt

def require_nonsymlink_kernel_root(root: Path) -> None:
    """Reject a symlinked project or field root before any artifact write."""
    scoped = _read_scope_active()
    cache_key = ("root_nonsymlink", str(root))
    if scoped and _read_cache_get(cache_key, False):
        return
    project = Path(root)
    if project.is_symlink():
        die(f"unsafe project root {project}: kernel artifact root is a symlink")
    field = project / ".orderfield"
    if field.is_symlink():
        die(f"unsafe field root {field}: kernel artifact root is a symlink")
    if scoped:
        _read_cache_set(cache_key, True)


def _field_base_for(path: Path) -> Path | None:
    """The nearest enclosing ``.orderfield`` directory of ``path`` (the field home),
    or ``None`` when ``path`` is not under one. Uses the deepest ``.orderfield``
    component so a nested field binds to its own home."""
    parts = path.parts
    for i in range(len(parts) - 1, -1, -1):
        if parts[i] == ".orderfield":
            return Path(*parts[: i + 1])
    return None


_DIR_FD_OPEN = (
    os.open in os.supports_dir_fd
    and hasattr(os, "O_NOFOLLOW")
    and hasattr(os, "O_DIRECTORY")
)
_DIR_FD_REPLACE = os.name == "posix" and hasattr(os, "replace")


def _invalidate_read_cache() -> None:
    """Drop the per-invocation WAL read cache after any write."""
    mod = sys.modules.get("of.wal")
    clear = getattr(mod, "clear_read_cache", None) if mod is not None else None
    if clear is not None:
        clear()


_CACHE_MISSING = object()


def _read_cache_get(key: Any, default: Any = None) -> Any:
    mod = sys.modules.get("of.wal")
    getter = getattr(mod, "read_cache_get", None) if mod is not None else None
    if getter is None:
        return default
    return getter(key, default)


def _read_cache_set(key: Any, value: Any) -> None:
    mod = sys.modules.get("of.wal")
    setter = getattr(mod, "read_cache_set", None) if mod is not None else None
    if setter is not None:
        setter(key, value)


def _read_scope_active() -> bool:
    mod = sys.modules.get("of.wal")
    checker = getattr(mod, "read_scope_active", None) if mod is not None else None
    return bool(checker()) if checker is not None else False


def _open_verified_parent(base: Path, target: Path) -> tuple[int, str]:
    """Open base and every parent of target by dir_fd with O_NOFOLLOW.

    Returns (dir_fd, leaf_name). The descriptor pins the directory inode, so
    a symlink swap after this call cannot redirect the write outside base.
    Missing intermediate directories are created through the open dir_fd.
    """
    if base.is_symlink():
        die(f"unsafe field write: base {base} is a symlink")
    base.mkdir(parents=True, exist_ok=True)
    try:
        base_fd = os.open(str(base), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as exc:
        die(f"unsafe field write: base {base} is not a real directory ({exc.strerror or exc})")
    try:
        rel = target.relative_to(base)
    except ValueError:
        os.close(base_fd)
        die(f"unsafe field write: {target} is not under {base}")
    if not rel.parts or any(part in ("", ".", "..") for part in rel.parts):
        os.close(base_fd)
        die(f"unsafe field write: {target!r} is not a canonical path under {base}")
    cur = base_fd
    try:
        for part in rel.parts[:-1]:
            try:
                os.mkdir(part, 0o755, dir_fd=cur)
            except FileExistsError:
                pass
            try:
                nxt = os.open(
                    part,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=cur,
                )
            except OSError as exc:
                die(
                    f"unsafe field write: component {base / Path(*rel.parts[: rel.parts.index(part) + 1])} "
                    f"is not a real directory ({exc.strerror or exc})"
                )
            os.close(cur)
            cur = nxt
        leaf = rel.parts[-1]
        try:
            info = os.lstat(leaf, dir_fd=cur)
        except FileNotFoundError:
            info = None
        except OSError as exc:
            die(f"unsafe field write: cannot inspect {target}: {exc}")
        if info is not None and stat.S_ISLNK(info.st_mode):
            die(f"unsafe field write: symlink leaf {target}")
        return cur, leaf
    except BaseException:
        os.close(cur)
        raise


def _write_atomic_dirfd(
    base: Path,
    target: Path,
    payload: bytes,
    *,
    sync: Any,
    skip_dir_fsync: bool,
) -> Path:
    """Atomic temp+rename inside the dir_fd verified by _open_verified_parent."""
    dir_fd, leaf = _open_verified_parent(base, target)
    tmp_name = f".{leaf}.{os.urandom(8).hex()}.tmp"
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            fd = os.open(tmp_name, flags, 0o600, dir_fd=dir_fd)
        except OSError as exc:
            die(f"unsafe field write: cannot create temp for {target}: {exc}")
        try:
            view = memoryview(payload)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise OSError(errno.EIO, "short write")
                view = view[written:]
            sync(fd)
        finally:
            os.close(fd)
        os.replace(tmp_name, leaf, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        if not skip_dir_fsync:
            try:
                sync(dir_fd)
            except OSError:
                pass
    finally:
        try:
            os.unlink(tmp_name, dir_fd=dir_fd)
        except OSError:
            pass
        os.close(dir_fd)
    _invalidate_read_cache()
    return base / target.relative_to(base)


def _write_atomic_fallback(
    base: Path | None,
    path: Path,
    payload: bytes,
    *,
    sync: Any,
    skip_dir_fsync: bool,
) -> None:
    import tempfile
    if base is not None:
        verify_no_symlink_under(base, path)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            sync(handle.fileno())
        os.replace(str(tmp), str(path))
        if not skip_dir_fsync:
            try:
                dir_fd = os.open(str(path.parent), os.O_RDONLY)
            except OSError:
                dir_fd = None
            if dir_fd is not None:
                try:
                    sync(dir_fd)
                finally:
                    os.close(dir_fd)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
    _invalidate_read_cache()


def dump_bytes(
    path: Path,
    payload: bytes,
    skip_dir_fsync: bool = False,
    *,
    durable: bool = False,
) -> None:
    """Durably replace a file without exposing a partial write. Per-file fsync+replace.

    durable=True is the power-loss barrier (F_FULLFSYNC on darwin) for the
    few pointer files nothing re-derives (ACTIVE, a restore). Live caches
    of a committed generation stay plain fsync: CURRENT is the truth and
    the next command re-materializes them.
    """
    sync = durable_fsync if durable else os.fsync
    base = _field_base_for(path)
    if base is not None and _DIR_FD_OPEN and _DIR_FD_REPLACE:
        _write_atomic_dirfd(
            base, path, payload, sync=sync, skip_dir_fsync=skip_dir_fsync
        )
        return
    _write_atomic_fallback(
        base, path, payload, sync=sync, skip_dir_fsync=skip_dir_fsync
    )


def verify_no_symlink_under(base: Path, target: Path) -> Path:
    """Refuse any symlink between ``base`` and ``target`` (leaf included), creating
    missing intermediate directories as real dirs. ``target`` must be lexically under
    ``base``. Returns the verified leaf. A child can write ``.orderfield/`` and plant a
    symlink there; this keeps a leader write from following it outside the field.

    ``base`` is the caller's already-containment-checked path and is used as given
    (not re-resolved), so ``target`` stays lexically under it on symlinked prefixes
    such as macOS ``/var`` -> ``/private/var``."""
    if base.is_symlink():
        die(f"unsafe field write: base {base} is a symlink")
    base.mkdir(parents=True, exist_ok=True)
    if base.is_symlink() or not base.is_dir():
        die(f"unsafe field write: base {base} is not a real directory")
    try:
        rel = target.relative_to(base)
    except ValueError:
        die(f"unsafe field write: {target} is not under {base}")
    if not rel.parts or any(part in ("", ".", "..") for part in rel.parts):
        die(f"unsafe field write: {target!r} is not a canonical path under {base}")
    cur = base
    for part in rel.parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            die(f"unsafe field write: symlink component {cur}")
        try:
            cur.mkdir(exist_ok=True)
        except FileExistsError:
            pass
        if cur.is_symlink() or not cur.is_dir():
            die(f"unsafe field write: component {cur} is not a real directory")
    leaf = cur / rel.parts[-1]
    if leaf.is_symlink():
        die(f"unsafe field write: symlink leaf {leaf}")
    return leaf


def require_physical_under(base: Path, target: Path) -> Path:
    """Refuse unless every component from ``base`` to ``target`` is a real (non-symlink)
    path, creating nothing. For leader rmtree/move/unlink whose path contains a
    child-writable component (home/work, .orderfield/fields, .orderfield/archive): a
    planted symlink there must not redirect the operation outside the field."""
    if base.is_symlink():
        die(f"unsafe field path: base {base} is a symlink")
    try:
        rel = target.relative_to(base)
    except ValueError:
        die(f"unsafe field path: {target} is not under {base}")
    if any(part in ("", ".", "..") for part in rel.parts):
        die(f"unsafe field path: {target!r} is not canonical under {base}")
    cur = base
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            die(f"unsafe field path: symlink component {cur}")
    return cur


def _no_sync(_fd: int) -> None:
    return None


def write_field_bytes(base: Path, target: Path, payload: bytes) -> Path:
    """Replace ``target`` (under ``base``) with ``payload`` without following a
    symlinked leaf or any planted parent. Atomic temp+rename inside the verified dir.

    POSIX opens base and every parent through dir_fd/O_NOFOLLOW, creating
    missing dirs through the pinned descriptor; the write and rename stay in
    that directory inode, closing the check/write TOCTOU (#460).
    """
    import tempfile
    if _DIR_FD_OPEN and _DIR_FD_REPLACE:
        return _write_atomic_dirfd(
            base, target, payload, sync=_no_sync, skip_dir_fsync=True
        )
    leaf = verify_no_symlink_under(base, target)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{leaf.name}.", suffix=".tmp", dir=str(leaf.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
        os.replace(str(tmp), str(leaf))
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
    _invalidate_read_cache()
    return leaf


def _symlink_component(base: Path, target: Path) -> Path | None:
    """First symlink from base through target, else None. Ancestors of base are ignored."""
    base = Path(base)
    target = Path(target)
    if base.is_symlink():
        return base
    try:
        rel = target.relative_to(base)
    except ValueError:
        die(f"unsafe private create: {target} is not under {base}")
    current = base
    for part in rel.parts:
        if part in ("", "."):
            continue
        if part == "..":
            die(f"unsafe private create: {target} is not canonical")
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            return None
        if stat.S_ISLNK(info.st_mode):
            return current
    return None


def _create_private_dirfd(
    base: Path, target: Path, payload: bytes, *, mode: int
) -> None:
    """Exclusive create inside the dir_fd pinned by _open_verified_parent."""
    dir_fd, leaf = _open_verified_parent(base, target)
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            fd = os.open(leaf, flags, mode, dir_fd=dir_fd)
        except OSError as exc:
            die(
                f"unsafe private create: refusing {target.name}: "
                f"{exc.strerror or exc.__class__.__name__}"
            )
        try:
            os.fchmod(fd, mode)
            view = memoryview(payload)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise OSError(errno.EIO, "short write")
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        os.close(dir_fd)
    _invalidate_read_cache()


def create_private_nofollow(
    path: Path, payload: bytes, *, mode: int = 0o600, base: Path | None = None
) -> None:
    """Exclusive create under base (default: parent). O_EXCL|O_NOFOLLOW, mode 0600.

    POSIX opens the enclosing .orderfield root and every parent component through
    dir_fd/O_NOFOLLOW, so a symlink swap cannot redirect the key outside (#460).
    """
    path = Path(path)
    root = Path(base) if base is not None else path.parent
    if _DIR_FD_OPEN and _DIR_FD_REPLACE:
        _create_private_dirfd(
            _field_base_for(path) or root, path, payload, mode=mode
        )
        return
    link = _symlink_component(root, path)
    if link is not None:
        die(f"unsafe private create: symlink component {link}")
    parent = path.parent
    try:
        parent_info = os.lstat(parent)
    except FileNotFoundError:
        die(f"unsafe private create: missing parent of {path.name}")
    if stat.S_ISLNK(parent_info.st_mode) or not stat.S_ISDIR(parent_info.st_mode):
        die(f"unsafe private create: symlink component {parent}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags, mode)
    except OSError as exc:
        die(
            f"unsafe private create: refusing {path.name}: "
            f"{exc.strerror or exc.__class__.__name__}"
        )
    try:
        os.fchmod(fd, mode)
        if os.write(fd, payload) != len(payload):
            die(f"unsafe private create: short write of {path.name}")
        os.fsync(fd)
    finally:
        os.close(fd)
    _invalidate_read_cache()


def append_field_text(base: Path, target: Path, text: str) -> None:
    """Append one line to ``target`` (under ``base``) opening the leaf no-follow, so a
    child-planted symlink at the leaf or a parent cannot redirect the append."""
    if _DIR_FD_OPEN:
        dir_fd, leaf = _open_verified_parent(base, target)
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
            try:
                fd = os.open(leaf, flags, 0o644, dir_fd=dir_fd)
            except OSError as exc:
                die(f"unsafe field write: cannot append {target}: {exc}")
            try:
                os.write(fd, text.encode("utf-8"))
            finally:
                os.close(fd)
        finally:
            os.close(dir_fd)
        _invalidate_read_cache()
        return
    leaf = verify_no_symlink_under(base, target)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(leaf), flags, 0o644)
    try:
        os.write(fd, text.encode("utf-8"))
    finally:
        os.close(fd)
    _invalidate_read_cache()


_WINDOWS_LOCK_OFFSET = 0x40000000


_WINDOWS_CONTENTION_ERRNOS = frozenset(
    code
    for code in (
        getattr(errno, "EACCES", None),
        getattr(errno, "EDEADLK", None),
        getattr(errno, "EDEADLOCK", None),
    )
    if code is not None
)


def _windows_locking(handle: Any, mode: int) -> None:
    """msvcrt.locking on a fixed byte, restoring the caller's file position."""
    fd = handle.fileno()
    handle.flush()
    pos = os.lseek(fd, 0, os.SEEK_CUR)
    os.lseek(fd, _WINDOWS_LOCK_OFFSET, os.SEEK_SET)
    try:
        msvcrt.locking(fd, mode, 1)
    finally:
        os.lseek(fd, pos, os.SEEK_SET)


def flock_acquire(handle: Any) -> None:
    """Take the exclusive field lock, or raise BlockingIOError if it is held.

    Both backends are byte-range locks the OS releases when the owner dies, so
    a killed leader never strands the field.
    """
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    try:
        _windows_locking(handle, msvcrt.LK_NBLCK)
    except OSError as exc:  # msvcrt raises OSError where flock raises BlockingIOError
        if exc.errno not in _WINDOWS_CONTENTION_ERRNOS:
            raise
        raise BlockingIOError(str(exc)) from exc


def flock_release(handle: Any) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return
    _windows_locking(handle, msvcrt.LK_UNLCK)


def flock_wait(handle: Any, timeout: float, tick: float) -> None:
    """Poll LOCK_NB until this process holds it, or re-raise BlockingIOError."""
    started = time.monotonic()
    while True:
        try:
            flock_acquire(handle)
            return
        except BlockingIOError:
            if time.monotonic() - started >= timeout:
                raise
            time.sleep(tick)


def _open_lock(path: Path) -> Any:
    """Open a single regular file. Inspect its descriptor before any write."""
    flags = os.O_RDWR | getattr(os, "O_NONBLOCK", 0)
    if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            flags |= os.O_NOFOLLOW
            try:
                fd = os.open(path.name, flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
            except FileExistsError:
                fd = os.open(path.name, flags, dir_fd=parent)
        finally:
            os.close(parent)
    else:
        # Exclusive create cannot create the target of a dangling link.
        try:
            fd = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise OSError(f"unsafe lock file: {path}")
            fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or not os.path.samestat(opened, path.lstat())):
            raise OSError(f"unsafe lock file: {path}")
        return os.fdopen(fd, "r+", encoding="utf-8")
    except BaseException:
        os.close(fd)
        raise


def _lock_owner_text(handle: Any) -> str:
    try:
        handle.seek(0)
        owner = json.loads(handle.read() or "{}")
    except (OSError, ValueError):
        return "owner metadata unavailable"
    return ", ".join(
        f"{key}={owner[key]}" for key in ("pid", "command", "acquired_at") if key in owner
    ) or "owner metadata unavailable"


class FieldLockBusy(Exception):
    """Non-blocking lock acquire failed. Resume opportunistic gc skips."""


def safe_relative_path(
    root: Path,
    value: Any,
    label: str,
    *,
    must_exist: bool = False,
    reject_symlinks: bool = False,
) -> Path:
    """Resolve a portable project-relative path without traversal or symlink escape."""
    text = str(value or "")
    rel = Path(text)
    if (
        not text
        or "\\" in text
        or any(ord(char) < 32 for char in text)
        or rel.is_absolute()
        or any(part in ("", ".", "..") for part in rel.parts)
        or rel.as_posix() != text
    ):
        die(f"unsafe {label} {text!r}: expected a canonical project-relative path")
    scoped = _read_scope_active()
    cache_key = (
        "safe_relative_path",
        str(root),
        text,
        bool(must_exist),
        bool(reject_symlinks),
    )
    if scoped:
        cached = _read_cache_get(cache_key, _CACHE_MISSING)
        if cached is not _CACHE_MISSING:
            return cached
    project = _read_cache_get(("root_resolved", str(root))) if scoped else None
    if project is None:
        project = root.resolve()
        if scoped:
            _read_cache_set(("root_resolved", str(root)), project)
    project_s = str(project)
    parts = rel.parts
    if reject_symlinks:
        require_nonsymlink_kernel_root(root)
        candidate = project
        missing = False
        done: list[str] = []
        for idx, part in enumerate(parts):
            leaf = idx == len(parts) - 1
            dir_key = ("dir_safe", project_s, "/".join(done + [part])) if scoped else None
            if not leaf and dir_key is not None and _read_cache_get(dir_key, False):
                candidate = candidate / part
                done.append(part)
                continue
            candidate = candidate / part
            try:
                info = os.lstat(candidate)
            except FileNotFoundError:
                missing = True
                break
            if stat.S_ISLNK(info.st_mode):
                die(
                    f"unsafe {label} {text!r}: kernel artifact path contains "
                    f"symlink component {candidate.relative_to(project)}"
                )
            if not leaf and dir_key is not None and stat.S_ISDIR(info.st_mode):
                _read_cache_set(dir_key, True)
            done.append(part)
        if must_exist and missing:
            die(f"missing {label} at {text}")
        resolved = project / rel
    else:
        candidate = project / rel
        cur = project
        missing = False
        symlink = False
        done = []
        try:
            for idx, part in enumerate(parts):
                leaf = idx == len(parts) - 1
                dir_key = ("dir_safe", project_s, "/".join(done + [part])) if scoped else None
                if not leaf and dir_key is not None and _read_cache_get(dir_key, False):
                    cur = cur / part
                    done.append(part)
                    continue
                cur = cur / part
                try:
                    info = os.lstat(cur)
                except FileNotFoundError:
                    missing = True
                    break
                if stat.S_ISLNK(info.st_mode):
                    symlink = True
                    break
                if not leaf and dir_key is not None and stat.S_ISDIR(info.st_mode):
                    _read_cache_set(dir_key, True)
                done.append(part)
            if symlink:
                resolved = candidate.resolve(strict=must_exist)
            elif missing:
                if must_exist:
                    die(f"missing {label} at {text}")
                resolved = candidate
            else:
                resolved = candidate
        except OSError:
            try:
                resolved = candidate.resolve(strict=must_exist)
            except FileNotFoundError:
                die(f"missing {label} at {text}")
    try:
        resolved.relative_to(project)
    except ValueError:
        die(f"unsafe {label} {text!r}: path escapes the project")
    if scoped:
        _read_cache_set(cache_key, resolved)
    return resolved


def durable_fsync(fd: int) -> None:
    """fsync that survives power loss: F_FULLFSYNC on darwin, else fsync.

    Darwin fsync stops at the drive cache; F_FULLFSYNC flushes it, which
    also makes every earlier fsync'd write durable (a barrier).
    """
    if sys.platform == "darwin":
        try:
            import fcntl

            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except (ImportError, AttributeError, OSError):
            pass
    os.fsync(fd)
