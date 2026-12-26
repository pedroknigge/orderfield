"""Field WAL: one generation publish, CURRENT-only reads."""
from __future__ import annotations

import errno
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import sys
import threading
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from of.errors import die
from of.events import (
    bounded_warning_message,
    emit_event,
    json_events_enabled,
    warn_oserror,
)
from of.home import (
    FIELD_SPEC_MD,
    field_home,
    field_lock_path,
    fields_dir,
    of_dir,
    using_field_home,
)
from of.jsonutil import _read_json_object, json_payload_bytes
from of.spawn_registry import spawned_child_id
from of.fs import (
    _DIR_FD_OPEN,
    _DIR_FD_REPLACE,
    _field_base_for,
    _open_verified_parent,
    _symlink_component,
    create_private_nofollow,
    dump_bytes,
    durable_fsync,
    flock_acquire,
    flock_release,
)
from of.timeutil import sha256_text, utc_now

OF_WAL_CRASH_ENV = "OF_WAL_CRASH"
OF_WAL_ADOPT_LIVE_ENV = "OF_WAL_ADOPT_LIVE"
OF_LEADER_KEY_ENV = "OF_LEADER_KEY"
OF_LEADER_TOKEN_ENV = "OF_LEADER_TOKEN"
OF_HANDOFF_CHILD_ENV = "OF_HANDOFF_CHILD"
WAL_DIRNAME = "wal"
WAL_ORPHANS = "orphans"
GEN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")


def valid_generation_id(gid: Any) -> bool:
    return isinstance(gid, str) and ".." not in gid and bool(GEN_ID_RE.match(gid))
WAL_MATERIALIZED = "MATERIALIZED.json"
WAL_LEADER_KEY = ".leader_key"
LEGACY_CLOSE_KEY = "legacy_close_sha256"
LEGACY_CLOSE_PRE_JSON = "pre-close-json"
LEGACY_CLOSE_FILE = "CLOSE.json"
_WAL_VIEW_COMMANDS = frozenset(
    {
        "resume",
        "status",
        "render",
        "pulse",
        "progress",
        "contrast",
        "spec-diff",
        "handoff",
        "spawn",
        "validate",
    }
)
_WAL_SNAPSHOT_NAMES = frozenset(
    {
        "ORDER.json",
        "state.json",
        "session.json",
        "SPEC.md",
        "REQUIREMENTS.json",
        "PHASE.md",
        "SLAVE.md",
        "CLOSE.json",
    }
)
_wal_read_current: ContextVar[bool] = ContextVar("of_wal_read_current", default=False)
_READ_CACHE: ContextVar[dict[str, Any] | None] = ContextVar("of_read_cache", default=None)
_READ_SCOPE: ContextVar[bool] = ContextVar("of_read_scope", default=False)
_SNAPSHOT_LOCK = threading.RLock()
_CACHE_SENTINEL = object()


def _read_cache() -> dict[str, Any]:
    cache = _READ_CACHE.get()
    if cache is None:
        cache = {}
        _READ_CACHE.set(cache)
    return cache


def clear_read_cache() -> None:
    """Drop cached WAL snapshots/memos after a write; keep immutable blob hashes.

    Verified generation blobs are immutable and self-validated by their stat
    signature on every lookup, so a live-file write need not re-hash them.
    """
    cache = _READ_CACHE.get()
    if cache is not None:
        for key in list(cache):
            if isinstance(key, tuple) and key and key[0] == "bytes":
                continue
            cache.pop(key, None)


def begin_read_command() -> Any:
    """Start a command-scoped read cache. Returns a token for end_read_command.

    Nested command scopes reuse the outer cache so one invocation has one
    snapshot even when dispatch and the verb both establish a scope.
    """
    if _READ_SCOPE.get():
        return None
    token = (_READ_SCOPE.set(True), _READ_CACHE.set({}))
    return token


def end_read_command(token: Any) -> None:
    if token is None:
        return
    scope_token, cache_token = token
    try:
        cur = _READ_CACHE.get()
        if cur is not None:
            cur.clear()
    finally:
        _READ_CACHE.reset(cache_token)
        _READ_SCOPE.reset(scope_token)


def read_scope_active() -> bool:
    return _READ_SCOPE.get()


def read_cache_get(key: Any, default: Any = None) -> Any:
    return _read_cache().get(key, default)


def read_cache_set(key: Any, value: Any) -> None:
    _read_cache()[key] = value


def read_cache_pop(key: Any, default: Any = None) -> Any:
    return _read_cache().pop(key, default)


def _stat_sig(path: Path) -> tuple[int, int, int, int, int] | None:
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return (
        st.st_dev,
        st.st_ino,
        st.st_size,
        st.st_ctime_ns,
        stat.S_IFMT(st.st_mode),
    )


def _leader_key_sig(root: Path | None) -> tuple[Any, ...]:
    env = (os.environ.get(LeaderKey.KEY_ENV) or "").strip()
    if env:
        return ("env", env)
    return ("file", _stat_sig(LeaderKey.path(root)))


def _file_valid_sig(sig: tuple[int, int, int, int, int] | None) -> bool:
    return sig is not None and stat.S_ISREG(sig[4])


def try_load_json(path: Path) -> tuple[Any | None, str | None]:
    """Safe JSON loader returning (data, None) on success or (None, error_str) on error."""
    known, payload = _field_view_bytes(path)
    if known:
        if payload is None:
            return None, f"missing {path}"
        try:
            return json.loads(payload.decode("utf-8")), None
        except UnicodeDecodeError as e:
            return None, f"invalid UTF-8 in {path}: {e}"
        except json.JSONDecodeError as e:
            return None, f"invalid JSON in {path}: {e}"
        except (ValueError, RecursionError) as e:
            return None, f"malformed JSON in {path}: {e}"
    try:
        if path.is_file() and not path.is_symlink():
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8")
                return json.loads(text), None
            except UnicodeDecodeError as e:
                return None, f"invalid UTF-8 in {path}: {e}"
            except json.JSONDecodeError as e:
                return None, f"invalid JSON in {path}: {e}"
            except (ValueError, RecursionError) as e:
                return None, f"malformed JSON in {path}: {e}"
    except OSError as e:
        return None, f"cannot read {path}: {e}"
    return None, f"missing {path}"


def load_json(path: Path) -> Any:
    data, err = try_load_json(path)
    if err:
        die(err)
    return data


def dump_json(path: Path, data: Any, skip_dir_fsync: bool = False) -> None:
    """Durably replace a JSON artifact without exposing a partial file.

    Inside a multi-file field generation the write is staged (WAL-001) and
    published with a MANIFEST; otherwise this is a live fsync+replace.
    """
    ctx = _WAL_CTX.get()
    if ctx is not None and ctx.capture(path, data):
        return
    dump_bytes(path, json_payload_bytes(data), skip_dir_fsync=skip_dir_fsync)
    clear_read_cache()


def dump_text(path: Path, text: str, skip_dir_fsync: bool = False) -> None:
    """Durably replace a text artifact (prompt.md). Joins the field WAL when open."""
    payload = text.encode("utf-8")
    ctx = _WAL_CTX.get()
    if ctx is not None and ctx.capture(path, payload):
        return
    dump_bytes(path, payload, skip_dir_fsync=skip_dir_fsync)
    clear_read_cache()


_WAL_CTX: ContextVar[Any] = ContextVar("of_wal", default=None)




