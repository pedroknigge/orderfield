"""Public CLI package: parser + dispatch; commands live in sibling modules.

Public entry remains `scripts/of.py` (`from of.cli import main`).
Command groups: init_cmd, ops, wave, field_cmd, spec_cmd, eval_cmd, issue_cmd.

The parser is data: `_COMMANDS` is one ordered row per subcommand. Each row
carries the handler, the help/description text, and the exact `add_argument`
rows (`A(...)`) in registration order — order is visible in help output, so it
is part of the contract. A row may instead be a callable invoked with the
parser (mutually-exclusive groups, `_agent_band_flags`, list options).
Nested subparsers (`wave`, `worktree`) keep small dedicated builders; a table
cannot express them without becoming a second argparse.
"""
from __future__ import annotations

import os
import sys

from of.constants import (
    ADAPTER_ORDER,
    ISSUE_LABELS,
    KNOWN_TOOLS,
    PACK_DEFAULT_SECONDS,
    PHASES,
    PULSE_STALE_MINUTES,
    ROLES,
    spec_mutating,
)


def _lazy_handler(module_name: str, attr: str):
    """Import a command module on dispatch, not on every CLI startup."""

    def run(args):
        import importlib

        return getattr(importlib.import_module(module_name), attr)(args)

    run.__name__ = attr
    run.__qualname__ = attr
    return run


_LAZY_HANDLERS = {
    "cmd_init": "of.cli.init_cmd",
    "cmd_new": "of.cli.init_cmd",
    "cmd_checkpoint": "of.cli.ops",
    "cmd_detect": "of.cli.ops",
    "cmd_doctor": "of.cli.ops",
    "cmd_fields": "of.cli.ops",
    "cmd_gc": "of.cli.ops",
    "cmd_learn": "of.cli.ops",
    "cmd_migrate": "of.cli.ops",
    "cmd_pulse": "of.cli.ops",
    "cmd_resume": "of.cli.ops",
    "cmd_retain": "of.cli.ops",
    "cmd_status": "of.cli.ops",
    "cmd_validate": "of.cli.ops",
    "cmd_wave": "of.cli.ops",
    "cmd_worktree": "of.cli.ops",
    "cmd_worktree_add": "of.cli.ops",
    "cmd_worktree_land": "of.cli.ops",
    "cmd_worktree_list": "of.cli.ops",
    "cmd_worktree_remove": "of.cli.ops",
    "cmd_collect": "of.cli.wave",
    "cmd_handoff": "of.cli.wave",
    "cmd_pack": "of.cli.wave",
    "cmd_render": "of.cli.wave",
    "cmd_spawn": "of.cli.wave",
    "cmd_unpack": "of.cli.wave",
    "cmd_integrate": "of.cli.field_cmd",
    "cmd_next_wave": "of.cli.field_cmd",
    "cmd_patch": "of.cli.field_cmd",
    "cmd_phase": "of.cli.field_cmd",
    "cmd_close": "of.cli.spec_cmd",
    "cmd_contrast": "of.cli.spec_cmd",
    "cmd_spec": "of.cli.spec_cmd",
    "cmd_spec_diff": "of.cli.spec_cmd",
    "cmd_issue": "of.cli.issue_cmd",
    "cmd_eval": "of.cli.eval_cmd",
    "cmd_progress": "of.cli.progress_cmd",
    "cmd_stop": "of.cli.progress_cmd",
}
for _handler_name, _handler_module in _LAZY_HANDLERS.items():
    globals()[_handler_name] = _lazy_handler(_handler_module, _handler_name)


def _cmd_models_lazy(args: "argparse.Namespace") -> None:
    """models-only weight (model_discovery + model_enrich) stays off the
    every-invocation import path."""
    from of.model_discovery import cmd_models

    cmd_models(args)


def _agent_band_flags(parser):
    from of.host_ram import AgentBand

    AgentBand.add_flags(parser)


_agent_band_flags._fast_rows = (
    (("--agent-band",), {"dest": "agent_band", "choices": ["1-4", "5-10", "10-50"]}),
    (("--multi-model",), {"dest": "multi_model", "choices": ["yes", "no"]}),
)


_REEXPORT_OWNERS = (
    "of.cli.init_cmd",
    "of.cli.ops",
    "of.cli.wave",
    "of.cli.field_cmd",
    "of.cli.spec_cmd",
    "of.cli.issue_cmd",
    "of.cli.eval_cmd",
    "of.cli.progress_cmd",
    "of.field",
    "of.events",
    "of_adapters",
    "of.host_ram",
)


_SUBMODULES = {
    "ops", "spec_cmd", "field_cmd", "init_cmd", "wave", "issue_cmd", "eval_cmd",
    "progress_cmd",
}


import of.lazyattr as _lazyattr

__getattr__ = _lazyattr.module_getattr(
    __name__, globals(), _REEXPORT_OWNERS, blocked=_SUBMODULES
)


def A(*flags, **kw):
    """One add_argument row: flags plus the exact argparse kwargs."""
    return (flags, kw)


def _collect_with_unverified(args: argparse.Namespace) -> None:
    from of.cli.wave import cmd_collect
    from of.field import print_owned_unverified

    try:
        cmd_collect(args)
    except SystemExit as exc:
        if exc.code not in (0, None, 2):
            raise
        print_owned_unverified(_resolve_find_root()())
        if exc.code not in (0, None):
            raise
        return
    print_owned_unverified(_resolve_find_root()())


def _list_options(parser: argparse.ArgumentParser, items: str) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--all", dest="list_all", action="store_true",
                       help=f"print all {items} (default list is capped)")
    group.add_argument("--cursor", dest="list_cursor", default="",
                       help="continue a capped list from this id")


def _fields_exclusive(parser: argparse.ArgumentParser) -> None:
    exclusive = parser.add_mutually_exclusive_group()
    exclusive.add_argument(
        "--all",
        dest="list_all",
        action="store_true",
        help="print every field (default of fields is capped)",
    )
    exclusive.add_argument(
        "--cursor",
        dest="list_cursor",
        default="",
        help="continue a capped of fields from this id",
    )


