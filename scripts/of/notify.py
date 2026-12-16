"""Opt-in notification hook (`OF_NOTIFY_CMD`). Best-effort, never fatal.

The hook receives one bounded, redacted JSON event on stdin. It runs without
a shell (`shlex.split`), with a short timeout, and never changes a command's
exit code. Children (`OF_CHILD` / `OF_HANDOFF_CHILD`) never trigger it.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from typing import Any

from of.events import bounded_warning_message, emit_event, json_events_enabled

ENV = "OF_NOTIFY_CMD"
TIMEOUT_S = 5.0
_MAX_ITEMS = 32
_MAX_DEPTH = 4
_CHILD_ENVS = ("OF_CHILD", "OF_HANDOFF_CHILD")


def _warn(message: str) -> None:
    """Bounded failure note; never names the hook argv or its output."""
    try:
        text = bounded_warning_message(message)
        if json_events_enabled():
            emit_event("warning", ok=True, kind="notify_failed", message=text)
        else:
            print(f"of: warning: {text}", file=sys.stderr)
    except Exception:
        return


def _clean(value: Any, depth: int = 0) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return bounded_warning_message(value)
    if depth >= _MAX_DEPTH:
        return bounded_warning_message(str(value))
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in list(value.items())[:_MAX_ITEMS]:
            out[bounded_warning_message(str(key))] = _clean(item, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_clean(item, depth + 1) for item in list(value)[:_MAX_ITEMS]]
    return bounded_warning_message(str(value))


def notify(event: str, **fields: Any) -> bool:
    """Run the opt-in hook with one sanitized JSON event. Never raises."""
    try:
        return _notify(event, **fields)
    except Exception:
        return False


def _notify(event: str, **fields: Any) -> bool:
    raw_cmd = (os.environ.get(ENV) or "").strip()
    if not raw_cmd:
        return False
    if any((os.environ.get(name) or "").strip() for name in _CHILD_ENVS):
        return False
    try:
        argv = shlex.split(raw_cmd)
    except ValueError as exc:
        _warn(f"notify hook invalid: {exc.__class__.__name__}")
        return False
    if not argv:
        return False
    payload: dict[str, Any] = {"event": bounded_warning_message(str(event))}
    for key, value in fields.items():
        if key == "event":
            continue
        payload[str(key)] = _clean(value)
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    # Children never inherit the hook; the hook must not re-trigger itself.
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in _CHILD_ENVS and key != ENV
    }
    try:
        proc = subprocess.run(
            argv,
            input=body + "\n",
            text=True,
            capture_output=True,
            timeout=TIMEOUT_S,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        _warn(f"notify hook timed out after {TIMEOUT_S:g}s")
        return False
    except FileNotFoundError:
        _warn("notify hook failed: FileNotFoundError")
        return False
    except OSError as exc:
        _warn(f"notify hook failed: {exc.__class__.__name__}")
        return False
    except Exception as exc:
        _warn(f"notify hook failed: {exc.__class__.__name__}")
        return False
    if proc.returncode != 0:
        _warn(f"notify hook exited {proc.returncode}")
        return False
    return True