def _fsync_dir(path: Path, *, full: bool = False) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        (durable_fsync if full else os.fsync)(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_synced(path: Path, payload: bytes, *, full: bool = False) -> None:
    """tmp + fsync + replace. full=True is the publish barrier (MANIFEST/CURRENT).

    Under .orderfield the temp/replace stays inside a dir_fd + O_NOFOLLOW
    pinned parent, so a symlink swap cannot redirect CURRENT/MANIFEST (#460).
    """
    clear_read_cache()
    dump_bytes(path, payload, skip_dir_fsync=False, durable=full)


def _warn(kind: str, message: str) -> None:
    text = bounded_warning_message(message)
    if json_events_enabled():
        emit_event("warning", ok=True, kind=kind, message=text)
        return
    print(f"of: warning: {text}", file=sys.stderr)


def wal_home(root: Path | None = None) -> Path:
    return field_home(root) / WAL_DIRNAME


def wal_current_path(root: Path | None = None) -> Path:
    return wal_home(root) / "CURRENT.json"


def _wal_rel(root: Path, path: Path) -> str | None:
    """Field-home-relative posix path, or None when the file is not a field artifact."""
    try:
        home = field_home(root).resolve()
        rel = path.resolve().relative_to(home)
    except (OSError, ValueError):
        return None
    posix = rel.as_posix()
    if posix == WAL_DIRNAME or posix.startswith(WAL_DIRNAME + "/"):
        return None
    return posix


def _wal_payload_bytes(data: Any) -> bytes:
    if isinstance(data, bytes):
        return data
    if isinstance(data, str):
        return data.encode("utf-8")
    return json_payload_bytes(data)


def _wal_snapshot_rel(rel: str) -> bool:
    """True when this field-home path belongs in a committed generation."""
    posix = str(rel).replace("\\", "/")
    if posix in _WAL_SNAPSHOT_NAMES:
        return True
    if posix.startswith(("spec-log/", "checks/")):
        return True
    if not posix.startswith("waves/"):
        return False
    if "/packets/" in posix or "/prompts/" in posix or "/integrations/" in posix:
        return True
    return posix.endswith("/report.json") or posix == "report.json"


def _wal_live_snapshot_rels(root: Path) -> set[str]:
    home = field_home(root)
    if not home.is_dir():
        return set()
    cache_key = ("wal_live_rels", str(root), str(home))
    if read_scope_active():
        cached = read_cache_get(cache_key)
        if cached is not None:
            return set(cached)
    out: set[str] = set()
    skip_dirs = {WAL_DIRNAME, "work", "learnings"}

    def scan(base: Path, prefix: str) -> None:
        try:
            entries = list(os.scandir(base))
        except OSError:
            return
        for entry in entries:
            name = entry.name
            rel = prefix + name
            try:
                if entry.is_dir(follow_symlinks=False):
                    if prefix == "" and name in skip_dirs:
                        continue
                    scan(Path(entry.path), rel + "/")
                elif entry.is_file(follow_symlinks=False):
                    if _wal_snapshot_rel(rel):
                        out.add(rel)
            except OSError:
                continue

    scan(home, "")
    if read_scope_active():
        read_cache_set(cache_key, frozenset(out))
    return out


def wal_staged_items() -> dict[str, Any]:
    """Field-home-relative path → payload for the reader-visible generation.

    In-flight staging overlays CURRENT. Live unlinks during an open
    generation (unpack) hide CURRENT files so packed_children reconciles.
    """
    out: dict[str, Any] = {}
    view = _committed_generation()
    if view is not None:
        gen_dir, man = view
        for rel in man.get("files") or {}:
            out[str(rel)] = gen_dir / str(rel)
        for rel in man.get("deletions") or []:
            out.pop(str(rel), None)
    ctx = _WAL_CTX.get()
    if ctx is not None:
        home = field_home(ctx.root)
        for rel in list(out):
            if rel in ctx.blobs or rel in ctx.staged:
                continue
            live = home / rel
            if not live.is_file() or live.is_symlink():
                out.pop(rel, None)
        out.update(ctx.staged)
        for rel in getattr(ctx, "deleted", ()):
            out.pop(rel, None)
    return out


def field_is_file(path: Path) -> bool:
    """True if CURRENT (or the open generation) has the file, else live disk."""
    known, payload = _field_view_bytes(path)
    if known:
        return payload is not None
    return path.is_file() and not path.is_symlink()


def field_read_bytes(path: Path) -> bytes | None:
    """Bytes from CURRENT / in-flight overlay. Live is cache only. None if absent."""
    known, payload = _field_view_bytes(path)
    if known:
        return payload
    try:
        if path.is_file() and not path.is_symlink():
            return path.read_bytes()
    except OSError:
        return None
    return None


def field_read_text(path: Path) -> str | None:
    payload = field_read_bytes(path)
    if payload is None:
        return None
    return payload.decode("utf-8")


def field_inflight_bytes(path: Path) -> bytes | None:
    """Staged bytes for an open generation, or None when WAL is idle / other path."""
    ctx = _WAL_CTX.get()
    if ctx is None:
        return None
    rel = _wal_rel(ctx.root, path)
    if rel is None:
        return None
    if rel in getattr(ctx, "deleted", ()):
        return None
    if rel in ctx.blobs:
        return ctx.blobs[rel]
    if rel in ctx.staged:
        return _wal_payload_bytes(ctx.staged[rel])
    return None


def _fast_view_rel(home_raw: Path, home: Path, path: Path) -> str | None:
    """Field-relative path without resolving the deep absolute prefix again."""
    try:
        if path.is_absolute() and home_raw.is_absolute():
            rel_path = path.relative_to(home_raw)
            parts = rel_path.parts
            if parts and ".." not in parts and "." not in parts:
                cur = home_raw
                ok = True
                done: list[str] = []
                home_s = str(home_raw)
                for idx, part in enumerate(parts):
                    leaf = idx == len(parts) - 1
                    dir_key = ("view_dir_safe", home_s, "/".join(done + [part])) if not leaf else None
                    if dir_key is not None and read_cache_get(dir_key, False):
                        cur = cur / part
                        done.append(part)
                        continue
                    cur = cur / part
                    try:
                        info = os.lstat(cur)
                    except FileNotFoundError:
                        break
                    except OSError:
                        ok = False
                        break
                    if stat.S_ISLNK(info.st_mode):
                        ok = False
                        break
                    if dir_key is not None and stat.S_ISDIR(info.st_mode):
                        read_cache_set(dir_key, True)
                    done.append(part)
                if ok:
                    return rel_path.as_posix()
        return path.resolve().relative_to(home).as_posix()
    except (OSError, ValueError):
        return None


def _field_view_bytes(path: Path) -> tuple[bool, bytes | None]:
    """(known, payload). In-flight WAL, then CURRENT generation files.

    After wal/CURRENT flips, generation bytes are the sole authoritative read.
    Live materialization is a cache/tamper signal and must not override them.
    """
    try:
        home_raw = field_home()
        home_key = ("home_resolved", str(home_raw))
        home = read_cache_get(home_key)
        if home is None:
            home = home_raw.resolve()
            read_cache_set(home_key, home)
        rel_key = ("view_rel", str(home), str(path))
        rel_entry = read_cache_get(rel_key)
        if rel_entry is not None:
            rel = rel_entry
        else:
            rel = _fast_view_rel(home_raw, home, path)
            read_cache_set(rel_key, rel)
        if rel is None:
            return False, None
    except (OSError, ValueError):
        return False, None
    if rel == WAL_DIRNAME or rel.startswith(WAL_DIRNAME + "/"):
        return False, None
    ctx = _WAL_CTX.get()
    if ctx is not None:
        if rel in getattr(ctx, "deleted", ()):
            return True, None
        if rel in ctx.blobs:
            return True, ctx.blobs[rel]
        if rel in ctx.staged:
            return True, _wal_payload_bytes(ctx.staged[rel])
        try:
            live_missing = (not path.is_file()) or path.is_symlink()
        except OSError:
            live_missing = True
        if live_missing:
            view = _committed_generation(ctx.root)
            files = (view[1].get("files") or {}) if view is not None else {}
            if rel in files:
                return True, None
    if not _wal_read_current.get():
        try:
            if path.is_file() and not path.is_symlink():
                return False, None
        except OSError:
            pass
    view = _committed_generation()
    if view is None:
        if _wal_read_current.get() and wal_current_path().is_file():
            return True, None
        return False, None
    gen_dir, man = view
    if rel in {str(x) for x in (man.get("deletions") or [])}:
        return True, None
    files = man.get("files") if isinstance(man.get("files"), dict) else {}
    if rel not in files:
        return False, None
    return True, _verified_bytes(gen_dir, rel, files[rel])


def _wal_crash(point: str) -> None:
    """Test-only: OF_WAL_CRASH=<point> dies after that publish step."""
    want = (os.environ.get(OF_WAL_CRASH_ENV) or "").strip()
    if want and want == point:
        die(f"{OF_WAL_CRASH_ENV}={point}", kind="wal-crash")


def _sha_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _seq(meta: Any) -> int | None:
    """Chain position, or None for a pre-chain (v0.8.34) record."""
    if not isinstance(meta, dict):
        return None
    value = meta.get("seq")
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def _gen_parent_safe(gen_dir: Path, rel: str) -> bool:
    parent = Path(rel).parent
    parent_key = parent.as_posix()
    key = ("gen_parent_safe", str(gen_dir), parent_key)
    cached = read_cache_get(key, None)
    if cached is not None:
        return bool(cached)
    target = gen_dir if parent_key in ("", ".") else gen_dir / parent
    ok = _symlink_component(gen_dir, target) is None
    read_cache_set(key, ok)
    return ok


def _sig_from_stat(st: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        st.st_dev,
        st.st_ino,
        st.st_size,
        st.st_ctime_ns,
        stat.S_IFMT(st.st_mode),
    )


def _verified_bytes(gen_dir: Path, rel: str, digest: str) -> bytes | None:
    path = gen_dir / rel
    sig = _stat_sig(path)
    if not _file_valid_sig(sig):
        read_cache_pop(("bytes", str(gen_dir), rel))
        return None
    cache_key = ("bytes", str(gen_dir), rel)
    entry = read_cache_get(cache_key)
    if entry is not None and entry[0] == digest and entry[1] == sig:
        return entry[2]
    if not _gen_parent_safe(gen_dir, rel):
        read_cache_pop(cache_key)
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(str(path), flags)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                read_cache_pop(cache_key)
                return None
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                read_cache_pop(cache_key)
                return None
            size = int(st.st_size)
            if size >= 0:
                raw = os.read(fd, size) if size else b""
                if len(raw) != size:
                    parts = [raw]
                    while True:
                        chunk = os.read(fd, 1 << 20)
                        if not chunk:
                            break
                        parts.append(chunk)
                    raw = b"".join(parts)
            else:
                parts = []
                while True:
                    chunk = os.read(fd, 1 << 20)
                    if not chunk:
                        break
                    parts.append(chunk)
                raw = b"".join(parts)
            after = _sig_from_stat(os.fstat(fd))
        finally:
            os.close(fd)
    except OSError:
        read_cache_pop(cache_key)
        return None
    blob = raw if hashlib.sha256(raw).hexdigest() == digest else None
    # Capture the signature after reading; a concurrent change makes it stale.
    read_cache_set(cache_key, (digest, after if after == sig else None, blob))
    return blob


def _manifest_complete(gen_dir: Path, man: dict[str, Any]) -> bool:
    cache_key = None
    if read_scope_active():
        cache_key = (
            "manifest_complete",
            str(gen_dir),
            str(man.get("hmac_sha256") or ""),
            str(man.get("manifest_sha256") or ""),
            _seq(man),
            len(man.get("files") or ()),
        )
        if read_cache_get(cache_key, False):
            return True
    ok = all(
        _verified_bytes(gen_dir, rel, digest) is not None
        for rel, digest in man["files"].items()
    )
    if ok and cache_key is not None:
        read_cache_set(cache_key, True)
    return ok


def _prechain_unsigned_ok(
    meta: dict[str, Any], *, strict: bool, head_signed: bool = False
) -> bool:
    return (
        meta.get("v") == 1 and "seq" not in meta
        and bool(re.fullmatch(r"[0-9a-f]{12}", str(meta.get("generation") or "")))
        and not strict and not head_signed
    )


class LeaderKey:
    """W9 cryptographic WAL authority: HMAC-SHA256 over causal chain & receipts."""

    FILENAME = WAL_LEADER_KEY
    KEY_ENV = OF_LEADER_KEY_ENV
    TOKEN_ENV = OF_LEADER_TOKEN_ENV
    HANDOFF_CHILD_ENV = OF_HANDOFF_CHILD_ENV

    @staticmethod
    def path(root: Path | None = None) -> Path:
        return wal_home(root) / LeaderKey.FILENAME

    @staticmethod
    def read(root: Path | None = None) -> bytes | None:
        env_key = (os.environ.get(LeaderKey.KEY_ENV) or "").strip()
        if env_key:
            return env_key.encode("utf-8")
        key_path = LeaderKey.path(root)
        link = _symlink_component(field_home(root), key_path)
        if link is not None:
            die(f"unsafe leader key: symlink component {link}")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(os.fspath(key_path), flags)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                die(f"unsafe leader key: symlink component {key_path}")
            die(f"cannot read WAL leader key {key_path}: {exc.strerror}", kind="wal-broken")
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                die(f"WAL leader key {key_path} must be a regular file", kind="wal-broken")
            raw = os.read(fd, 4096).decode("utf-8").strip()
        except (OSError, UnicodeError):
            die(f"cannot read WAL leader key {key_path}; restore the key", kind="wal-broken")
        finally:
            os.close(fd)
        if not raw:
            die(f"empty WAL leader key {key_path}; restore the key", kind="wal-broken")
        return raw.encode("utf-8")

    @staticmethod
    def ensure(root: Path | None = None) -> bytes:
        key_path = LeaderKey.path(root)
        link = _symlink_component(field_home(root), key_path)
        if link is not None:
            die(f"unsafe leader key: symlink component {link}")
        existing = LeaderKey.read(root)
        if existing is not None:
            return existing
        token = secrets.token_hex(32)
        parent = key_path.parent
        if parent.is_symlink():
            die(f"unsafe leader key: symlink component {parent}")
        if not parent.is_dir():
            parent.mkdir(parents=True, exist_ok=True)
        create_private_nofollow(key_path, (token + "\n").encode("utf-8"), base=field_home(root))
        return token.encode("utf-8")

    @staticmethod
    def exists(root: Path | None = None) -> bool:
        key_path = LeaderKey.path(root)
        try:
            return key_path.is_symlink() or key_path.exists()
        except OSError:
            return True

    @staticmethod
    def _manifest_chain_bytes(man: dict[str, Any]) -> bytes:
        files = man.get("files") if isinstance(man.get("files"), dict) else {}
        body: dict[str, Any] = {
            "v": 2,
            "generation": str(man.get("generation") or ""),
            "seq": _seq(man) or 1,
            "parent": man.get("parent"),
            "parent_manifest_sha256": man.get("parent_manifest_sha256"),
            "order_sha256": man.get("order_sha256"),
            "files": {str(k): str(v) for k, v in sorted(files.items())},
            "deletions": sorted(str(d) for d in (man.get("deletions") or [])),
        }
        if man.get(LEGACY_CLOSE_KEY):
            body[LEGACY_CLOSE_KEY] = str(man[LEGACY_CLOSE_KEY])
        return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def sign_manifest(root: Path | None, man: dict[str, Any]) -> str:
        key = LeaderKey.ensure(root)
        return hmac.new(key, LeaderKey._manifest_chain_bytes(man), hashlib.sha256).hexdigest()

    @staticmethod
    def verify_head(root: Path | None, current: dict[str, Any], man: dict[str, Any]) -> bool:
        if current.get("hmac_sha256") != man.get("hmac_sha256"):
            return False
        return LeaderKey.verify_candidate(root, man, current)

    @staticmethod
    def verify_candidate(
        root: Path | None, cman: dict[str, Any], current: dict[str, Any]
    ) -> bool:
        strict = bool((os.environ.get(LeaderKey.KEY_ENV) or "").strip()) or LeaderKey.exists(root)
        c_sig = str(cman.get("hmac_sha256") or "")
        cur_sig = str(current.get("hmac_sha256") or "")
        if not c_sig:
            return _prechain_unsigned_ok(cman, strict=strict, head_signed=bool(cur_sig))
        if cman.get("v") != 2 or _seq(cman) is None:
            return False
        key = LeaderKey.read(root)
        if key is None or not re.fullmatch(r"[0-9a-f]{64}", c_sig):
            return False
        expected = hmac.new(key, LeaderKey._manifest_chain_bytes(cman), hashlib.sha256).hexdigest()
        return hmac.compare_digest(c_sig, expected)

    @staticmethod
    def sign_bytes(root: Path | None, payload: bytes) -> str:
        key = LeaderKey.ensure(root)
        return hmac.new(key, payload, hashlib.sha256).hexdigest()

    @staticmethod
    def verify_bytes(root: Path | None, payload: bytes, signature: str) -> bool:
        sig = str(signature or "").strip()
        if not sig:
            return False
        key = LeaderKey.read(root)
        if key is None:
            return False
        expected = hmac.new(key, payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)


def _read_manifest(gen_dir: Path, digest: str | None = None) -> dict[str, Any] | None:
    path = gen_dir / "MANIFEST.json"
    try:
        if not valid_generation_id(gen_dir.name) or _symlink_component(gen_dir.parent, path):
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                return None
            raw = handle.read()
        if digest is not None and hashlib.sha256(raw).hexdigest() != digest:
            return None
        man = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(man, dict):
        return None
    if man.get("generation") != gen_dir.name:
        return None
    files, deletions = man.get("files"), man.get("deletions", [])
    if not isinstance(files, dict) or not files or not isinstance(deletions, list):
        return None
    if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
           for value in files.values()):
        return None
    for rel in (*files, *deletions):
        if (not isinstance(rel, str) or not rel or "\\" in rel or "\0" in rel
                or Path(rel).is_absolute() or ".." in Path(rel).parts
                or Path(rel).as_posix() != rel or not _wal_snapshot_rel(rel)):
            return None
    return man


