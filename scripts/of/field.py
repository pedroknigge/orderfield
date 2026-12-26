"""Field I/O: ORDER/state/session, lock, schemas, pulse, migrate, worktree.

SCOPE-GODSPLIT named extractions are complete: WAL/view in of.wal,
learnings in of.learn, retention/gc in of.retain, redaction in of.redact.
This module re-exports public names so callers keep importing of.field.
Bind, lock, and roster talk through FieldWal / FieldLearnings /
FieldRetain. Remaining size is this owner, not a leftover god-module.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import uuid
from contextlib import contextmanager, nullcontext
from pathlib import Path

from of.process_origin import (  # noqa: F401 — kernel re-export surface
    _proc_starttime,
    host_id, parse_lstart, proc_start_epoch,
)
from of.process_origin import proc_pcpu as proc_pcpu  # noqa: F401
from of.errors import die
from of.fs import (  # noqa: F401 — kernel re-export surface
    FieldLockBusy,
    _lock_owner_text,
    _open_lock,
    _symlink_component,
    append_field_text,
    create_private_nofollow,
    dump_bytes,
    flock_acquire,
    flock_release,
    flock_wait,
    require_nonsymlink_kernel_root,
    require_physical_under,
    safe_relative_path,
    verify_no_symlink_under,
    write_field_bytes,
)
from of.events import (  # noqa: F401 — kernel re-export surface
    WARNING_MESSAGE_MAX_CHARS,
    bounded_warning_message,
    emit_event,
    json_events_enabled,
    set_json_events,
    warn_oserror,
)
from of.jsonutil import _read_json_object, json_payload_bytes
from of.wal import (  # noqa: F401 — kernel re-export surface
    FieldWal,
    begin_read_command,
    clear_read_cache,
    dump_json,
    dump_text,
    end_read_command,
    ensure_committed_field_view,
    field_generation,
    field_inflight_bytes,
    field_is_file,
    field_read_bytes,
    field_read_text,
    load_json,
    read_cache_get,
    read_cache_set,
    read_scope_active,
    recover_field_wal,
    try_load_json,
    wal_current_path,
    wal_home,
    wal_staged_items,
)
from of.home import (  # noqa: F401 — kernel re-export surface
    dir_exists,
    FIELD_ID_RE,
    FIELD_SPEC_MD,
    _active_field_home,
    _field_tree_at,
    bound_field_home,
    clear_field_home,
    field_home,
    field_is_open,
    field_lock_path,
    field_rel,
    fields_dir,
    find_root,
    kernel_repo_root,
    of_dir,
    order_path,
    origin_session_id,
    physical_artifact_path,
    physical_field_rel,
    require_field_id,
    requirements_path,
    session_path,
    set_field_home,
    skill_root,
    spec_log_dir,
    spec_path,
    state_path,
    using_field_home,
    wave_dir,
    wave_numbers,
    worktrees_path,
)
from of.spawn_registry import (  # noqa: F401 — kernel re-export surface
    OF_CHILD_ENV,
    _ANCESTRY_UNBOUNDED,
    _MAX_SPAWN_ANCESTORS,
    OF_SPAWN_REGISTRY_ENV,
    _load_spawn_registry_unlocked,
    register_spawned_child,
    spawn_registry_path,
    spawned_child_id,
)
from of.schema import (  # noqa: F401 — kernel re-export surface
    PUBLIC_SCHEMA_FILES,
    SCHEMA_ANNOTATIONS,
    SCHEMA_APPLICATORS,
    SchemaHomeHint,
    _load_public_schema,
    _schema_types,
    require_public_schema,
    schema_unknown_keywords,
    validate_public_schema,
    validate_schema,
)
from of.timeutil import fmt_age, parse_utc, utc_now
from of.constants import (  # noqa: F401 — re-exported kernel names
    FIELD_WRITE_COMMANDS,
    MUTATING_COMMANDS,
    MUTATING_COMMANDS_ORDER,
    PHASES,
    PULSE_QUIET_SECONDS,
    PULSE_STALE_MINUTES,
    ROLES,
)


# The role IS a contract, not a label. Injected into every rendered prompt so
# the leader never has to restate it as a prose constraint.
ROLE_CONTRACTS = {
    "explorer": (
        "explorer is read-only: report file:line facts with evidence; "
        "no edits, no design proposals, no recommendations."
    ),
    "implementer": (
        "implementer edits only inside the slice and the writable workspace; "
        "run the gates the field names before reporting done."
    ),
    "adversary": (
        "adversary tries to break the wave's claims with direct evidence; "
        "it reports the break, it does not fix it."
    ),
    "synthesizer": (
        "synthesizer reduces existing residuals and scratch into one coherent "
        "picture; no new exploration, no edits outside its own scratch."
    ),
    "verifier": (
        "verifier checks SPEC.md against ORDER and against the product's "
        "public surface. Prefer evidence receipts and published artifacts "
        "over implementer narrative. A receipt that fails the deterministic "
        "gate is not green; fall back to the archived original. Do not trust "
        "a summary. Internal unit tests are VERIFIED_INTERNAL, not closed. "
        "If SPEC names a CLI, HTTP API, file format, exit code, or stdout schema, "
        "exercise that surface (separate processes when the contract is a command). "
        "Pair-shaped requirements (same/different, valid/invalid, success/fail) "
        "need both sides. of spec --verified-contract ID [--both-sides]. "
        "Missing or internal-only evidence is threshold, not done."
    ),
}
CHECKPOINT_MAX_CHARS = 2000
CHECKPOINT_MAX_LINES = 24
LIST_DEFAULT_LIMIT = 32  # of learn --list / of worktree list / of fields; --all prints the rest
# Draft 2020-12 keywords validate_schema enforces. Public schemas may
# also carry annotations. A keyword outside both sets is dual-truth.
LEARNING_SOURCE_LEADER = "leader"
LEARNING_SOURCE_CHILD = "child"
LEARNING_SOURCE_UNAUTHENTICATED = "unauthenticated"
PYTHON_FLOOR = (3, 11)  # mirrored literally in scripts/of.py (checked before import)
# Dirs whose mtimes are noise, not evidence of a child working.
PULSE_PRUNE_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".next",
    "dist",
    "build",
    "out",
    "coverage",
    ".turbo",
    ".cache",
    ".pytest_cache",
    "target",
}
SESSION_FORBIDDEN = ".orderfield/session.json"
FIELD_SLAVE_MD = ".orderfield/SLAVE.md"
FIELD_REQUIREMENTS_JSON = ".orderfield/REQUIREMENTS.json"
FIELD_LOCK_WAIT_SECONDS = 10.0
# Source of truth for the CLI field.lock wrapper. Docs must quote this order.
OF_FIELD_STRICT_ENV = "OF_FIELD_STRICT"


def mutating_commands_prose() -> str:
    """Stable lock-set list for architecture / README / principles."""
    return ", ".join(f"`{name}`" for name in MUTATING_COMMANDS_ORDER)
OF_FIELD_ENV = "OF_FIELD"
ROSTER_EXIT = 2
# Commands that resolve a field before running. init/new/fields manage the roster
# themselves; detect/eval/doctor do not need a live ORDER. Doctor is tree-wide
# read-path (one-pass skew) and must not write ACTIVE via --field. validate
# binds so field artifacts are read from CURRENT, not a mixed live cache.
FIELD_BIND_COMMANDS = {
    "resume",
    "status",
    "pulse",
    "progress",
    "stop",
    "checkpoint",
    "pack",
    "unpack",
    "spawn",
    "handoff",
    "render",
    "collect",
    "integrate",
    "phase",
    "patch",
    "next-wave",
    "close",
    "contrast",
    "spec",
    "spec-diff",
    "validate",
    "learn",
    "retain",
    "gc",
    "migrate",
    "worktree",
    "wave",
}
_LEGACY_FIELD_FILES = (
    "ORDER.json",
    "state.json",
    "session.json",
    "SPEC.md",
    "REQUIREMENTS.json",
    "PHASE.md",
    "ingest.md",
    "plan-baseline.json",
)
_LEGACY_FIELD_DIRS = ("waves", "work", "spec-log", "learnings")
# Frozen protocol keys. Terminology migration may map aliases onto these;
# it must not rename them without a versioned migration of its own.
PROTOCOL_WRITABLE_KEY = "writable_by_slaves"
PROTOCOL_SLAVE_MD = FIELD_SLAVE_MD
CURRENT_ARTIFACT_GENERATION = "0.4.2"
_HELD_FIELD_LOCK: Path | None = None
# Per-thread lock tracking; re-entry is for the holding thread only.
_HELD_FIELD_LOCK_LOCAL = threading.local()
_HELD_FIELD_LOCK_GUARD = threading.Lock()
_HELD_FIELD_LOCKS_BY_THREAD: dict[int, Path] = {}


def holds_field_lock(root: Path | None = None) -> bool:
    """True iff the current thread holds the field lock (for root, if given)."""
    held = getattr(_HELD_FIELD_LOCK_LOCAL, "path", None)
    if held is None:
        return False
    if root is None:
        return True
    return held == field_lock_path(root.resolve())


def _set_held_field_lock(path: Path | None) -> None:
    global _HELD_FIELD_LOCK
    tid = threading.get_ident()
    _HELD_FIELD_LOCK_LOCAL.path = path
    with _HELD_FIELD_LOCK_GUARD:
        if path is None:
            _HELD_FIELD_LOCKS_BY_THREAD.pop(tid, None)
        else:
            _HELD_FIELD_LOCKS_BY_THREAD[tid] = path
        _HELD_FIELD_LOCK = next(iter(_HELD_FIELD_LOCKS_BY_THREAD.values()), None)














class ActiveField:
    """Tree-level pointer at `.orderfield/ACTIVE`. Not a field-home WAL file."""

    FILENAME = "ACTIVE"

    @staticmethod
    def path(root: Path | None = None) -> Path:
        return of_dir(root) / ActiveField.FILENAME

    @staticmethod
    def read(root: Path | None = None) -> str | None:
        path = ActiveField.path(root)
        try:
            text = path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            return None
        if not FIELD_ID_RE.match(text):
            return None
        return text

    @staticmethod
    def write(root: Path, field_id: str) -> None:
        fid = require_field_id(field_id)
        dump_bytes(ActiveField.path(root), (fid + "\n").encode("utf-8"), durable=True)

    @staticmethod
    def release_closed(root: Path, field_id: str) -> None:
        """Drop ACTIVE when it names a just-closed field. Prefer one open sibling."""
        fid = str(field_id or "").strip()
        if not fid or ActiveField.read(root) != fid:
            return
        try:
            ActiveField.path(root).unlink()
        except OSError:
            pass
        opens = [
            hid
            for hid, _home, order in list_field_homes(root)
            if hid != fid and field_is_open(order)
        ]
        if len(opens) == 1:
            ActiveField.write(root, opens[0])


    @staticmethod
    def fallback_note(root: Path, closed_id: str) -> str | None:
        """Leader-directed note when close leaves ACTIVE on another open field.

        Dogfood: after `of close`, ACTIVE silently fell back to a stale open
        field. Name it, its age and mission, and the leader's ask.
        """
        import time as _time

        opens = [
            (hid, home, order)
            for hid, home, order in list_field_homes(root)
            if hid != closed_id and field_is_open(order)
        ]
        if not opens:
            return None
        pointed = ActiveField.read(root)

        def age(home: Path) -> str:
            try:
                secs = max(0.0, _time.time() - (home / "ORDER.json").stat().st_mtime)
            except OSError:
                return "age unknown"
            days = int(secs // 86400)
            return f"{days}d old" if days else f"{int(secs // 3600)}h old"

        if pointed and any(hid == pointed for hid, _h, _o in opens):
            _hid, home, order = next(x for x in opens if x[0] == pointed)
            mission = str(order.get("mission") or "").replace("\n", " ")[:60]
            return (
                f"active      fell back to open field {pointed} ({age(home)}; "
                f"{mission!r}). Leader: ask the user whether to continue it. "
                f"Close it with of close --field {pointed}. Archive with "
                f"of close --field {pointed} --abandoned --reason TEXT then "
                f"of gc --archive-field {pointed}. Do not work in it silently."
            )
        if len(opens) >= 2:
            ids = ", ".join(f"{hid} ({age(home)})" for hid, home, _o in opens[:6])
            return (
                f"active      unset; {len(opens)} open fields remain: {ids}. "
                "Leader: ask the user which to continue. Close or archive "
                "stale ones with --abandoned and of gc --archive-field"
            )
        return None



class RootStub:
    """Leftover `.orderfield/ORDER.json` once `fields/<id>/` exists.

    Legacy single-field layout (no nested homes) stays valid. A leftover
    root ORDER next to nested homes is not a live field: auto-bind ignores
    it, `--field` of its id dies, `of migrate` archives it. Never a silent
    delete. Doctor already names this as `stub SKEW` (0.7.25).
    """

    FILENAME = "ORDER.json"
    ARCHIVE_SUFFIX = ".stub"
    LABEL = "root_stub"
    KIND_ABSENT = "absent"
    KIND_LEGACY = "legacy"
    KIND_STALE = "stale"
    KIND_AMBIGUOUS = "ambiguous"

    @staticmethod
    def migrate_hint(root: Path | None = None) -> str:
        """A migrate command that actually runs.

        The stub id itself is refused by `--field`, so the hint must name a
        live home (prefer an open one): migrate archives the leftover stub
        as a tree-level action. No live homes: plain `of migrate`.
        """
        try:
            homes = list_field_homes(root)
        except Exception:
            homes = []
        # A partial home (dir without ORDER.json) is not a live field; naming
        # it in the hint makes `of migrate --field <id>` die "unknown field"
        # (dogfood #455 F7). Only homes with an ORDER qualify.
        valid = [
            (fid, order)
            for fid, _home, order in homes
            if isinstance(order, dict) and order.get("id")
        ]
        pick = ""
        for fid, order in valid:
            try:
                is_open = field_is_open(order)
            except Exception:
                is_open = False
            if is_open:
                pick = str(fid)
                break
        if not pick and valid:
            pick = str(valid[0][0])
        if pick:
            return f"of migrate --field {pick}"
        return "of migrate"

    @staticmethod
    def path(root: Path | None = None) -> Path:
        return of_dir(root) / RootStub.FILENAME

    @staticmethod
    def nested_homes(
        root: Path | None = None,
    ) -> list[tuple[str, Path, dict[str, Any]]]:
        root = root or find_root()
        fields = fields_dir(root)
        out: list[tuple[str, Path, dict[str, Any]]] = []
        if not fields.is_dir():
            return out
        try:
            children = sorted(fields.iterdir(), key=lambda p: p.name)
        except OSError:
            return out
        for child in children:
            if child.is_symlink() or not child.is_dir():
                continue
            order_file = child / "ORDER.json"
            if order_file.is_file():
                data = _read_json_object(order_file) or {}
            else:
                # A committed field can outlive its materialized ORDER cache.
                with using_field_home(child):
                    data = FieldWal.committed_order(root)
                if not data:
                    continue
            # ORDER.json is child-writable and its id flows into archive/drop
            # paths (gc). Trust it only when canonical; else use the
            # leader-created directory name, which is the real field id.
            raw = str(data.get("id") or "")
            fid = raw if FIELD_ID_RE.match(raw) else child.name
            out.append((fid, child, data))
        return out

    @staticmethod
    def inspect(root: Path | None = None) -> dict[str, Any]:
        root = root or find_root()
        stub = RootStub.path(root)
        nested = RootStub.nested_homes(root)
        if not stub.is_file():
            return {"kind": RootStub.KIND_ABSENT, "path": stub, "field_id": None}
        data = _read_json_object(stub) or {}
        fid = str(data.get("id") or "").strip() or None
        if not nested:
            return {"kind": RootStub.KIND_LEGACY, "path": stub, "field_id": fid}
        nested_ids = {nid for nid, _home, _order in nested}
        if fid and fid in nested_ids:
            return {"kind": RootStub.KIND_STALE, "path": stub, "field_id": fid}
        return {"kind": RootStub.KIND_AMBIGUOUS, "path": stub, "field_id": fid}

    @staticmethod
    def leftover_path(root: Path | None = None) -> Path | None:
        info = RootStub.inspect(root)
        if info["kind"] in {RootStub.KIND_STALE, RootStub.KIND_AMBIGUOUS}:
            return info["path"]
        return None

    @staticmethod
    def format_line(root: Path | None = None, *, key_width: int = 12) -> str | None:
        info = RootStub.inspect(root)
        if info["kind"] not in {RootStub.KIND_STALE, RootStub.KIND_AMBIGUOUS}:
            return None
        rel = field_rel(root or find_root(), info["path"])
        return (
            f"{RootStub.LABEL.ljust(key_width)}{info['kind']:<10} {rel}  "
            f"({RootStub.migrate_hint(root)})"
        )

    @staticmethod
    def emit(root: Path | None = None, *, key_width: int = 12) -> None:
        line = RootStub.format_line(root, key_width=key_width)
        if line:
            print(line)

    @staticmethod
    def refuse_field(root: Path, field_id: str) -> None:
        """Refuse `--field` / OF_FIELD when it names a leftover stub id.

        A stale same-id leftover shares the nested field's id — bind the
        nested home. Only a different-id leftover is not a live field.
        """
        info = RootStub.inspect(root)
        if (
            info["kind"] == RootStub.KIND_AMBIGUOUS
            and info.get("field_id")
            and info["field_id"] == field_id
        ):
            die(
                f"root stub {field_id} is not a live field; "
                f"{RootStub.migrate_hint(root)} archives it",
                kind="root-stub",
            )

    @staticmethod
    def archive_dest(root: Path) -> Path:
        dest = of_dir(root) / (RootStub.FILENAME + RootStub.ARCHIVE_SUFFIX)
        if not dest.exists():
            return dest
        stamp = utc_now().replace(":", "").replace("-", "")
        return dest.with_name(dest.name + "." + stamp)

    @staticmethod
    def plan(root: Path) -> dict[str, Any] | None:
        info = RootStub.inspect(root)
        if info["kind"] not in {RootStub.KIND_STALE, RootStub.KIND_AMBIGUOUS}:
            return None
        dest = RootStub.archive_dest(root)
        return {
            "id": "root-stub-archive",
            "kind": "root-stub",
            "path": info["path"],
            "dest": dest,
            "data": {},
            "notes": [
                f"archive leftover root ORDER.json to {field_rel(root, dest)}; "
                "nested fields stay authority (not a silent delete)"
            ],
        }

    @staticmethod
    def apply(action: dict[str, Any]) -> None:
        import shutil
        src = Path(action["path"])
        dest = Path(action["dest"])
        if dest.exists():
            stamp = utc_now().replace(":", "").replace("-", "")
            dest = dest.with_name(dest.name + "." + stamp)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))








def _activate_field_home(
    root: Path,
    home: Path,
    cmd: str = "",
    fid: str = "",
    by: str = "",
    *,
    view: bool = False,
) -> Path:
    # View commands read CURRENT generation files, not a mixed live cache.
    set_field_home(home)
    if cmd in FieldWal.VIEW_COMMANDS or view:
        FieldWal.read_current.set(True)
        FieldWal.ensure_view(root)
    # Which field a write lands on matters once the tree holds 2+ fields;
    # single-field stderr stays one clean line (error-boundary contract).
    if cmd in MUTATING_COMMANDS and fid and len(list_field_homes(root)) > 1:
        if json_events_enabled():
            emit_event("bind", field=fid, bound_by=by)
        else:
            print(f"field={fid} bound_by={by}", file=sys.stderr)
    return home


def list_field_homes(root: Path | None = None) -> list[tuple[str, Path, dict[str, Any]]]:
    """Return (id, home, order-dict) for every live field.

    Nested `fields/<id>/` homes win. A leftover top-level ORDER.json is
    not a live field once nested homes exist (`RootStub`). Legacy
    `.orderfield/ORDER.json` still counts when it is the only home.
    """
    root = root or find_root()
    cache_key: Any = None
    if read_scope_active():
        cache_key = ("list_field_homes", str(root))
        cached = read_cache_get(cache_key)
        if cached is not None:
            return list(cached)
    of = of_dir(root)
    out = list(RootStub.nested_homes(root))
    seen = {fid for fid, _home, _order in out}
    if not out:
        legacy = of / "ORDER.json"
        if legacy.is_file():
            data = _read_json_object(legacy) or {}
            fid = str(data.get("id") or "legacy")
            if fid not in seen:
                out.append((fid, of, data))
    if cache_key is not None:
        read_cache_set(cache_key, tuple(out))
    return out


class NestedField:
    """Phase-of-epic nesting on existing sibling homes.

    Flat `.orderfield/fields/<id>/` plus optional `ORDER.parent`. Plain
    `of new` stays an unrelated epic. `of new --parent` stamps the bound
    field. `of close` returns `.orderfield/ACTIVE` to that parent.
    Not a bot org, not `of merge`, not a second ORDER kind.
    """

    KEY = "parent"
    ACTIVE_TOKEN = "ACTIVE"

    @staticmethod
    def id_of(order: dict[str, Any]) -> str:
        raw = str(order.get(NestedField.KEY) or "").strip()
        return raw if FIELD_ID_RE.match(raw) else ""

    @staticmethod
    def format_line(order: dict[str, Any], *, key_width: int = 12) -> str | None:
        pid = NestedField.id_of(order)
        if not pid:
            return None
        return f"{'parent'.ljust(key_width)}{pid}"

    @staticmethod
    def format_return_line(parent_id: str, *, key_width: int = 12) -> str:
        return f"{'return'.ljust(key_width)}--field {parent_id}"

    @staticmethod
    def new_note(parent_id: str) -> str:
        return (
            f"note          nested field (phase of {parent_id}). "
            "close returns ACTIVE to parent; not of merge"
        )

    @staticmethod
    def lookup(
        root: Path, field_id: str
    ) -> tuple[str, Path, dict[str, Any]] | None:
        for fid, home, order in list_field_homes(root):
            if fid == field_id:
                return fid, home, order
        return None

    @staticmethod
    def resolve(root: Path, requested: str | None) -> str:
        token = (requested or "").strip()
        if not token or token == NestedField.ACTIVE_TOKEN:
            pointed = ActiveField.read(root)
            if pointed:
                token = pointed
            else:
                opens = [
                    fid
                    for fid, _home, order in list_field_homes(root)
                    if field_is_open(order)
                ]
                if len(opens) == 1:
                    token = opens[0]
                else:
                    die(
                        "of new --parent needs ACTIVE or --parent <id> "
                        "(open epic)"
                    )
        fid = require_field_id(token)
        hit = NestedField.lookup(root, fid)
        if hit is None:
            die(f"parent {fid} is not a live field")
        _fid, _home, order = hit
        if not field_is_open(order):
            die(f"parent {fid} is closed; of new --parent needs an open epic")
        return fid

    @staticmethod
    def stamp(order: dict[str, Any], parent_id: str) -> None:
        pid = require_field_id(parent_id)
        if pid == str(order.get("id") or ""):
            die("parent cannot be this field")
        order[NestedField.KEY] = pid

    @staticmethod
    def return_active(root: Path, order: dict[str, Any]) -> str | None:
        """Rewrite ACTIVE after close. Parent if live; else release this field."""
        pid = NestedField.id_of(order)
        if pid and NestedField.lookup(root, pid) is not None:
            ActiveField.write(root, pid)
            return pid
        ActiveField.release_closed(root, str(order.get("id") or ""))
        return None


def promote_legacy_layout(root: Path) -> Path | None:
    """Move a top-level ORDER.json field into `.orderfield/fields/<id>/`.

    Returns the new home, or None if there was no legacy ORDER.json.
    """
    import shutil
    of = of_dir(root)
    legacy = of / "ORDER.json"
    if not legacy.is_file():
        return None
    data = _read_json_object(legacy) or {}
    fid = str(data.get("id") or "").strip()
    if not FIELD_ID_RE.match(fid):
        fid = f"ord_{uuid.uuid4().hex[:8]}"
        if isinstance(data, dict) and data.get("id") != fid:
            data = dict(data)
            data["id"] = fid
            dump_json(legacy, data)
    dest = fields_dir(root) / fid
    if RootStub.nested_homes(root):
        dest_order = dest / "ORDER.json"
        dest_data = _read_json_object(dest_order) if dest_order.is_file() else None
        dest_id = str((dest_data or {}).get("id") or "").strip()
        if dest_order.is_file() and dest_id == fid:
            # Leftover top-level ORDER.json after an already-promoted sibling
            # field. Do not merge into dest (would clobber the live field).
            print(
                f"stale-legacy {legacy.relative_to(root)} "
                f"(already {dest.relative_to(root)})"
            )
            return None
        if data.get("spec_closed"):
            # A closed pre-fields ORDER is history, not a live field: archive
            # it once (rename, never delete) instead of printing
            # `root_stub ambiguous` on every of new.
            action = RootStub.plan(root)
            if action is not None:
                RootStub.apply(action)
                print(
                    f"{RootStub.LABEL.ljust(12)}archived closed leftover "
                    f"{field_rel(root, legacy)} -> "
                    f"{field_rel(root, Path(action['dest']))} (not a live field)"
                )
                return None
        line = RootStub.format_line(root)
        if line:
            print(line)
            print(
                f"{'why'.ljust(12)}an open pre-fields ORDER.json (id {fid}) sits "
                "next to fields/; it is not bound and not deleted. Leader: ask "
                f"the user whether it is still live; if not, "
                f"{RootStub.migrate_hint(root)} archives it"
            )
        return None
    if dest.exists():
        die(f"cannot promote legacy field: {dest} already exists")
    dest.mkdir(parents=True, exist_ok=True)
    for name in _LEGACY_FIELD_FILES:
        src = of / name
        if src.exists() and src.resolve() != (dest / name).resolve():
            shutil.move(str(src), str(dest / name))
    for name in _LEGACY_FIELD_DIRS:
        src = of / name
        if src.is_dir() and src.resolve() != (dest / name).resolve():
            shutil.move(str(src), str(dest / name))
    try:
        extras = list(of.glob("waves-archived-*"))
    except OSError:
        extras = []
    for src in extras:
        shutil.move(str(src), str(dest / src.name))
    print(f"promoted     {dest.relative_to(root)}")
    return dest

def persist_learning_source() -> str:
    """Who may be stamped on a new learning.

    A process started with OF_CHILD is `child`. Missing OF_CHILD is not
    leader proof (LEARN-002); persist unauthenticated, never leader.
    """
    if spawned_child_id():
        return LEARNING_SOURCE_CHILD
    return LEARNING_SOURCE_UNAUTHENTICATED


_CHILD_FORGE_OK_KEY = ("child_forge_ok",)


def _child_forge_verified() -> bool:
    return bool(read_scope_active() and read_cache_get(_CHILD_FORGE_OK_KEY, False))


def _mark_child_forge_verified() -> None:
    if read_scope_active():
        read_cache_set(_CHILD_FORGE_OK_KEY, True)


def refuse_child_forge(action: str) -> None:
    """Leader-only verbs. OF_CHILD or OF_HANDOFF_CHILD cannot forge protocol or ORDER."""
    if _child_forge_verified():
        return
    cid = spawned_child_id()
    if cid:
        label = action if action.startswith("of ") else f"of learn {action}"
        die(
            f"{label} refused while {OF_CHILD_ENV}={cid} (leader-only)",
            kind="child-forge",
        )
    handoff = (os.environ.get("OF_HANDOFF_CHILD") or "").strip()
    if handoff:
        label = action if action.startswith("of ") else f"of learn {action}"
        die(
            f"{label} refused while OF_HANDOFF_CHILD={handoff} (leader-only)",
            kind="child-forge",
        )
    _mark_child_forge_verified()


















# Byte-range offset for the Windows lock. Past any owner payload so
# _lock_owner_text() can still read the file from another process, which
# LockFile would refuse if the lock covered the bytes holding the JSON.

# Contention on MSVC _locking with LK_NBLCK surfaces as EACCES; the deadlock
# codes are the documented siblings. Anything else (EBADF, EINVAL) is a real
# error, not a held lock, and must not be reported as a wait timeout.
















@contextmanager
def field_lock(
    root: Path,
    command: str,
    wait_seconds: float | None = None,
    *,
    generation: bool = True,
) -> Any:
    """Serialize a field mutation; flock releases automatically after owner death.

    generation=False holds the flock without opening a WAL generation, so
    writes go straight to live disk. Only for commands that span several
    field homes in one process (gc): one home-relative generation cannot
    stage N homes without their relative keys colliding.
    """
    require_nonsymlink_kernel_root(root)
    path = field_lock_path(root.resolve())
    if getattr(_HELD_FIELD_LOCK_LOCAL, "path", None) == path:
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if wait_seconds is None:
        raw_timeout = os.environ.get("OF_FIELD_LOCK_WAIT_SECONDS")
        try:
            timeout = (
                FIELD_LOCK_WAIT_SECONDS
                if raw_timeout is None
                else max(0.0, float(raw_timeout))
            )
        except ValueError:
            die("OF_FIELD_LOCK_WAIT_SECONDS must be a nonnegative number")
    else:
        timeout = max(0.0, wait_seconds)
    try:
        handle = _open_lock(path)
    except OSError as exc:
        die(f"cannot open field lock {path}: {exc}")
    try:
        try:
            flock_wait(handle, timeout, 0.05)
        except BlockingIOError:
            if timeout <= 0:
                raise FieldLockBusy(str(path))
            die(
                f"field lock wait exceeded {timeout:g}s ({_lock_owner_text(handle)}); "
                "a dead owner is recovered automatically by the OS"
            )
        owner = {
            "pid": os.getpid(),
            "command": command,
            "acquired_at": utc_now(),
        }
        handle.seek(0)
        handle.truncate()
        json.dump(owner, handle, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
        _set_held_field_lock(path)
        try:
            if command == "init --force":
                command = "init"
            if command == "worktree":
                # The registry is outside the snapshot. Only serialize its Git
                # operation and read/modify/write against other tree writers.
                yield
                return
            FieldWal.recover(root)
            # Mutating lock holders rematerialize CURRENT onto live before
            # inherit. migrate plans from live bytes; CURRENT overwrite
            # would hide them. spec --revise-file must see the live brief;
            # pack/close still refuse a silent SPEC rewrite before inherit.
            # learn: a session.json-only writer; its generation must not
            # inherit a live tamper, so it runs the writer prelude too.
            if (command in MUTATING_COMMANDS and command != "migrate") or command == "learn":
                if command != "spec":
                    FieldWal.refuse_live_spec_tamper(root)
                    FieldWal.refuse_live_order_tamper(root)
                FieldWal.materialize_current(root, overwrite=True, verified=True)
                if command not in ("init", "new"):
                    SpawnRecord.settle_orphans(root)
            elif command in ("spawn", "handoff"):
                # spawn/handoff write snapshot paths only under this lock,
                # so they re-copy CURRENT like any writer. A planted or
                # rewritten packet is refused first: the caller already
                # read it and would run it. RESTORE is the leader's act.
                FieldWal.refuse_live_spec_tamper(root)
                FieldWal.refuse_live_order_tamper(root)
                planted = [rel for rel in refused_drift(root) if "/packets/" in rel]
                if planted:
                    die(
                        "LIVE!=CURRENT " + ", ".join(planted[:5]) + f"; of {command} "
                        "refuses a packet WAL CURRENT does not hold. RESTORE: of "
                        "patch --from-current (quarantines it under wal/orphans/)"
                    )
                FieldWal.materialize_current(root, overwrite=True, verified=True)
            with FieldWal.generation(root) if generation else nullcontext():
                yield
        finally:
            _set_held_field_lock(None)
            handle.seek(0)
            handle.truncate()
            handle.flush()
            os.fsync(handle.fileno())
            flock_release(handle)
    finally:
        handle.close()












def default_order(mission: str, phase: str) -> dict[str, Any]:
    from of.regime import DoneWhenLint

    return {
        "v": 1,
        "id": f"ord_{uuid.uuid4().hex[:8]}",
        "rev": 1,
        "mission": mission,
        "phase": phase,
        "done_when": [DoneWhenLint.DEFAULT],
        "constraints": ["slaves do not mutate ORDER", "one phase at a time"],
        "workspace": {
            "readable": [
                ".orderfield/ORDER.json",
                FIELD_SPEC_MD,
                FIELD_REQUIREMENTS_JSON,
                ".",
            ],
            "writable_by_slaves": [".orderfield/work/scratch/"],
            "forbidden": [
                ".orderfield/ORDER.json",
                ".orderfield/state.json",
                SESSION_FORBIDDEN,
            ],
        },
        "thresholds": {
            "tool_failures": 2,
            "divergence": 0.4,
            "novelty": True,
        },
        "caps": {
            "max_children": 4,
            "max_depth": 2,
        },
        "enabled_regimes": [
            "escalate_up",
            "scale_out",
            "human",
            "hold",
            "phase",
        ],
        "done_when_closed": False,
        "notes": "",
    }


ORIGIN_ENV = "OF_ORIGIN"
SESSION_ID_ENV = "OF_SESSION_ID"


def format_origin_line(order: dict[str, Any]) -> str | None:
    """One resume/status line. None when origin is missing (zero cost)."""
    origin = order.get("origin")
    if not isinstance(origin, dict):
        return None
    harness = str(origin.get("harness") or "").strip()
    if not harness:
        return None
    session_id = str(origin.get("session_id") or "").strip()
    if session_id:
        return f"origin        {harness} {session_id}"
    return f"origin        {harness}"


def apply_origin_stamp(
    order: dict[str, Any],
    harness: str,
    session_id: str | None,
) -> None:
    stamp: dict[str, Any] = {
        "harness": harness,
        "recorded_at": utc_now(),
    }
    if session_id:
        stamp["session_id"] = session_id
    order["origin"] = stamp


def _stripped_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def resolve_init_origin(
    origin_flag: str | None,
    session_id_flag: str | None,
) -> tuple[str | None, str | None]:
    """Flag wins over OF_ORIGIN / OF_SESSION_ID. Does not guess from PATH."""
    from of_adapters import ADAPTER_ORDER

    origin = _stripped_or_none(
        origin_flag if origin_flag is not None else os.environ.get(ORIGIN_ENV)
    )
    session_id = _stripped_or_none(
        session_id_flag
        if session_id_flag is not None
        else os.environ.get(SESSION_ID_ENV)
    )
    if session_id and not origin:
        die("--session-id requires --origin or OF_ORIGIN")
    if origin is None:
        return None, None
    name = origin.lower()
    if name not in ADAPTER_ORDER:
        die(f"--origin must be one of {ADAPTER_ORDER}")
    return name, session_id


def patch_origin(
    order: dict[str, Any],
    origin_flag: str | None,
    session_id_flag: str | None,
) -> bool:
    """Apply of patch --origin / --session-id. Env is init-only."""
    from of_adapters import ADAPTER_ORDER

    if origin_flag is None and session_id_flag is None:
        return False
    session_id = _stripped_or_none(session_id_flag)
    if origin_flag is None:
        existing = order.get("origin")
        if not isinstance(existing, dict) or not str(
            existing.get("harness") or ""
        ).strip():
            die("--session-id requires --origin or an existing ORDER.origin")
        if not session_id:
            die("--session-id must be nonempty (omit the key when unknown)")
        apply_origin_stamp(
            order, str(existing["harness"]).strip().lower(), session_id
        )
        return True
    value = str(origin_flag).strip().lower()
    if value in ("-", "none"):
        if session_id_flag is not None:
            die("--session-id cannot be combined with --origin -")
        if "origin" in order:
            del order["origin"]
            return True
        return False
    if value not in ADAPTER_ORDER:
        die(f"--origin must be one of {ADAPTER_ORDER} (or '-' to clear)")
    apply_origin_stamp(order, value, session_id)
    return True


def default_state() -> dict[str, Any]:
    return {
        "wave": 1,
        "last_regime": None,
        "spawn_blocked": False,
        "blocked_at_order_rev": None,
        "mission_change_streak": 0,
        "mission_streak_waves": [],
        "integration_history": [],
        "phase_overrides": [],
        "updated_at": utc_now(),
    }


def validate_order(order: dict[str, Any]) -> list[str]:
    return validate_public_schema(order, "order.schema.json", "ORDER")


def validate_state(state: dict[str, Any]) -> list[str]:
    return validate_public_schema(state, "state.schema.json", "state")


def validate_wave_report(report: dict[str, Any]) -> list[str]:
    return validate_public_schema(
        report, "wave-report.schema.json", "wave report"
    )


def artifact_generation(kind: str, data: dict[str, Any]) -> str:
    """Classify an artifact as pre-0.4.2 or current. Detection, not telemetry."""
    from of.pack import PACKET_IDENTITY_FIELDS, packet_has_identity
    if kind == "packet":
        return CURRENT_ARTIFACT_GENERATION if packet_has_identity(data) else "pre-0.4.2"
    if kind == "state":
        if "integration_history" in data and "phase_overrides" in data:
            return CURRENT_ARTIFACT_GENERATION
        return "pre-0.4.2"
    if kind == "wave-report":
        if isinstance(data.get("integration"), dict):
            return CURRENT_ARTIFACT_GENERATION
        return "pre-0.4.2"
    if kind == "residual":
        if all(key in data for key in PACKET_IDENTITY_FIELDS):
            return CURRENT_ARTIFACT_GENERATION
        return "pre-0.4.2"
    return CURRENT_ARTIFACT_GENERATION






def load_worktrees(root: Path) -> dict[str, Any]:
    path = worktrees_path(root)
    data = _read_json_object(path)
    if not isinstance(data, dict) or not isinstance(data.get("trees"), dict):
        return {"trees": {}}
    return data


def save_worktrees(root: Path, data: dict[str, Any]) -> None:
    dump_json(worktrees_path(root), data)


def default_worktree_path(root: Path, child_id: str) -> Path:
    return root.parent / f"{root.name}-of-{child_id}"


def require_git() -> str:
    import shutil
    bin_ = shutil.which("git")
    if not bin_:
        die("git is not on PATH; of worktree is an opt-in helper, not a process manager")
    return bin_


# Repository config and hooks are child-writable (shared .git); leader-side git
# must never run them. Applied to every kernel git invocation.
GIT_HARDEN = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")


def run_git(root: Path, *git_args: str) -> subprocess.CompletedProcess[str]:
    import subprocess
    bin_ = require_git()
    return subprocess.run(
        [bin_, "-C", str(root), *GIT_HARDEN, *git_args],
        capture_output=True,
        text=True,
    )


def git_repo_root(root: Path) -> Path | None:
    proc = run_git(root, "rev-parse", "--show-toplevel")
    if proc.returncode != 0:
        return None
    text = (proc.stdout or "").strip()
    return Path(text) if text else None


def worktree_path_inside_project(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


WORKTREE_CLUTTER = frozenset({
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".coverage", ".DS_Store",
})


def is_clutter(rel: str) -> bool:
    """A file that a run leaves behind, not a product file."""
    return bool(WORKTREE_CLUTTER & set(Path(rel).parts))


def worktree_unlanded(dest: Path, recorded: dict[str, Any]) -> bool:
    """The worktree holds work that the field checkout does not have.

    ``head`` moves with each land, so the next wave in the same worktree
    counts again. A record of an older kernel did not move it: its ``landed``
    stands."""
    if recorded.get("landed") and not recorded.get("landed_head"):
        return False
    status = run_git(dest, "status", "--porcelain", "-z", "--untracked-files=all").stdout or ""
    if any(row[3:] and not is_clutter(row[3:]) for row in status.split("\0")):
        return True
    base = str(recorded.get("head") or "")
    head = (run_git(dest, "rev-parse", "HEAD").stdout or "").strip()
    if not base or base == "-" or not head:
        return False
    return bool((run_git(dest, "rev-list", f"{base}..{head}").stdout or "").strip())


def stamp_checkout(root: Path, child_id: str) -> Path:
    """Tree that a proof of this child's work runs in: its worktree until the
    work is landed, the field checkout after that."""
    tree = proof_checkout(root, child_id)
    recorded = load_worktrees(root)["trees"].get(child_id)
    if isinstance(recorded, dict) and tree.is_dir() and worktree_unlanded(tree, recorded):
        return tree
    return root


def proof_checkout(root: Path, child_id: str) -> Path:
    """Linked worktree recorded for this child, else the field checkout.

    A path git does not list as a worktree of this repository stays the
    field, so a rewritten ``worktrees.json`` cannot move proof.
    ``ScopeWrite.checkout`` calls this.
    """
    field = Path(root).resolve()
    child = str(child_id or "").strip()
    if not child:
        return field
    recorded = (load_worktrees(root).get("trees") or {}).get(child)
    if not isinstance(recorded, dict) or not recorded.get("path"):
        return field
    try:
        dest = Path(str(recorded["path"])).expanduser().resolve()
    except OSError:
        return field
    if not dest.is_dir() or dest == field:
        return field
    if not _linked_worktree(field, dest):
        return field
    return dest


def _git_common_dir(cwd: Path) -> str | None:
    proc = run_git(cwd, "rev-parse", "--git-common-dir")
    if proc.returncode != 0:
        return None
    text = (proc.stdout or "").strip()
    if not text:
        return None
    path = Path(text)
    if not path.is_absolute():
        path = cwd / path
    try:
        return os.path.realpath(path)
    except OSError:
        return None


def _linked_worktree(field: Path, other: Path) -> bool:
    here = _git_common_dir(field)
    if here is None or here != _git_common_dir(other):
        return False
    listed = run_git(field, "worktree", "list", "--porcelain")
    if listed.returncode != 0:
        return False
    try:
        want = os.path.realpath(other)
    except OSError:
        return False
    if want == os.path.realpath(field):
        return False
    for line in (listed.stdout or "").splitlines():
        if not line.startswith("worktree "):
            continue
        path = line[len("worktree "):].strip()
        try:
            if os.path.realpath(path) == want:
                return True
        except OSError:
            continue
    return False


def open_backlog(order: dict[str, Any]) -> list[str]:
    """Ordered, still-open backlog items. This is the user's binding order."""
    return [
        str(b.get("text"))
        for b in (order.get("backlog") or [])
        if isinstance(b, dict) and not b.get("done")
    ]


