"""Deliberate refusal: one stderr line, or one JSON error event."""
from __future__ import annotations

import sys

from of.events import emit_event, json_events_enabled
from of.redact import redact_text


def die(msg: str, code: int = 1, *, kind: str | None = None) -> None:
    message = redact_text(" ".join(str(msg).split()))
    event_kind = kind or "refused"
    if json_events_enabled():
        emit_event("error", ok=False, kind=event_kind, message=message)
    elif kind:
        print(f"of: error: {kind}: {redact_text(str(msg))}", file=sys.stderr)
    else:
        print(f"of: {redact_text(str(msg))}", file=sys.stderr)
    raise SystemExit(code)