def _authenticated_manifest(root: Path | None, current: dict[str, Any]) -> dict[str, Any] | None:
    gen_dir = wal_home(root) / current["generation"]
    man_path = gen_dir / "MANIFEST.json"
    cache_key = ("auth", str(gen_dir), id(current))
    man_sig = _stat_sig(man_path)
    key_sig = _leader_key_sig(root)
    entry = read_cache_get(cache_key)
    if (
        entry is not None
        and entry[0] is current
        and entry[1] == man_sig
        and entry[2] == key_sig
    ):
        return entry[3]
    man = _read_manifest(gen_dir, current.get("manifest_sha256"))
    if man is not None and LeaderKey.verify_head(root, current, man):
        if (current.get("files") != man["files"]
                or current.get("deletions", []) != man.get("deletions", [])):
            man = None
        elif man.get("v") == 1 and "hmac_sha256" not in man and "hmac_sha256" not in current:
            # Some published v1 heads omit the completion flag. Only CURRENT can
            # establish that such a generation was published.
            if man.get("complete", True) is not True:
                man = None
            elif current.get("v") == 1 and "seq" not in current:
                pass
            elif (current.get("v") == 2 and _seq(current) is not None
                    and current.get("adopted") == "pre-chain"
                    and current.get("manifest_sha256")):
                legacy = current.get(LEGACY_CLOSE_KEY)
                if legacy is not None:
                    expected_close = man["files"].get(LEGACY_CLOSE_FILE)
                    if expected_close:
                        if legacy != str(expected_close):
                            man = None
                    elif legacy != LEGACY_CLOSE_PRE_JSON:
                        man = None
            else:
                man = None
        elif (current.get("v") != 2 or man.get("complete") is not True
                or not current.get("manifest_sha256") or _seq(man) is None
                or _seq(man) != _seq(current)
                or current.get(LEGACY_CLOSE_KEY) != man.get(LEGACY_CLOSE_KEY)):
            man = None
    else:
        man = None
    read_cache_set(cache_key, (current, man_sig, key_sig, man))
    return man