def _register_wave(s: argparse.ArgumentParser) -> None:
    wave_sub = s.add_subparsers(dest="wave_cmd", required=True)
    wave_sub.add_parser("list", help="roster of wave dirs; * is live")
    wshow = wave_sub.add_parser(
        "show",
        help="one wave: packets, residuals, live? (default: live wave)",
    )
    wshow.add_argument(
        "wave_n",
        nargs="?",
        type=int,
        help="wave number (default: live state.wave)",
    )


def _register_worktree(s: argparse.ArgumentParser) -> None:
    wt = s.add_subparsers(dest="worktree_cmd", required=True)
    wadd = wt.add_parser("add", help="create a detached worktree outside the project")
    wadd.add_argument("--child-id", required=True)
    wadd.add_argument(
        "--path",
        help="destination outside the project (default: sibling <repo>-of-<child_id>)",
    )
    wland = wt.add_parser(
        "land", help="land/merge commits from child worktree into current branch"
    )
    wland.add_argument("--child-id", required=True)
    wrm = wt.add_parser("remove", help="remove a recorded worktree")
    wrm.add_argument("--child-id", required=True)
    wrm.add_argument(
        "--force",
        action="store_true",
        help="force remove even if worktree has unlanded changes",
    )
    wrm.add_argument(
        "--prune-record",
        action="store_true",
        help="drop the ledger record when the worktree path is already gone "
        "(externally pruned); never deletes files",
    )
    _list_options(wt.add_parser("list", help="list recorded worktrees"), "worktrees")


def _init_new_rows(nested: bool) -> list:
    """`init`/`new` rows in original registration order (help order is contract).

    `init` (not nested) carries the longer --source/--source-file help text
    and takes --force; `new` takes --parent."""
    rows = [
        A("--mission", required=True),
        A("--phase", default="explore", choices=PHASES),
        A("--done-when", action="append"),
        A("--source",
          help="verbatim user brief (lossless SPEC.md)" + ("; do not compress the contract" if not nested else "")),
        A("--source-file",
          help="verbatim brief file or '-'" + ("; copied to SPEC.md then discarded if ingest/prompt.md" if not nested else "")),
    ]
    if not nested:
        rows.append(A("--force", action="store_true"))
    rows += [
        A("--cite", action="append",
          help="pin a linked doc or docs dir into the mother contract (repeatable; kernel hashes it, no hand sha)"),
        A("--chat-capture-file",
          help="compile a conversation export into a pinned capture ('-' reads stdin); clears the chat hold with evidence"),
        A("--origin",
          help=f"stamp ORDER.origin harness (provenance, not spawn pin); one of {ADAPTER_ORDER}; OF_ORIGIN when omitted"),
        A("--session-id",
          help="opaque harness session id (requires --origin or OF_ORIGIN); OF_SESSION_ID when omitted"),
    ]
    if nested:
        rows.append(A(
            "--parent",
            nargs="?",
            const="ACTIVE",
            default=None,
            help=(
                "nest this field as a phase of an existing epic "
                "(ACTIVE when the id is omitted); close returns ACTIVE. "
                "Plain of new stays an unrelated epic"
            ),
        ))
    return rows


