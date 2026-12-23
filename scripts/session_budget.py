#!/usr/bin/env python3
"""Read a Grok Build session and report the token-diet cut verdict.

Inputs are a Grok session directory (positional or ``--session-dir``) holding
``usage.json`` and ``grok-session-tally``, or explicit ``--usage-json`` and
``--tally`` paths. ``usage.json`` gives ``session.inputTokens`` and
``turns[]`` with ``inputTokens`` / ``modelCalls``; the tally line gives
``compactions``.

Metrics and thresholds (docs/harness-budget-handoff.md):

- peak context proxy = max(turn inputTokens // modelCalls) over turns with
  modelCalls; cut at >= 150,000
- compactions from the tally; cut at >= 2
- total input tokens = session.inputTokens; cut at >= 10,000,000

Exit 0 means continue; exit 2 means cut (print the verdict plus
``of handoff``). ``--json`` prints one JSON object instead of text. A missing
or unreadable input exits 1.

Examples::

    python3 scripts/session_budget.py ~/.grok/agent-host/sessions/<id>
    python3 scripts/session_budget.py --usage-json usage.json --tally tally
    python3 scripts/session_budget.py --session-dir DIR --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

CONTEXT_THRESHOLD = 150_000
COMPACTION_THRESHOLD = 2
INPUT_THRESHOLD = 10_000_000
HANDOFF = "of handoff"


class BudgetError(Exception):
    """Unreadable or malformed session inputs (exit 1)."""


def _load_json_object(path: Path, *, label: str) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise BudgetError(f"{label} not readable: {path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise BudgetError(f"{label} is not valid JSON: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BudgetError(f"{label} must be a JSON object: {path}")
    return data


def _int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def resolve_paths(args: argparse.Namespace) -> tuple[Path, Path | None]:
    if args.usage_json:
        usage = Path(args.usage_json).expanduser()
        tally = (
            Path(args.tally).expanduser()
            if args.tally
            else usage.parent / "grok-session-tally"
        )
        if not args.tally and not tally.is_file():
            tally = None
        return usage, tally
    raw_dir = args.session_dir or args.session
    if not raw_dir:
        raise BudgetError(
            "pass a Grok session dir, --session-dir DIR, or --usage-json PATH"
        )
    session = Path(raw_dir).expanduser()
    usage = session / "usage.json"
    if args.tally:
        tally: Path | None = Path(args.tally).expanduser()
    else:
        candidate = session / "grok-session-tally"
        tally = candidate if candidate.is_file() else None
    return usage, tally


def measure(usage: dict[str, Any], tally: dict[str, Any] | None) -> dict[str, Any]:
    turns = usage.get("turns")
    if not isinstance(turns, list):
        turns = []
    peak_context = 0
    for turn in turns:
        if not isinstance(turn, dict):
            continue
        calls = _int(turn.get("modelCalls"))
        if calls <= 0:
            continue
        proxy = _int(turn.get("inputTokens")) // calls
        if proxy > peak_context:
            peak_context = proxy
    session = usage.get("session")
    if not isinstance(session, dict):
        session = {}
    total_input = _int(session.get("inputTokens"))
    if total_input <= 0:
        total_input = sum(
            _int(t.get("inputTokens")) for t in turns if isinstance(t, dict)
        )
    compactions = _int((tally or {}).get("compactions"))
    reasons: list[str] = []
    if peak_context >= CONTEXT_THRESHOLD:
        reasons.append("context")
    if compactions >= COMPACTION_THRESHOLD:
        reasons.append("compactions")
    if total_input >= INPUT_THRESHOLD:
        reasons.append("input_tokens")
    cut = bool(reasons)
    return {
        "v": 1,
        "cut": cut,
        "verdict": "cut" if cut else "continue",
        "context_proxy": peak_context,
        "compactions": compactions,
        "input_tokens": total_input,
        "next": HANDOFF if cut else None,
        "reasons": reasons,
        "thresholds": {
            "context": CONTEXT_THRESHOLD,
            "compactions": COMPACTION_THRESHOLD,
            "input_tokens": INPUT_THRESHOLD,
        },
    }


def render_text(result: dict[str, Any]) -> str:
    lines = [
        f"context~{result['context_proxy']}  "
        f"compactions={result['compactions']}  "
        f"input={result['input_tokens']}",
        f"thresholds  context>={CONTEXT_THRESHOLD}  "
        f"compactions>={COMPACTION_THRESHOLD}  "
        f"input>={INPUT_THRESHOLD}",
    ]
    if result["cut"]:
        lines.append(
            "verdict     CUT (" + ", ".join(result["reasons"]) + ") -> " + HANDOFF
        )
    else:
        lines.append("verdict     CONTINUE")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="session_budget",
        description="Read a Grok session and print the token-diet cut verdict.",
    )
    ap.add_argument("session", nargs="?", help="Grok session directory")
    ap.add_argument(
        "--session-dir",
        default="",
        help="Grok session directory (alternative to the positional arg)",
    )
    ap.add_argument("--usage-json", default="", help="explicit usage.json path")
    ap.add_argument("--tally", default="", help="explicit grok-session-tally path")
    ap.add_argument("--json", action="store_true", help="emit one JSON object on stdout")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        usage_path, tally_path = resolve_paths(args)
        usage = _load_json_object(usage_path, label="usage.json")
        tally = (
            _load_json_object(tally_path, label="grok-session-tally")
            if tally_path is not None
            else None
        )
        result = measure(usage, tally)
    except BudgetError as exc:
        print(f"session_budget: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(render_text(result))
    return 2 if result["cut"] else 0


if __name__ == "__main__":
    sys.exit(main())