def _head_manifest(root: Path | None, current: dict[str, Any]) -> dict[str, Any] | None:
    man = _authenticated_manifest(root, current)
    if man and _manifest_complete(wal_home(root) / current["generation"], man):
        return man
    return None


def _load_wal_current(root: Path | None) -> dict[str, Any] | None:
    path = wal_current_path(root)
    sig = _stat_sig(path)
    cache_key = ("current", str(path))
    entry = read_cache_get(cache_key)
    if entry is not None and entry[0] == sig:
        return entry[1]
    data: Any = None
    if _file_valid_sig(sig):
        data = _read_json_object(path)
        if not isinstance(data, dict) or not valid_generation_id(data.get("generation")):
            data = None
    read_cache_set(cache_key, (sig, data))
    return data


def committed_bytes(root: Path, rel: str) -> bytes | None:
    """Bytes of ``rel`` as WAL CURRENT holds them; None when CURRENT does not
    list it or its copy does not hash to the MANIFEST. Never live."""
    view = _committed_generation(root)
    if view is None:
        return None
    gen_dir, man = view
    if rel not in man["files"]:
        return None
    return _verified_bytes(gen_dir, rel, man["files"][rel])


def legacy_close_adopted(root: Path, data: bytes | None = None) -> bool:
    """``data`` (a v1 CLOSE.json, or None for a pre-0.7.7 closed field without
    CLOSE.json) is the one a pre-chain head held when the chain adopted it, or
    CURRENT is still pre-chain. A v1 close that first appears in a chained
    generation is not legacy: it is unproven."""
    current = _load_wal_current(root)
    if current is None or _head_manifest(root, current) is None:
        return False
    if data is None:
        if not _committed_order(root).get("spec_closed"):
            return False
        if _seq(current) is None:
            return True
        return current.get(LEGACY_CLOSE_KEY) == LEGACY_CLOSE_PRE_JSON
    if _seq(current) is None:
        return True
    return current.get(LEGACY_CLOSE_KEY) == hashlib.sha256(data).hexdigest()


def _committed_order(root: Path) -> dict[str, Any]:
    raw = committed_bytes(root, "ORDER.json")
    try:
        order = json.loads(raw) if raw else None
    except (ValueError, RecursionError):
        return {}
    return order if isinstance(order, dict) else {}


def _compute_committed_generation(
    root: Path | None,
) -> tuple[Path, dict[str, Any]] | None:
    current = _load_wal_current(root)
    if not current:
        return None
    gid = str(current.get("generation") or "")
    gen_dir = wal_home(root) / gid
    man = _authenticated_manifest(root, current)
    if man is None:
        return None
    return gen_dir, man


def _committed_generation(root: Path | None = None) -> tuple[Path, dict[str, Any]] | None:
    """CURRENT generation dir + MANIFEST, or None when no committed pointer."""
    if not read_scope_active():
        return _compute_committed_generation(root)
    key = ("committed_generation", str(wal_home(root)))
    cached = read_cache_get(key, _CACHE_SENTINEL)
    if cached is not _CACHE_SENTINEL:
        return cached
    with _SNAPSHOT_LOCK:
        cached = read_cache_get(key, _CACHE_SENTINEL)
        if cached is not _CACHE_SENTINEL:
            return cached
        view = _compute_committed_generation(root)
        read_cache_set(key, view)
        return view


def _write_current(root: Path, current: dict[str, Any]) -> None:
    _write_synced(wal_current_path(root), json_payload_bytes(current), full=True)


def _publish_pointer(root: Path, gen_dir: Path, man: dict[str, Any]) -> dict[str, Any]:
    files = man.get("files") or {}
    current = {
        "v": 2,
        "generation": str(man.get("generation") or gen_dir.name),
        "seq": _seq(man) or 1,
        "manifest_sha256": _sha_file(gen_dir / "MANIFEST.json"),
        "order_sha256": man.get("order_sha256") or files.get("ORDER.json"),
        "published_at": utc_now(),
        "files": files,
        "deletions": list(man.get("deletions") or []),
    }
    if man.get("hmac_sha256"):
        current["hmac_sha256"] = man["hmac_sha256"]
    if man.get(LEGACY_CLOSE_KEY):
        current[LEGACY_CLOSE_KEY] = man[LEGACY_CLOSE_KEY]
    _write_current(root, current)
    return current


def _materialized_generation(root: Path) -> str:
    data = _read_json_object(wal_home(root) / WAL_MATERIALIZED)
    return str((data or {}).get("generation") or "")


def _write_materialized(root: Path, current: dict[str, Any]) -> None:
    marker = {
        "v": 1,
        "generation": str(current.get("generation") or ""),
        "seq": _seq(current),
    }
    _write_synced(wal_home(root) / WAL_MATERIALIZED, json_payload_bytes(marker))


def _materialize_generation(
    root: Path,
    gen_dir: Path,
    man: dict[str, Any],
    *,
    crash_after_first: bool = False,
    overwrite: bool = True,
    keep_live_spec: bool = False,
) -> list[str]:
    """Copy a generation onto live paths and apply tombstones.

    Readers pass overwrite=False so silent SPEC rewrites and packet tampers
    stay on disk as a cache/tamper signal; missing CURRENT files are still
    filled. keep_live_spec: a writer lock keeps a deliberate live SPEC.md
    edit (spec --revise-file reads it; other writers refuse it first).
    Returns the live paths written or removed.
    """
    home = field_home(root)
    files = man.get("files") if isinstance(man.get("files"), dict) else {}
    changed: list[str] = []
    retaining = _lock_command(root) == "gc"
    first_write = True
    for rel in files:
        live = home / str(rel)
        live_s = str(live)
        if retaining and rel not in _WAL_SNAPSHOT_NAMES and _symlink_component(home, live):
            continue
        try:
            live_exists = stat.S_ISREG(os.lstat(live_s).st_mode)
        except OSError:
            live_exists = False
        if not overwrite and live_exists:
            if crash_after_first:
                _wal_crash(f"after-live:{rel}")
            continue
        blob = _verified_bytes(gen_dir, rel, files[rel])
        if blob is None:
            die(f"cannot materialize unverified {rel} from {gen_dir.name}", kind="wal-broken")
        if overwrite:
            same = False
            if live_exists:
                try:
                    fd = os.open(
                        live_s,
                        os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
                    )
                    try:
                        chunks: list[bytes] = []
                        while True:
                            chunk = os.read(fd, 1 << 20)
                            if not chunk:
                                break
                            chunks.append(chunk)
                        same = b"".join(chunks) == blob
                    finally:
                        os.close(fd)
                except OSError:
                    same = False
            if keep_live_spec and live_exists and not same and rel == "SPEC.md":
                continue
            should_write = not same
        else:
            should_write = True
        if should_write:
            dump_bytes(live, blob, skip_dir_fsync="/packets/" in rel)
            changed.append(rel)
            if crash_after_first and first_write:
                first_write = False
                _wal_crash("after-first-live")
        if crash_after_first:
            _wal_crash(f"after-live:{rel}")
    for rel in man.get("deletions") or []:
        live = home / str(rel)
        try:
            if not _symlink_component(home, live) and live.is_file():
                live.unlink()
                changed.append(str(rel))
        except OSError:
            pass
        if crash_after_first:
            _wal_crash(f"after-tombstone:{rel}")
    return changed