_COMMANDS: dict[str, dict] = {
    "init": dict(
        func=cmd_init,
        help="create .orderfield/ORDER.json",
        args=_init_new_rows(nested=False) + [_agent_band_flags],
    ),
    "new": dict(
        func=cmd_new,
        help="open a sibling field without closing the others; --parent nests a phase",
        args=_init_new_rows(nested=True) + [_agent_band_flags],
    ),
    "fields": dict(
        func=cmd_fields,
        help="list sibling fields in this working tree",
        args=[
            A("--json", dest="fields_json", action="store_true",
              help="print one cross-field pack roster JSON object on stdout (dashboard path)"),
            A("--open", dest="open_only", action="store_true",
              help="list only open fields (spec_closed false)"),
            _fields_exclusive,
            A("--use", dest="use_field", metavar="FIELD_ID",
              help="point .orderfield/ACTIVE at this field (read default; leader only)"),
        ],
    ),
    "wave": dict(
        func=cmd_wave,
        help="list or show waves; * marks the live state.wave",
        description=(
            "Read-only multi-wave roster. Live wave is state.wave. "
            "It is not a second ledger. Status and resume stay one-screen "
            "on the live wave."
        ),
        args=[_register_wave],
    ),
    "status": dict(
        func=cmd_status,
        help="show field and caps",
        args=[
            A("--json", dest="status_json", action="store_true",
              help="print one live-status JSON object on stdout (dashboard path)"),
            A("--silence-after", dest="silence_after", metavar="SECONDS",
              help="evidence age threshold (default 300) before the evidence "
                   "line prints SILENT"),
        ],
    ),
    "resume": dict(
        func=cmd_resume,
        help="one-screen continuation brief reconstructed from disk",
        args=[
            A("--json", dest="resume_json", action="store_true",
              help="print the structured next (action, reason_code, targets[].argv, "
                   "inputs_digest) as one JSON object on stdout"),
            A("--silence-after", dest="silence_after", metavar="SECONDS",
              help="evidence age threshold (default 300) before the evidence "
                   "line prints SILENT"),
            A("--brief", action="store_true",
              help="print only the compact next block (no mission or in-flight rows)"),
        ],
    ),
    "pulse": dict(
        func=cmd_pulse,
        help="read-only child activity heuristic (spawn meta + scratch; no repo walk)",
        description=(
            "Read-only activity heuristic. No shared-repo mtimes scan. "
            "Child verdicts use spawn metadata and packet/scratch evidence. "
            "ALIVE requires an open spawn (no ended_at). A settled spawn "
            "without a residual is done_without_residual. Exit 2 on STALE. "
            "--wait polls bounded until no children are in flight or --timeout "
            "expires (exit 2 on timeout while still in flight). It is not a daemon."
        ),
        args=[
            A("--wave", type=int),
            A("--watch", action="store_true",
              help="refresh while children fly; exit when idle (not the product path)"),
            A("--wait", action="store_true",
              help="bounded poll until no children are in flight or --timeout expires"),
            A("--timeout", type=float, default=60.0,
              help="seconds for --wait (positive; default 60; exit 0 idle/settled, 2 timeout)"),
            A("--interval", type=int, default=30, help="seconds between refreshes"),
            A("--stale-min", type=float, default=PULSE_STALE_MINUTES,
              help=f"minutes without newer activity evidence before STALE (default {PULSE_STALE_MINUTES:g})"),
        ],
    ),
    "progress": dict(
        func=cmd_progress,
        help="live state of every requirement and child; --follow until the leader has work",
        description=(
            "Read-only. One row per binding requirement (verified, in progress, "
            "needs proof, unassigned, needs attention) and one per child of the "
            "live wave (running, quiet, hung, reported). --follow has no time "
            "limit: it prints each change and ends when every child ended, or "
            "at once when one needs the leader (exit 2). It is not a daemon."
        ),
        args=[
            A("--json", dest="progress_json", action="store_true",
              help="print one JSON snapshot on stdout"),
            A("--follow", action="store_true",
              help="print changes until every child ends; exit 2 when one needs the leader"),
            A("--until-change", action="store_true",
              help="like --follow, but end as soon as one child ends"),
        ],
    ),
    "stop": dict(
        func=cmd_stop,
        help="end one spawned child by its spawn record (never a name pattern)",
        description=(
            "Signals only the process group that the spawn record proves is "
            "this child (pid, start time, host): SIGTERM, then SIGKILL. The "
            "packet stays packed. Use it, not pkill."
        ),
        args=[
            A("--child-id", required=True),
            A("--reason", help="stored on the spawn record"),
            A("--wave", type=int),
        ],
    ),
    "checkpoint": dict(
        func=cmd_checkpoint,
        help="optional one-screen leader continuation summary",
        args=[A("--summary", required=True)],
    ),
    "detect": dict(
        func=cmd_detect,
        help="list harness CLIs on PATH (present/missing; PATH≠auth)",
        args=[],
    ),
    "models": dict(
        func=_cmd_models_lazy,
        help="query live harness model metadata (no inference or routing)",
        args=[
            A("--adapter", choices=ADAPTER_ORDER, help="omit to inventory every adapter"),
            A("--timeout", type=float, default=15, help="seconds per adapter (default 15; maximum 120)"),
            A("--headroom", action="store_true",
              help="also read quota headroom + roster before fan-out (a probe may spend a turn)"),
            A("--refresh-prices", action="store_true",
              help="opt-in OpenRouter price refresh (cached; failure keeps prior cache)"),
            A("--json", dest="models_json", action="store_true",
              help="print model discovery JSON on stdout"),
        ],
    ),
    "issue": dict(
        func=cmd_issue,
        help="auto-report of kernel defects; never consumer origin",
        description=(
            "Auto-report of Orderfield kernel defects to pedroknigge/orderfield after HITL. "
            "Never file on the consumer origin. It works with no ORDER. "
            "--dry-run prints gh argv and does not post (dry-run is not HITL). "
            "Create requires a TTY yes, or a human "
            ".orderfield/work/scratch/leader/HITL.md (yes) then --confirm. "
            "Bare --confirm on non-TTY/cloud is not HITL. "
            "OF_CHILD cannot submit. --search is a read (no confirm; "
            "empty lists all open; query filters)."
        ),
        args=[
            A("--title", help="issue title (create)"),
            A("--body", help="issue body (create)"),
            A("--body-file",
              help="canonical scratch draft under .orderfield/work/scratch/<child_id>/ "
                   "(leader: ISSUE.md or ISSUE-*.md; child: ISSUE.md or issues/<slug>.md)"),
            A("--label", choices=ISSUE_LABELS, help="bug or enhancement (create)"),
            A("--dry-run", action="store_true", help="print gh argv; do not post (not HITL)"),
            A("--confirm", action="store_true",
              help="after TTY yes or human HITL.md yes; bare flag is not HITL on non-TTY/cloud. Dry-run is not HITL"),
            A("--search", nargs="?", const="", default=None, metavar="QUERY",
              help="list open issues on pedroknigge/orderfield (empty=all; query filters)"),
        ],
    ),
    "doctor": dict(
        func=cmd_doctor,
        help=("local prereqs, ACTIVE/version/pack skew, adapter PATH, "
              "schemas, lock (local-only; --online adds repo metrics)"),
        description=(
            "Kernel-verifiable local checks in one pass: skill VERSION skew, "
            "ACTIVE pointer/stub, stale packs (closed-field historical "
            "is informational), PATH (not auth, credentials, or session authority). "
            "Local-only by default: no repo metrics, no gh, no network. "
            "--online adds the read-only repo block (revert and rewrite counts, "
            "PR data when gh is installed and authenticated). Those counts do not "
            "change ok, WARN, or FAIL."
        ),
        args=[
            A("--online", action="store_true",
              help="also run repo metrics (git counts + gh PR data; network)"),
        ],
    ),
    "retain": dict(
        func=cmd_retain,
        help="show episodic keep/drop/dump plan (read-only, no transcript copy)",
        args=[],
    ),
    "gc": dict(
        func=cmd_gc,
        help="apply episodic retention; audit/drop/keep sibling fields (HITL)",
        description=(
            "Walk every field home. Dump non-risky ephemeral after 7 days "
            "(closed fields immediately). Over tree budget: print audit of "
            "open ORDERs. Never auto-drops an open field. Kernel never prompts. "
            "Closed fields with CLOSE.json archive via --archive-field; "
            "--drop-field refuses that contrast trail without --force --reason."
        ),
        args=[
            A("--dry-run", action="store_true", help="print the plan without deleting (same as of retain)"),
            A("--audit", action="store_true", help="print tree budget + open-field sizes; do not delete"),
            A("--drop-field", metavar="ID",
              help="unlink .orderfield/fields/<id>/ (closed without CLOSE.json, "
                   "or --force --reason if open or if contrast trail exists)"),
            A("--archive-field", metavar="ID",
              help="move a closed field to .orderfield/archive/<id>/ "
                   "(keeps CLOSE.json / SPEC / REQUIREMENTS)"),
            A("--keep-field", metavar="ID",
              help="HITL keep: silence audit nag for this open field (7d or until size doubles)"),
            A("--force", action="store_true",
              help="with --drop-field: allow dropping an open, active, or CLOSE.json field"),
            A("--reason", help="required with --drop-field --force on an open field or contrast trail"),
        ],
    ),
    "learn": dict(
        func=cmd_learn,
        help="this-mission notes (field, default) or durable Orderfield lessons (--protocol)",
        description=(
            "Bare 'of learn TEXT' is field-local (this ORDER; needs of init). "
            "Cross-project memory needs an explicit --protocol, or "
            "--promote ID to copy a field learning into the protocol store "
            "(user cache, OF_LEARNINGS). Every learning carries provenance; "
            "unprovenanced items are skipped on load and never enter a prompt (an audit trail, not authentication). "
            "gc never drops protocol. Packets get a capped protocol list; "
            "it is not SPEC."
        ),
        args=[
            A("text", nargs="?", default="", help="lesson text"),
            A("--protocol", action="store_true",
              help="explicit cross-project memory: how to run a field, not this product"),
            A("--field", action="store_true",
              help="this ORDER only (the default); dropped when the mission no longer applies"),
            A("--promote", metavar="ID",
              help="copy a field learning of this ORDER into the protocol store"),
            A("--list", action="store_true", help="print protocol and field lessons"),
            lambda s: _list_options(s, "learnings"),
            A("--forget", help="delete by id or unique substring"),
            A("--checks", action="store_true",
              help="propose an ordered check when the same residual claim is in two fields; writes nothing"),
            A("--accept", metavar="ID",
              help="write the check from of learn --checks; the repo stays unchanged until this"),
        ],
    ),
    "migrate": dict(
        func=cmd_migrate,
        help="apply versioned artifact migrations (pre-0.4.2 and protocol keys)",
        description=(
            "Rewrite field artifacts onto the current generation. "
            "Does not invent telemetry. Frozen protocol keys: "
            "workspace.writable_by_slaves and .orderfield/SLAVE.md."
        ),
        args=[
            A("--dry-run", action="store_true", help="print the plan without writing"),
            A("--list", action="store_true", help="print the migration catalog without touching the field"),
            A("--field", dest="field_id", help="same as of --field; accepted after migrate"),
        ],
    ),
    "worktree": dict(
        func=cmd_worktree,
        help="opt-in git worktree helper (not a process manager)",
        description=(
            "Create or remove a detached git worktree for a child. "
            "Never starts, stops, or supervises a process. "
            "Do not symlink node_modules or the leader .orderfield."
        ),
        args=[_register_worktree],
    ),
    "validate": dict(
        func=cmd_validate,
        help="validate a contract JSON file",
        args=[
            A("file"),
            A("--kind", default="auto", choices=["auto", "order", "packet", "residual"]),
            A("--packet", help="run the exact of collect gate on FILE (a residual) for this packet"),
        ],
    ),
    "pack": dict(
        func=cmd_pack,
        help="build a slaving packet",
        args=[
            A("--slice", required=True),
            A("--role", required=True, choices=ROLES),
            A("--out"),
            A("--wave", type=int),
            A("--child-id"),
            A("--allow-nested", action="store_true"),
            A("--requires-tool", action="append",
              help=f"tool the slice needs; spawn refuses adapters without it {KNOWN_TOOLS}"),
            A("--seconds", type=int, default=PACK_DEFAULT_SECONDS,
              help="wall-clock estimate in seconds for of status (not tokens, "
                   "not a limit; default 600)"),
            A("--owns-requirement", action="append",
              help="binding requirement id this packet owns (repeatable)"),
            A("--owns-path", action="append",
              help="exclusive product path this packet may write (repeatable; not a file lock)"),
            A("--force", action="store_true",
              help="allow a second implementer that shares one git worktree"),
            A("--force-spawn", action="store_true", help="bypass spawn_blocked after escalate_up"),
            A("--explain", action="store_true",
              help="dry-run slice sizing; print why the pack is oversized; do not write"),
            A("--model-tier", choices=["cheap", "frontier"],
              help="per-packet model tier hint (consent for this pack; not a router)"),
            A("--model", help="passthrough --model NAME for adapters that have the flag"),
            A("--verify-cmd", help="deterministic command kernel runs at collect to attest a receipt"),
            A("--verify-timeout", type=int, default=None,
              help="seconds for --verify-cmd (default 120; not spawn --timeout or budget.seconds)"),
            A("--verify-req", action="append", metavar="ID",
              help="owned requirement the --verify-cmd receipt proves at the contract "
                   "(repeatable; unbound IDs stay unverified; never a PAIR)"),
        ],
    ),
    "unpack": dict(
        func=cmd_unpack,
        help="release a packed child that never reported (the cap counts packets)",
        args=[
            A("--child-id", required=True),
            A("--wave", type=int),
            A("--force", action="store_true", help="release even with nonempty scratch (scratch is kept)"),
        ],
    ),
    "render": dict(
        func=cmd_render,
        help="print the child prompt (CHILD.md contract)",
        args=[
            A("--packet", required=True),
            A("--inline", action="store_true", help="paste CHILD.md instead of referencing it"),
        ],
    ),
    "handoff": dict(
        func=cmd_handoff,
        help="mid-epic field packet, or write a child prompt (--packet)",
        description=(
            "Without --packet: one mid-epic field packet for a human or next "
            "harness (next, in-flight packet paths, pulse). Does not unpack. "
            "With --packet: write the child prompt file (existing path)."
        ),
        args=[
            A("--packet", help="child packet JSON; omit for the mid-epic field packet"),
            A("--json", dest="handoff_json", action="store_true",
              help="print one mid-epic JSON packet on stdout (omit --packet)"),
            A("--inline", action="store_true", help="paste CHILD.md instead of referencing it"),
        ],
    ),
    "spawn": dict(
        func=cmd_spawn,
        help="launch a child via a headless adapter",
        args=[
            A("--packet", required=True),
            A("--adapter", choices=ADAPTER_ORDER),
            A("--dry-run", action="store_true"),
            A("--force-spawn", action="store_true",
              help="bypass spawn_blocked after escalate_up; override a started-only "
                   "spawn only when its recorded pid is not running"),
            A("--reason", help="required with --force-spawn to override a live claim or unwatched scratch"),
            A("--force-tool", action="store_true",
              help="acknowledge and bypass a requires_tool capability mismatch"),
            A("--timeout", type=int, default=None,
              help="hard limit in seconds; omit it to let the child run while it "
                   "shows signs of life"),
            A("--hang-seconds", type=int, default=None,
              help="stop the child after this long with no output, scratch write "
                   "or CPU (default 1800, OF_HANG_SECONDS; 0 only reports)"),
        ],
    ),
    "collect": dict(
        func=_collect_with_unverified,
        help="validate residuals for a wave",
        args=[
            A("--wave", type=int),
            A("--accept-unclaimed", action="append", default=[], metavar="CHILD_ID",
              help="leader owns a residual no spawn record or claim backs (rule=Unclaimed)"),
            A("--revert-out-of-scope", action="store_true",
              help="quarantine out-of-scope product writes to waves/<n>/scope/<child>.quarantine.patch and restore baseline"),
        ],
    ),
    "integrate": dict(
        func=cmd_integrate,
        help="reduce residuals and choose a regime",
        args=[
            A("--wave", type=int),
            A("--apply", action="store_true",
              help="apply verifier/adversary done_when_closed carrying an evidence "
                   "receipt; constraints+/done_when+ escalate_up "
                   "(leader applies with of patch). Owned requirements_failed "
                   "land on every integrate"),
            A("--next-wave", action="store_true"),
            A("--partial", action="store_true",
              help="reduce the residuals that landed; missing children stay in flight"),
            A("--recompute", action="store_true",
              help="replace a report after changed inputs while retaining integration history"),
        ],
    ),
    "phase": dict(
        func=cmd_phase,
        help="change phase (single writer)",
        args=[
            A("phase", choices=PHASES),
            A("--force", action="store_true", help="audited break-glass override of phase transition guards"),
            A("--reason", help="required audit reason with --force"),
        ],
    ),
    "patch": dict(
        func=cmd_patch,
        help="explicit ORDER patch",
        args=[
            A("--from-current", action="store_true",
              help="restore live field files from WAL CURRENT (the RESTORE next after "
                   "LIVE!=CURRENT); tampered bytes are kept under wal/orphans/"),
            A("--mission", help="replace the mission (reopens done_when)"),
            A("--constraints-add", action="append"),
            A("--constraints-rm", action="append",
              help="remove a constraint by exact text, unique substring, or 1-based index"),
            A("--pin-contract", action="append",
              help="pin a shared contract/schema path as read-only for children (repeatable)"),
            A("--unpin-contract", action="append",
              help="unpin a pinned contract path (repeatable; '-' clears all)"),
            A("--harness", help=f"pin the spawn adapter for this field {ADAPTER_ORDER}; '-' clears"),
            A("--evaluator-consent", choices=["yes", "no"],
              help="store ORDER.evaluator_consent for adversary+verifier (start consent; not a close gate)"),
            A("--review-attackers", type=int,
              help="store ORDER.review_attackers: how many cheap-tier "
                   "--role adversary packets beside one verifier judge "
                   "(default 2-3, ceiling 3; not a close gate)"),
            A("--model-hints", choices=["field", "wave", "off"],
              help="consent for per-task model hints (field|wave) or clear (off)"),
            A("--model-tier", choices=["cheap", "frontier"],
              help="field/wave default tier; requires --model-hints or existing consent"),
            A("--model", help="field/wave default --model NAME; requires consent; not a catalog"),
            _agent_band_flags,
            A("--backlog-add", action="append",
              help="append an ordered backlog step (the user's binding order)"),
            A("--backlog-done", action="append", type=int, help="mark backlog step N (1-based) done"),
            A("--backlog-undone", action="append", type=int, help="mark backlog step N (1-based) not done"),
            A("--done-when", action="append",
              help="replace the current phase's criteria (auto-prefixed; reopens the phase)"),
            A("--done-when-mission", action="append",
              help="replace the stable untagged mission criteria (reopens done_when)"),
            A("--notes"),
            A("--done-when-closed", action="store_true"),
            A("--reopen", action="store_true",
              help="reopen the current phase's done_when (inverse of --done-when-closed)"),
            A("--origin",
              help=f"set ORDER.origin harness {ADAPTER_ORDER} (provenance, not spawn pin); '-' clears"),
            A("--session-id",
              help="set origin session_id (requires --origin or an existing ORDER.origin)"),
            A("--quiet", action="store_true", help="print only rev=N"),
            A("--source", help="refused: SPEC.md is immutable; of spec --revise-file PATH"),
            A("--source-file", help="refused: SPEC.md is immutable; of spec --revise-file PATH"),
        ],
    ),
    "next-wave": dict(
        func=cmd_next_wave,
        help="advance an integrated wave, or skip a fully stale wave",
        args=[],
    ),
    "spec": dict(
        func=cmd_spec,
        help="list/add/extract/verify binding requirements (lossless contract coverage)",
        args=[
            A("--add", help="new requirement id (PREFIX-001)"),
            A("--text", help="requirement text (with --add)"),
            A("--text-file", help="requirement text from a file or '-' (stdin; with --add)"),
            A("--paraphrase-ok", action="store_true",
              help="with --add: allow text not verbatim in SPEC or plan_source"),
            A("--why", default="", help="with --paraphrase-ok: reason (required)"),
            A("--non-binding", action="store_true", help="mark --add as advisory, not binding"),
            A("--from-file", help="load requirements list or {requirements:[...]} JSON"),
            A("--extract", action="store_true",
              help="heuristic extract from SPEC.md (does not replace a hand-written list)"),
            A("--verified", action="append",
              help="mark VERIFIED_INTERNAL (repeatable; not enough for a public surface)"),
            A("--verified-internal", action="append",
              help="mark VERIFIED_INTERNAL (unit/component checks)"),
            A("--verified-contract", action="append",
              help="mark VERIFIED_CONTRACT after exercising the public surface"),
            A("--cite", default="",
              help="with --verified-contract: existing file inside the project "
                   "(surface-run log or evidence receipt); its sha is bound into CLOSE.json"),
            A("--run", dest="run_cmd", default="",
              help="with --verified-contract: execute command, emit a kernel-attested "
                   "receipt, and bind it as --cite; of close runs it again, so it must "
                   "work more than once"),
            A("--timeout", dest="run_timeout", type=int, default=None,
              help="with --run: seconds before the command is exit 124 (default 120)"),
            A("--both-sides", action="store_true",
              help="with --verified-contract: pair-shaped requirement had both sides at the surface"),
            A("--bind-all", action="store_true",
              help="with --verified-contract: one --run receipt stamps every listed ID "
                   "(each must still tie to the receipt)"),
            A("--takeover", action="store_true",
              help="with --verified-contract: re-own a failed requirement as leader and record the reason"),
            A("--surface", choices=("contract", "internal"),
              help="with --add, or ID: public surface vs internal-only (reclassify)"),
            A("req_ids", nargs="*", metavar="ID",
              help="requirement IDs to reclassify with --surface (without --add)"),
            A("--failed", action="append", help="mark requirement failed (repeatable)"),
            A("--supersede", action="append",
              help="mark requirement superseded (no longer binding; repeatable)"),
            A("--amend", help="append a new human request to SPEC.md (original stays; dated amendment)"),
            A("--amend-file", help="append a new human request from a file or '-' (stdin)"),
            A("--revise", help="replace SPEC.md (archives previous to spec-log; not a silent rewrite)"),
            A("--revise-file", help="replace SPEC.md from a file or '-' (stdin)"),
            A("--verbose", action="store_true",
              help="after a mutating call also print the per-requirement rows"),
        ],
    ),
    "spec-diff": dict(
        func=cmd_spec_diff,
        help="binding requirements missing from ORDER text or coverage",
        args=[],
    ),
    "contrast": dict(
        func=cmd_contrast,
        help="review gate: one-pager + JSON; exit 2 while CLOSE BLOCKED",
        args=[
            A("--diff", action="store_true",
              help="human narrative of SPEC vs coverage (same facts as spec-diff + "
                   "ContrastReport; not a second ledger; RESOLVED is not CLOSED)"),
            A("--brief", action="store_true",
              help="compact gate/blocking/counts/next without the requirement rows"),
        ],
    ),
    "close": dict(
        func=cmd_close,
        help=("stamp SPEC closed; refused while contrast is OPEN or residual "
              "MISSING (slice done ≠ closed)"),
        args=[
            A("--checklist", action="store_true",
              help="print contrast + residual-empty proof; do not stamp"),
            A("--abandoned", action="store_true",
              help="stamp CLOSE.json verdict ABANDONED without contrast; "
                   "requires --reason; then of gc --archive-field"),
            A("--reason", default="", help="required with --abandoned; stored on CLOSE.json"),
        ],
    ),
    "eval": dict(
        func=cmd_eval,
        help="run recovery eval fixtures; verify the kernel manifest",
        args=[
            A("eval_id", nargs="?",
              help="optional eval id or substring filter (default: all recovery evals)"),
            A("--list", action="store_true", help="list discovered recovery evals"),
            A("--strict", action="store_true", help="exit non-zero when any eval fails"),
            A("--jobs", type=int, default=os.cpu_count() or 2,
              help="parallel recovery evals (default: CPU count)"),
            A("--step-timeout", type=float, default=120.0,
              help="seconds per eval step (default: 120)"),
            A("--kernel", action="store_true",
              help="also verify the kernel unittest eval manifest resolves (the split test modules already run the behavior)"),
        ],
    ),
}


