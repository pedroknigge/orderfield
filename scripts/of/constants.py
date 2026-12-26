"""Pure parser/dispatch data shared by the CLI and kernel modules.

No imports from the kernel: small tables only, so the CLI can parse argv
without loading the field, WAL, or adapter modules.
"""
from __future__ import annotations


PHASES = ["explore", "cut", "build", "verify", "deliver"]
ROLES = ["explorer", "implementer", "adversary", "synthesizer", "verifier"]
PULSE_STALE_MINUTES = 30.0
PULSE_QUIET_SECONDS = 300
PACK_DEFAULT_SECONDS = 600
ISSUE_LABELS = ("bug", "enhancement")

MUTATING_COMMANDS_ORDER = (
    "init",
    "new",
    "pack",
    "unpack",
    "collect",
    "integrate",
    "phase",
    "patch",
    "next-wave",
    "migrate",
    "spec",
    "checkpoint",
    "close",
    "gc",
)
MUTATING_COMMANDS = frozenset(MUTATING_COMMANDS_ORDER)
# Tree-wide verbs name their own targets; init/new create one.
FIELD_WRITE_COMMANDS = MUTATING_COMMANDS - {"init", "new", "migrate", "gc"}

ADAPTER_ORDER = [
    "claude",
    "codex",
    "cursor",
    "opencode",
    "orca",
    "grok",
    "agy",
    "qwen",
    "generic",
]
ADAPTER_TOOLS = {
    "claude": {"read", "write", "bash", "web", "subagents", "mcp"},
    "codex": {"read", "write", "bash", "web", "mcp"},
    "cursor": {"read", "write", "bash", "mcp"},
    "opencode": {"read", "write", "bash", "mcp"},
    "orca": {"read", "write", "bash"},
    "grok": {"read", "write", "bash", "web", "image", "video"},
    "agy": {"read", "write", "bash", "web", "mcp"},
    "qwen": {"read", "write", "bash", "web", "mcp"},
    "generic": {"read", "write", "bash", "web", "image", "video", "subagents", "mcp"},
}
KNOWN_TOOLS = sorted(set().union(*ADAPTER_TOOLS.values()))


def spec_mutating(args: Any) -> bool:
    """True when an `of spec` invocation writes; bare listing stays read-only."""
    return any(
        [
            getattr(args, "amend", None),
            getattr(args, "amend_file", None),
            getattr(args, "revise", None),
            getattr(args, "revise_file", None),
            getattr(args, "from_file", None),
            getattr(args, "extract", False),
            getattr(args, "add", None),
            getattr(args, "supersede", None),
            # Status stamps write REQUIREMENTS and checks/ (next's green).
            getattr(args, "verified", None),
            getattr(args, "verified_internal", None),
            getattr(args, "verified_contract", None),
            getattr(args, "failed", None),
            getattr(args, "surface", None),
            getattr(args, "bind", None),
            getattr(args, "unbind", None),
            getattr(args, "drop", None),
            getattr(args, "sync", False),
        ]
    )

PACKET_REV_STALE_ACTION = "unpack --force"
WAVE_BLOCK_IN_FLIGHT = "in_flight"
WAVE_BLOCK_NOT_INTEGRATED = "not_integrated"
WAVE_BLOCK_DRIFT = "report_drift"
WAVE_BLOCK_NO_BLOCKED_REV = "no_blocked_rev"
WAVE_BLOCK_REV_NOT_BUMPED = "rev_not_bumped"
WAVE_BLOCK_REVIEW = "review_pack"
