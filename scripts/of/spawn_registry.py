"""Process ancestry registry for spawned children (L0).

A child can exec or lose OF_CHILD. The registry keeps pid/starttime and the
session leader so leader-only verbs cannot be forged by a descendant.
"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from of.fs import _open_lock, dump_bytes, flock_wait
from of.process_origin import (
    _proc_exec_environ,
    _proc_ppid,
    _proc_sid,
    _proc_starttime,
)

LOCK_WAIT_SECONDS = 10.0


OF_CHILD_ENV = "OF_CHILD"


OF_SPAWN_REGISTRY_ENV = "OF_SPAWN_REGISTRY"


_SPAWN_REGISTRY_TTL_S = 24 * 3600


_SPAWN_REGISTRY_MAX = 1024


_MAX_SPAWN_ANCESTORS = 4096


_ANCESTRY_UNBOUNDED = "<ancestry-unbounded>"


def _marker_from_env_map(env: dict[str, str] | None) -> str | None:
    if not env or OF_CHILD_ENV not in env:
        return None
    raw = str(env.get(OF_CHILD_ENV) or "").strip()
    return raw or "<empty>"


def spawn_registry_path() -> Path:
    override = (os.environ.get(OF_SPAWN_REGISTRY_ENV) or "").strip()
    if override:
        return Path(override)
    return Path.home() / ".cache" / "orderfield" / "spawn-registry.json"


def _load_spawn_registry_unlocked(path: Path) -> list[dict[str, Any]]:
    if not path.is_file() or path.is_symlink():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return []
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


@contextmanager
def _spawn_registry_lock(path: Path) -> Any:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with _open_lock(lock_path) as handle:
        flock_wait(handle, LOCK_WAIT_SECONDS, 0.01)
        yield


def register_spawned_child(
    pid: int, child_id: str, *, session: bool = False
) -> None:
    """Record pid/starttime (and session-leader pid) so exec cannot drop OF_CHILD."""
    pid_n = int(pid)
    if pid_n <= 1:
        return
    cid = str(child_id or "").strip() or "<empty>"
    starttime = _proc_starttime(pid_n)
    now = time.time()
    item = {
        "pid": pid_n,
        "starttime": starttime,
        "session": bool(session),
        "child_id": cid,
        "recorded_at": now,
    }
    path = spawn_registry_path()
    with _spawn_registry_lock(path):
        if path.is_symlink():
            raise OSError(f"unsafe spawn registry: {path}")
        items = _load_spawn_registry_unlocked(path)
        items = [
            existing
            for existing in items
            if not (
                int(existing.get("pid") or 0) == pid_n
                and existing.get("starttime") == starttime
            )
        ]
        items.append(item)
        cutoff = now - _SPAWN_REGISTRY_TTL_S
        kept: list[dict[str, Any]] = []
        for existing in items:
            try:
                recorded = float(existing.get("recorded_at") or 0)
            except (TypeError, ValueError):
                continue
            if recorded >= cutoff:
                kept.append(existing)
        payload = json.dumps({"v": 1, "items": kept[-_SPAWN_REGISTRY_MAX:]})
        dump_bytes(path, payload.encode("utf-8"), skip_dir_fsync=True)


def _registry_match_pid(
    item: dict[str, Any], pid: int, starttime: str | None
) -> bool:
    if int(item.get("pid") or 0) != int(pid):
        return False
    recorded = item.get("starttime")
    if recorded is None or starttime is None:
        return False
    return recorded == starttime


def _table_starttime(
    table: dict[int, tuple[int, str | None]], pid: int
) -> str | None:
    entry = table.get(int(pid))
    if entry is not None:
        return entry[1]
    return None if table else _proc_starttime(pid)


def _registry_match_session(
    item: dict[str, Any],
    sid: int,
    table: dict[int, tuple[int, str | None]] | None = None,
) -> bool:
    if not item.get("session") or not sid:
        return False
    if int(item.get("pid") or 0) != int(sid):
        return False
    live = _table_starttime(table, int(item["pid"])) if table is not None else _proc_starttime(int(item["pid"]))
    return live is None or live == item.get("starttime")


def _registry_child_id_for_self() -> str | None:
    path = spawn_registry_path()
    try:
        items = _load_spawn_registry_unlocked(path)
    except OSError:
        return None
    if not items:
        return None
    my_pid = os.getpid()
    my_start = _proc_starttime(my_pid)
    my_sid = _proc_sid(0)
    ancestors: dict[int, str | None] | None = None

    def ancestor_start(pid: int) -> tuple[bool, str | None]:
        nonlocal ancestors
        if ancestors is None:
            ancestors = {}
            walk = os.getppid()
            seen = {my_pid}
            for _ in range(_MAX_SPAWN_ANCESTORS):
                if walk <= 1 or walk in seen:
                    break
                seen.add(walk)
                ancestors[walk] = _proc_starttime(walk)
                walk = _proc_ppid(walk)
        return (pid in ancestors, ancestors.get(pid))

    for item in items:
        cid = str(item.get("child_id") or "").strip()
        if not cid:
            continue
        if _registry_match_pid(item, my_pid, my_start):
            return cid
        if _registry_match_session(item, my_sid, None):
            return cid
        try:
            item_pid = int(item.get("pid") or 0)
        except (TypeError, ValueError):
            continue
        found, start = ancestor_start(item_pid)
        if found and _registry_match_pid(item, item_pid, start):
            return cid
    return None


def _remember_spawned_self(child_id: str) -> None:
    try:
        session = bool(_proc_sid(0) == os.getpid())
        register_spawned_child(os.getpid(), child_id, session=session)
    except Exception:
        return


_SPAWNED_CACHE_KEY = ("spawned_child_id",)
_CACHE_MISSING = object()


def _scope_cached() -> Any:
    try:
        from of.wal import read_cache_get, read_scope_active

        if read_scope_active():
            return read_cache_get(_SPAWNED_CACHE_KEY, _CACHE_MISSING)
    except Exception:
        pass
    return _CACHE_MISSING


def _scope_store(value: str | None) -> None:
    try:
        from of.wal import read_cache_set, read_scope_active

        if read_scope_active():
            read_cache_set(_SPAWNED_CACHE_KEY, value)
    except Exception:
        pass


def _resolve_spawned_child_id() -> str | None:
    if OF_CHILD_ENV in os.environ:
        raw = str(os.environ.get(OF_CHILD_ENV) or "").strip()
        live = raw or "<empty>"
        _remember_spawned_self(live)
        return live
    self_exec = _marker_from_env_map(_proc_exec_environ(os.getpid()))
    if self_exec:
        _remember_spawned_self(self_exec)
        return self_exec
    registered = _registry_child_id_for_self()
    if registered:
        return registered
    sid = _proc_sid(0)
    if sid and sid != os.getpid():
        inherited = _marker_from_env_map(_proc_exec_environ(sid))
        if inherited:
            _remember_spawned_self(inherited)
            return inherited
    pid = os.getppid()
    seen = {os.getpid()}
    for _ in range(_MAX_SPAWN_ANCESTORS):
        if pid <= 1 or pid in seen:
            return None
        seen.add(pid)
        inherited = _marker_from_env_map(_proc_exec_environ(pid))
        if inherited:
            return inherited
        pid = _proc_ppid(pid)
    return _ANCESTRY_UNBOUNDED


def spawned_child_id() -> str | None:
    """Spawned identity. Missing live OF_CHILD is not proof of leader.

    LEARN-002: pid/starttime registry (survives exec) plus ancestor exec-env.
    Inspection failure is not a spawned-context signal. Resolved once per
    command invocation (one batch ancestry snapshot, no per-ancestor probes).
    """
    cached = _scope_cached()
    if cached is not _CACHE_MISSING:
        return cached
    value = _resolve_spawned_child_id()
    _scope_store(value)
    return value