LIFECYCLE_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "start / plan",
        (
            "init",
            "new",
            "fields",
            "spec",
            "spec-diff",
            "phase",
            "patch",
            "status",
            "resume",
            "handoff",
            "checkpoint",
            "learn",
        ),
    ),
    (
        "run / wave",
        (
            "pack",
            "unpack",
            "render",
            "spawn",
            "progress",
            "stop",
            "wave",
            "pulse",
            "collect",
            "integrate",
            "next-wave",
            "worktree",
        ),
    ),
    (
        "close / verify",
        ("contrast", "close", "validate", "eval", "doctor"),
    ),
    (
        "admin",
        ("retain", "gc", "migrate", "detect", "models", "issue"),
    ),
)


def _help_epilog() -> str:
    lines = ["verbs by lifecycle:"]
    grouped = {name for _title, names in LIFECYCLE_GROUPS for name in names}
    for title, names in LIFECYCLE_GROUPS:
        lines.append("")
        lines.append(f"  {title}")
        for name in names:
            spec = _COMMANDS.get(name)
            if spec is not None:
                lines.append(f"    {name:<12} {spec.get('help') or ''}".rstrip())
    missing = [name for name in _COMMANDS if name not in grouped]
    if missing:
        lines.append("")
        lines.append("  other")
        for name in missing:
            spec = _COMMANDS[name]
            lines.append(f"    {name:<12} {spec.get('help') or ''}".rstrip())
    return "\n".join(lines)