def _quarantine(root: Path, src: Path, label: str) -> Path | None:
    """Move src under wal/orphans/ (never delete evidence). Returns the dest."""
    import shutil
    orphans = wal_home(root) / WAL_ORPHANS
    if src.is_symlink() or src.parent.resolve() != wal_home(root).resolve():
        warn_oserror("wal_quarantine", OSError(f"refusing to quarantine {src} outside wal/"))
        return None
    dest = orphans / f"{label}-{src.name}"
    if dest.exists():
        dest = orphans / f"{label}-{src.name}-{uuid.uuid4().hex[:8]}"
    try:
        orphans.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
    except OSError as exc:
        warn_oserror("wal_quarantine", exc)
        return None
    return dest


def wal_drift(root: Path) -> list[str]:
    """Field-home-relative live paths whose bytes differ from CURRENT.

    Missing CURRENT files, live tombstoned files and live snapshot files
    CURRENT does not list all count. [] when there is no intact CURRENT.
    """
    cache_key = ("wal_drift", str(root), str(field_home(root)))
    if read_scope_active():
        cached = read_cache_get(cache_key, _CACHE_SENTINEL)
        if cached is not _CACHE_SENTINEL:
            return list(cached)
    current = _load_wal_current(root)
    if not current:
        return []
    man = _head_manifest(root, current)
    if man is None:
        return []
    home = field_home(root)
    files = {str(rel): str(digest) for rel, digest in (man.get("files") or {}).items()}
    out: set[str] = set()
    for rel, digest in files.items():
        live = home / rel
        try:
            info = os.lstat(live)
        except OSError:
            out.add(rel)
            continue
        if not stat.S_ISREG(info.st_mode):
            out.add(rel)
            continue
        try:
            fd = os.open(
                str(live),
                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
            )
            try:
                raw = os.read(fd, int(info.st_size)) if info.st_size else b""
                if len(raw) != int(info.st_size):
                    raw = live.read_bytes()
            finally:
                os.close(fd)
        except OSError:
            out.add(rel)
            continue
        if hashlib.sha256(raw).hexdigest() != digest:
            out.add(rel)
    for rel in man.get("deletions") or []:
        live = home / str(rel)
        try:
            info = os.lstat(live)
        except OSError:
            continue
        if stat.S_ISLNK(info.st_mode) or stat.S_ISREG(info.st_mode):
            out.add(str(rel))
    out.update(_wal_live_snapshot_rels(root) - set(files))
    result = sorted(out)
    if read_scope_active():
        read_cache_set(cache_key, tuple(result))
    return result

_REPAIRED: list[str] = []


def repaired_live() -> list[str]:
    return sorted(set(_REPAIRED))


def _finish_materialize(root: Path, current: dict[str, Any], gen_dir: Path, man: dict[str, Any]) -> None:
    """MATERIALIZED != CURRENT: a crash after the flip. Copy CURRENT over live."""
    gid = str(current.get("generation") or "")
    if _materialized_generation(root) == gid:
        return
    changed = _materialize_generation(root, gen_dir, man, overwrite=True)
    _write_materialized(root, current)
    _REPAIRED.extend(changed)
    if changed:
        shown = ", ".join(changed[:5]) + (" …" if len(changed) > 5 else "")
        _warn(
            "wal_materialize",
            f"live restored from WAL CURRENT {gid} (crash after commit): {shown}",
        )


def ensure_committed_field_view(root: Path) -> None:
    """Make live files match CURRENT. Does not roll forward unpublished gens."""
    if _WAL_CTX.get() is not None:
        return
    import of.field as field_mod
    if field_mod.holds_field_lock(root):
        _reader_view(root)
        return
    path = field_lock_path(root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = field_mod._open_lock(path)
    except OSError:
        return
    try:
        try:
            flock_acquire(handle)
        except BlockingIOError:
            _reader_guard(root)
            return
        try:
            _reader_view(root)
        finally:
            try:
                flock_release(handle)
            except OSError:
                pass
    except OSError:
        return
    finally:
        handle.close()


def _reader_guard(root: Path) -> bool:
    """True when CURRENT is intact. A broken CURRENT refuses (never live);
    no WAL at all on a revised ORDER is shown live with a warning."""
    path = wal_current_path(root)
    if not path.is_file():
        rev = _live_order_rev(root)
        if rev > 1 or (rev and _committed_traces(root)):
            _warn(
                "wal_current",
                f"ORDER rev {rev} but no WAL CURRENT; showing live files (untrusted). "
                "Mutating commands refuse until the leader acts",
            )
        return False
    current = _load_wal_current(root)
    gid = str((current or {}).get("generation") or "")
    if current is None:
        problem = "wal/CURRENT.json is unreadable"
    elif (man := _authenticated_manifest(root, current)) is None:
        problem = f"CURRENT generation {gid} MANIFEST or leader HMAC is invalid; check the leader key"
    elif not _manifest_complete(wal_home(root) / gid, man):
        _warn(
            "wal_current",
            f"WAL CURRENT {gid} does not hash to its MANIFEST; showing its "
            "individually verified files. Mutating commands refuse until the leader acts",
        )
        return False
    else:
        return True
    _refuse_broken_wal(root, problem, reader=True)
    _wal_read_current.set(False)
    return False


def _reader_view(root: Path) -> None:
    """Reader under the lock. A broken CURRENT is never replaced by live."""
    _adopt_misplaced_wal(root)
    if _reader_guard(root):
        _materialize_current_only(root, verified=True)


def _materialize_current_only(
    root: Path, *, overwrite: bool = False, verified: bool = False
) -> None:
    """Copy the already-selected CURRENT generation onto live.

    Readers pass overwrite=False: fill missing, leave tampers as a signal,
    unless MATERIALIZED != CURRENT (crash after the flip), then finish the
    copy. Writers pass overwrite=True: live snapshot files CURRENT does not
    list are quarantined (tamper, never inherited) and the rest is restored
    so inherit does not republish a mixed live cache. A writer immediately
    after recover_field_wal passes verified=True: recovery just verified the
    whole head, and every blob read below is still SHA-256 checked.
    """
    current = _load_wal_current(root)
    if not current:
        return
    gid = str(current.get("generation") or "")
    gen_dir = wal_home(root) / gid
    man = _authenticated_manifest(root, current) if verified else _head_manifest(root, current)
    if man is None:
        return
    if not overwrite:
        if _seq(current) is not None and _materialized_generation(root) != gid:
            _finish_materialize(root, current, gen_dir, man)
            return
        _materialize_generation(root, gen_dir, man, overwrite=False)
        return
    _quarantine_live_extras(root, gid, man)
    _materialize_generation(root, gen_dir, man, overwrite=True, keep_live_spec=True)
    if _materialized_generation(root) != gid:
        _write_materialized(root, current)


def _quarantine_live_extras(root: Path, gid: str, man: dict[str, Any]) -> None:
    import shutil
    files = set(str(rel) for rel in (man.get("files") or {})) | {"SPEC.md"}
    extras = sorted(_wal_live_snapshot_rels(root) - files)
    if not extras:
        return
    home = field_home(root)
    dest_root = wal_home(root) / WAL_ORPHANS / f"live-{gid}"
    moved: list[str] = []
    for rel in extras:
        dest = dest_root / rel
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                dest = dest.with_name(f"{dest.name}.{uuid.uuid4().hex[:8]}")
            shutil.move(str(home / rel), str(dest))
            moved.append(rel)
        except OSError as exc:
            warn_oserror("wal_quarantine", exc)
    if moved:
        shown = ", ".join(moved[:5]) + (" …" if len(moved) > 5 else "")
        _warn(
            "wal_tamper",
            f"live files not in WAL CURRENT {gid} quarantined to "
            f"wal/{WAL_ORPHANS}/live-{gid}/ (not inherited): {shown}",
        )


def restore_live(root: Path) -> list[str]:
    """Live field files ← intact CURRENT; the caller holds the field lock.

    The leader's way out of LIVE!=CURRENT (``of patch --from-current``).
    Evidence is kept: each drifted live file is copied to
    ``wal/orphans/live-restore-<gid>/`` before CURRENT's bytes replace it,
    unlisted snapshot files are quarantined, SPEC.md is restored too.
    Returns the restored rels ([] = live already matched).
    """
    import shutil
    current = _load_wal_current(root)
    gid = str((current or {}).get("generation") or "")
    man = _head_manifest(root, current) if current and gid else None
    if current is None or man is None:
        die(
            "no intact WAL CURRENT to restore from; the leader adopts live "
            f"with {OF_WAL_ADOPT_LIVE_ENV}=1 or of init --force"
        )
    drift = wal_drift(root)
    if not drift:
        return []
    home = field_home(root)
    keep = wal_home(root) / WAL_ORPHANS / f"live-restore-{gid}"
    for rel in drift:
        live = home / rel
        if live.is_file() and not live.is_symlink():
            dest = keep / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(live), str(dest))
    _quarantine_live_extras(root, gid, man)
    _materialize_generation(root, wal_home(root) / gid, man, overwrite=True)
    _write_materialized(root, current)
    return drift