def strip_retired_runtime_keys(order: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Remove W7b keys from an ORDER-shaped document. Idempotent."""
    thresholds = order.get("thresholds")
    caps = order.get("caps")
    regimes = order.get("enabled_regimes")
    if not (
        "contest" in order
        or (isinstance(thresholds, dict) and "local_budget_pct" in thresholds)
        or (
            isinstance(caps, dict)
            and {"max_across_per_wave", "cooldown_waves_after_across"} & set(caps)
        )
        or (
            isinstance(regimes, list)
            and any(r in ("scale_up", "scale_across") for r in regimes)
        )
    ):
        return order, []
    out = dict(order)
    notes: list[str] = []
    if out.pop("contest", None) is not None:
        notes.append("dropped ORDER.contest")
    thresholds = out.get("thresholds")
    if isinstance(thresholds, dict) and "local_budget_pct" in thresholds:
        thresholds = dict(thresholds)
        thresholds.pop("local_budget_pct", None)
        out["thresholds"] = thresholds
        notes.append("dropped ORDER.thresholds.local_budget_pct")
    caps = out.get("caps")
    if isinstance(caps, dict):
        retired = {"max_across_per_wave", "cooldown_waves_after_across"}
        if retired & set(caps):
            caps = dict(caps)
            for key in retired:
                caps.pop(key, None)
            out["caps"] = caps
            notes.append("dropped ORDER across caps")
    regimes = out.get("enabled_regimes")
    if isinstance(regimes, list):
        kept = [r for r in regimes if r not in ("scale_up", "scale_across")]
        if kept != regimes:
            out["enabled_regimes"] = kept or ["hold"]
            notes.append("dropped reserved enabled_regimes")
    return out, notes


def load_order(root: Path | None = None) -> dict[str, Any]:
    p = order_path(root)
    if not field_is_file(p):
        die(f"no ORDER at {p}. Run: of init --mission '...'")
    order = load_json(p)
    order, _retired = strip_retired_runtime_keys(order)
    errs = validate_order(order)
    if errs:
        die("invalid ORDER:\n  " + "\n  ".join(errs))
    return order


def load_state(root: Path | None = None) -> dict[str, Any]:
    p = state_path(root)
    if not field_is_file(p):
        return default_state()
    data = load_json(p)
    if not isinstance(data, dict):
        die(f"invalid state {p}: expected an object")
    base = default_state()
    base.update(data)
    for key in (
        "across_this_wave",
        "waves_since_across",
        "last_across_wave",
        "children_spawned",
        "path_index",
    ):
        base.pop(key, None)
    if base.get("last_regime") in ("scale_up", "scale_across"):
        base["last_regime"] = "hold"
    errs = validate_state(base)
    if errs:
        die("invalid state:\n  " + "\n  ".join(errs))
    return base


def save_order(order: dict[str, Any], root: Path | None = None) -> None:
    require_public_schema(order, "order.schema.json", "ORDER")
    dump_json(order_path(root), order)


def save_state(state: dict[str, Any], root: Path | None = None) -> None:
    state["updated_at"] = utc_now()
    require_public_schema(state, "state.schema.json", "state")
    dump_json(state_path(root), state)


def migrate_wave_report_artifact(
    report: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Do not invent integration digests. Pre-0.4.2 reports stay readable."""
    out = report
    notes: list[str] = []
    caps = out.get("caps_remaining")
    if isinstance(caps, dict) and "across_this_wave" in caps:
        out = dict(out)
        caps = dict(caps)
        caps.pop("across_this_wave", None)
        out["caps_remaining"] = caps
        notes.append("dropped report caps_remaining.across_this_wave")
    if out.get("regime") in ("scale_up", "scale_across"):
        if out is report:
            out = dict(out)
        out["regime"] = "hold"
        notes.append("retired report regime remapped to hold")
    if "integration" not in out:
        notes.append("left pre-digest report readable; no invented hash")
    return out, notes


def load_wave_report(path: Path) -> dict[str, Any]:
    report = load_json(path)
    if not isinstance(report, dict):
        die(f"invalid wave report {path}: expected an object")
    report, _retired = migrate_wave_report_artifact(report)
    errs = validate_wave_report(report)
    if errs:
        die(f"invalid wave report {path}:\n  " + "\n  ".join(errs))
    return report






def installed_version() -> str | None:
    try:
        return (skill_root() / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return None


class SkillVersionSkew:
    """Compare checkout VERSION to skill copies already on disk under HOME.

    Does not create dests. Missing paths are silent. A readable mismatch is skew.
    """

    GENERIC = (".agents", "skills", "orderfield")
    HARNESS_NAMES = ("claude", "codex", "cursor", "opencode", "orca", "grok", "qwen")
    AGY_REL = (
        (".gemini", "antigravity-cli", "skills", "orderfield"),
        (".gemini", "skills", "orderfield"),
        (".gemini", "config", "skills", "orderfield"),
    )
    SKILL_VERSION_RE = re.compile(r'(?m)^\s*version:\s*"([^"]+)"')

    @staticmethod
    def known_relpaths() -> tuple[tuple[str, ...], ...]:
        harness = tuple(
            ("." + name, "skills", "orderfield")
            for name in SkillVersionSkew.HARNESS_NAMES
        )
        return (SkillVersionSkew.GENERIC, *harness, *SkillVersionSkew.AGY_REL)

    @staticmethod
    def label(rel: tuple[str, ...]) -> str:
        if rel == SkillVersionSkew.GENERIC:
            return "agents"
        if rel[:3] == (".gemini", "antigravity-cli", "skills"):
            return "agy"
        if rel[:2] == (".gemini", "skills"):
            return "agy-shared"
        if rel[:3] == (".gemini", "config", "skills"):
            return "gemini"
        if rel[0].startswith(".") and rel[1:3] == ("skills", "orderfield"):
            return rel[0][1:]
        return rel[0].lstrip(".")

    @staticmethod
    def read_version(dest: Path) -> str | None:
        try:
            text = (dest / "VERSION").read_text(encoding="utf-8").strip()
        except OSError:
            text = ""
        if text:
            return text
        try:
            body = (dest / "SKILL.md").read_text(encoding="utf-8")
        except OSError:
            return None
        match = SkillVersionSkew.SKILL_VERSION_RE.search(body)
        if match is None:
            return None
        found = match.group(1).strip()
        return found or None

    @staticmethod
    def scan(
        home: Path | None = None, expected: str | None = None
    ) -> list[dict[str, Any]]:
        base = Path(home) if home is not None else Path.home()
        want = expected if expected is not None else installed_version()
        rows: list[dict[str, Any]] = []
        for rel in SkillVersionSkew.known_relpaths():
            dest = base.joinpath(*rel)
            if not dest.is_dir():
                continue
            found = SkillVersionSkew.read_version(dest)
            if found is None:
                continue
            rows.append(
                {
                    "label": SkillVersionSkew.label(rel),
                    "path": dest,
                    "display": "~/" + "/".join(rel),
                    "version": found,
                    "expected": want or "",
                    "skew": bool(want) and found != want,
                }
            )
        return rows

    @staticmethod
    def report(
        home: Path | None = None, expected: str | None = None
    ) -> tuple[list[str], bool]:
        want = expected if expected is not None else installed_version()
        shown = want or "-"
        rows = SkillVersionSkew.scan(home=home, expected=want)
        lines = [f"  checkout     {shown}"]
        if not rows:
            lines.append("  installs     none  (missing dests are silent)")
            return lines, False
        skewed = any(row["skew"] for row in rows)
        if not skewed:
            # All installs match: one count line instead of one row per dest.
            # Skewed rows keep their per-dest detail (path + version + fix).
            lines.append(
                f"  installs     {len(rows)}/{len(rows)} ok  v{shown}"
            )
            return lines, False
        for row in rows:
            mark = "SKEW" if row["skew"] else "ok"
            lines.append(
                f"  {str(row['label']):12} {row['version']}  {mark}  {row['display']}"
            )
        return lines, skewed


def newest_mtime(path: Path, prune: set[str] | None = None) -> tuple[float, str] | None:
    """Newest file mtime under path, recursive. Returns (mtime, relpath) or None.

    Scratch trees are measured with one local walk (no git subprocess per child).
    """
    if not path.is_dir():
        return None
    skip = prune or set()
    best: tuple[float, str] | None = None
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in skip and not os.path.islink(os.path.join(dirpath, d))
        ]
        for name in filenames:
            f = Path(dirpath) / name
            try:
                m = f.stat().st_mtime
            except OSError:
                continue
            if best is None or m > best[0]:
                best = (m, str(f.relative_to(path)))
    return best


def repo_newest_mtime(root: Path) -> tuple[float, str] | None:
    """Newest shared-repo product mtime. `.orderfield/` is excluded; scratch
    activity is measured separately per child."""
    return newest_mtime(root, PULSE_PRUNE_DIRS | {".orderfield"})


SESSION_PULSE_VERDICTS = frozenset({"ALIVE", "QUIET", "STALE"})


def pulse_verdict(
    age_seconds: float,
    stale_minutes: float = PULSE_STALE_MINUTES,
    *,
    live_pid: int | None = None,
) -> str:
    """ALIVE / QUIET / STALE from activity-evidence age. STALE is a signal,
    never an action: the kernel does not kill or unpack on it.

    A live spawn pid keeps QUIET even when mtime is old — STALE is for
    dead-and-quiet children only (#245). Live + long QUIET + no residual
    is a named HOLD next (`LiveQuietStuck`; #256), not a kill.
    """
    if age_seconds < PULSE_QUIET_SECONDS:
        return "ALIVE"
    if age_seconds < stale_minutes * 60:
        return "QUIET"
    if live_pid is not None:
        return "QUIET"
    return "STALE"


def session_pulse_verdicts(raw: Any) -> dict[str, str] | None:
    """session.pulse_verdicts enum only. PACKED / done_without_residual stay on pulse."""
    if not isinstance(raw, dict) or not raw:
        return None
    kept = {
        str(cid): str(verdict)
        for cid, verdict in raw.items()
        if str(verdict) in SESSION_PULSE_VERDICTS
    }
    return kept or None


class SpawnRecord:
    """Read-path: waves/<n>/spawns/<id>.json. Presence is spawned, not health."""

    LABEL = "PACKED"
    OK = "ok"
    ENDED_WITHOUT_RESIDUAL = "done_without_residual"
    # Exit 0, a residual file is on disk, and it fails the gate (#361).
    RESIDUAL_INVALID = "residual_invalid"
    # Documented quota / rate-limit stop, no schema-valid residual.
    QUOTA_EXHAUSTED = "quota_exhausted"

    @staticmethod
    def path(root: Path, packet: dict[str, Any]) -> Path:
        wave = int(packet.get("wave") or 1)
        cid = str(packet.get("child_id") or "")
        return wave_dir(wave, root) / "spawns" / f"{cid}.json"

    @staticmethod
    def load(root: Path, packet: dict[str, Any]) -> dict[str, Any] | None:
        cid = str(packet.get("child_id") or "")
        path = SpawnRecord.path(root, packet)
        if not cid or not dir_exists(path.parent) or not path.is_file():
            return None
        try:
            data = load_json(path)
        except (OSError, SystemExit, ValueError, TypeError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def present(root: Path, packet: dict[str, Any]) -> bool:
        return SpawnRecord.load(root, packet) is not None

    @staticmethod
    def count(root: Path, packets: list[dict[str, Any]]) -> int:
        return sum(1 for pkt in packets if SpawnRecord.present(root, pkt))

    @staticmethod
    def started_ts(root: Path, packet: dict[str, Any]) -> float | None:
        meta = SpawnRecord.load(root, packet)
        if meta is None:
            return None
        started = parse_utc(meta.get("started_at"))
        if started is not None:
            return started
        packed = parse_utc(packet.get("packed_at"))
        return packed

    @staticmethod
    def settled(meta: dict[str, Any] | None) -> bool:
        """Ended spawn: outcome or ended_at. Not a process poll."""
        if not isinstance(meta, dict) or meta.get("dry_run"):
            return False
        if "outcome" in meta:
            return True
        return bool(str(meta.get("ended_at") or "").strip())

    @staticmethod
    def review_pending(meta: dict[str, Any] | None) -> bool:
        return (meta is not None and "review_start" in meta
                and not meta.get("dry_run") and not SpawnRecord.settled(meta))

    @staticmethod
    def review_snapshot(meta: dict[str, Any]) -> dict[str, Any] | None:
        snapshot = meta.get("review_start")
        if isinstance(snapshot, dict) and (
            "completed" in snapshot or meta.get("review_result_reused") or meta.get("residual_present")
            or meta.get("outcome") == SpawnRecord.ORPHAN_SETTLED
        ):
            return snapshot
        return None

    @staticmethod
    def unsettled_at(path: Path) -> bool:
        """Started-only spawn meta: no outcome/ended_at yet. Not a process poll."""
        if not path.is_file():
            return False
        try:
            data = load_json(path)
        except (OSError, SystemExit, ValueError, TypeError):
            return False
        if not isinstance(data, dict) or data.get("dry_run"):
            return False
        return not SpawnRecord.settled(data)

    @staticmethod
    def unsettled(root: Path, packet: dict[str, Any]) -> bool:
        return SpawnRecord.unsettled_at(SpawnRecord.path(root, packet))

    @staticmethod
    def residual_valid(
        root: Path, packet: dict[str, Any], path: Path
    ) -> bool:
        """Schema-valid residual file bound to this packet. Existence is not enough."""
        if not path.is_file():
            return False
        try:
            data = load_json(path)
        except (OSError, SystemExit, ValueError, TypeError):
            return False
        from of.pack import validate_residual_for_packet

        return not validate_residual_for_packet(data, packet, root)

    ORPHAN_SETTLED = "orphan_settled"

    @staticmethod
    def orphan(root: Path, packet: dict[str, Any]) -> bool:
        """Started-only record, pid gone on this host, residual passes the gate.

        The leader's ``of spawn`` died (harness tool timeout, SIGKILL) while
        the child finished: settled by disk, not by a finalize() that never
        ran. Read path; mutating verbs stamp it (settle_orphans).
        """
        if not SpawnRecord.unsettled(root, packet):
            return False
        meta = SpawnRecord.load(root, packet)
        if (
            SpawnRecord.liveness(meta) != SpawnRecord.DEAD
            or SpawnRecord.launching(meta)
            or SpawnRecord.attended(meta)
        ):
            return False
        return ResidualClass.of(root, packet)[0] == ResidualClass.VALID

    @staticmethod
    def settle_orphans(root: Path) -> list[str]:
        """Under field.lock: stamp outcome=orphan_settled on live-wave orphans."""
        if not order_path(root).is_file():
            return []
        stamped: list[str] = []
        try:
            wave = int(load_state(root).get("wave") or 1)
            spawns = wave_dir(wave, root) / "spawns"
            if not spawns.is_dir():
                return []
            metas = sorted(
                p for p in spawns.iterdir()
                if p.name.endswith(".json") and p.is_file() and not p.is_symlink()
            )
            if not metas:
                return []
            from of.pack import load_packet

            packets = wave_dir(wave, root) / "packets"
            for path in metas:
                if not SpawnRecord.unsettled_at(path):
                    continue
                raw = load_json(path)
                cid = str(raw.get("child_id") or path.stem)
                pkt_path = packets / f"{cid}.json"
                if not pkt_path.is_file():
                    continue
                pkt = load_packet(pkt_path)
                if pkt.get("wave") != wave:
                    continue
                if not SpawnRecord.orphan(root, pkt):
                    continue
                meta = raw
                meta.update(
                    outcome=SpawnRecord.ORPHAN_SETTLED,
                    ok=True,
                    ended_at=utc_now(),
                )
                dump_bytes(path, json_payload_bytes(meta))
                stamped.append(str(pkt.get("child_id") or "?"))
        except (Exception, SystemExit):  # noqa: BLE001 — never abort the writer
            return stamped  # read path still derives the same verdict
        return stamped

    @staticmethod
    def outcome_for(
        returncode: int | None,
        residual_valid: bool,
        residual_present: bool = False,
        *,
        adapter: str | None = None,
        output: str | None = None,
        timed_out: bool = False,
    ) -> tuple[str, bool]:
        """Harness exit 0 without a valid residual is not a healthy ok flight.

        ``timed_out``: the kernel ended the wait (an explicit --timeout, or
        silence past the hang window). A present file that fails the gate is ``residual_invalid`` (next
        REPAIR), not ``done_without_residual`` (nothing landed).

        The one quota door: a failed run (nonzero exit or packet-budget
        timeout) with a documented stop phrase and no schema-valid residual
        is ``quota_exhausted`` instead of ``nonzero_exit`` or ``timeout``.
        Exit 0 stays the residual outcome even if the transcript quotes a
        limit. A valid residual stays the exit it already was. Callers do
        not re-read the log.
        """
        failed = timed_out or (returncode is not None and returncode != 0)
        if (
            failed
            and not residual_valid
            and SpawnRecord._quota_hit(adapter, output)
        ):
            return SpawnRecord.QUOTA_EXHAUSTED, False
        if timed_out:
            return "timeout", False
        if returncode == 0 and residual_valid:
            return SpawnRecord.OK, True
        if returncode == 0 and residual_present:
            return SpawnRecord.RESIDUAL_INVALID, False
        if returncode == 0:
            return SpawnRecord.ENDED_WITHOUT_RESIDUAL, False
        return "nonzero_exit", False

    @staticmethod
    def _quota_hit(adapter: str | None, output: str | None) -> bool:
        from of_adapters import QuotaSignal

        return QuotaSignal.hit(adapter, output)

    @staticmethod
    def flying(root: Path, packet: dict[str, Any]) -> bool:
        """Started-only spawn dominates a leftover residual, unless its pid is
        gone and the residual passes the gate (orphan). Not a supervisor."""
        if SpawnRecord.unsettled(root, packet):
            return not SpawnRecord.orphan(root, packet)
        from of.pack import packet_residual_missing

        return packet_residual_missing(root, packet)

    STUCK = "stuck"
    # Also the outcome of a child that of spawn stopped for silence.
    HUNG = "hung"
    DEAD_WITHOUT_METADATA = "dead-without-metadata"

    @staticmethod
    def pid_of(meta: dict[str, Any] | None) -> int | None:
        if not isinstance(meta, dict):
            return None
        raw = meta.get("pid")
        if raw is None or raw == "":
            return None
        try:
            pid = int(raw)
        except (TypeError, ValueError):
            return None
        return pid if pid > 1 else None

    @staticmethod
    def starttime_of(meta: dict[str, Any] | None) -> str | None:
        if not isinstance(meta, dict):
            return None
        raw = meta.get("starttime")
        if raw is None:
            return None
        text = str(raw).strip()
        return text or None

    @staticmethod
    def pid_label(meta: dict[str, Any] | None) -> str:
        pid = SpawnRecord.pid_of(meta)
        return str(pid) if pid is not None else "none"

    ALIVE = "alive"
    DEAD = "dead"
    UNKNOWN = "unknown"
    START_SLACK_S = 2
    LAUNCH_GRACE_S = 60
    # A v0.8.34 local-time lstart read under another TZ is off by a whole
    # zone offset (15-minute steps, at most 14h): ambiguous, never dead.
    TZ_STEP_S = 900
    TZ_MAX_S = 14 * 3600

    @staticmethod
    def pid_liveness(
        pid: int, start_epoch: Any = None, starttime: str | None = None
    ) -> str:
        """Signal-0 plus a numeric start-time match. Not a supervisor; does not kill.

        ``start_epoch`` (UTC seconds) is the record format. ``starttime`` is
        the legacy token: Linux ticks compare exactly; a v0.8.34 lstart
        string is parsed with C-locale names as local time. A string that
        does not parse, or is off by a TZ offset, is UNKNOWN, not dead.
        """
        try:
            pid_n = int(pid)
        except (TypeError, ValueError):
            return SpawnRecord.DEAD
        if pid_n <= 1:
            return SpawnRecord.DEAD
        try:
            os.kill(pid_n, 0)
        except ProcessLookupError:
            return SpawnRecord.DEAD
        except PermissionError:
            pass
        except OSError:
            return SpawnRecord.DEAD
        if isinstance(start_epoch, int) and not isinstance(start_epoch, bool):
            live = proc_start_epoch(pid_n)
            if live is None or abs(live - start_epoch) <= SpawnRecord.START_SLACK_S:
                return SpawnRecord.ALIVE
            return SpawnRecord.DEAD
        if starttime is None:
            return SpawnRecord.ALIVE
        live_token = _proc_starttime(pid_n)
        if live_token is None or str(live_token) == str(starttime):
            return SpawnRecord.ALIVE
        if str(starttime).isdigit():
            return SpawnRecord.DEAD  # Linux ticks: exact or reused
        recorded = parse_lstart(starttime, utc=False)
        live = proc_start_epoch(pid_n)
        if recorded is None or live is None:
            return SpawnRecord.UNKNOWN
        drift = abs(recorded - live)
        if drift <= SpawnRecord.START_SLACK_S:
            return SpawnRecord.ALIVE
        off = drift % SpawnRecord.TZ_STEP_S
        if drift <= SpawnRecord.TZ_MAX_S and min(off, SpawnRecord.TZ_STEP_S - off) <= SpawnRecord.START_SLACK_S:
            return SpawnRecord.UNKNOWN
        return SpawnRecord.DEAD

    @staticmethod
    def proc_alive(pid: int, starttime: str | None = None) -> bool:
        """Registry check: alive only when the token says so (unknown is not alive)."""
        return SpawnRecord.pid_liveness(pid, starttime=starttime) == SpawnRecord.ALIVE

    @staticmethod
    def liveness(meta: dict[str, Any] | None) -> str:
        """alive | dead | unknown for a spawn record.

        A record from another host_id is UNKNOWN: its pid is not ours to
        poll, so it is never read as dead (no silent second writer).
        """
        if not isinstance(meta, dict):
            return SpawnRecord.DEAD
        recorded_host = str(meta.get("host_id") or "").strip()
        if recorded_host and recorded_host != host_id():
            return SpawnRecord.UNKNOWN
        pid = SpawnRecord.pid_of(meta)
        if pid is None:
            cid = str(meta.get("child_id") or "")
            if SpawnRecord.registry_live_pid(cid) is not None:
                return SpawnRecord.ALIVE
            return SpawnRecord.DEAD
        return SpawnRecord.pid_liveness(
            pid, meta.get("start_epoch"), SpawnRecord.starttime_of(meta)
        )

    @staticmethod
    def launching(meta: dict[str, Any] | None, now: float | None = None) -> bool:
        """The ``of spawn`` that claimed the record has not stamped a pid yet.

        claim_started releases field.lock before run_child stamps the pid.
        A slow harness probe can take a minute, so the launcher's own process
        answers (``attended``); a record without one gets LAUNCH_GRACE_S.
        """
        if not isinstance(meta, dict) or SpawnRecord.pid_of(meta) is not None:
            return False
        if "launcher" in meta:
            return SpawnRecord.attended(meta)
        started = parse_utc(meta.get("started_at"))
        clock = now if now is not None else time.time()
        return started is not None and clock < started + SpawnRecord.LAUNCH_GRACE_S

    @staticmethod
    def attended(meta: dict[str, Any] | None) -> bool:
        """An open record whose ``of spawn`` still runs: starting the child,
        waiting for it, or settling it. Its verdict is not final yet."""
        if not isinstance(meta, dict) or SpawnRecord.settled(meta) or meta.get("dry_run"):
            return False
        launcher = meta.get("launcher")
        if not isinstance(launcher, dict):
            return False
        pid = SpawnRecord.pid_of(launcher)
        if pid is None or pid == os.getpid():
            return False  # this command is the reader now, not the watcher
        return SpawnRecord.liveness(launcher) != SpawnRecord.DEAD

    @staticmethod
    def hang_window(meta: dict[str, Any] | None) -> int:
        """Seconds of silence that mean hung for this spawn. 0 = never."""
        chosen = meta.get("hang_s") if isinstance(meta, dict) else None
        if isinstance(chosen, int) and not isinstance(chosen, bool) and chosen >= 0:
            return chosen
        return int(PULSE_STALE_MINUTES * 60)

    @staticmethod
    def launcher() -> dict[str, Any]:
        """Identity of this ``of spawn`` process, for ``launching``."""
        pid = os.getpid()
        return {"pid": pid, "start_epoch": proc_start_epoch(pid), "host_id": host_id()}

    @staticmethod
    def registry_live_pid(child_id: str) -> int | None:
        """Reuse LEARN-002 registry when the spawn record omitted pid."""
        cid = str(child_id or "").strip()
        if not cid:
            return None
        try:
            items = _load_spawn_registry_unlocked(spawn_registry_path())
        except OSError:
            return None
        for item in items:
            if str(item.get("child_id") or "").strip() != cid:
                continue
            try:
                pid = int(item.get("pid") or 0)
            except (TypeError, ValueError):
                continue
            recorded = item.get("starttime")
            start = str(recorded).strip() if recorded is not None else None
            if SpawnRecord.proc_alive(pid, start or None):
                return pid
        return None

    @staticmethod
    def live_pid(meta: dict[str, Any] | None) -> int | None:
        """Recorded pid if still that process; else registry for missing pid."""
        pid = SpawnRecord.pid_of(meta)
        if pid is not None:
            if SpawnRecord.liveness(meta) == SpawnRecord.ALIVE:
                return pid
            return None
        if not isinstance(meta, dict):
            return None
        return SpawnRecord.registry_live_pid(str(meta.get("child_id") or ""))

    @staticmethod
    def stamp_pid(path: Path, meta: dict[str, Any], pid: int) -> None:
        """Write pid + start_epoch (UTC) + host_id onto started-only spawn meta."""
        try:
            pid_n = int(pid)
        except (TypeError, ValueError):
            return
        if pid_n <= 1:
            return
        meta["pid"] = pid_n
        meta["host_id"] = host_id()
        start = proc_start_epoch(pid_n)
        if start is not None:
            meta["start_epoch"] = start
        meta.pop("starttime", None)
        dump_json(path, meta)

    @staticmethod
    def claim_started(
        root: Path,
        path: Path,
        meta: dict[str, Any],
        *,
        force: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any] | None:
        """Serialize the started-only spawn claim.

        Holds field.lock only for the check+write. Writes live via dump_bytes
        so WAL inherit does not delete waves/<n>/spawns/<id>.json (not a
        snapshot rel). Not a supervisor. Not the CLI MUTATING_COMMANDS wrapper.
        """
        overridden: dict[str, Any] | None = None
        with field_lock(root, "spawn"):
            if path.is_file():
                prior = load_json(path)
                if dry_run and isinstance(prior, dict):
                    # A dry-run preview never overwrites a real spawn record
                    # (settled or in flight): session_id / outcome stay put.
                    if not prior.get("dry_run"):
                        return None
                    snapshot = SpawnRecord.review_snapshot(prior)
                    if snapshot is not None:
                        meta.update(review_start=snapshot, review_result_reused=True)
                elif (
                    isinstance(prior, dict)
                    and "outcome" not in prior
                    and not prior.get("dry_run")
                ):
                    live = SpawnRecord.live_pid(prior)
                    cid = str(
                        meta.get("child_id") or prior.get("child_id") or "?"
                    )
                    if live is not None:
                        die(
                            SpawnRecord.live_refuse_message(
                                cid, prior, path, live
                            )
                        )
                    if not force or SpawnRecord.attended(prior):
                        die(SpawnRecord.in_flight_message(cid, prior, path))
                    overridden = prior
            dump_bytes(path, json_payload_bytes(meta))
        return overridden

    @staticmethod
    def live_refuse_message(
        child_id: str, meta: dict[str, Any], path: Path, live: int
    ) -> str:
        return (
            f"{child_id} still has a live spawn pid={live} since "
            f"{meta.get('started_at')} ({path}). "
            "--force-spawn refuses while that process is running."
        )

    @staticmethod
    def in_flight_message(
        child_id: str, meta: dict[str, Any], path: Path
    ) -> str:
        return (
            f"{child_id} already has a spawn in flight since "
            f"{meta.get('started_at')} ({path}) "
            f"pid={SpawnRecord.pid_label(meta)}. "
            "Wait for it."
        )

    @staticmethod
    def silence(
        meta: dict[str, Any] | None, now: float, beat: float | None = None
    ) -> float | None:
        """Seconds since the newest recorded sign of life of an open spawn.

        Signs come from the record (``activity.last_sign_at``, written by the
        ``of spawn`` that watches the child) and the child's PULSE heartbeat.
        """
        if not isinstance(meta, dict):
            return None
        activity = meta.get("activity")
        signs = [
            parse_utc(meta.get("started_at")),
            parse_utc((activity if isinstance(activity, dict) else {}).get("last_sign_at")),
            beat,
        ]
        known = [sign for sign in signs if sign is not None]
        return max(0.0, now - max(known)) if known else None

    @staticmethod
    def stuck(
        meta: dict[str, Any] | None,
        *,
        now: float | None = None,
        age_s: float | None = None,
    ) -> dict[str, Any] | None:
        """Open spawn that will not report: hung, or its process is gone.

        ``hung``: live pid, no sign of life for the hang window. Elapsed
        time alone is never a reason. ``age_s`` is a fresher sign the caller
        measured (scratch mtime). Signal, not a kill."""
        if SpawnRecord.settled(meta) or not isinstance(meta, dict):
            return None
        started = parse_utc(meta.get("started_at"))
        if meta.get("dry_run") or started is None:
            return None
        clock = now if now is not None else time.time()
        live = SpawnRecord.live_pid(meta)
        quiet = SpawnRecord.silence(meta, clock) or 0.0
        if age_s is not None:
            quiet = min(quiet, float(age_s))
        if live is not None:
            window = SpawnRecord.hang_window(meta)
            if not window or quiet < window:
                return None
            kind = SpawnRecord.HUNG
        elif SpawnRecord.attended(meta) or SpawnRecord.launching(meta, clock) or (
            SpawnRecord.liveness(meta) != SpawnRecord.DEAD
        ):
            return None
        else:
            kind = SpawnRecord.DEAD_WITHOUT_METADATA
        return {
            "child_id": str(meta.get("child_id") or "?"),
            "kind": kind,
            "pid": live if live is not None else SpawnRecord.pid_of(meta),
            "silent_s": int(quiet),
            "age_s": int(clock - started),
        }


class DeadStartedOnly:
    """Started-only + live_pid is None. HOLD detail names SPAWN --FORCE.

    Read-path guidance. Does not stamp outcome. Not a supervisor.
    Same pattern as PacketRevStale → UNPACK --FORCE: named force next
    on the existing packet. Machine next stays HOLD (do not invent PACK).
    """

    ACTION = "hold"
    LABEL = "HOLD"
    DETAIL = (
        "started-only pid gone; of spawn --force-spawn on the same packet; "
        "do not pack"
    )

    @staticmethod
    def of(root: Path, flying: list[dict[str, Any]]) -> bool:
        return any(
            isinstance(pkt, dict)
            and ChildState.of(root, pkt)["state"] == ChildState.DEAD
            for pkt in flying
        )

    @staticmethod
    def next_lines() -> list[str]:
        return [DeadStartedOnly.LABEL, DeadStartedOnly.DETAIL]


class LiveQuietStuck:
    """live pid, no sign of life for the hang window, no residual.

    Complementary to #245 (QUIET not STALE while live) and DeadStartedOnly
    (pid gone). Read-path guidance. Does not stop the child. Does not stamp
    outcome. Machine next stays HOLD; the target is ``of stop``. The clock
    is the last recorded sign (``SpawnRecord.silence``), never the packet
    budget and never scratch mtime. Usual cause: the ``of spawn`` that
    watched this child was killed, so nobody stops it.
    """

    ACTION = "hold"
    LABEL = "HOLD"
    DETAIL = (
        "live pid with no sign of life past the hang window. of stop "
        "--child-id ID ends only that child. Then of spawn the same packet "
        "or switch adapter; do not claim done"
    )

    @staticmethod
    def of(
        root: Path,
        flying: list[dict[str, Any]],
        *,
        now: float | None = None,
    ) -> bool:
        return any(
            isinstance(pkt, dict)
            and ChildState.of(root, pkt, now=now)["state"] == ChildState.HUNG
            for pkt in flying
        )

    @staticmethod
    def next_lines() -> list[str]:
        return [LiveQuietStuck.LABEL, LiveQuietStuck.DETAIL]


class QuotaExhausted:
    """Settled ``quota_exhausted``. HOLD, same packet, no automatic retry.

    Read-path guidance. Does not re-read the harness log and does not stamp
    outcome. The stamp is ``SpawnRecord.outcome_for``. Not a supervisor.
    Machine next stays HOLD (empty target argv; do not invent SPAWN).
    """

    ACTION = "hold"
    LABEL = "HOLD"
    DETAIL = (
        "quota or rate limit stopped the child. Same packet stays packed. "
        "Leader relaunches later with of spawn --packet, or switches harness "
        "with of patch --harness. There is no automatic retry"
    )

    @staticmethod
    def next_lines() -> list[str]:
        return [QuotaExhausted.LABEL, QuotaExhausted.DETAIL]


class ResidualClass:
    """valid | invalid(reason) | missing, by the collect gate. Read-only.

    Existence is not landing: a truncated or rejected residual is INVALID
    (next REPAIR), never "all residuals landed" (D5).
    """

    VALID = "valid"
    INVALID = "invalid"
    MISSING = "missing"

    @staticmethod
    def of(root: Path, packet: dict[str, Any]) -> tuple[str, str]:
        from of.pack import packet_residual_file

        try:
            path = packet_residual_file(root, packet)
        except SystemExit:
            return ResidualClass.INVALID, "residual_path escapes the field"
        if path is None:
            return ResidualClass.MISSING, ""
        errs = CollectGate.errors(root, packet, path)
        if not errs:
            return ResidualClass.VALID, ""
        why = "; ".join(errs)
        for prefix in {str(root.resolve()), str(root)}:
            why = why.replace(prefix + os.sep, "")  # same reason in any copy
        return ResidualClass.INVALID, bounded_warning_message(why)


class CollectGate:
    """The one definition of a valid residual: ``of collect``, resume and
    ``of validate --packet`` all judge through it; only collect writes.

    Order: kernel pin, JSON parse, then the packet-bound validators
    (artifact_sha is judged as the kernel would stamp it; ScopeWrite judges
    the changed set spawn exit or the last collect recorded). ``scope=True``
    diffs git live for a child the kernel did not watch, as collect does;
    resume skips that cost.
    """

    @staticmethod
    def judge(
        root: Path,
        packet: dict[str, Any],
        path: Path,
        *,
        run_verify: bool = False,
    ) -> tuple[list[str], Any, bool, str | None, bool]:
        """(errors, data, stamped, pin warning, pin held). ``data`` is a
        copy, with the kernel's artifact_sha stamped in when ``stamped``;
        pin held is False when the kernel pin refused the bytes."""
        import copy

        from of.pack import validate_residual_for_packet
        from of.residual_pin import KernelSha, ResidualPin

        child = str(packet.get("child_id") or "?")
        pin_dir = wave_dir(int(packet.get("wave") or 1), root)
        pin_err, pin_warn = ResidualPin.check(pin_dir, child, path)
        if (
            pin_err is None
            and ResidualPin.record(pin_dir, child) is None
            and ResidualPin.required(SpawnRecord.load(root, packet))
        ):
            pin_err = ResidualPin.missing_error(child)
        if pin_err:
            return [pin_err], None, False, pin_warn, False
        data, parse_err = try_load_json(path)
        if parse_err:
            return [parse_err], None, False, pin_warn, True
        data = copy.deepcopy(data)
        verify_errs: list[str] = []
        verify_stamped = False
        if (
            run_verify
            and packet.get("verify_cmd")
            and isinstance(data, dict)
            and data.get("status") == "done"
        ):
            from of.receipt import KernelVerify

            verify_errs, _receipt_rel, verify_stamped = KernelVerify.run_for_packet(
                root, packet, data
            )
        errs, stamped = KernelSha.validate(
            data, packet, root, validate_residual_for_packet
        )
        return (
            list(verify_errs) + list(errs),
            data,
            bool(stamped or verify_stamped),
            pin_warn,
            True,
        )

    @staticmethod
    def errors(
        root: Path,
        packet: dict[str, Any],
        path: Path,
        *,
        scope: bool = False,
    ) -> list[str]:
        from of.pack import ScopeWrite

        errs, _data, _stamped, _warn, _held = CollectGate.judge(root, packet, path)
        if scope and not errs:
            errs = ScopeWrite.errors(root, packet, live=True)
        return errs


class ChildState:
    """One packet's disk facts → one state. The input row of ``next``.

    No mtime anywhere: liveness is the spawn record (pid + start_epoch +
    host_id); a lease is a claim's lease_expires, extended while the
    child's PULSE content heartbeat (a leading UTC stamp) is younger than
    the hang window. Scratch work with no claim and no spawn record never
    expires by clock (packed_at is not a lease): HOLD, a human or
    --force-spawn --reason decides. Scratch mtime stays a displayed hint.
    """

    LANDED = "landed"
    ORPHAN = SpawnRecord.ORPHAN_SETTLED
    INVALID = "invalid_residual"
    RUNNING = "live_spawn"
    HUNG = "live_hung"
    UNKNOWN = "liveness_unknown"
    CLAIMED = "claimed"
    EXPIRED = "lease_expired"
    DEAD = "dead_started_only"
    ENDED = "ended_without_residual"
    QUOTA = SpawnRecord.QUOTA_EXHAUSTED
    UNCLAIMED = "scratch_unclaimed"
    PACKED = "packed"
    SETTLED_OK = frozenset({LANDED, ORPHAN})
    # Silence, not elapsed time: the same window that calls a spawn hung.
    LEASE_S = int(PULSE_STALE_MINUTES * 60)

    @staticmethod
    def heartbeat(root: Path, packet: dict[str, Any]) -> float | None:
        """Newest ``<UTC> <words>`` line in scratch/<id>/PULSE (content, not mtime)."""
        rel = packet.get("scratch_dir")
        if not rel:
            return None
        try:
            path = physical_artifact_path(root, str(rel), "packet scratch_dir") / "PULSE"
            raw = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, SystemExit):
            return None
        for line in reversed(raw.splitlines()):
            stamp = parse_utc((line.split() or [""])[0])
            if stamp is not None:
                return stamp
        return None

    @staticmethod
    def of(
        root: Path, packet: dict[str, Any], *, now: float | None = None
    ) -> dict[str, Any]:
        from of.pack import (
            ScratchBind,
            _cached_physical_field_rel,
            scratch_nonempty,
        )

        clock = now if now is not None else time.time()
        cid = str(packet.get("child_id") or "?")
        wave = int(packet.get("wave") or 1)
        residual, why = ResidualClass.of(root, packet)
        meta = SpawnRecord.load(root, packet)
        spawn = "none"
        live = "-"
        if isinstance(meta, dict) and not meta.get("dry_run"):
            spawn = "settled" if SpawnRecord.settled(meta) else "started"
            if spawn == "started":
                live = SpawnRecord.liveness(meta)
        claim = None
        claims_dir = wave_dir(wave, root) / "claims"
        if dir_exists(claims_dir):
            raw_claim, _err = try_load_json(claims_dir / f"{cid}.json")
            claim = raw_claim if isinstance(raw_claim, dict) else None
        lease = "none"
        if claim is not None:
            expires = parse_utc(claim.get("lease_expires"))
            # unreadable expiry is live: fail closed (ChildClaim.live)
            lease = "expired" if expires is not None and expires <= clock else "live"
            beat = ChildState.heartbeat(root, packet) if lease == "expired" else None
            if beat is not None and clock < beat + ChildState.LEASE_S:
                lease = "live"  # the claimant is still writing its heartbeat
        try:
            scratch = scratch_nonempty(root, packet)
            # Byte bind, not mtime: a prior wave's scratch does not hold next.
            unclaimed_scratch = ScratchBind.blocks(root, packet)
        except SystemExit:
            scratch = False
            unclaimed_scratch = False
        if live == SpawnRecord.ALIVE:
            silent = SpawnRecord.silence(
                meta, clock, ChildState.heartbeat(root, packet)
            )
            window = SpawnRecord.hang_window(meta)
            hung = (
                residual != ResidualClass.VALID
                and silent is not None
                and 0 < window <= silent
            )
            state = ChildState.HUNG if hung else ChildState.RUNNING
        elif live == SpawnRecord.UNKNOWN:
            state = ChildState.UNKNOWN
        elif (
            spawn == "started"
            and (
                SpawnRecord.attended(meta)
                or (residual != ResidualClass.MISSING
                    and SpawnRecord.launching(meta, clock))
            )
        ):
            # Starting (it will rewrite a prior residual), or its process
            # ended and of spawn is still judging the result.
            state = ChildState.RUNNING
        elif residual == ResidualClass.VALID:
            state = ChildState.ORPHAN if spawn == "started" else ChildState.LANDED
        elif (
            isinstance(meta, dict)
            and str(meta.get("outcome") or "") == SpawnRecord.QUOTA_EXHAUSTED
        ):
            state = ChildState.QUOTA
        elif residual == ResidualClass.INVALID:
            state = ChildState.INVALID
        elif spawn == "started":
            state = ChildState.DEAD
        elif claim is not None:
            state = ChildState.EXPIRED if lease == "expired" else ChildState.CLAIMED
        elif spawn == "settled":
            state = ChildState.ENDED
        elif unclaimed_scratch:
            state = ChildState.UNCLAIMED
        else:
            state = ChildState.PACKED
        return {
            "child_id": cid,
            "packet": _cached_physical_field_rel(
                root, f".orderfield/waves/{wave:03d}/packets/{cid}.json"
            ),
            "state": state,
            "residual": residual,
            "reason": why,
            "spawn": spawn,
            "liveness": live,
            "lease": lease,
            "scratch": scratch,
        }


class FieldSignal:
    """Read-path honesty: empty waves + age is abandoned, not a fake deliver.

    Does not delete, unpack, or close. Same 7-day window as SAT-002 safe TTL.
    """

    LABEL = "abandoned"
    ABANDONED_SECONDS = 7 * 24 * 3600

    @staticmethod
    def activity_ts(
        state: dict[str, Any], session: dict[str, Any] | None = None
    ) -> float | None:
        stamps: list[float] = []
        for blob in (state, session or {}):
            ts = parse_utc(blob.get("updated_at"))
            if ts is not None:
                stamps.append(ts)
        return max(stamps) if stamps else None

    @staticmethod
    def verdict(
        *,
        spec_closed: bool,
        packet_count: int,
        age_seconds: float | None,
    ) -> str | None:
        if spec_closed:
            return None
        if packet_count > 0:
            return None
        if age_seconds is None or age_seconds < FieldSignal.ABANDONED_SECONDS:
            return None
        return FieldSignal.LABEL

    @staticmethod
    def of(
        order: dict[str, Any],
        state: dict[str, Any],
        packets: list[Any],
        session: dict[str, Any] | None = None,
        now: float | None = None,
    ) -> str | None:
        ts = FieldSignal.activity_ts(state, session)
        if ts is None:
            return None
        age = (now if now is not None else time.time()) - ts
        return FieldSignal.verdict(
            spec_closed=bool(order.get("spec_closed")),
            packet_count=len(packets),
            age_seconds=age,
        )

    @staticmethod
    def backdate_empty(root: Path, when: str) -> None:
        """Persist an old state.updated_at through WAL. Eval/unittest helper."""
        state = load_state(root)
        state["updated_at"] = when
        require_public_schema(state, "state.schema.json", "state")
        with field_generation(root):
            dump_json(state_path(root), state)
            session = load_session(root)
            if session:
                session["updated_at"] = when
                dump_json(session_path(root), session)


class PackedAge:
    """Read-path: in-flight children whose packed_at is older than the SLA.

    Same 7-day window as FieldSignal / SAT-002. Pulse STALE stays activity
    evidence; this is wall-clock since packed_at. Does not unpack, spawn,
    watch, or write.
    """

    LABEL = "packed_age"
    SLA_SECONDS = FieldSignal.ABANDONED_SECONDS
    SLA_LABEL = f"{FieldSignal.ABANDONED_SECONDS // 86400}d"

    @staticmethod
    def age_seconds(packet: dict[str, Any], now: float) -> float | None:
        ts = parse_utc(packet.get("packed_at"))
        if ts is None:
            return None
        return now - ts

    @staticmethod
    def overdue(
        packets: list[dict[str, Any]],
        *,
        now: float | None = None,
        sla_seconds: float | None = None,
    ) -> list[tuple[str, float]]:
        clock = now if now is not None else time.time()
        sla = PackedAge.SLA_SECONDS if sla_seconds is None else sla_seconds
        out: list[tuple[str, float]] = []
        for pkt in packets:
            age = PackedAge.age_seconds(pkt, clock)
            if age is None or age < sla:
                continue
            out.append((str(pkt.get("child_id") or "?"), age))
        return out

    @staticmethod
    def format_line(
        overdue: list[tuple[str, float]],
        *,
        key_width: int = 12,
    ) -> str | None:
        if not overdue:
            return None
        parts = "; ".join(f"{cid} {fmt_age(age)}" for cid, age in overdue)
        return f"{PackedAge.LABEL.ljust(key_width)}{parts}  (past {PackedAge.SLA_LABEL} SLA)"

    @staticmethod
    def emit(
        packets: list[dict[str, Any]],
        *,
        now: float | None = None,
        key_width: int = 12,
    ) -> None:
        line = PackedAge.format_line(
            PackedAge.overdue(packets, now=now), key_width=key_width
        )
        if line:
            print(line)

    @staticmethod
    def backdate_packet(root: Path, child_id: str, when: str) -> None:
        """Rewrite packed_at through WAL. Eval/unittest helper."""
        from of.pack import packet_digest

        state = load_state(root)
        wave = int(state.get("wave") or 1)
        path = wave_dir(wave, root) / "packets" / f"{child_id}.json"
        if not field_is_file(path):
            die(f"no packet for {child_id}")
        pkt = load_json(path)
        if not isinstance(pkt, dict):
            die(f"invalid packet {path}")
        pkt["packed_at"] = when
        pkt["packet_hash"] = packet_digest(pkt)
        require_public_schema(pkt, "packet.schema.json", "packet")
        with field_generation(root):
            dump_json(path, pkt)


class WaveRoster:
    """Read-path multi-wave roster. Live wave is state.wave.

    Reuses `.orderfield/waves/NNN/{packets,residuals,report.json}`.
    No second ledger, no new ORDER field, no new schema.
    `of status` / `of resume` stay one-screen on the live wave.
    `of fields` is sibling fields plus open packs, not waves. `of pulse` is activity.
    """

    @staticmethod
    def live_wave(state: dict[str, Any]) -> int:
        try:
            return int(state.get("wave") or 1)
        except (TypeError, ValueError):
            return 1

    @staticmethod
    def numbers(root: Path, state: dict[str, Any]) -> list[int]:
        nums = set(wave_numbers(root))
        nums.add(WaveRoster.live_wave(state))
        return sorted(n for n in nums if n > 0)

    @staticmethod
    def facts(root: Path, wave: int, live: int) -> dict[str, Any]:
        wdir = wave_dir(int(wave), root)
        children: list[dict[str, Any]] = []
        pdir = wdir / "packets"
        if pdir.is_dir():
            try:
                paths = sorted(pdir.glob("*.json"))
            except OSError:
                paths = []
            for path in paths:
                data = _read_json_object(path) or {}
                cid = str(data.get("child_id") or path.stem)
                residual = _read_json_object(wdir / "residuals" / f"{path.stem}.json")
                if residual is None:
                    child_status = "in-flight"
                    residual_status = None
                else:
                    child_status = "done"
                    residual_status = residual.get("status")
                children.append(
                    {
                        "child_id": cid,
                        "role": str(data.get("role") or "-"),
                        "status": child_status,
                        "residual_status": residual_status,
                    }
                )
        report = None
        report_path = wdir / "report.json"
        if report_path.is_file():
            report = _read_json_object(report_path)
        in_flight_n = sum(1 for child in children if child["status"] == "in-flight")
        residual_n = sum(1 for child in children if child["status"] == "done")
        if report is not None:
            status = "integrated"
        elif in_flight_n:
            status = "in-flight"
        elif children:
            status = "complete"
        else:
            status = "empty"
        regime = None
        if isinstance(report, dict) and report.get("regime"):
            regime = str(report.get("regime"))
        return {
            "wave": int(wave),
            "live": int(wave) == int(live),
            "status": status,
            "packets": len(children),
            "residuals": residual_n,
            "in_flight": in_flight_n,
            "integrated": report is not None,
            "regime": regime,
            "children": children,
        }

    @staticmethod
    def format_list(root: Path, state: dict[str, Any]) -> list[str]:
        live = WaveRoster.live_wave(state)
        nums = WaveRoster.numbers(root, state)
        lines = [f"waves         {len(nums)}  live {live}"]
        for n in nums:
            facts = WaveRoster.facts(root, n, live)
            mark = "*" if facts["live"] else " "
            lines.append(
                f"  {n:<3} {mark} {facts['status']:<11} "
                f"packets {facts['packets']}  residuals {facts['residuals']}  "
                f"in_flight {facts['in_flight']}"
            )
        lines.append(f"live          {live}")
        return lines

    @staticmethod
    def format_show(
        root: Path, state: dict[str, Any], wave: int
    ) -> list[str]:
        live = WaveRoster.live_wave(state)
        facts = WaveRoster.facts(root, int(wave), live)
        lines = [
            f"wave          {facts['wave']}",
            f"live          {'yes' if facts['live'] else 'no'}",
            f"status        {facts['status']}",
            f"packets       {facts['packets']}",
            f"residuals     {facts['residuals']}",
            f"in_flight     {facts['in_flight']}",
            f"integrated    {'yes' if facts['integrated'] else 'no'}",
        ]
        if facts["regime"]:
            lines.append(f"regime        {facts['regime']}")
        if facts["children"]:
            lines.append("children")
            for child in facts["children"]:
                extra = ""
                if child.get("residual_status"):
                    extra = f"  residual={child['residual_status']}"
                lines.append(
                    f"  {child['child_id']:<12} {child['role']:<13} "
                    f"{child['status']}{extra}"
                )
        else:
            lines.append("children      (none)")
        return lines

    @staticmethod
    def print_list(root: Path, state: dict[str, Any]) -> None:
        for line in WaveRoster.format_list(root, state):
            print(line)

    @staticmethod
    def print_show(root: Path, state: dict[str, Any], wave: int) -> None:
        for line in WaveRoster.format_show(root, state, wave):
            print(line)


def load_session(root: Path | None = None) -> dict[str, Any]:
    p = session_path(root)
    if not field_is_file(p):
        return {}
    try:
        payload = field_read_bytes(p)
        data = json.loads((payload or b"").decode("utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"of: warning — corrupt session.json ignored ({e})", file=sys.stderr)
        return {}
    if not isinstance(data, dict):
        print(
            "of: warning — session.json is not an object; ignored",
            file=sys.stderr,
        )
        return {}
    errs = validate_public_schema(data, "session.schema.json", "session")
    if errs:
        print(
            "of: warning — invalid session.json ignored (" + "; ".join(errs) + ")",
            file=sys.stderr,
        )
        return {}
    return data


def snapshot_session(
    root: Path,
    last_cmd: str,
    summary: str | None = None,
    pulse_verdicts: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Facts only: wave, last_cmd, in_flight, updated_at. Preserve checkpoint summary."""
    from of.pack import in_flight_children, truncate_slice
    state = load_state(root)
    wave = int(state.get("wave") or 1)
    flying = in_flight_children(root, wave)
    prev = load_session(root)
    data: dict[str, Any] = {
        "wave": wave,
        "last_cmd": last_cmd,
        "in_flight": [str(p.get("child_id") or "?") for p in flying],
        "updated_at": utc_now(),
    }
    detail = [
        {
            "child_id": str(p.get("child_id") or "?"),
            "role": str(p.get("role") or "?"),
            "packed_at": p.get("packed_at"),
            "slice": truncate_slice(p.get("slice") or ""),
        }
        for p in flying
    ]
    if detail:
        data["in_flight_detail"] = detail
    kept = summary if summary is not None else prev.get("summary")
    if isinstance(kept, str) and kept.strip():
        data["summary"] = kept.strip()
    raw_verdicts = (
        pulse_verdicts if pulse_verdicts is not None else prev.get("pulse_verdicts")
    )
    verdicts = session_pulse_verdicts(raw_verdicts)
    if verdicts:
        data["pulse_verdicts"] = verdicts
    require_public_schema(data, "session.schema.json", "session")
    dump_json(session_path(root), data)
    return data


def _pulse_signals(root: Path, packet: dict[str, Any]) -> tuple[float, ...]:
    key = None
    if read_scope_active():
        key = (
            "pulse_signals",
            str(root),
            str(field_home(root)),
            str(packet.get("child_id") or ""),
            str(packet.get("packet_hash") or ""),
            str(packet.get("scratch_dir") or ""),
        )
        cached = read_cache_get(key)
        if cached is not None:
            return cached
    signals: list[float] = []
    started = SpawnRecord.started_ts(root, packet)
    if started is not None:
        signals.append(started)
    activity = (SpawnRecord.load(root, packet) or {}).get("activity")
    if isinstance(activity, dict):
        sign = parse_utc(activity.get("last_sign_at"))
        if sign is not None:
            signals.append(sign)
    scratch_rel = packet.get("scratch_dir")
    if scratch_rel:
        from of.pack import _cached_physical_field_rel

        scratch = newest_mtime(
            root / _cached_physical_field_rel(root, str(scratch_rel))
        )
        if scratch:
            signals.append(scratch[0])
    result = tuple(signals)
    if key is not None:
        read_cache_set(key, result)
    return result


def child_pulse_age(
    root: Path, packet: dict[str, Any], now: float
) -> float | None:
    """Seconds since freshest spawn/scratch evidence. None = packed-only."""
    signals = _pulse_signals(root, packet)
    if not signals:
        return None
    return now - max(signals)


def child_pulse_verdict(
    root: Path,
    packet: dict[str, Any],
    now: float,
    stale_minutes: float = PULSE_STALE_MINUTES,
) -> str:
    """Pulse verdict: spawn/scratch evidence. Packed-only is PACKED, not ALIVE.

    ALIVE requires an open spawn (no outcome/ended_at). After the spawn
    settles, leftover PULSE scratch mtime is not liveness.
    """
    from of.pack import packet_residual_missing

    key = None
    if read_scope_active():
        key = (
            "pulse_verdict",
            str(root),
            str(field_home(root)),
            str(packet.get("child_id") or ""),
            str(packet.get("packet_hash") or ""),
            str(packet.get("scratch_dir") or ""),
            stale_minutes,
        )
        cached = read_cache_get(key)
        if cached is not None:
            return cached
    meta = SpawnRecord.load(root, packet)
    if SpawnRecord.settled(meta) and packet_residual_missing(root, packet):
        verdict = SpawnRecord.ENDED_WITHOUT_RESIDUAL
    else:
        age = child_pulse_age(root, packet, now)
        if age is None:
            verdict = SpawnRecord.LABEL
        else:
            verdict = pulse_verdict(
                age,
                stale_minutes,
                live_pid=SpawnRecord.live_pid(meta),
            )
    if key is not None:
        read_cache_set(key, verdict)
    return verdict


class EscalateUnblock:
    """Named next after escalate_up. Rev gate stays. Not a supervisor.

    Idle + blocked + ORDER.rev not past blocked_at_order_rev: one
    ``of patch --<flag>`` + expected rev, then next-wave. After a legal
    bump, next is next-wave. Spawned children still flying: HOLD /
    collect-then-patch — do not of patch mid-flight (#253/#258).
    Packed-only leftover (no spawn record) may still patch.
    """

    ACTION = "patch then next-wave"
    LABEL = "PATCH THEN NEXT-WAVE"
    DEFAULT_FLAG = "--constraints-add"
    WANT_FLAGS = (
        ("constraints", "--constraints-add"),
        ("done_when", "--done-when"),
        ("mission", "--mission"),
    )

    @staticmethod
    def launched_flying(root: Path, flying: list[Any]) -> bool:
        for pkt in flying:
            if isinstance(pkt, dict) and SpawnRecord.present(root, pkt):
                return True
        return False

    @staticmethod
    def already_bumped(state: dict[str, Any], order_rev: int | None) -> bool:
        blocked = state.get("blocked_at_order_rev")
        if blocked is None or order_rev is None:
            return False
        try:
            return int(order_rev) > int(blocked)
        except (TypeError, ValueError):
            return False

    @staticmethod
    def flag_of(wants: list[str]) -> str:
        have = set(wants)
        for key, flag in EscalateUnblock.WANT_FLAGS:
            if key in have:
                return flag
        return EscalateUnblock.DEFAULT_FLAG

    @staticmethod
    def wants_of(root: Path, state: dict[str, Any]) -> list[str]:
        from of.regime import current_wave_report

        try:
            report = current_wave_report(root, state)
        except SystemExit:
            return []
        if not isinstance(report, dict):
            return []
        wants: list[str] = []
        for item in report.get("residuals") or []:
            if not isinstance(item, dict):
                continue
            raw = item.get("wants") or []
            if isinstance(raw, list):
                wants.extend(str(x) for x in raw if x)
        return wants

    @staticmethod
    def patch_phrase(flag: str, blocked: int | None) -> str:
        rev = "blocked_at_order_rev" if blocked is None else str(blocked)
        return f"of patch {flag} (rev must exceed {rev}) then of next-wave"

    @staticmethod
    def blocked_rev(state: dict[str, Any] | None) -> int | None:
        if not state:
            return None
        raw = state.get("blocked_at_order_rev")
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def detail(
        root: Path | None,
        state: dict[str, Any] | None,
        flying: list[Any] | None = None,
    ) -> str:
        flag = EscalateUnblock.DEFAULT_FLAG
        blocked = EscalateUnblock.blocked_rev(state)
        if root is not None and state is not None:
            flag = EscalateUnblock.flag_of(EscalateUnblock.wants_of(root, state))
        phrase = EscalateUnblock.patch_phrase(flag, blocked)
        if root is not None and EscalateUnblock.launched_flying(root, flying or []):
            return (
                f"continue existing packets; collect then {phrase}; "
                "do not of patch while flying; rewrite: of unpack --force "
                "--child-id <id> then of patch"
            )
        return phrase

    @staticmethod
    def next_lines(
        root: Path | None = None,
        state: dict[str, Any] | None = None,
        flying: list[Any] | None = None,
    ) -> list[str]:
        detail = EscalateUnblock.detail(root, state, flying)
        if root is not None and EscalateUnblock.launched_flying(root, flying or []):
            return ["HOLD", detail]
        return [EscalateUnblock.LABEL, detail]


class CollectReady:
    """Successful collect (ok=N invalid=0 missing=0) selects INTEGRATE.

    Collect already writes ``session.last_cmd=collect``. That receipt plus
    every packet residual present and valid is the gate. Failed collect
    still stamps last_cmd, so residual completeness is required. A later
    pack/checkpoint resets last_cmd and returns next to COLLECT.
    """

    ACTION = "integrate"
    LABEL = "INTEGRATE"
    DETAIL = "residuals collected; run integrate"

    @staticmethod
    def of(
        root: Path,
        packets: list[dict[str, Any]],
        session: dict[str, Any] | None = None,
    ) -> bool:
        if str((session or {}).get("last_cmd") or "") != "collect":
            return False
        return CollectReady.residuals_complete(root, packets)

    @staticmethod
    def residuals_complete(root: Path, packets: list[dict[str, Any]]) -> bool:
        if not packets:
            return False
        from of.pack import try_load_packet_residual, validate_residual_for_packet

        for pkt in packets:
            try:
                data = try_load_packet_residual(root, pkt)
            except SystemExit:
                return False
            if not isinstance(data, dict):
                return False
            if validate_residual_for_packet(data, pkt, root):
                return False
        return True


def next_legal_action(
    state: dict[str, Any],
    flying: list[dict[str, Any]],
    packets: list[dict[str, Any]],
    *,
    integrated: bool = False,
    covering: bool = True,
    stale: bool = False,
    children_stale: bool = False,
    children_packed: bool = False,
    spec_closed: bool = False,
    collected: bool = False,
    order_rev: int | None = None,
    spawned_flying: bool = False,
    children_invalid: bool = False,
) -> str:
    """Wave-level action from disk facts. ``flying`` = packets not landed
    (an INVALID residual is not landed: ``children_invalid`` → repair)."""
    # Every "next-wave" below is guarded like regime.wave_transition_errors:
    # a report that no longer covers the wave is refused there, so next names
    # the recompute instead (else next-wave loops on its own refusal).
    wave_done = "integrate --recompute" if integrated and not covering else "next-wave"
    if spec_closed:
        return "closed"
    if state.get("spawn_blocked"):
        if spawned_flying:
            return "hold"
        if EscalateUnblock.already_bumped(state, order_rev):
            if flying:
                # Spawn stays forbidden until next-wave, and next-wave waits
                # for these: only unpack clears a packed/invalid leftover.
                from of.pack import PacketRevStale

                return PacketRevStale.ACTION
            return wave_done
        return EscalateUnblock.ACTION
    if packets and stale:
        # Identity-stale + still flying: spawn/handoff refuse (PacketRevStale).
        # Pulse STALE without a rev bump stays HANDOFF below.
        if flying:
            from of.pack import PacketRevStale

            return PacketRevStale.ACTION
        return wave_done
    if flying:
        if children_invalid:
            return "repair"
        if children_packed:
            return "spawn"
        if children_stale:
            return "handoff"
        return "hold"
    if packets:
        if integrated:
            return wave_done
        if collected:
            return CollectReady.ACTION
        return "collect"
    return "pack"


def write_phase_md(root: Path, order: dict[str, Any]) -> None:
    from of.regime import mission_done_when, phase_done_when

    mission = mission_done_when(order)
    phase = phase_done_when(order)
    lines = [
        f"# Phase: {order['phase']}",
        "",
        f"Mission: {order['mission']}",
        "",
    ]
    if not mission and not phase:
        lines.append("no phase criteria; of patch --done-when")
        lines.append("")
    else:
        lines.append("done_when_mission:")
        lines.extend(f"- {x}" for x in mission)
        lines.append("")
        lines.append("done_when_phase:")
        lines.extend(f"- {x}" for x in phase)
        lines.append("")
    dump_text(field_home(root) / "PHASE.md", "\n".join(lines))


def owned_unverified_ids(root: Path) -> list[str]:
    """Binding IDs that are owned and not close-ok (the contrast oracle:
    a PAIR without both sides is still unverified, #356)."""
    from of.spec import is_active_requirement, load_requirements, requirement_close_ok

    data = load_requirements(root)
    ids: list[str] = []
    for item in data.get("requirements") or []:
        if not is_active_requirement(item):
            continue
        owners = item.get("owned_by") or []
        status = str(item.get("status") or "unowned")
        if not owners and status != "owned":
            continue
        if requirement_close_ok(item):
            continue
        rid = str(item.get("id") or "").strip()
        if rid:
            ids.append(rid)
    return ids


def format_owned_unverified_line(ids: list[str] | None = None) -> str:
    found = list(ids or [])
    if found:
        return "owned-but-unverified " + " ".join(found)
    return "owned-but-unverified none"


def print_owned_unverified(root: Path, *, file: Any = None) -> None:
    print(format_owned_unverified_line(owned_unverified_ids(root)), file=file or sys.stdout)



def argv_preview(argv: list[str]) -> str:
    from of.redact import ArgvRedact

    return ArgvRedact.preview(argv)


def probe_lock_capability(root: Path) -> dict[str, str]:
    path = field_lock_path(root)
    parent = path.parent
    rel = path.relative_to(root).as_posix() if parent.exists() else str(path)
    info = {"path": rel, "status": "missing-field"}
    if parent.is_symlink():
        info["status"] = "not-writable"
        return info
    if not parent.is_dir():
        return info
    if not os.access(parent, os.W_OK):
        info["status"] = "not-writable"
        return info
    if not path.is_symlink() and not path.exists():
        info["status"] = "acquirable"
        return info
    try:
        handle = _open_lock(path)
    except OSError:
        info["status"] = "not-writable"
        return info
    try:
        flock_acquire(handle)
        flock_release(handle)
        info["status"] = "acquirable"
    except BlockingIOError:
        info["status"] = "held"
        info["owner"] = _lock_owner_text(handle)
    finally:
        handle.close()
    return info


def writable_status(path: Path) -> str:
    if not path.exists():
        parent = path.parent
        if parent.is_dir() and os.access(parent, os.W_OK):
            return "creatable"
        return "missing"
    if os.access(path, os.W_OK):
        return "yes"
    return "no"


def refused_drift(root: Path, drift: list[str] | None = None) -> list[str]:
    """LIVE!=CURRENT that writers refuse, so RESTORE is the only way out:
    ORDER.json, SPEC.md, and a live packet CURRENT does not hold byte for
    byte (planted or rewritten; spawn would run it). Other drift is printed
    and the next writer re-materializes it from CURRENT."""
    rels = FieldWal.drift(root) if drift is None else drift
    home = field_home(root)
    return [
        rel for rel in rels
        if rel in ("ORDER.json", "SPEC.md")
        or ("/packets/" in rel and (home / rel).is_file())
    ]


def restore_live_from_current(root: Path) -> list[str]:
    """``of patch --from-current``: live field files ← WAL CURRENT. Leader act.

    The way out of LIVE!=CURRENT, which every writer refuses. The lock skips
    the writer tamper refusal (that is the state being repaired);
    ``FieldWal.restore_live`` keeps the evidence under wal/orphans/.
    Returns the restored rels ([] = live already matched).
    """
    refuse_child_forge("of patch --from-current")
    with field_lock(root, "patch --from-current", generation=False):
        return FieldWal.restore_live(root)


def remove_constraint(order: dict[str, Any], spec: str) -> str:
    """Remove one constraint by exact text, unique substring, or 1-based index."""
    constraints: list[str] = order.get("constraints") or []
    target = str(spec).strip()
    if not target:
        die("--constraints-rm: empty selector")
    if target.isdigit():
        i = int(target) - 1
        if not 0 <= i < len(constraints):
            die(
                f"--constraints-rm: index {target} out of range "
                f"(1..{len(constraints)})"
            )
        return constraints.pop(i)
    if target in constraints:
        constraints.remove(target)
        return target
    matches = [c for c in constraints if target.lower() in c.lower()]
    if len(matches) == 1:
        constraints.remove(matches[0])
        return matches[0]
    if len(matches) > 1:
        die(
            f"--constraints-rm: {target!r} matches {len(matches)} constraints; "
            "use exact text or a 1-based index (see of status)"
        )
    die(
        f"--constraints-rm: no constraint matches {target!r} "
        "(exact text, unique substring, or 1-based index)"
    )
    return ""  # unreachable


def __getattr__(name: str):
    """One-release compatibility: read removed names from their owner module."""
    if name.startswith("_"):
        raise AttributeError(name)
    if name in ("subprocess", "shutil"):
        import importlib

        value = importlib.import_module(name)
        globals()[name] = value
        return value
    import importlib

    for module_name in ("of.learn", "of.retain", "of.doctor", "of.roster", "of.redact"):
        module = importlib.import_module(module_name)
        if hasattr(module, name):
            value = getattr(module, name)
            globals()[name] = value
            return value
    raise AttributeError(f"module 'of.field' has no attribute {name!r}")