_CLIParser: object | None = None


def _clip_parser_class():
    """Build the argparse subclass lazily (argparse/difflib/re off hot paths)."""
    global _CLIParser
    if _CLIParser is not None:
        return _CLIParser
    import argparse
    import difflib
    import re

    class _CLIParserImpl(argparse.ArgumentParser):
        """Argparse with closest-verb suggestions on an unknown choice."""

        def error(self, message: str) -> None:
            match = re.search(r"invalid choice: '([^']+)'", message)
            if match and "choose from" in message:
                bad = match.group(1)
                tail = message.split("choose from", 1)[1]
                choices = re.findall(r"'([^']+)'", tail)
                if choices:
                    close = difflib.get_close_matches(bad, choices, n=1, cutoff=0.0)
                    if close:
                        tip = close[0]
                        arg_match = re.match(r"argument ([^:]+):", message)
                        arg = arg_match.group(1) if arg_match else ""
                        if arg == "wave_cmd":
                            nxt = f"of wave {tip} --help"
                        elif arg == "worktree_cmd":
                            nxt = f"of worktree {tip} --help"
                        else:
                            nxt = f"of {tip} --help"
                        message = (
                            f"{message}; did you mean '{tip}'? next: {nxt}"
                        )
            super().error(message)

    _CLIParser = _CLIParserImpl
    return _CLIParser


