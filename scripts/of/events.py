"""Bounded warnings and optional machine-readable events (L0)."""
from __future__ import annotations

import errno
import json
import os
import sys
from pathlib import Path
from typing import Any

from of.redact import redact_text

WARNING_MESSAGE_MAX_CHARS = 400
_JSON_EVENTS = False


def set_json_events(enabled: bool) -> None:
    global _JSON_EVENTS
    _JSON_EVENTS = bool(enabled)


def json_events_enabled() -> bool:
    return bool(_JSON_EVENTS or os.environ.get("OF_JSON") == "1")


def emit_event(event: str, **fields: Any) -> None:
    if not json_events_enabled():
        return
    payload = {"event": event, **fields}
    print(json.dumps(payload, sort_keys=True), file=sys.stderr, flush=True)


def bounded_warning_message(text: str) -> str:
    message = " ".join(str(text).split())
    home = str(Path.home())
    if home and home != "/":
        message = message.replace(home, "~")
    message = redact_text(message)
    if len(message) > WARNING_MESSAGE_MAX_CHARS:
        message = message[: WARNING_MESSAGE_MAX_CHARS - 1] + "…"
    return message


def warn_oserror(kind: str, exc: OSError) -> None:
    if exc.errno == errno.ENOENT:
        return
    bits = [exc.__class__.__name__]
    if exc.strerror:
        bits.append(exc.strerror)
    if exc.errno is not None:
        bits.append(f"errno={exc.errno}")
    message = bounded_warning_message(" ".join(bits))
    if json_events_enabled():
        emit_event("warning", ok=True, kind=kind, message=message)
        return
    print(f"of: warning: {message}", file=sys.stderr)
