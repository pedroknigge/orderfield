"""Small JSON read/write helpers shared by L0 and L1 (L0)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_MISSING = object()


def _wal_call(name: str, *args: Any) -> Any:
    wal = sys.modules.get("of.wal")
    fn = getattr(wal, name, None) if wal is not None else None
    return fn(*args) if fn is not None else None


def _json_sig(path: Path) -> tuple[int, int, int, int] | None:
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return (st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns)


def _read_json_object(path: Path) -> dict[str, Any] | None:
    scoped = bool(_wal_call("read_scope_active"))
    if scoped:
        key = ("json_object", str(path), _json_sig(path))
        cached = _wal_call("read_cache_get", key, _MISSING)
        if cached is not _MISSING:
            return cached
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        data = None
    result = data if isinstance(data, dict) else None
    if scoped:
        _wal_call("read_cache_set", key, result)
    return result


def json_payload_bytes(data: Any) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