def _build_subparser(
    name: str,
    spec: dict,
    sub: "argparse._SubParsersAction",
    *,
    show_in_parent: bool = True,
) -> None:
    kwargs: dict = {"description": spec.get("description")}
    if show_in_parent and spec.get("help"):
        kwargs["help"] = spec.get("help")
    s = sub.add_parser(name, **kwargs)
    for row in spec["args"]:
        if callable(row):
            row(s)
        else:
            flags, kw = row
            s.add_argument(*flags, **kw)
    s.set_defaults(func=spec["func"])


def _new_top_parser():
    import argparse

    parser_cls = _clip_parser_class()
    p = parser_cls(
        prog="of",
        description="Orderfield kernel — order-parameter orchestration (Haken).",
        epilog=_help_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="emit machine-readable event lines on stderr (also OF_JSON=1)",
    )
    p.add_argument(
        "--field",
        dest="field_id",
        help="operate on this field id (ord_…); OF_FIELD when omitted",
    )
    sub = p.add_subparsers(dest="cmd", required=True, metavar="<verb>")
    return p, sub


def build_parser() -> "argparse.ArgumentParser":
    p, sub = _new_top_parser()
    for name, spec in _COMMANDS.items():
        _build_subparser(name, spec, sub, show_in_parent=False)
    _forbid_abbrev(p)
    return p