def _refuse_live_order_tamper(root: Path) -> None:
    """See live ORDER.json before writer rematerialize undoes a silent rewrite.

    Hash against CURRENT only. A crash-stale live ORDER was already restored
    by recover (MATERIALIZED != CURRENT), so any difference left is a rewrite.
    """
    live = field_home(root) / "ORDER.json"
    staged_raw = committed_bytes(root, "ORDER.json")
    if staged_raw is None or not live.is_file() or live.is_symlink():
        return
    try:
        live_raw = live.read_bytes()
    except OSError:
        return
    if live_raw == staged_raw:
        return
    try:
        live_obj = json.loads(live_raw.decode("utf-8"))
        staged_obj = json.loads(staged_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        die(
            "ORDER.json disagrees with WAL CURRENT (silent rewrite); "
            "restore from wal/ or of patch with an explicit leader change"
        )
    if json.dumps(live_obj, sort_keys=True) == json.dumps(staged_obj, sort_keys=True):
        return
    die(
        "ORDER.json disagrees with WAL CURRENT (silent rewrite); "
        "restore from wal/ or of patch with an explicit leader change"
    )


def _refuse_live_spec_tamper(root: Path) -> None:
    """See live SPEC.md before writer rematerialize undoes a silent rewrite.

    Hash against CURRENT ORDER.spec_hash only (crash-stale SPEC was already
    restored by recover). A rewrite or non-UTF-8 SPEC is a field error.
    """
    spec = field_home(root) / "SPEC.md"
    stored = str(_committed_order(root).get("spec_hash") or "")
    if not stored:
        return
    if not spec.is_file() or spec.is_symlink():
        return
    try:
        raw = spec.read_bytes()
    except OSError:
        return
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        die(
            f"{FIELD_SPEC_MD}: not valid UTF-8 text "
            f"(byte {exc.start}: {exc.reason}); re-save the file as UTF-8"
        )
    if sha256_text(text) != stored:
        die(
            "SPEC.md hash mismatch (silent rewrite); "
            "of spec --revise-file PATH for an explicit revision"
        )


def _lock_command(root: Path) -> str:
    """Command recorded by this process in the held field.lock, or ''."""
    import of.field as field_mod

    if not field_mod.holds_field_lock(root):
        return ""
    data = _read_json_object(field_lock_path(root))
    if not data or data.get("pid") != os.getpid():
        return ""
    return str(data.get("command") or "")


def _refuse_broken_wal(
    root: Path, problem: str, *, reader: bool = False, migrate: bool = False
) -> None:
    """Fail closed. The leader acts with OF_WAL_ADOPT_LIVE=1 or of init --force.

    migrate=True: a field from before the WAL (no wal/ at all) may be
    adopted by the leader's own `of migrate`.
    """
    adopt = (os.environ.get(OF_WAL_ADOPT_LIVE_ENV) or "").strip() == "1"
    command = _lock_command(root)
    if migrate and command == "migrate":
        adopt = True
    if (adopt or command == "init --force") and not spawned_child_id():
        if reader:
            _warn("wal_adopt", f"{problem}; showing live files (untrusted)")
        else:
            _warn("wal_adopt", f"{problem}; the leader adopts live files as the new WAL head")
        return
    die(
        f"WAL refused: {problem}. Field commands stay refused until the "
        f"leader acts. Inspect wal/{WAL_ORPHANS}/ and live files, then re-run "
        f"with {OF_WAL_ADOPT_LIVE_ENV}=1 to adopt live as the new chain head, "
        "or run of init --force",
        kind="wal-broken",
    )


def _live_order_rev(root: Path) -> int:
    data = _read_json_object(field_home(root) / "ORDER.json") or {}
    rev = data.get("rev")
    return rev if isinstance(rev, int) and not isinstance(rev, bool) else 0


def _committed_traces(root: Path) -> bool:
    home = field_home(root)
    named = ["REQUIREMENTS.json", "SPEC.md", "CLOSE.json", "session.json"]
    siblings = fields_dir(root)
    if not siblings.is_dir() or home.parent == siblings:
        # Every init writes these. `of new` leaves them at the top level when
        # it moves the field to fields/<id>/, so there they prove nothing.
        named += ["PHASE.md", "feature-map.md"]
    return any((home / name).exists() for name in named) or any(
        home.glob("waves/*/packets/*.json")
    )


def _adopt_misplaced_wal(root: Path) -> None:
    """Nested-home compat: `of new` promotes a legacy field without its
    top-level wal/, and v0.8.34 also staged the new sibling's first
    generation there. Once fields/ exists, move each piece to the home whose
    CURRENT or ORDER id names it (rename, never copy or delete).
    """
    import shutil
    legacy_wal = of_dir(root) / WAL_DIRNAME
    if not legacy_wal.is_dir() or legacy_wal.is_symlink():
        return
    try:
        homes = [
            h for h in sorted(fields_dir(root).iterdir())
            if h.is_dir() and not h.is_symlink()
        ]
    except OSError:
        return
    if not homes:
        return
    try:
        for home in homes:
            cur = _read_json_object(home / WAL_DIRNAME / "CURRENT.json") or {}
            gid = str(cur.get("generation") or "")
            if not valid_generation_id(gid):
                continue
            src = legacy_wal / gid
            dest = home / WAL_DIRNAME / gid
            if src.is_dir() and not src.is_symlink() and not dest.exists():
                shutil.move(str(src), str(dest))
        with using_field_home(of_dir(root)):
            owner = str(_committed_order(root).get("id") or "")
        from of.home import FIELD_ID_RE

        target = fields_dir(root) / owner if owner and FIELD_ID_RE.match(owner) else None
        if target is None or not (target / "ORDER.json").is_file():
            return
        wal = target / WAL_DIRNAME
        if wal.exists():
            dest = wal / WAL_ORPHANS / f"root-wal-{uuid.uuid4().hex[:8]}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(legacy_wal), str(dest))
        else:
            shutil.move(str(legacy_wal), str(wal))
    except OSError as exc:
        warn_oserror("wal_adopt_misplaced", exc)


def _adopt_pre_chain(root: Path, current: dict[str, Any], gen_dir: Path) -> dict[str, Any]:
    """A v0.8.34 CURRENT becomes the chain head. Never rolls back; older
    generations are history (no seq, never republished, pruned later).

    v0.8.34 materialized live in the same step and kept no MATERIALIZED
    marker, so the head is recorded as materialized: a live difference is
    the leader's edit (SPEC.md) or a tamper the writer checks refuse, never
    a crash to restore over.
    """
    order = _committed_order(root)
    rev = order.get("rev")
    seq = rev if isinstance(rev, int) and not isinstance(rev, bool) and rev > 0 else 1
    files = current.get("files") or {}
    adopted = dict(current)
    adopted.update(
        {
            "v": 2,
            "seq": seq,
            "manifest_sha256": _sha_file(gen_dir / "MANIFEST.json"),
            "order_sha256": files.get("ORDER.json"),
            "adopted": "pre-chain",
        }
    )
    if files.get(LEGACY_CLOSE_FILE):
        adopted[LEGACY_CLOSE_KEY] = str(files[LEGACY_CLOSE_FILE])
    elif order.get("spec_closed"):
        adopted[LEGACY_CLOSE_KEY] = LEGACY_CLOSE_PRE_JSON
    _write_current(root, adopted)
    if not _materialized_generation(root):
        _write_materialized(root, adopted)
    return adopted


def _uncommitted_or_manifest(root: Path, child: Path) -> dict[str, Any] | None:
    """MANIFEST of a complete generation dir, else None after cleanup.

    No MANIFEST.json is a crashed stage (MANIFEST is written last): drop it.
    A MANIFEST that is unreadable or not complete is evidence: quarantine.
    """
    import shutil
    path = child / "MANIFEST.json"
    if not path.exists() and not path.is_symlink():
        shutil.rmtree(child, ignore_errors=True)
        return None
    man = _read_manifest(child)
    if man is not None and man.get("complete") is True:
        return man
    _quarantine(root, child, "corrupt")
    _warn(
        "wal_orphan",
        f"generation {child.name} has a corrupt MANIFEST; "
        f"quarantined to wal/{WAL_ORPHANS}/, not published",
    )
    return None


def _recover_without_current(root: Path) -> str | None:
    """No CURRENT: only a lone genesis generation (crash in the very first
    commit) may publish. With ORDER.rev > 1 or any chain history, refuse."""
    wal = wal_home(root)
    generations: list[tuple[Path, dict[str, Any]]] = []
    if wal.is_dir():
        try:
            children = list(wal.iterdir())
        except OSError as exc:
            _refuse_broken_wal(root, f"cannot inspect WAL for genesis: {exc.strerror}")
            return None
        for child in children:
            if not child.is_dir() or child.is_symlink() or child.name == WAL_ORPHANS:
                continue
            man = _uncommitted_or_manifest(root, child)
            if man is not None:
                generations.append((child, man))
    rev = _live_order_rev(root)
    has_history = (wal / WAL_ORPHANS).exists() or (wal / WAL_MATERIALIZED).exists()
    if rev <= 1 and len(generations) == 1 and not has_history:
        child, man = generations[0]
        if (
            _seq(man) == 1
            and not man.get("parent")
            and not man.get("parent_manifest_sha256")
            and LeaderKey.verify_candidate(root, man, {})
            and _manifest_complete(child, man)
        ):
            current = _publish_pointer(root, child, man)
            _finish_materialize(root, current, child, man)
            return child.name
    # The kernel materializes these only after a commit, so with no WAL they
    # prove removed history even when ORDER says rev 1. A bare hand-made
    # ORDER stub has none of them.
    if rev > 1 or (rev and not generations and not has_history and _committed_traces(root)):
        what = "wal/" if not wal.is_dir() else "wal/CURRENT.json"
        _refuse_broken_wal(
            root, f"ORDER rev {rev} but {what} is missing", migrate=not wal.is_dir()
        )
    elif generations or has_history:
        _refuse_broken_wal(root, "no authenticated genesis for missing wal/CURRENT.json; check the leader key")
    return None


def recover_field_wal(root: Path) -> str | None:
    """Idempotent WAL recovery under the field lock.

    Rolls forward only the single complete child of CURRENT (parent ==
    CURRENT.generation, seq == CURRENT.seq + 1). Unchained or ambiguous
    generations go to wal/orphans/ with a warning. Uncommitted stage dirs
    without a MANIFEST are dropped. A missing or corrupt CURRENT generation
    is quarantined (never deleted) and mutating commands refuse. Finishes
    materializing when MATERIALIZED != CURRENT. No filesystem metadata.
    """
    _adopt_misplaced_wal(root)
    home = wal_home(root)
    if not home.is_dir() or not wal_current_path(root).is_file():
        return _recover_without_current(root)
    current = _load_wal_current(root)
    if current is None:
        _refuse_broken_wal(root, "wal/CURRENT.json is unreadable")
        return None
    gid = str(current.get("generation") or "")
    gen_dir = home / gid
    man = _authenticated_manifest(root, current)
    if man is None:
        _refuse_broken_wal(root, f"CURRENT generation {gid} MANIFEST or leader HMAC is invalid; check the leader key")
        if gen_dir.is_dir():
            _quarantine(root, gen_dir, "unverified")
        return gid
    if not _manifest_complete(gen_dir, man):
        where = ""
        if gen_dir.exists() and not gen_dir.is_symlink():
            dest = _quarantine(root, gen_dir, "corrupt")
            if dest is not None:
                where = f" (quarantined to wal/{WAL_ORPHANS}/{dest.name})"
        _refuse_broken_wal(
            root,
            f"CURRENT generation {gid} has missing, unreadable, or incorrectly hashed files{where}",
        )
        return gid
    if _seq(current) is None:
        current = _adopt_pre_chain(root, current, gen_dir)
    head_seq = _seq(current) or 1
    try:
        children = list(home.iterdir())
    except OSError as exc:
        warn_oserror("wal_enum", exc)
        return gid
    candidates: list[tuple[Path, dict[str, Any]]] = []
    for child in sorted(children):
        if not child.is_dir() or child.is_symlink():
            continue
        if child.name in {gid, WAL_ORPHANS}:
            continue
        cman = _uncommitted_or_manifest(root, child)
        if cman is None:
            continue
        cseq = _seq(cman)
        if cseq is None or cseq <= head_seq:
            continue
        if (
            cseq == head_seq + 1
            and cman.get("parent") == gid
            and cman.get("parent_manifest_sha256") == current.get("manifest_sha256")
            and cman.get(LEGACY_CLOSE_KEY) == current.get(LEGACY_CLOSE_KEY)
            and LeaderKey.verify_candidate(root, cman, current)
            and _manifest_complete(child, cman)
        ):
            candidates.append((child, cman))
            continue
        _quarantine(root, child, "unchained")
        _warn(
            "wal_orphan",
            f"generation {child.name} is not the child of CURRENT {gid}; "
            f"quarantined to wal/{WAL_ORPHANS}/, not published",
        )
    if len(candidates) > 1:
        for child, _cman in candidates:
            _quarantine(root, child, "ambiguous")
        _warn(
            "wal_orphan",
            f"{len(candidates)} generations claim CURRENT {gid} as parent; "
            f"quarantined to wal/{WAL_ORPHANS}/, none published",
        )
    elif candidates:
        child, cman = candidates[0]
        current = _publish_pointer(root, child, cman)
        gid, gen_dir, man = child.name, child, cman
    _finish_materialize(root, current, gen_dir, man)
    return gid


def _write_generation_blob(path: Path, payload: bytes) -> None:
    """Create a staged WAL blob inside a dir_fd + O_NOFOLLOW pinned parent (#460)."""
    if _DIR_FD_OPEN and _DIR_FD_REPLACE:
        dir_fd, leaf = _open_verified_parent(_field_base_for(path) or path.parent, path)
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
            try:
                fd = os.open(leaf, flags, 0o644, dir_fd=dir_fd)
            except OSError as exc:
                die(f"unsafe field write: cannot write {path}: {exc}")
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            os.close(dir_fd)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    with os.fdopen(fd, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())


def _read_pinned_blob(dir_fd: int, leaf: str) -> bytes | None:
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(leaf, flags, dir_fd=dir_fd)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        parts: list[bytes] = []
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            parts.append(chunk)
        return b"".join(parts)
    except OSError:
        return None
    finally:
        os.close(fd)


def _link_reused_blob(gen_dir: Path, rel: str, dest: Path, digest: str) -> bool:
    """Hardlink verified parent bytes into ``dest`` when unchanged; else False."""
    src = gen_dir / rel
    if _symlink_component(gen_dir, src) is not None:
        return False
    if not (_DIR_FD_OPEN and _DIR_FD_REPLACE):
        try:
            if not stat.S_ISREG(os.lstat(src).st_mode):
                return False
            if _sha_file(src) != digest:
                return False
            os.link(str(src), str(dest))
            return True
        except OSError:
            return False
    try:
        src_base = _field_base_for(src) or gen_dir
        dst_base = _field_base_for(dest) or dest.parent
        sfd, sleaf = _open_verified_parent(src_base, src)
        try:
            info = os.lstat(sleaf, dir_fd=sfd)
            if not stat.S_ISREG(info.st_mode):
                return False
            raw = _read_pinned_blob(sfd, sleaf)
            if raw is None or hashlib.sha256(raw).hexdigest() != digest:
                return False
            dfd, dleaf = _open_verified_parent(dst_base, dest)
            try:
                try:
                    os.lstat(dleaf, dir_fd=dfd)
                    return False
                except FileNotFoundError:
                    pass
                os.link(
                    sleaf,
                    dleaf,
                    src_dir_fd=sfd,
                    dst_dir_fd=dfd,
                    follow_symlinks=False,
                )
                return True
            finally:
                os.close(dfd)
        finally:
            os.close(sfd)
    except OSError:
        return False


class _WalGeneration:
    """One in-flight field generation: complete snapshot, MANIFEST, CURRENT, live.

    Writes stay in memory until commit, so the generation lands in the
    home that is active at commit (of new switches homes mid-command).
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.generation = ""
        self.staged: dict[str, Any] = {}
        self.blobs: dict[str, bytes] = {}
        self.inherited: dict[str, bytes] = {}
        self.deleted: set[str] = set()
        self.stage_dir: Path | None = None
        self._manifest_written = False

    def capture(self, path: Path, data: Any) -> bool:
        rel = _wal_rel(self.root, path)
        if rel is None or not _wal_snapshot_rel(rel):
            return False
        blob = _wal_payload_bytes(data)
        self.deleted.discard(rel)
        self.inherited.pop(rel, None)
        self.staged[rel] = data
        self.blobs[rel] = blob
        clear_read_cache()
        return True

    def abort(self) -> None:
        import shutil
        if self._manifest_written or self.stage_dir is None:
            return
        shutil.rmtree(self.stage_dir, ignore_errors=True)

    def _inherit_and_detect_deletions(
        self, prev: dict[str, Any] | None, man: dict[str, Any] | None
    ) -> None:
        """Carry live snapshot files the command did not stage.

        Writers quarantined pre-existing extras and restored CURRENT before
        the command ran, so live differences here are this command's own.
        """
        home = field_home(self.root)
        live_rels = _wal_live_snapshot_rels(self.root)
        for rel, digest in (man["files"] if man else {}).items():
            if rel in self.blobs:
                continue
            if rel not in live_rels:
                if prev and _symlink_component(home, home / rel):
                    gen_dir = wal_home(self.root) / prev["generation"]
                    blob = _verified_bytes(gen_dir, rel, digest)
                    if blob is None:
                        die(f"cannot retain committed bytes for {rel}", kind="wal-broken")
                    self.inherited[rel] = blob
                    continue
                self.deleted.add(rel)
        for rel in live_rels:
            if rel in self.blobs or rel in self.deleted:
                continue
            live = home / rel
            if not live.is_file() or live.is_symlink():
                continue
            self.inherited[rel] = live.read_bytes()

    def commit(self) -> None:
        if self._manifest_written:
            return
        clear_read_cache()
        prev = _load_wal_current(self.root)
        man = _authenticated_manifest(self.root, prev) if prev else None
        if prev and man is None:
            _refuse_broken_wal(self.root, "cannot inherit an unverified WAL head")
            prev = None
        self._inherit_and_detect_deletions(prev, man)
        if not self.blobs and not self.deleted and prev is not None:
            return
        payload = dict(self.inherited)
        payload.update(self.blobs)
        for rel in self.deleted:
            payload.pop(rel, None)
        if not payload:
            return
        files = {rel: hashlib.sha256(blob).hexdigest() for rel, blob in payload.items()}
        seq = (_seq(prev) or 0) + 1
        self.generation = f"{seq:08d}-{uuid.uuid4().hex[:12]}"
        self.stage_dir = wal_home(self.root) / self.generation
        prev_gid = str((prev or {}).get("generation") or "")
        prev_gen_dir = (
            wal_home(self.root) / prev_gid
            if prev_gid and man is not None and valid_generation_id(prev_gid)
            else None
        )
        prev_files = (man.get("files") or {}) if (prev_gen_dir is not None and man) else {}
        dirs: set[Path] = {self.stage_dir}
        for rel, blob in payload.items():
            dest = self.stage_dir / rel
            digest = files[rel]
            if (
                prev_gen_dir is not None
                and prev_files.get(rel) == digest
                and _link_reused_blob(prev_gen_dir, rel, dest, digest)
            ):
                dirs.add(dest.parent)
                continue
            _write_generation_blob(dest, blob)
            dirs.add(dest.parent)
        for directory in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
            _fsync_dir(directory)
        manifest: dict[str, Any] = {
            "v": 2,
            "generation": self.generation,
            "seq": seq,
            "parent": str((prev or {}).get("generation") or "") or None,
            "parent_manifest_sha256": (prev or {}).get("manifest_sha256"),
            "order_sha256": files.get("ORDER.json"),
            "complete": True,
            "files": files,
            "deletions": sorted(self.deleted),
        }
        legacy = (prev or {}).get(LEGACY_CLOSE_KEY)
        if legacy:
            manifest[LEGACY_CLOSE_KEY] = legacy
        manifest["hmac_sha256"] = LeaderKey.sign_manifest(self.root, manifest)
        _write_synced(self.stage_dir / "MANIFEST.json", json_payload_bytes(manifest))
        _fsync_dir(self.stage_dir.parent)
        self._manifest_written = True
        _wal_crash("after-manifest")
        current = _publish_pointer(self.root, self.stage_dir, manifest)
        _wal_crash("after-current")
        try:
            _materialize_generation(
                self.root, self.stage_dir, manifest, crash_after_first=True
            )
            _write_materialized(self.root, current)
            self._prune(current)
            clear_read_cache()
        except Exception as exc:  # noqa: BLE001
            _warn(
                "wal_materialize",
                f"committed generation {self.generation}; live materialize failed "
                f"({exc.__class__.__name__}); the next of command finishes it",
            )

    def _prune(self, current: dict[str, Any]) -> None:
        """Keep CURRENT and its parent; orphans stay for the leader."""
        import shutil
        home = wal_home(self.root)
        keep = {str(current.get("generation") or ""), WAL_ORPHANS}
        man = _read_json_object(home / str(current.get("generation") or "") / "MANIFEST.json")
        if isinstance(man, dict) and man.get("parent"):
            keep.add(str(man["parent"]))
        try:
            children = list(home.iterdir())
        except OSError as exc:
            warn_oserror("wal_enum", exc)
            return
        for child in children:
            if child.is_dir() and not child.is_symlink() and child.name not in keep:
                shutil.rmtree(child, ignore_errors=True)


@contextmanager
def field_generation(root: Path, *, independent: bool = False) -> Any:
    """Batch dump_json/dump_text into one generation while the field lock is held."""
    if not independent and _WAL_CTX.get() is not None:
        yield
        return
    gen = _WalGeneration(root)
    token = _WAL_CTX.set(gen)
    try:
        yield gen
    except BaseException:
        gen.abort()
        raise
    else:
        gen.commit()
    finally:
        _WAL_CTX.reset(token)


def commit_open_generation() -> None:
    """Publish the open generation now. No-op when none is open.

    ``field_generation`` aborts on BaseException, including SystemExit.
    Collect exits 2 after a partial wave; committing first keeps the
    MANIFEST, so that abort does not drop the generation.
    """
    gen = _WAL_CTX.get()
    if gen is not None:
        gen.commit()


class FieldWal:
    """Generation WAL. Methods are the moved field.py functions."""

    CRASH_ENV = OF_WAL_CRASH_ENV
    ADOPT_LIVE_ENV = OF_WAL_ADOPT_LIVE_ENV
    DIRNAME = WAL_DIRNAME
    VIEW_COMMANDS = _WAL_VIEW_COMMANDS
    read_current = _wal_read_current
    home = staticmethod(wal_home)
    current_path = staticmethod(wal_current_path)
    committed_order = staticmethod(_committed_order)
    staged_items = staticmethod(wal_staged_items)
    is_file = staticmethod(field_is_file)
    read_bytes = staticmethod(field_read_bytes)
    read_text = staticmethod(field_read_text)
    inflight_bytes = staticmethod(field_inflight_bytes)
    recover = staticmethod(recover_field_wal)
    ensure_view = staticmethod(ensure_committed_field_view)
    refuse_live_spec_tamper = staticmethod(_refuse_live_spec_tamper)
    refuse_live_order_tamper = staticmethod(_refuse_live_order_tamper)
    materialize_current = staticmethod(_materialize_current_only)
    generation = staticmethod(field_generation)
    commit_open = staticmethod(commit_open_generation)
    drift = staticmethod(wal_drift)
    restore_live = staticmethod(restore_live)
    durable_fsync = staticmethod(durable_fsync)
    load_json = staticmethod(load_json)
    dump_json = staticmethod(dump_json)
    dump_text = staticmethod(dump_text)
    leader_key = LeaderKey