_COMMAND_PARSERS: dict = {}


def build_command_parser(verb: str) -> "argparse.ArgumentParser":
    """Top parser with only `verb` registered (cached per process)."""
    parser = _COMMAND_PARSERS.get(verb)
    if parser is None:
        p, sub = _new_top_parser()
        _build_subparser(verb, _COMMANDS[verb], sub, show_in_parent=False)
        _forbid_abbrev(p)
        _COMMAND_PARSERS[verb] = p
        parser = p
    return parser


def _selected_verb(argv: list[str]) -> str | None:
    """Simple argv prefix -> one verb; unusual/help/error shapes use full parser."""
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--json":
            i += 1
            continue
        if arg == "--field":
            if i + 1 >= len(argv):
                return None
            i += 2
            continue
        if arg.startswith("--field="):
            i += 1
            continue
        if arg.startswith("-"):
            return None
        return arg if arg in _COMMANDS else None
    return None


class _NeedArgparse(Exception):
    pass


class _FastGroup:
    def __init__(self, owner, gid):
        self.owner = owner
        self.gid = gid

    def add_argument(self, *flags, **kw):
        self.owner._record(flags, kw, self.gid)


class _FastCollector:
    def __init__(self):
        self.rows = []
        self.groups = 0

    def add_argument(self, *flags, **kw):
        self._record(flags, kw, None)

    def _record(self, flags, kw, group):
        self.rows.append((flags, kw, group))

    def add_mutually_exclusive_group(self, *args, **kw):
        self.groups += 1
        return _FastGroup(self, self.groups)

    def add_subparsers(self, *args, **kw):
        raise _NeedArgparse()


class _FastArgs:
    def __init__(self, values):
        self.__dict__.update(values)


def _fast_parse(argv: list[str]):
    """Parse common valid invocations without importing argparse.

    Returns a Namespace-like object, or None so the caller falls back to the
    real parser (help, errors, nested verbs, unusual shapes).
    """
    i = 0
    values = {"json": False, "field_id": None}
    while i < len(argv):
        arg = argv[i]
        if arg == "--json":
            values["json"] = True
            i += 1
            continue
        if arg == "--field":
            if i + 1 >= len(argv):
                return None
            values["field_id"] = argv[i + 1]
            i += 2
            continue
        if arg.startswith("--field="):
            values["field_id"] = arg.split("=", 1)[1]
            i += 1
            continue
        if arg == "--":
            return None
        if arg.startswith("-"):
            return None
        break
    if i >= len(argv):
        return None
    verb = argv[i]
    if verb not in _COMMANDS:
        return None
    values["cmd"] = verb
    values["func"] = _COMMANDS[verb]["func"]
    rest = argv[i + 1 :]
    if any(tok in ("-h", "--help") for tok in rest):
        return None
    rows = []
    try:
        for row in _COMMANDS[verb]["args"]:
            if callable(row):
                fast_rows = getattr(row, "_fast_rows", None)
                if fast_rows is not None:
                    for flags, kw in fast_rows:
                        rows.append((flags, kw, None))
                else:
                    collector = _FastCollector()
                    row(collector)
                    rows.extend(collector.rows)
            else:
                flags, kw = row
                rows.append((flags, kw, None))
    except _NeedArgparse:
        return None
    except Exception:
        return None
    opts = {}
    positional = None
    defs = []
    for flags, kw, group in rows:
        is_opt = bool(flags) and all(str(f).startswith("-") for f in flags)
        action = kw.get("action", "store")
        if is_opt:
            dest = kw.get("dest")
            if dest is None:
                long_flags = [f for f in flags if str(f).startswith("--")]
                dest = (long_flags[0] if long_flags else flags[0]).lstrip("-").replace("-", "_")
            values.setdefault(
                dest, kw.get("default", action == "store_false" if action in ("store_true", "store_false") else None)
            )
            d = {"kind": "opt", "flags": flags, "dest": dest, "kw": kw,
                 "action": action, "group": group, "nargs": kw.get("nargs")}
            defs.append(d)
            for flag in flags:
                if flag in opts:
                    return None
                opts[flag] = d
        else:
            if len(flags) != 1 or positional is not None:
                return None
            name = flags[0]
            nargs = kw.get("nargs")
            default = kw.get("default", [] if nargs == "*" else None)
            if isinstance(default, list):
                default = list(default)
            values.setdefault(name, default)
            d = {"kind": "pos", "dest": name, "kw": kw, "action": action, "nargs": nargs}
            defs.append(d)
            positional = d

    def convert(d, raw):
        conv = d["kw"].get("type")
        if conv is not None:
            try:
                val = conv(raw)
            except Exception:
                raise ValueError(raw)
        else:
            val = raw
        choices = d["kw"].get("choices")
        if choices is not None and val not in choices:
            raise ValueError(raw)
        return val

    pos_tokens = []
    used = set()
    group_used = {}
    j = 0
    try:
        while j < len(rest):
            tok = rest[j]
            if tok == "--":
                return None
            if tok.startswith("-") and tok != "-":
                if tok.startswith("--") and "=" in tok:
                    name, inline = tok.split("=", 1)
                    has_inline = True
                else:
                    name, inline, has_inline = tok, None, False
                d = opts.get(name)
                if d is None:
                    return None
                action = d["action"]
                kw = d["kw"]
                if action in ("store_true", "store_false"):
                    if has_inline:
                        return None
                    values[d["dest"]] = action == "store_true"
                elif d["nargs"] == "?":
                    if has_inline:
                        raw = inline
                    elif j + 1 < len(rest) and not rest[j + 1].startswith("-"):
                        j += 1
                        raw = rest[j]
                    else:
                        raw = kw.get("const")
                        values[d["dest"]] = raw
                        used.add(d["dest"])
                        j += 1
                        continue
                    values[d["dest"]] = convert(d, raw)
                else:
                    if has_inline:
                        raw = inline
                    else:
                        if j + 1 >= len(rest):
                            return None
                        j += 1
                        raw = rest[j]
                    val = convert(d, raw)
                    if action == "append":
                        cur = values.get(d["dest"])
                        if cur is None:
                            cur = []
                        values[d["dest"]] = list(cur) + [val]
                    else:
                        values[d["dest"]] = val
                used.add(d["dest"])
                gid = d.get("group")
                if gid is not None:
                    prev = group_used.get(gid)
                    if prev is not None and prev != d["dest"]:
                        return None
                    group_used[gid] = d["dest"]
            else:
                pos_tokens.append(tok)
            j += 1
        for d in defs:
            if d["kind"] == "opt" and d["kw"].get("required") and d["dest"] not in used:
                return None
        if positional is not None:
            nargs = positional["nargs"]
            if nargs == "*":
                values[positional["dest"]] = [convert(positional, t) for t in pos_tokens]
            elif nargs == "?":
                if len(pos_tokens) > 1:
                    return None
                if pos_tokens:
                    values[positional["dest"]] = convert(positional, pos_tokens[0])
            else:
                if len(pos_tokens) != 1:
                    return None
                values[positional["dest"]] = convert(positional, pos_tokens[0])
        elif pos_tokens:
            return None
    except ValueError:
        return None
    return _FastArgs(values)


def _parse_command_args(argv: list[str]) -> tuple["argparse.ArgumentParser | None", object]:
    fast = _fast_parse(argv)
    if fast is not None:
        return None, fast
    verb = _selected_verb(argv)
    parser = build_parser() if verb is None else build_command_parser(verb)
    return parser, parser.parse_args(argv)


def _forbid_abbrev(parser: "argparse.ArgumentParser") -> None:
    """No prefix matching anywhere: `--constraint` must not silently become
    `--constraints-add`. A flag is spelled in full or argparse refuses it."""
    import argparse

    parser.allow_abbrev = False
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for child in action.choices.values():
                _forbid_abbrev(child)


ERROR_MESSAGE_MAX_CHARS = 400


def _check_restore_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    # Restore is its own act: silently dropping --mission etc. is a lie.
    base, plain = (vars(parser.parse_args(argv)) for argv in (["patch"], ["resume"]))
    mixed = sorted(
        k for k, v in vars(args).items()
        if k in base and k not in plain and k != "from_current" and v != base[k]
    )
    if mixed:
        from of.field import die

        die(f"of patch --from-current takes no other patch flags (got {', '.join(mixed)})")


def _dispatch() -> None:
    from of.wal import begin_read_command, end_read_command

    token = begin_read_command()
    try:
        _dispatch_command()
    finally:
        end_read_command(token)


def _resolve_find_root():
    fn = globals().get("find_root")
    if fn is None:
        from of.field import find_root as fn
    return fn


def _dispatch_command() -> None:
    from of.constants import MUTATING_COMMANDS
    from of.events import set_json_events
    from of.field import (
        FIELD_BIND_COMMANDS,
        field_lock,
        refuse_child_forge,
        require_nonsymlink_kernel_root,
    )
    from of.roster import bind_active_field

    parser, args = _parse_command_args(sys.argv[1:])
    set_json_events(bool(getattr(args, "json", False)))
    read_only = args.cmd == "spec" and not spec_mutating(args)
    if args.cmd in (MUTATING_COMMANDS - {"pack", "unpack"}) and not read_only:
        label = (
            "of patch --from-current"
            if args.cmd == "patch" and getattr(args, "from_current", False)
            else f"of {args.cmd}"
        )
        refuse_child_forge(label)
    root = _resolve_find_root()()
    if args.cmd in FIELD_BIND_COMMANDS:
        bind_active_field(
            root,
            getattr(args, "field_id", None),
            cmd=args.cmd,
            view=read_only,
        )
        if read_only:
            args._view_ready = True
    if args.cmd in ("pack", "unpack"):
        from of.cli.wave import ChildForge

        ChildForge.refuse(root, f"of {args.cmd}")
    if args.cmd == "patch" and getattr(args, "from_current", False):
        # Takes its own lock: the writer tamper refusal is what it repairs.
        _check_restore_options(build_parser(), args)
        from of.cli.field_cmd import patch_from_current

        patch_from_current(root)
        return
    if args.cmd in MUTATING_COMMANDS and not read_only:
        require_nonsymlink_kernel_root(root)
        if args.cmd not in ("init", "new") and not (root / ".orderfield").is_dir():
            # No field here: let the handler refuse ("no ORDER") without
            # creating a stray .orderfield/field.lock first.
            args.func(args)
            return
        command = "init --force" if args.cmd == "init" and args.force else args.cmd
        with field_lock(root, command):
            args.func(args)
    else:
        args.func(args)


def _error_message(exc: BaseException) -> str:
    from pathlib import Path

    from of.redact import redact_text

    text = " ".join(str(exc).split()) or exc.__class__.__name__
    home = str(Path.home())
    if home and home != "/":
        text = text.replace(home, "~")  # no local username / home layout in output
    text = redact_text(text)
    if len(text) > ERROR_MESSAGE_MAX_CHARS:
        text = text[: ERROR_MESSAGE_MAX_CHARS - 1] + "…"
    return text


def report_error(exc: BaseException) -> None:
    """One sanitized line. Plain: stderr 'of: error: <kind>: <message>'.
    --json / OF_JSON=1: the `error` event (docs/events.md) instead."""
    from of.events import emit_event, json_events_enabled

    kind = exc.__class__.__name__
    message = _error_message(exc)
    if json_events_enabled():
        emit_event("error", ok=False, kind=kind, message=message)
    else:
        print(f"of: error: {kind}: {message}", file=sys.stderr)


def main() -> None:
    """Sanitized exception boundary. SystemExit (die, argparse) passes through
    untouched; KeyboardInterrupt exits 130; any other exception exits 1 with one
    line and no traceback unless OF_DEBUG=1."""
    try:
        _dispatch()
    except SystemExit:
        raise
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as exc:  # noqa: BLE001 — this is the boundary
        if os.environ.get("OF_DEBUG") == "1":
            raise
        report_error(exc)
        raise SystemExit(1)
