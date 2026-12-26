"""Wave commands: pack, unpack, render, handoff, spawn, collect."""
from __future__ import annotations

from of.constants import PACK_DEFAULT_SECONDS

import contextvars
import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from types import SimpleNamespace

from of.supervise import (
    ChildStopped, ChildTree, ChildWatch, StopRequest, hang_seconds, progress_seconds,
)
from of.timeutil import fmt_age, format_utc


from of.field import (
    OF_CHILD_ENV,
    OF_FIELD_ENV,
    OF_SPAWN_REGISTRY_ENV,
    ROLES,
    fields_dir,
    of_dir,
    set_field_home,
    argv_preview,
    bounded_warning_message,
    die,
    dump_json,
    dump_text,
    emit_event,
    field_lock,
    field_home,
    write_field_bytes,
    find_root,
    json_events_enabled,
    list_field_homes,
    load_json,
    parse_utc,
    refuse_child_forge,
    register_spawned_child,
    spawn_registry_path,
    spawned_child_id,
    try_load_json,
    load_order,
    load_state,
    load_worktrees,
    open_backlog,
    physical_artifact_path,
    physical_field_rel,
    redact_text,
    require_public_schema,
    safe_relative_path,
    snapshot_session,
    spec_path,
    utc_now,
    wave_dir,
    ChildState,
    CollectGate,
    SpawnRecord,
)





# Canonical `.orderfield/...` artifact -> physical field home (of.field owns it).
field_artifact_path = physical_artifact_path

# Harnesses whose headless mode cannot prompt: a conservative child that must
# write simply exits without a residual. Named so spawn can say why.
PRINT_MODE_ADAPTERS = {"claude", "codex", "cursor", "agy", "opencode", "grok", "qwen"}


class CollectDiagnostic:
    """Render only spawn facts known for a missing residual."""

    @staticmethod
    def spawn_note(meta: Any) -> str:
        from of_adapters import HostMcp, OperatorAction
        if not isinstance(meta, dict):
            return ""
        adapter = str(meta.get("adapter") or "").strip()
        trust = str(meta.get("trust") or "").strip()
        outcome = str(meta.get("outcome") or "in-flight").strip()
        facts = []
        if adapter:
            facts.append(f"adapter={adapter}")
        if trust:
            facts.append(f"trust={trust}")
        env_mode = str(meta.get("env_mode") or "").strip()
        if env_mode == OperatorAction.INHERIT:
            facts.append("env_mode=inherit")
        mcp_mode = str(meta.get("mcp_mode") or "").strip()
        if mcp_mode == HostMcp.INHERIT:
            facts.append("mcp_mode=inherit")
        if outcome:
            facts.append(f"outcome={outcome}")
        note = f" spawned {' '.join(facts)}" if facts else ""
        raw_denied = meta.get("denied_actions")
        if isinstance(raw_denied, list) and raw_denied:
            names = ",".join(str(item) for item in raw_denied if str(item).strip())
            if names:
                note += f"; denied_actions={names}"
        if trust == "conservative" and adapter in PRINT_MODE_ADAPTERS:
            note += (
                f"; permissions may be involved for conservative {adapter} "
                "headless mode"
            )
        return note


# COST-001: no harness reports paid usage to the kernel. Never label tokens
# as a budget.
COST_DISCLAIMER = (
    "harness paid usage is not measured; this is not a budget"
)
_EXPECTED_SCRATCH_RMDIR = (errno.ENOTEMPTY, errno.ENOENT, errno.ENOTDIR)


class BudgetSeconds:
    """Packet wall-clock estimate. Not tokens. It never stops a child.

    ``of spawn`` watches signs of life (``ChildWatch``). A hard limit exists
    only when the leader asks for one: ``of spawn --timeout N``."""

    KIND = "budget.seconds"
    PACK_DEFAULT = PACK_DEFAULT_SECONDS

    @staticmethod
    def require(seconds: Any, *, where: str) -> int:
        try:
            value = int(seconds)
        except (TypeError, ValueError):
            die(
                f"{where} must be a positive integer wall-clock "
                f"(got {seconds!r}); of pack --seconds N",
                kind=BudgetSeconds.KIND,
            )
        if value < 1:
            die(
                f"{where} must be >= 1 wall-clock seconds (got {value}); "
                "of pack --seconds N",
                kind=BudgetSeconds.KIND,
            )
        return value

    @staticmethod
    def from_packet(packet: dict[str, Any]) -> int:
        budget = packet.get("budget") if isinstance(packet.get("budget"), dict) else {}
        return BudgetSeconds.require(budget.get("seconds"), where="packet budget.seconds")

    @staticmethod
    def resolve_spawn(packet: dict[str, Any], timeout_arg: Any) -> int | None:
        """The hard limit --timeout asked for, else None (no time limit)."""
        BudgetSeconds.from_packet(packet)  # a malformed estimate still refuses
        if timeout_arg is None:
            return None
        return BudgetSeconds.require(timeout_arg, where="of spawn --timeout")

    @staticmethod
    def timeout_fail_message(child_id: str, timeout_s: int, log_path: Path) -> str:
        return (
            f"timeout child_id={child_id} after {timeout_s}s log={log_path}. "
            f"of spawn --timeout set this limit; omit it to let the child run "
            f"while it shows signs of life. "
            f"If the stream carried a session id, re-running the same packet "
            f"continues that session instead of starting over"
        )


class ChildForge:
    """pack / unpack / spawn / handoff are leader verbs (CC-2).

    A spawned child may run them only when its own packet has
    ``allow_nested`` and only in another (nested) field, never in the
    field that packed it. Same heuristic identity as refuse_child_forge.
    """

    @staticmethod
    def _committed_allows_nested(root: Path, home: Path, path: Path) -> bool:
        """allow_nested is True in this packet's WAL-committed bytes (not live)."""
        from of.wal import committed_bytes

        set_field_home(home)
        cur = committed_bytes(root, path.relative_to(home).as_posix())
        if cur is None:
            return False
        try:
            doc = json.loads(cur.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        return isinstance(doc, dict) and doc.get("allow_nested") is True

    @staticmethod
    def _granted(root: Path, cid: str) -> bool:
        """True only when the nesting grant is leader-committed. allow_nested is a
        leader-set flag; read it from each own packet's WAL CURRENT, not the
        child-writable live bytes, so a child cannot self-grant by editing its packet."""
        current = field_home(root).resolve()
        own = [
            (home.resolve(), path)
            for _fid, home, _order in list_field_homes(root)
            for path in home.glob(f"waves/*/packets/{cid}.json")
        ]
        if not own or any(home == current for home, _path in own):
            return False
        saved = field_home(root)
        try:
            return all(
                ChildForge._committed_allows_nested(root, home, path)
                for home, path in own
            )
        finally:
            set_field_home(saved)

    @staticmethod
    def refuse(root: Path, action: str) -> None:
        from of.pack import CHILD_ID_RE
        from of.field import _child_forge_verified, _mark_child_forge_verified

        if _child_forge_verified():
            return
        cid = spawned_child_id()
        if not cid:
            if (os.environ.get("OF_HANDOFF_CHILD") or "").strip():
                refuse_child_forge(action)
                return
            _mark_child_forge_verified()
            return
        if CHILD_ID_RE.fullmatch(cid) and ChildForge._granted(root, cid):
            _mark_child_forge_verified()
            return
        refuse_child_forge(action)


class ChildClaim:
    """waves/<n>/claims/<id>.json: a child run outside ``of spawn``.

    ``of handoff`` writes {mode, harness, session, lease_expires} under the
    field lock; the lease is the hang window (``ChildState.LEASE_S``) and
    each PULSE heartbeat extends it. A landed residual
    releases it. ``of spawn`` refuses a live lease unless --force-spawn
    --reason. Not a supervisor.
    """

    DIR = "claims"

    @staticmethod
    def path(root: Path, packet: dict[str, Any]) -> Path:
        wave = int(packet.get("wave") or 1)
        return wave_dir(wave, root) / ChildClaim.DIR / f"{packet.get('child_id')}.json"

    @staticmethod
    def write(root: Path, packet: dict[str, Any], *, mode: str, harness: str) -> None:
        expires = format_utc(time.time() + ChildState.LEASE_S)
        doc = {
            "mode": mode,
            "harness": harness or "unknown",
            "session": uuid.uuid4().hex,
            "lease_expires": expires,
        }
        path = ChildClaim.path(root, packet)
        with field_lock(root, "handoff"):
            path.parent.mkdir(parents=True, exist_ok=True)
            dump_json(path, doc)

    @staticmethod
    def live(root: Path, packet: dict[str, Any]) -> dict[str, Any] | None:
        from of.pack import packet_residual_file
        if packet_residual_file(root, packet) is not None:
            return None  # residual landed: that writer finished
        doc, _err = try_load_json(ChildClaim.path(root, packet))
        if not isinstance(doc, dict):
            return None
        expires = parse_utc(doc.get("lease_expires"))
        if expires is not None and expires <= time.time():
            return None
        return doc  # unreadable expiry is live: fail closed

    @staticmethod
    def drop(root: Path, packet: dict[str, Any]) -> None:
        try:
            ChildClaim.path(root, packet).unlink()
        except FileNotFoundError:
            pass

    @staticmethod
    def refuse_second_writer(
        root: Path, packet: dict[str, Any], *, force: bool, reason: str
    ) -> None:
        """A live handoff lease or unwatched scratch work is a second writer."""
        from of.pack import ScratchBind, packet_residual_file
        child = str(packet.get("child_id") or "?")
        claim = ChildClaim.live(root, packet)
        why = ""
        if claim is not None:
            why = (
                f"{child} has a live {claim.get('mode') or 'handoff'} claim "
                f"(harness={claim.get('harness')}, lease until "
                f"{claim.get('lease_expires')})"
            )
        elif (
            packet_residual_file(root, packet) is None
            and ScratchBind.blocks(root, packet)
            and (SpawnRecord.load(root, packet) or {"dry_run": True}).get("dry_run")
        ):
            # Landed residual = that child finished; only in-flight work blocks.
            # Scratch is keyed by child_id. Bytes that still match this
            # packet's scratch_bind predate it (prior wave, or empty at pack).
            # A kernel spawn record (started-only too) is claim_started's call:
            # it checks the recorded pid and honours --force-spawn.
            why = (
                f"{child} has nonempty scratch, no residual, and no of spawn "
                "record (a handoff or native child may still be working)"
            )
        if not why:
            return
        if force and reason.strip():
            emit_wave_warning(
                "spawn_claim_override",
                f"{why}; overridden: {reason.strip()}",
            )
            ChildClaim.drop(root, packet)  # the spawn record owns it now
            return
        wait = " or for the lease to expire" if claim is not None else ""
        die(
            f"{why}; refusing a second writer on this packet. Wait for its "
            f"residual to land{wait}, or of spawn --force-spawn --reason TEXT"
        )


import of.lazyattr as _lazyattr

__getattr__ = _lazyattr.module_getattr(
    __name__,
    globals(),
    ("of_adapters", "of.doctor", "of.host_ram", "of.notify", "of.pack",
     "of.receipt", "of.regime", "of.residual_pin", "of.spec",
     "of.timeutil", "of.field"),
)


def emit_wave_warning(
    kind: str, message: str, *, plain: str | None = None, **fields: Any
) -> None:
    """Stderr note: JSON `warning` event; plain keeps legacy prose."""
    bounded = bounded_warning_message(message)
    if json_events_enabled():
        emit_event("warning", ok=True, kind=kind, message=bounded, **fields)
        return
    print(plain if plain is not None else f"of: warning: {bounded}", file=sys.stderr)


def _warn_oserror(kind: str, exc: OSError) -> None:
    """SWALLOW-001: process-kill / cleanup OSError is a bounded warning."""
    bits = [exc.__class__.__name__]
    if exc.strerror:
        bits.append(exc.strerror)
    if exc.errno is not None:
        bits.append(f"errno={exc.errno}")
    emit_wave_warning(kind, " ".join(bits))


def speak_warning(kind: str, line: str | None) -> None:
    """One advisory speak-line: structured warning + `of: note —` plain echo."""
    if line:
        emit_wave_warning(kind, line, plain=f"of: note — {line}")


def print_cost_disclaimer() -> None:
    """Pre-spawn: paid usage is unmeasured. Not a budget line."""
    if json_events_enabled():
        emit_event(
            "warning",
            ok=True,
            kind="cost_unmeasured",
            message=COST_DISCLAIMER,
        )
        return
    print(f"of: cost: {COST_DISCLAIMER}", file=sys.stderr)


def kill_child_tree(
    proc: "subprocess.Popen[str]", tree: ChildTree | None = None
) -> None:
    """Kill the harness AND its tool subprocesses. Popen(start_new_session)
    put them in one process group; a bare proc.kill() would orphan the
    grandchildren, which keep spending and can still write the residual
    after the kernel recorded the outcome. ``tree`` adds the tools that a
    harness runs in a session of their own."""
    if tree is not None:
        tree.scan()
        try:
            kill_child_tree(proc)
        finally:
            tree.reap()
        return
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
        return
    except ProcessLookupError:
        return
    except OSError as exc:
        try:
            proc.kill()
        except ProcessLookupError:
            return
        except OSError as inner:
            _warn_oserror("process_kill", inner)
            return
        _warn_oserror("process_kill", exc)


class ChildIO:
    """Bound teardown so spawn can finalize.

    A grandchild that escaped the process group can keep the write end of
    stdout/stderr open. A blocking join then never returns and spawn
    metadata stays started-only (outcome/exit missing). Reader threads
    are daemons; join is bounded. Do not close the pipes from this
    thread — that deadlocks with readline on the same object.
    """

    JOIN_S = 2.0
    WAIT_S = 1.0
    TICK_S = 1.0
    DRAIN_S = 10.0

    @staticmethod
    def stop(
        proc: "subprocess.Popen[str]",
        t_out: threading.Thread,
        t_err: threading.Thread,
        tree: ChildTree | None = None,
    ) -> int | None:
        kill_child_tree(proc, tree)
        try:
            proc.wait(timeout=ChildIO.WAIT_S)
        except subprocess.TimeoutExpired:
            pass
        t_out.join(timeout=ChildIO.JOIN_S)
        t_err.join(timeout=ChildIO.JOIN_S)
        return proc.returncode


class SpawnResidual:
    """Land residual from stream/stdout. Same extract as the success path."""

    @staticmethod
    def from_event(event: dict[str, Any] | None) -> dict[str, Any] | None:
        """Reuse StreamJson unwrap, then the raw object if it has status."""
        from of_adapters import StreamJson
        if not isinstance(event, dict):
            return None
        unwrapped = StreamJson.residual(event)
        if isinstance(unwrapped, dict):
            return unwrapped
        if "status" in event:
            return event
        return None

    @staticmethod
    def payload(
        last_residual: dict[str, Any] | None, stdout: Any
    ) -> dict[str, Any] | None:
        from of.pack import extract_json_object
        found = SpawnResidual.from_event(last_residual)
        if found is not None:
            return found
        text = stdout if isinstance(stdout, str) else ""
        return SpawnResidual.from_event(extract_json_object(text))

    @staticmethod
    def harness_refuse_hint(text: str) -> str | None:
        """Name a small harness refuse so schema noise is not the headline (#249)."""
        low = (text or "").casefold()
        if "requires --effort" in low or (
            "invalid model selection" in low and "--effort" in low
        ):
            return (
                "harness refused argv: agy --model requires --effort "
                "(available: low, medium, high)"
            )
        if "print timeout after" in low or "print-timeout" in low and "partial" in low:
            return (
                "harness print-timeout expired with turn in progress "
                "(partial output; not a clean residual)"
            )
        if "a headless run cannot ask for approval" in low:
            return (
                "grok refused a shell command under acceptEdits. next: "
                "OF_TRUST=auto of spawn the same packet (grok reviews each command)"
            )
        return None

    @staticmethod
    def refuse_line(extracted: dict[str, Any], errs: list[str]) -> str:
        from of_adapters import StreamJson
        detail = "; ".join(errs)
        blob = f"{extracted!r} {detail}"
        hint = SpawnResidual.harness_refuse_hint(blob)
        if hint:
            return hint + " — " + detail
        status = extracted.get("status")
        prefix = "invalid residual extracted from stdout; not written: "
        if status in StreamJson.STATUSES:
            return prefix + detail
        return (
            prefix
            + f"stdout JSON is a harness envelope (status={status!r}); "
            + "no residual in structured_output/result/result_json/output; "
            + detail
        )

    @staticmethod
    def write(
        extracted: dict[str, Any] | None,
        packet: dict[str, Any],
        root: Path,
        dest: Path,
        rel: str,
    ) -> None:
        from of.pack import CodexNullOmit, validate_residual_for_packet
        if dest.exists() or not extracted:
            return
        viewed = CodexNullOmit.for_residual(extracted)
        if not isinstance(viewed, dict):
            viewed = extracted
        errs = validate_residual_for_packet(viewed, packet, root)
        if errs:
            print(SpawnResidual.refuse_line(extracted, errs))
            return
        dump_json(dest, viewed, skip_dir_fsync=True)
        print(f"residual extracted from stdout -> {rel}")


class ResidualLanding:
    """Spawn end: which bytes are the residual. One rule for every adapter (#361).

    The child-written ``packet.residual_path`` is the channel. Harness
    output (the codex ``-o`` sidecar ``OutputSchema.sidecar``, then the
    stream/stdout residual) is a fallback: promoted only when the child's
    file is missing or fails the gate, and the printed line names the
    source. A rejected child file is kept as ``logs/<child>.rejected.json``.
    Both fail: the child's file stays and the outcome is ``residual_invalid``.
    The gate is ``of validate --packet`` minus the pin (spawn pins next)
    and ScopeWrite (one changed set judges either source).
    """

    CHILD = "child_file"
    SIDECAR = "harness_sidecar"
    STDOUT = "harness_stdout"

    @staticmethod
    def errors(data: Any, packet: dict[str, Any], root: Path) -> list[str]:
        from of.pack import validate_residual_for_packet
        from of.residual_pin import KernelSha
        import copy

        if not isinstance(data, dict):
            return ["residual is not a JSON object"]
        errs, _stamped = KernelSha.validate(
            copy.deepcopy(data), packet, root, validate_residual_for_packet
        )
        return list(errs)

    @staticmethod
    def file_errors(path: Path, packet: dict[str, Any], root: Path) -> list[str] | None:
        """None = no file; [] = the file passes the gate."""
        if not path.is_file():
            return None
        data, err = try_load_json(path)
        if err:
            return [str(err)]
        return ResidualLanding.errors(data, packet, root)

    @staticmethod
    def sidecar_payload(path: Path) -> dict[str, Any] | None:
        from of.pack import extract_json_object
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        return SpawnResidual.from_event(extract_json_object(text))

    @staticmethod
    def promote(
        payload: dict[str, Any] | None,
        packet: dict[str, Any],
        root: Path,
        dest: Path,
    ) -> list[str]:
        """Write ``payload`` over ``dest`` when it passes; [] = promoted."""
        from of.pack import CodexNullOmit
        if not isinstance(payload, dict):
            return ["no residual JSON object"]
        viewed = CodexNullOmit.for_residual(payload)
        if not isinstance(viewed, dict):
            viewed = payload
        errs = ResidualLanding.errors(viewed, packet, root)
        if errs:
            return errs
        if dest.is_file():
            keep = dest.parent.parent / "logs" / f"{dest.stem}.rejected.json"
            write_field_bytes(field_home(root), keep, dest.read_bytes())
        dump_json(dest, viewed, skip_dir_fsync=True)
        return []

    @staticmethod
    def settle(
        packet: dict[str, Any],
        root: Path,
        dest: Path,
        rel: str,
        stdout_payload: dict[str, Any] | None,
    ) -> str | None:
        """Land the residual at ``dest``; return the source used, or None."""
        from of_adapters import OutputSchema
        sidecar = OutputSchema.sidecar(dest)
        child = ResidualLanding.file_errors(dest, packet, root)
        if child == []:
            if sidecar.is_file():
                print(
                    f"residual source={ResidualLanding.CHILD} -> {rel} "
                    f"(harness output kept as log {sidecar.name})"
                )
            return ResidualLanding.CHILD
        why = "missing" if child is None else f"invalid: {child[0]}"
        refused: list[str] = []
        candidates: list[tuple[str, dict[str, Any] | None]] = []
        if sidecar.is_file():
            candidates.append(
                (ResidualLanding.SIDECAR, ResidualLanding.sidecar_payload(sidecar))
            )
        if child is not None:
            candidates.append((ResidualLanding.STDOUT, stdout_payload))
        for label, payload in candidates:
            errs = ResidualLanding.promote(payload, packet, root, dest)
            if not errs:
                print(f"residual source={label} -> {rel} (child file {why})")
                return label
            refused.append(f"{label}: {errs[0]}")
        if child is None:
            for line in refused:
                print(f"harness output not promoted ({line})")
            # Missing file, no passing sidecar: the stdout extract (unchanged).
            SpawnResidual.write(stdout_payload, packet, root, dest, rel)
            return ResidualLanding.STDOUT if dest.is_file() else None
        print(
            f"{SpawnRecord.RESIDUAL_INVALID} {rel}: child file {why}; "
            + ("; ".join(refused) or "no harness output")
        )
        return None


def cleanup_scratch_dir(path: Path) -> None:
    """Remove an empty scratch dir. Nonempty is evidence; other OSError warns."""
    try:
        path.rmdir()
    except OSError as exc:
        if exc.errno in _EXPECTED_SCRATCH_RMDIR:
            return
        _warn_oserror("cleanup", exc)


class Interrupts:
    """Ctrl-C, SIGTERM and SIGHUP to ``of spawn``, delivered between steps.

    The default action would end only the watcher and leave the child alone.
    While held, a signal waits: a child must not start, and a record must not
    settle, half-way. ``release`` raises the signal that waited."""

    def __init__(self) -> None:
        self._saved: list[tuple[int, Any]] = []
        self._held = False
        self._pending: int | None = None

    def install(self) -> None:
        if threading.current_thread() is not threading.main_thread():
            return
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            signum = getattr(signal, name, None)
            # nohup: an ignored SIGHUP stays ignored.
            if signum is None or signal.getsignal(signum) is signal.SIG_IGN:
                continue
            self._saved.append((signum, signal.signal(signum, self._arrive)))

    def _arrive(self, signum: int, _frame: Any) -> None:
        if self._held:
            self._pending = signum
        else:
            raise KeyboardInterrupt(f"signal {signum}")

    def hold(self) -> None:
        self._held = True

    def release(self) -> None:
        self._held = False
        if self._pending is not None:
            signum, self._pending = self._pending, None
            raise KeyboardInterrupt(f"signal {signum}")

    def restore(self) -> None:
        while self._saved:
            signum, handler = self._saved.pop()
            signal.signal(signum, handler)


class TolerantStream:
    """stdout / stderr that may lose its reader (``| head``, a closed panel).

    A status line nobody reads is not a reason to stop a healthy child."""

    def __init__(self, base: Any) -> None:
        self._base = base

    def _try(self, action: Callable[[], Any]) -> Any:
        try:
            return action()
        except OSError:
            try:
                null = os.open(os.devnull, os.O_WRONLY)
                os.dup2(null, self._base.fileno())
                os.close(null)
            except (OSError, ValueError, AttributeError):
                pass
            return None

    def write(self, text: str) -> int:
        self._try(lambda: self._base.write(text))
        return len(text)

    def flush(self) -> None:
        self._try(self._base.flush)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._base, name)


class SpawnFlight:
    """One ``of spawn`` from claim to settled record.

    From the claim on, every exit settles the record: a started-only record
    without a process refuses the next ``of spawn``."""

    def __init__(self) -> None:
        self.gate = Interrupts()
        self._meta: dict[str, Any] = {}
        self._settle: Callable[..., None] | None = None

    def arm(self, meta: dict[str, Any], settle: Callable[..., None]) -> None:
        self._meta, self._settle = meta, settle

    def abandon(self, exc: BaseException) -> None:
        if self._settle is None or "outcome" in self._meta:
            return
        self.gate.hold()
        stopped = isinstance(exc, KeyboardInterrupt)
        self._settle("interrupted" if stopped else "error", ok=False)


def run_child(
    argv: list[str],
    root: Path,
    env: dict[str, str],
    timeout_s: float | None,
    on_stdout_line: Callable[[str], None] | None = None,
    on_start: Callable[["subprocess.Popen[str]"], None] | None = None,
    watch: ChildWatch | None = None,
    gate: Interrupts | None = None,
) -> "subprocess.CompletedProcess[str]":
    """subprocess.run with a process group and no stdin.

    stdin=/dev/null: a harness that prompts for approval fails fast on EOF
    instead of blocking invisibly on the leader's terminal until timeout.
    The wait ends as soon as the process ends. It ends earlier only for an
    explicit ``timeout_s`` or when ``watch`` finds the child hung: the whole
    process tree is killed and ChildStopped carries the captured output. Any other
    interruption (Ctrl-C, SIGTERM to of spawn) also kills the tree, so no
    child runs on without its watcher. ``gate`` holds signals while the child
    starts, and again once it ended; the caller releases it. Optional ``on_stdout_line``
    sees each stdout line as it arrives so stream-json can feed PULSE."""
    kwargs: dict[str, Any] = {
        "cwd": str(root),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "stdin": subprocess.DEVNULL,
        "text": True,
        "env": env,
    }
    if os.name == "posix":
        kwargs["start_new_session"] = True
    gate = gate or Interrupts()
    gate.hold()
    proc = subprocess.Popen(argv, **kwargs)
    tree = ChildTree(proc.pid)
    try:
        if OF_CHILD_ENV in env:
            register_spawned_child(proc.pid, env[OF_CHILD_ENV], session=os.name == "posix")
        if on_start is not None:
            on_start(proc)
    except BaseException:
        kill_child_tree(proc)
        proc.stdout.close()
        proc.stderr.close()
        proc.wait()
        raise
    out_chunks: list[str] = []
    err_chunks: list[str] = []

    def _read(
        pipe: Any,
        chunks: list[str],
        callback: Callable[[str], None] | None,
    ) -> None:
        try:
            for line in iter(pipe.readline, ""):
                chunks.append(line)
                if watch is not None:
                    watch.output()
                if callback is not None:
                    callback(line.rstrip("\n\r"))
        finally:
            try:
                pipe.close()
            except OSError:
                pass

    # ContextVars (active field home binding) are thread-local by default;
    # copy the launcher's context so stream milestones append to the bound
    # field's physical PULSE, not the legacy top-level scratch.
    ctx_out = contextvars.copy_context()
    ctx_err = contextvars.copy_context()
    t_out = threading.Thread(
        target=ctx_out.run,
        args=(_read, proc.stdout, out_chunks, on_stdout_line),
        daemon=True,
    )
    t_err = threading.Thread(
        target=ctx_err.run,
        args=(_read, proc.stderr, err_chunks, None),
        daemon=True,
    )
    t_out.start()
    t_err.start()
    deadline = None if timeout_s is None else time.monotonic() + timeout_s
    outcome = ""
    lingered = False
    try:
        gate.release()
        if watch is not None:
            watch.begin(tree)
        while True:
            left = None if deadline is None else deadline - time.monotonic()
            if left is not None and left <= 0:
                outcome = "timeout"
                break
            step = ChildIO.TICK_S if watch is not None else left
            if step is not None and left is not None:
                step = min(step, left)
            try:
                proc.wait(timeout=step)
                break
            except subprocess.TimeoutExpired:
                pass
            state = watch.tick() if watch is not None else ""
            if state == ChildWatch.HUNG:
                outcome = SpawnRecord.HUNG
                break
            if state == ChildWatch.LINGER:
                lingered = True
                break
        if not outcome and not lingered:
            # A tool process that outlives its harness may hold the pipes open.
            t_out.join(timeout=ChildIO.DRAIN_S)
            t_err.join(timeout=0 if t_out.is_alive() else ChildIO.DRAIN_S)
            if t_out.is_alive() or t_err.is_alive():
                ChildIO.stop(proc, t_out, t_err, tree)
        gate.hold()
    except BaseException:
        gate.hold()
        ChildIO.stop(proc, t_out, t_err, tree)
        raise
    if outcome:
        rc = ChildIO.stop(proc, t_out, t_err, tree)
        stopped = ChildStopped(
            argv,
            timeout_s or 0,
            output="".join(out_chunks),
            stderr="".join(err_chunks),
        )
        stopped.returncode = rc
        stopped.outcome = outcome
        raise stopped
    if lingered:
        # The work landed; only the exit is missing.
        ChildIO.stop(proc, t_out, t_err, tree)
        return subprocess.CompletedProcess(
            argv, 0, "".join(out_chunks), "".join(err_chunks)
        )
    return subprocess.CompletedProcess(
        argv, proc.returncode, "".join(out_chunks), "".join(err_chunks)
    )


def _pack_preflight(args: argparse.Namespace) -> SimpleNamespace | None:
    from of.pack import OwnsPathCoverage, ReviewScope, SharedWorktree, SliceLint, canonical_residual_rel, canonical_scratch_rel, child_is_packed, copy_workspace_with_owns, die_on_stale_packets, packed_children, packet_owns_paths, prior_wave_path_owners, require_child_id, require_owns_paths, same_wave_owns_path_conflict, spawn_is_blocked
    from of.regime import PlanIngress, done_when_for
    from of.spec import is_active_requirement, load_requirements, require_req_id, require_spec_intact
    from of_adapters import KNOWN_TOOLS, SpawnAdapterMissing
    root = find_root()
    ChildForge.refuse(root, "of pack")
    order = load_order(root)
    if args.role not in ROLES:
        die(f"invalid role: {args.role}")
    slice_text = args.slice or ""
    if getattr(args, "explain", False):
        doc = SliceLint.document(slice_text, phase=order.get("phase"))
        print(SliceLint.human(doc), end="")
        emit_event("pack", **SliceLint.event_fields(doc))
        if doc.get("whole_phase"):
            SliceLint.refuse_whole_phase(slice_text, phase=order.get("phase"))
        return
    require_spec_intact(root, order)
    fidelity = PlanIngress.hold_pack(root, order)
    if fidelity:
        die(fidelity)
    state = load_state(root)
    blocked, why = spawn_is_blocked(
        state, force=bool(getattr(args, "force_spawn", False))
    )
    if blocked:
        die(why)
    SliceLint.refuse_whole_phase(slice_text, phase=order.get("phase"))
    slice_note = SliceLint.long_note(slice_text)
    requires_tool = [t.strip().lower() for t in (getattr(args, "requires_tool", None) or [])]
    unknown = [t for t in requires_tool if t not in KNOWN_TOOLS]
    if unknown:
        die(
            f"unknown --requires-tool: {sorted(set(unknown))}; known tools: {KNOWN_TOOLS}"
        )
    seconds = BudgetSeconds.require(
        getattr(args, "seconds", None), where="of pack --seconds"
    )
    if args.allow_nested and int(order["caps"].get("max_depth", 1)) < 2:
        die("allow_nested exceeds ORDER caps.max_depth")
    wave = args.wave or state["wave"]
    packets = packed_children(root, int(wave))
    die_on_stale_packets(packets, order, int(wave))
    max_c = int(order["caps"].get("max_children", 4))
    if len(packets) >= max_c:
        die(f"max_children cap {max_c} reached")
    child_id = require_child_id(
        args.child_id or f"{args.role}_{uuid.uuid4().hex[:6]}"
    )
    already = child_is_packed(root, int(wave), child_id)
    if already:
        die(
            f"child_id {child_id} is already registered in wave {wave}; "
            "use of unpack before replacing an in-flight packet"
        )
    wdir = wave_dir(wave, root)
    residual_path = canonical_residual_rel(int(wave), child_id)
    scratch = canonical_scratch_rel(child_id)
    owns_paths_raw = [
        str(x) for x in (getattr(args, "owns_path", None) or []) if str(x).strip()
    ]
    owns_paths = require_owns_paths(root, owns_paths_raw) if owns_paths_raw else []
    live = packed_children(root, int(wave))
    review_scope: dict[str, Any] | None = None
    if str(args.role) in ReviewScope.REVIEW_ROLES:
        review_scope = ReviewScope.inherit(
            root, order, int(wave), str(args.role), live
        )
        slice_text = ReviewScope.apply_slice(
            slice_text, str(args.role), review_scope
        )
        slice_note = SliceLint.long_note(slice_text)
    for kind, message in SpawnAdapterMissing.pack_notes(len(live)):
        speak_warning(kind, message)
    implementers = [p for p in live if p.get("role") == "implementer"]
    if args.role == "implementer" and implementers:
        if not owns_paths:
            die(
                "wave already has an implementer; of pack --owns-path PATH "
                "(repeatable) so write sets are disjoint"
            )
        unbounded = [
            str(p.get("child_id") or "?")
            for p in implementers
            if not packet_owns_paths(p)
        ]
        if unbounded:
            die(
                "wave already has implementer "
                + ", ".join(unbounded)
                + " without owns_paths; cannot prove disjoint write sets. "
                "of unpack or pack the first child with --owns-path"
            )
    if owns_paths:
        conflict = same_wave_owns_path_conflict(live, child_id, owns_paths)
        if conflict:
            other, mine, theirs = conflict
            die(
                f"owns_path {mine} overlaps {theirs} owned by {other} "
                f"in wave {wave}; same-wave write sets must be disjoint"
            )
        from of.pack import cross_field_owns_path_conflict

        foreign = cross_field_owns_path_conflict(root, owns_paths)
        if foreign:
            other_field, mine, theirs = foreign
            die(
                f"owns_path {mine} overlaps {theirs} in open field {other_field}; "
                "sibling fields must keep disjoint in-flight write sets"
            )
        for other, prior, mine in prior_wave_path_owners(
            root, int(wave), owns_paths
        ):
            emit_wave_warning(
                "owns_path_prior",
                f"{mine} was owned by child {other} in wave {prior}. "
                f"new owner {child_id} in wave {wave}. "
                f"consider continuing {other} if this is the same slice.",
                plain=(
                    f"note: {mine} was owned by child {other} in wave {prior}.\n"
                    f"new owner {child_id} in wave {wave}.\n"
                    f"consider continuing {other} if this is the same slice."
                ),
            )
    for kind, message in OwnsPathCoverage.notes(
        role=str(args.role),
        slice_text=slice_text,
        owns=owns_paths,
        root=root,
        order=order,
    ):
        speak_warning(kind, message)
    if review_scope is not None:
        for kind, message in ReviewScope.notes(
            role=str(args.role),
            slice_text=slice_text,
            scope=review_scope,
        ):
            speak_warning(kind, message)
        speak_warning(ReviewScope.KIND, ReviewScope.note(review_scope))
    order_view: dict[str, Any] = {
        "id": order["id"],
        "rev": order["rev"],
        "mission": order["mission"],
        "phase": order["phase"],
        "done_when": done_when_for(order),
        "constraints": order["constraints"],
        "workspace": copy_workspace_with_owns(order["workspace"], owns_paths),
        "thresholds": order["thresholds"],
    }
    backlog_open = open_backlog(order)
    if backlog_open:
        order_view["backlog"] = backlog_open
    if order.get("spec_ref"):
        order_view["spec_ref"] = order["spec_ref"]
        order_view["spec_hash"] = order.get("spec_hash") or ""
    pinned_list = [
        str(x).strip()
        for x in (order.get("pinned_contracts") or [])
        if str(x).strip()
    ]
    if pinned_list:
        order_view["pinned_contracts"] = list(pinned_list)
        for owned_p in owns_paths:
            if owned_p in pinned_list or any(
                owned_p.startswith(pin + "/") for pin in pinned_list
            ):
                die(
                    f"owns_path {owned_p} is a pinned contract in ORDER.pinned_contracts; "
                    f"unpin with of patch --unpin-contract {owned_p} before assigning a child to write it"
                )
    owns = [
        require_req_id(x)
        for x in (getattr(args, "owns_requirement", None) or [])
    ]
    reqs = load_requirements(root)
    unowned_ids = [
        str(r.get("id"))
        for r in (reqs.get("requirements") or [])
        if is_active_requirement(r)
        and str(r.get("status") or "unowned") == "unowned"
        and not (r.get("owned_by") or [])
    ]
    already_owns = any(
        child_id in (r.get("owned_by") or [])
        for r in (reqs.get("requirements") or [])
        if is_active_requirement(r)
    )
    # Continuation: a child that already owns a binding ID may pack again
    # without claiming a new one. A child that owns nothing still must.
    if not owns and unowned_ids and not already_owns and (
        str(args.role) not in ReviewScope.REVIEW_ROLES
    ):
        die(
            "binding requirements are unowned; "
            "of pack --owns-requirement ID (repeatable). "
            f"unowned: {', '.join(unowned_ids[:12])}"
            + ("…" if len(unowned_ids) > 12 else "")
        )
    if owns:
        from of.spec import find_requirement

        for req_id in owns:
            item = find_requirement(reqs, req_id)
            if item is None:
                die(f"unknown requirement {req_id}; of spec --add first")
            others = [o for o in (item.get("owned_by") or []) if o != child_id]
            if others:
                die(
                    f"requirement {req_id} already owned by {others[0]}; "
                    "one exclusive owner per binding requirement"
                )
    if args.role == "implementer" and implementers and owns_paths:
        missing = SharedWorktree.unsheltered(root, child_id, implementers)
        if missing and not getattr(args, "force", False):
            die(
                SharedWorktree.note(missing)
                + " of pack --force to share one worktree anyway."
            )
    return SimpleNamespace(
        root=root,
        order=order,
        state=state,
        slice_text=slice_text,
        slice_note=slice_note,
        requires_tool=requires_tool,
        seconds=seconds,
        wave=wave,
        child_id=child_id,
        wdir=wdir,
        residual_path=residual_path,
        scratch=scratch,
        owns_paths=owns_paths,
        owns=owns,
        reqs=reqs,
        review_scope=review_scope,
        order_view=order_view,
        pinned_list=pinned_list,
        packets=packets,
    )


def cmd_pack(args: argparse.Namespace) -> None:
    from of.host_ram import AgentBand
    from of.pack import OwnedWrite, ScopeWrite, ScratchBind, SliceLint, canonical_packet_rel, canonical_template_rel, ensure_field_slave_md, order_bind_digest, packet_digest, render_prompt, residual_template, validate_packet
    from of.receipt import KernelVerify
    from of.regime import PlanCoverage
    from of.spec import OutsideVerifier, mark_requirements_owned, save_requirements
    from of.timeutil import sha256_text
    from of_adapters import ADAPTER_ORDER, AdapterHints, missing_tools
    ctx = _pack_preflight(args)
    if ctx is None:
        return
    root = ctx.root
    order = ctx.order
    state = ctx.state
    slice_text = ctx.slice_text
    slice_note = ctx.slice_note
    requires_tool = ctx.requires_tool
    seconds = ctx.seconds
    wave = ctx.wave
    child_id = ctx.child_id
    wdir = ctx.wdir
    residual_path = ctx.residual_path
    scratch = ctx.scratch
    owns_paths = ctx.owns_paths
    owns = ctx.owns
    reqs = ctx.reqs
    review_scope = ctx.review_scope
    order_view = ctx.order_view
    pinned_list = ctx.pinned_list

    packet = {
        "v": 1,
        "packet_id": f"pkt_{uuid.uuid4().hex}",
        "wave": wave,
        "child_id": child_id,
        "packed_at": utc_now(),
        "order_id": order["id"],
        "order_rev": order["rev"],
        "order_bind": order_bind_digest(order),
        "order": order_view,
        "slice": slice_text,
        "role": args.role,
        "residual_path": residual_path,
        "scratch_dir": scratch,
        "allow_nested": bool(args.allow_nested),
        "requires_tool": requires_tool,
        "budget": {
            "seconds": seconds,
        },
    }
    hints = AdapterHints.resolve_pack(
        order,
        int(wave),
        str(args.role),
        pack_tier=getattr(args, "model_tier", None),
        pack_model=getattr(args, "model", None),
    )
    if hints:
        AdapterHints.require_named_model(
            str(order.get("harness") or "") or None,
            hints,
            verb="pack",
        )
        packet["adapter_hints"] = AgentBand.stamp_effort(hints) or hints
    if order.get("spec_ref"):
        packet["spec_ref"] = order["spec_ref"]
        packet["spec_hash"] = order.get("spec_hash") or ""
        packet["reads_spec"] = True
    if owns:
        packet["owns_requirements"] = owns
    if owns_paths:
        packet["owns_paths"] = owns_paths
    if pinned_list:
        import hashlib as _hashlib

        pinned_map: dict[str, str] = {}
        for pin in pinned_list:
            p_abs = root / pin
            if p_abs.is_file():
                pinned_map[pin] = _hashlib.sha256(p_abs.read_bytes()).hexdigest()
            else:
                pinned_map[pin] = OwnedWrite.EMPTY
        packet["pinned_contracts"] = pinned_map
    packet.update(KernelVerify.pack_fields(args, reqs, owns))
    if review_scope:
        packet["review_scope"] = review_scope
    # Bind scratch before the hash. The dir may already hold a prior wave's
    # notes; those bytes are this packet's baseline, not a second writer.
    scratch_abs = root / physical_field_rel(root, scratch)
    scratch_abs.mkdir(parents=True, exist_ok=True)
    try:
        packet[ScratchBind.KEY] = ScratchBind.digest_tree(scratch_abs)
    except OSError as exc:
        die(
            f"cannot bind scratch for {child_id}: "
            f"{exc.strerror or exc.__class__.__name__}"
        )
    packet["packet_hash"] = packet_digest(packet)
    require_public_schema(packet, "packet.schema.json", "packet")
    errors = validate_packet(packet)
    if errors:
        die("invalid packet:\n  " + "\n  ".join(errors))
    canonical_out = canonical_packet_rel(int(wave), child_id)
    out_rel = str(args.out) if args.out else canonical_out
    # Sibling / nested fields: --out may be the logical contract path or the
    # physical path pack prints. Compare after physical_field_rel (idempotent
    # on .orderfield/fields/…).
    out_physical_rel = physical_field_rel(root, canonical_out)
    if physical_field_rel(root, out_rel) != out_physical_rel:
        expected = canonical_out
        if out_physical_rel != canonical_out:
            expected = f"{canonical_out} (or {out_physical_rel})"
        die(f"noncanonical --out {out_rel!r}; expected {expected}")
    out = safe_relative_path(root, out_physical_rel, "--out", reject_symlinks=True)
    if owns:
        # Ownership is written only once the cap check has passed: a refused
        # pack must not leave requirements owned by a child that never existed.
        mark_requirements_owned(reqs, child_id, owns)
        spec = spec_path(root)
        if spec.is_file():
            reqs["spec_hash"] = sha256_text(spec.read_text(encoding="utf-8"))
        save_requirements(reqs, root)
    (root / physical_field_rel(root, scratch)).mkdir(parents=True, exist_ok=True)
    (wdir / "packets").mkdir(parents=True, exist_ok=True)
    (wdir / "residuals").mkdir(parents=True, exist_ok=True)
    (wdir / "prompts").mkdir(parents=True, exist_ok=True)
    if requires_tool:
        blind = [
            a
            for a in ADAPTER_ORDER
            if a != "generic" and missing_tools(a, requires_tool)
        ]
        if blind:
            emit_wave_warning(
                "requires_tool",
                f"requires_tool={requires_tool}; these adapters will refuse: "
                + ", ".join(blind),
                plain=(
                    f"of: requires_tool={requires_tool}; these adapters will refuse: "
                    + ", ".join(blind)
                ),
            )
    dump_json(out, packet, skip_dir_fsync=True)
    # long_note claims write-success; emit only after the packet is on disk (#267).
    if slice_note:
        emit_wave_warning(
            SliceLint.WARN_KIND,
            slice_note,
            plain=f"of: note — {slice_note}",
        )
    ensure_field_slave_md(root)
    prompt = render_prompt(packet, root=root)
    dump_text(wdir / "prompts" / f"{child_id}.md", prompt, skip_dir_fsync=True)
    dump_json(
        field_artifact_path(
            root, canonical_template_rel(int(wave), child_id), "residual template"
        ),
        residual_template(packet),
        skip_dir_fsync=True,
    )
    ScopeWrite.rebase(root, packet, fresh=True)
    snapshot_session(root, "pack")
    pack_event: dict[str, Any] = {
        "child_id": child_id,
        "wave": int(wave),
        "residual": residual_path,
        "ok": True,
    }
    if packet.get("adapter_hints"):
        pack_event["adapter_hints"] = packet["adapter_hints"]
    emit_event("pack", **pack_event)
    print(out_physical_rel)
    print(
        f"child_id={child_id} wave={wave} "
        f"residual (awaiting)={physical_field_rel(root, residual_path)}"
    )
    if packet.get("adapter_hints"):
        print(f"adapter_hints={AdapterHints.format_line(packet['adapter_hints'])}")
    if str(args.role) == "verifier" and not str(packet.get("verify_cmd") or "").strip():
        pair_hint = OutsideVerifier.verifier_verify_cmd_hint(reqs)
        if pair_hint:
            emit_wave_warning(
                "verifier_verify_cmd",
                pair_hint,
                plain=f"of: note — {pair_hint}",
            )
    if str(args.role) == "implementer" and not str(packet.get("verify_cmd") or "").strip():
        emit_wave_warning(
            "implementer_verify_cmd",
            "implementer packet has no --verify-cmd; bind a deterministic "
            "command (for example `pnpm agent:verify`) so collect can attest "
            "a receipt",
            plain=(
                "of: note — implementer packet has no --verify-cmd; bind a "
                "deterministic command so collect can attest a receipt"
            ),
        )
    band_note = AgentBand.pack_note(order, len(ctx.packets) + 1)
    if band_note:
        print(band_note)
    PlanCoverage.emit_pack(root, order, claimed=PlanCoverage.claimed(packet))


def cmd_unpack(args: argparse.Namespace) -> None:
    """Release a packed child that never reported: delete its packet and
    its residual/claim leftovers. The wave cap is derived from packet files,
    so deleting the packet is the refund."""
    from of.doctor import DoctorSkew
    from of.pack import ScopeWrite, canonical_template_rel, load_packet, packed_children, packet_residual_file, require_child_id, require_packet_artifact_paths, scratch_nonempty
    from of.residual_pin import ResidualPin
    from of.spec import load_requirements, release_requirement_owner, save_requirements
    root = find_root()
    ChildForge.refuse(root, "of unpack")
    order = load_order(root)
    state = load_state(root)
    wave = args.wave or state["wave"]
    child_id = require_child_id(args.child_id)
    pkt_path = wave_dir(int(wave), root) / "packets" / f"{child_id}.json"
    if not pkt_path.is_file():
        die(f"no packet for {child_id} in wave {wave}")
    packet = load_packet(pkt_path)
    require_packet_artifact_paths(root, packet, pkt_path)
    res_file = packet_residual_file(root, packet)
    if res_file is not None:
        if not args.force:
            die(
                f"{child_id} already wrote a residual; collect/integrate it "
                "instead of unpacking (pass --force to discard the residual and unpack)"
            )
        try:
            res_file.unlink()
            inv = res_file.with_suffix(res_file.suffix + ".invalid.txt")
            if inv.is_file():
                inv.unlink()
        except OSError:
            pass
    if scratch_nonempty(root, packet) and not args.force:
        die(
            f"{child_id} has nonempty scratch (work may be in flight); "
            "pass --force to release anyway (scratch is kept)"
        )
    pkt_path.unlink()
    wdir = wave_dir(int(wave), root)
    for leftover in (
        wdir / "prompts" / f"{child_id}.md",
        field_artifact_path(
            root, canonical_template_rel(int(wave), child_id), "residual template"
        ),
        wdir / "spawns" / f"{child_id}.json",
        ChildClaim.path(root, packet),
        ScopeWrite.path(root, packet),
    ):
        if leftover is not None and leftover.is_file():
            leftover.unlink()
    ResidualPin.drop(wdir, child_id)
    from of.cli.spec_cmd import ReviewWitness

    ReviewWitness.drop(wdir, child_id)
    scratch_rel = packet.get("scratch_dir")
    if scratch_rel:
        scratch = safe_relative_path(root, scratch_rel, "packet scratch_dir")
        cleanup_scratch_dir(scratch)  # empty only; nonempty is evidence
    reqs = load_requirements(root)
    if release_requirement_owner(reqs, child_id):
        save_requirements(reqs, root)
    snapshot_session(root, "unpack")
    emit_event(
        "unpack",
        child_id=child_id,
        wave=int(wave),
        ok=True,
    )
    max_c = int(order.get("caps", {}).get("max_children", 4))
    print(f"unpacked {child_id} wave={wave}")
    print(f"packed_children={len(packed_children(root, int(wave)))} / {max_c}")
    DoctorSkew.emit_teardown(root, [child_id])


def cmd_render(args: argparse.Namespace) -> None:
    from of.pack import render_prompt, require_registered_packet
    from of.spec import require_spec_intact
    root = find_root()
    order = load_order(root)
    require_spec_intact(root, order)
    state = load_state(root)
    packet = require_registered_packet(
        root, args.packet, order=order, state=state
    )
    sys.stdout.write(
        render_prompt(
            packet,
            inline=bool(getattr(args, "inline", False)),
            root=root,
        )
    )


def cmd_handoff(args: argparse.Namespace) -> None:
    from of.pack import ScopeWrite, ensure_field_slave_md, render_prompt, require_registered_packet
    from of.spec import require_spec_intact
    packet_arg = getattr(args, "packet", None)
    machine = bool(getattr(args, "handoff_json", False))
    inline = bool(getattr(args, "inline", False))
    if packet_arg and machine:
        die("of handoff --json is the mid-epic field packet; omit --packet")
    if inline and not packet_arg:
        die("--inline is for the child prompt; pass --packet")
    if not packet_arg:
        from of.cli.ops import HandoffReport

        HandoffReport.emit_cmd(machine=machine)
        return
    root = find_root()
    ChildForge.refuse(root, "of handoff")
    order = load_order(root)
    require_spec_intact(root, order)
    state = load_state(root)
    packet = require_registered_packet(
        root, packet_arg, order=order, state=state
    )
    child_id = packet.get("child_id")
    if not child_id:
        die("packet missing child_id")
    wave = int(packet.get("wave") or load_state(root)["wave"])
    residual_rel = packet.get("residual_path") or (
        f".orderfield/waves/{wave:03d}/residuals/{child_id}.json"
    )
    wdir = wave_dir(wave, root)
    (wdir / "prompts").mkdir(parents=True, exist_ok=True)
    prompt_path = wdir / "prompts" / f"{child_id}.md"
    # One generation: SLAVE.md and the prompt (snapshot paths) and the
    # claim land together, so LIVE == CURRENT after handoff.
    with field_lock(root, "handoff"):
        ensure_field_slave_md(root)
        dump_text(
            prompt_path,
            render_prompt(
                packet,
                inline=bool(getattr(args, "inline", False)),
                root=root,
            ),
        )
        ChildClaim.write(
            root,
            packet,
            mode="handoff",
            harness=str(order.get("harness") or os.environ.get("OF_ADAPTER") or ""),
        )
        ScopeWrite.rebase(root, packet)
    print(f"child_id={child_id}")
    print(f"prompt={prompt_path}")
    print(f"residual (awaiting)={physical_field_rel(root, str(residual_rel))}")
    emit_event(
        "handoff",
        kind="child",
        child_id=str(child_id),
        wave=wave,
        ok=True,
    )
    print(
        "That file is the entire message to the child. "
        "Do not truncate. Do not tell the child to re-run render."
    )




def _spawn_preflight(args: argparse.Namespace) -> SimpleNamespace:
    from of.pack import render_prompt, require_child_id, require_registered_packet, spawn_is_blocked
    from of.spec import require_spec_intact
    from of_adapters import ChildWorktree, HostMcp, INLINE_CONTRACT_ADAPTERS, OperatorAction, SensorTrust, SpawnAdapterMissing, TRUST_ENV, WriteFloor, missing_tools, named_adapter, pick_adapter, resolve_trust_profile, spawn_env_mode
    root = find_root()
    ChildForge.refuse(root, "of spawn")
    order = load_order(root)
    require_spec_intact(root, order)
    state = load_state(root)
    packet = require_registered_packet(
        root, args.packet, order=order, state=state
    )
    blocked, why = spawn_is_blocked(
        state,
        force=bool(args.force_spawn),
        reason=str(getattr(args, "reason", None) or ""),
    )
    if blocked:
        die(why)
    if args.force_spawn and state.get("spawn_blocked"):
        emit_wave_warning(
            "force_spawn",
            f"--force-spawn past escalate_up: {getattr(args, 'reason', '')}",
        )
    adapter = pick_adapter(args.adapter, order.get("harness"))
    env_adapter = (os.environ.get("OF_ADAPTER") or "").strip()
    if not args.adapter and env_adapter and env_adapter != adapter:
        emit_wave_warning(
            "adapter_pin",
            f"OF_ADAPTER={env_adapter} ignored: ORDER.harness={adapter} pins "
            "the adapter (of spawn --adapter overrides; of patch --harness "
            "changes the pin)",
        )
    SpawnAdapterMissing.refuse_implicit_spawn(
        explicit=getattr(args, "adapter", None),
        picked=adapter,
        named=named_adapter(args.adapter, order.get("harness")),
    )
    child_id = require_child_id(packet.get("child_id"), "packet child_id")
    wave = packet.get("wave") or state["wave"]
    profile = resolve_trust_profile()
    speak_warning(WriteFloor.UNSUPPORTED_KIND, WriteFloor.speak_line(adapter, profile))
    speak_warning(
        SensorTrust.KIND,
        SensorTrust.speak_line(
            adapter, profile, packet,
            existing=os.environ.get(SensorTrust.OPENCODE_ENV),
        ),
    )
    speak_warning(WriteFloor.HOST_KIND, WriteFloor.host_advisory(adapter, root))
    if (
        profile == "conservative"
        and adapter in PRINT_MODE_ADAPTERS
        and (packet.get("owns_paths") or packet.get("role") == "implementer")
    ):
        speak_warning(
            "trust_conservative",
            f"{TRUST_ENV}=conservative: {adapter} runs headless with no "
            "approval prompt, so a child that must write files can exit with "
            "no residual. Default write-floor is OF_TRUST=auto-edit; "
            "yolo is never implied.",
        )
    wdir = wave_dir(int(wave), root)
    residual_rel = str(packet["residual_path"])
    residual_abs = field_artifact_path(root, residual_rel, "packet residual_path")
    residual_abs.parent.mkdir(parents=True, exist_ok=True)
    required = [str(t).strip().lower() for t in (packet.get("requires_tool") or [])]
    lacking = missing_tools(adapter, required)
    if lacking and not args.force_tool:
        die(
            f"adapter {adapter} lacks required tools {sorted(set(lacking))} "
            f"(packet requires_tool={required}); pick --adapter with those tools "
            "or use --force-tool to acknowledge the capability override"
        )
    timeout_s = BudgetSeconds.resolve_spawn(packet, getattr(args, "timeout", None))
    hang_s = hang_seconds(getattr(args, "hang_seconds", None))
    progress_seconds()  # refuse a bad value before the claim
    force_reason = str(getattr(args, "reason", None) or "")
    if not args.dry_run:
        ChildClaim.refuse_second_writer(
            root, packet, force=bool(args.force_spawn), reason=force_reason
        )
    print_cost_disclaimer()
    env_mode = spawn_env_mode()
    operator_actions = OperatorAction.actions(trust=profile, env_mode=env_mode)
    speak_warning(OperatorAction.KIND, OperatorAction.speak_line(operator_actions))
    mcp_mode = HostMcp.mode(adapter)
    speak_warning(HostMcp.KIND, HostMcp.speak_line(adapter, mcp_mode))
    # The child, ScopeWrite and verify_cmd must see one checkout: a record
    # that cannot be honored refuses here for every adapter.
    worktree = ChildWorktree.recorded_path(load_worktrees(root), child_id)
    if worktree is not None:
        worktree, _common, _gitdir = ChildWorktree.verified(
            worktree, field_home(root), child_id
        )
    prompt = render_prompt(
        packet,
        inline=adapter in INLINE_CONTRACT_ADAPTERS,
        root=root,
    )
    (wdir / "prompts").mkdir(parents=True, exist_ok=True)
    prompt_path = wdir / "prompts" / f"{child_id}.md"
    pasted = adapter == "generic" and not os.environ.get("OF_AGENT")
    # Snapshot paths (SLAVE.md, the prompt, session.json) land only in a
    # WAL generation under the lock, so LIVE == CURRENT after spawn.
    return SimpleNamespace(
        root=root,
        order=order,
        state=state,
        packet=packet,
        adapter=adapter,
        child_id=child_id,
        wave=wave,
        profile=profile,
        wdir=wdir,
        residual_rel=residual_rel,
        residual_abs=residual_abs,
        timeout_s=timeout_s,
        hang_s=hang_s,
        force_reason=force_reason,
        env_mode=env_mode,
        operator_actions=operator_actions,
        mcp_mode=mcp_mode,
        prompt=prompt,
        prompt_path=prompt_path,
        pasted=pasted,
        worktree=worktree,
    )


def _relocate_promoted_child(
    old_home: Path, new_home: Path, wave: int, child_id: str
) -> None:
    """Move artifacts an in-flight child wrote to the stale legacy home.

    ``of new`` promotes ``.orderfield/`` to ``.orderfield/fields/<id>/`` while
    the spawn wrapper waits. Anything the child wrote afterwards under the old
    canonical path is moved to the same place in the new home, never copied
    twice (#464).
    """
    wold = old_home / "waves" / f"{int(wave):03d}"
    wnew = new_home / "waves" / f"{int(wave):03d}"
    rels = (
        f"residuals/{child_id}.json",
        f"scope/{child_id}.json",
        f"spawns/{child_id}.json",
        f"logs/{child_id}.log",
        f"prompts/{child_id}.md",
        f"prompts/{child_id}.RESIDUAL.template.json",
        f"packets/{child_id}.json",
    )
    for rel in rels:
        src = wold / rel
        dst = wnew / rel
        if not (src.is_file() or src.is_symlink()):
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                shutil.move(str(src), str(dst))
            else:
                src.unlink()
        except OSError:
            continue
    old_scratch = old_home / "work" / "scratch" / child_id
    new_scratch = new_home / "work" / "scratch" / child_id
    if old_scratch.is_dir() and not old_scratch.is_symlink():
        for dirpath, _dirnames, names in os.walk(old_scratch):
            base = Path(dirpath)
            rel_dir = base.relative_to(old_scratch)
            (new_scratch / rel_dir).mkdir(parents=True, exist_ok=True)
            for name in names:
                src = base / name
                dst = new_scratch / rel_dir / name
                try:
                    if not dst.exists():
                        shutil.move(str(src), str(dst))
                    else:
                        src.unlink()
                except OSError:
                    continue
        try:
            shutil.rmtree(old_scratch)
        except OSError:
            pass
    for parent in (
        wold / "residuals", wold / "scope", wold / "spawns",
        wold / "logs", wold / "prompts", wold / "packets", wold,
        old_home / "waves", old_home / "work" / "scratch", old_home / "work",
    ):
        try:
            parent.rmdir()
        except OSError:
            pass


def _normalize_promoted_result_ref(root: Path, residual: Path) -> None:
    """A mid-flight promotion moves scratch; keep the child's result_ref valid."""
    if not residual.is_file():
        return
    try:
        data = load_json(residual)
    except (OSError, SystemExit, ValueError, TypeError):
        return
    if not isinstance(data, dict):
        return
    ref = data.get("result_ref")
    if not isinstance(ref, str) or not ref.startswith(".orderfield/"):
        return
    if ref.startswith(".orderfield/fields/"):
        return
    mapped = physical_field_rel(root, ref)
    if mapped == ref or not (root / mapped).is_file() or (root / ref).is_file():
        return
    data["result_ref"] = mapped
    try:
        dump_json(residual, data, skip_dir_fsync=True)
    except OSError:
        pass


def cmd_spawn(args: argparse.Namespace) -> None:
    flight = SpawnFlight()
    streams = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = (TolerantStream(stream) for stream in streams)
    flight.gate.install()
    try:
        _spawn(args, flight)
        flight.gate.release()
    except BaseException as exc:
        flight.abandon(exc)
        raise
    finally:
        flight.gate.restore()
        sys.stdout.flush()
        sys.stdout, sys.stderr = streams


def _spawn(args: argparse.Namespace, flight: SpawnFlight) -> None:
    from of.notify import notify
    from of.pack import OwnedWrite, ReviewScope, ScopeWrite, ensure_field_slave_md, validate_residual_for_packet
    from of.field import newest_mtime
    from of.progress import ChildReport
    from of.residual_pin import KernelSha, ResidualPin
    from of_adapters import AdapterHints, AdapterResume, AgyDeniedActions, HostMcp, OperatorAction, OutputSchema, SensorTrust, StreamJson, WriteFloor, build_spawn_argv, spawn_env
    ctx = _spawn_preflight(args)
    root = ctx.root
    order = ctx.order
    state = ctx.state
    packet = ctx.packet
    adapter = ctx.adapter
    child_id = ctx.child_id
    wave = ctx.wave
    profile = ctx.profile
    wdir = ctx.wdir
    residual_rel = ctx.residual_rel
    residual_abs = ctx.residual_abs
    timeout_s = ctx.timeout_s
    hang_s = ctx.hang_s
    force_reason = ctx.force_reason
    env_mode = ctx.env_mode
    operator_actions = ctx.operator_actions
    mcp_mode = ctx.mcp_mode
    prompt = ctx.prompt
    prompt_path = ctx.prompt_path
    pasted = ctx.pasted
    worktree = ctx.worktree
    checkout = worktree or root

    with field_lock(root, "spawn"):
        ensure_field_slave_md(root)
        dump_text(prompt_path, prompt)
        if pasted:
            if not args.dry_run:
                # A pasted prompt is a handoff: claim it like of handoff does.
                ChildClaim.write(root, packet, mode="handoff", harness="generic")
                ScopeWrite.rebase(root, packet)
            snapshot_session(root, "spawn")
    if pasted:
        emit_event(
            "spawn",
            adapter=adapter,
            child_id=child_id,
            mode="handoff",
            ok=True,
            **OperatorAction.event_fields(operator_actions),
            **WriteFloor.event_fields(adapter, profile),
        )
        print(f"adapter=generic child_id={child_id} mode=handoff")
        print(f"prompt={prompt_path}")
        print(f"residual={physical_field_rel(root, residual_rel)}")
        print(
            "Paste the prompt into any agent. The child must write the residual JSON."
        )
        if args.dry_run:
            print("dry-run argv:")
            print("generic-handoff <prompt>")
        return
    sensor_writes = SensorTrust.write_globs(
        packet,
        str(field_home(root).resolve())
        if worktree is not None
        else physical_field_rel(root, ".orderfield/ORDER.json")[: -len("/ORDER.json")],
    )
    meta_path = wdir / "spawns" / f"{child_id}.json"
    owned_baseline = OwnedWrite.snapshot(root, packet)
    initial_started = utc_now()
    prior_review = None
    prior_session: dict[str, Any] | None = None
    if meta_path.is_file():
        try:
            prior_data = load_json(meta_path)
            if isinstance(prior_data, dict):
                prior_review = SpawnRecord.review_snapshot(prior_data)
                # A baseline of another checkout says nothing about this one.
                if isinstance(prior_data.get(OwnedWrite.DIGEST_KEY), dict) and (
                    prior_data.get("checkout") or str(root)
                ) == str(checkout):
                    owned_baseline = prior_data[OwnedWrite.DIGEST_KEY]
                if args.dry_run and prior_data.get("started_at"):
                    initial_started = prior_data["started_at"]
                # A prior attempt of the SAME child may have minted a session
                # the kernel harvested from its stdout (timeout kill). The
                # adapter match is enforced in AdapterResume.argv_flags.
                if str(prior_data.get("session_id") or "").strip():
                    prior_session = prior_data
        except Exception:
            pass
    argv = build_spawn_argv(
        adapter,
        prompt,
        packet,
        residual_abs,
        dry_run=bool(args.dry_run),
        worktree=worktree,
        field_home=field_home(root),
        sensor_writes=sensor_writes,
        prior_meta=prior_session,
        timeout_s=timeout_s,
    )
    meta: dict[str, Any] = {
        "child_id": child_id,
        "adapter": adapter,
        "argv_preview": argv_preview(argv),
        "wave": wave,
        "packet": str(Path(args.packet)),
        "residual": residual_rel,
        "started_at": initial_started,
        "launcher": SpawnRecord.launcher(),
        "hang_s": hang_s,
        "attempt_id": uuid.uuid4().hex,
        "dry_run": bool(args.dry_run),
        "trust": profile,
        "env_mode": env_mode,
        "mcp_mode": mcp_mode,
        OwnedWrite.DIGEST_KEY: owned_baseline,
    }
    if worktree is not None:
        meta["checkout"] = str(worktree)
    if force_reason.strip():
        meta["force_reason"] = force_reason.strip()
    WriteFloor.apply_meta(meta, adapter, profile)
    OperatorAction.apply_meta(meta)
    sensor_mode = SensorTrust.mode(
        adapter, profile, packet,
        existing=os.environ.get(SensorTrust.OPENCODE_ENV),
    )
    if sensor_mode:
        meta[SensorTrust.KIND] = sensor_mode
    model_name = AdapterHints.spawn_model(adapter, packet)
    if model_name:
        meta["model_hint"] = model_name
    log_path = wdir / "logs" / f"{child_id}.log"

    def refresh_layout() -> None:
        """Resolve the new nested home if ``of new`` promoted mid-flight."""
        nonlocal wdir, residual_abs, prompt_path, meta_path, log_path
        home = field_home(root)
        of_root = of_dir(root)
        try:
            home_res = home.resolve()
            of_res = of_root.resolve()
        except OSError:
            return
        if home_res != of_res:
            return
        fid = str(order.get("id") or "")
        if not fid:
            return
        new_home = fields_dir(root) / fid
        if not (new_home / "ORDER.json").is_file():
            return
        if (of_root / "ORDER.json").is_file():
            return
        old_home = home
        set_field_home(new_home)
        _relocate_promoted_child(old_home, new_home, int(wave), str(child_id))
        wdir = wave_dir(int(wave), root)
        residual_abs = field_artifact_path(root, residual_rel, "packet residual_path")
        _normalize_promoted_result_ref(root, residual_abs)
        prompt_path = wdir / "prompts" / f"{child_id}.md"
        meta_path = wdir / "spawns" / f"{child_id}.json"
        log_path = wdir / "logs" / f"{child_id}.log"

    if args.dry_run:
        meta.update(outcome="dry_run", ok=True, ended_at=utc_now(), exit=None)
    elif packet.get("role") in ReviewScope.REVIEW_ROLES:
        meta["review_start"] = prior_review  # claim precedes launch preparation
    flight.gate.hold()
    prior = SpawnRecord.claim_started(
        root,
        meta_path,
        meta,
        force=bool(args.force_spawn),
        dry_run=bool(args.dry_run),
    )
    if prior is not None:
        speak_warning(
            "spawn_in_flight",
            f"overriding in-flight spawn record {meta_path} "
            f"(recorded pid={SpawnRecord.pid_label(prior)} not running)",
        )

    previous_residual_sha = None

    def review_result_unchanged() -> bool:
        from of.residual_pin import ResidualPin
        return (previous_residual_sha is not None and residual_abs.is_file()
                and ResidualPin.digest(residual_abs) == previous_residual_sha)

    def finalize(outcome: str, *, reused_result: bool | None = None, **extra: Any) -> None:
        """Every spawn outcome lands here: never leave started-only metadata."""
        from of.notify import notify
        refresh_layout()
        if reused_result is None:
            reused_result = review_result_unchanged()
        if reused_result:
            if prior_review is None:
                meta.pop("review_start", None)
            else:
                meta["review_start"] = prior_review
                meta["review_result_reused"] = True
        meta.update(extra)
        meta["outcome"] = outcome
        meta["ended_at"] = utc_now()
        if "exit" not in meta:
            meta["exit"] = extra.get("exit")
        dump_json(meta_path, meta)
        notify(
            "spawn",
            kind="spawn_settle",
            child_id=child_id,
            field=str(order.get("id") or ""),
            order_id=str(order.get("id") or ""),
            wave=int(wave),
            adapter=adapter,
            outcome=outcome,
            ok=bool(meta.get("ok")),
            exit=meta.get("exit"),
            residual_present=bool(
                meta.get("residual_present", residual_abs.exists())
            ),
            **({"timeout_s": meta["timeout_s"]} if "timeout_s" in meta else {}),
        )

    flight.arm(meta, finalize)
    flight.gate.release()

    def settle_session() -> None:
        refresh_layout()
        with field_lock(root, "spawn"):
            snapshot_session(root, "spawn")
    print(f"adapter={adapter} child_id={child_id}")
    print(f"residual={physical_field_rel(root, residual_rel)}")
    if args.dry_run:
        settle_session()
        emit_event(
            "spawn",
            adapter=adapter,
            child_id=child_id,
            outcome="dry_run",
            ok=True,
            **OperatorAction.event_fields(operator_actions),
            **WriteFloor.event_fields(adapter, profile),
        )
        print("dry-run argv:")
        print(argv_preview(argv))
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    OutputSchema.sidecar(residual_abs).unlink(missing_ok=True)  # not a prior flight's
    ScopeWrite.rebase(root, packet)

    def write_log(stdout: Any, stderr: Any) -> None:
        refresh_layout()

        def text_of(chunk: Any) -> str:
            if chunk is None:
                return ""
            if isinstance(chunk, bytes):
                return chunk.decode("utf-8", errors="replace")
            return str(chunk)

        body = (f"# stdout\n{redact_text(text_of(stdout))}\n\n"
                f"# stderr\n{redact_text(text_of(stderr))}\n")
        write_field_bytes(field_home(root), log_path, body.encode("utf-8"))

    def fail(outcome: str, message: str, **extra: Any) -> None:
        from of_adapters import OperatorAction, WriteFloor
        finalize(outcome, ok=False, log=str(log_path), **extra)
        settle_session()
        emit_event(
            "spawn",
            adapter=adapter,
            child_id=child_id,
            outcome=outcome,
            ok=False,
            **{k: v for k, v in extra.items() if k in ("timeout_s", "hang_s")},
            **OperatorAction.event_fields(operator_actions),
            **WriteFloor.event_fields(adapter, profile),
        )
        ChildReport.emit(root, packet, meta)
        die(message)

    # The child gets the field binding explicitly: bind_active_field only
    # reads OF_FIELD, so a sibling-field child running `of spec ...` would
    # otherwise hit the roster and exit 2.
    child_env = spawn_env(adapter)
    sensor_env = SensorTrust.env(
        adapter,
        profile,
        packet,
        sensor_writes,
        existing=child_env.get(SensorTrust.OPENCODE_ENV),
        outside=field_home(root) if worktree is not None else None,
    )
    for key, value in sensor_env.items():
        if value is None:
            child_env.pop(key, None)
        else:
            child_env[key] = value
    child_env[OF_FIELD_ENV] = str(order["id"])
    child_env[OF_CHILD_ENV] = str(child_id)
    if worktree is not None:
        # Scripted agents (OF_AGENT) find the field from here; a worktree
        # has no .orderfield/.
        child_env["PWD"] = str(worktree)
        child_env["OF_FIELD_HOME"] = str(field_home(root).resolve())
    # A harness with an isolated HOME still shares its launcher's registry.
    child_env[OF_SPAWN_REGISTRY_ENV] = str(spawn_registry_path().absolute())
    scratch_rel = packet.get("scratch_dir")
    scratch_abs = (
        field_artifact_path(root, str(scratch_rel), "packet scratch_dir")
        if scratch_rel
        else None
    )
    prior_home = child_env.get("HOME") or child_env.get("USERPROFILE")
    applied_mcp = HostMcp.apply(
        adapter, child_env, scratch_abs, parent=os.environ
    )
    mcp_overlay = None
    if applied_mcp == HostMcp.ISOLATE:
        now_home = child_env.get("HOME")
        if now_home and now_home != prior_home:
            mcp_overlay = now_home
    if applied_mcp != mcp_mode:
        meta["mcp_mode"] = applied_mcp
    from of.cli.ops import PulseProgress

    last_residual: dict[str, Any] | None = None
    last_session_id = ""
    last_progress = ""

    def on_stdout_line(line: str) -> None:
        from of_adapters import AdapterResume, StreamJson
        nonlocal last_residual, last_session_id, last_progress
        event = StreamJson.parse_line(line)
        if event is None:
            return
        found = StreamJson.residual(event)
        if found is not None:
            last_residual = found
        sid = AdapterResume.from_event(event)
        if sid:
            last_session_id = sid
        note = StreamJson.milestone(event)
        if note:
            PulseProgress.append(root, packet, note)
            if note != last_progress:
                last_progress = note
                message = bounded_warning_message(note)
                emit_event(
                    "spawn_progress",
                    child_id=child_id,
                    wave=int(wave),
                    kind="milestone",
                    message=message,
                    ok=True,
                )
                watch.shown()
                if not json_events_enabled():
                    print(
                        f"spawn progress {child_id}: {message}",
                        file=sys.stderr,
                        flush=True,
                    )

    review_start = None
    if "review_start" in meta:
        from of.cli.spec_cmd import ReviewWitness

        review_tree = checkout.expanduser().resolve()
        review_start = ReviewWitness.snapshot(root, packet, review_tree)
        review_start["checkout"] = str(review_tree)
        meta["review_start"] = review_start
        if residual_abs.is_file():
            previous_residual_sha = ResidualPin.digest(residual_abs)
        dump_json(meta_path, meta)

    def say(kind: str, message: str) -> None:
        """One live line for the user: a JSON event, or plain stderr."""
        emit_event(
            "spawn_progress",
            child_id=child_id,
            wave=int(wave),
            kind=kind,
            message=bounded_warning_message(message),
            ok=kind != ChildWatch.HUNG,
        )
        if not json_events_enabled():
            print(f"spawn progress {child_id}: {message}", file=sys.stderr, flush=True)

    def newest_scratch() -> float | None:
        found = newest_mtime(scratch_abs) if scratch_abs is not None else None
        return found[0] if found else None

    def on_change(seen: ChildWatch, now_state: str) -> None:
        silent = fmt_age(seen.silence())
        if now_state == ChildWatch.QUIET:
            then = (
                f"stopped as hung at {fmt_age(seen.hang_s)}"
                if seen.hang_s else "it is never stopped (--hang-seconds 0)"
            )
            say(now_state, f"quiet {silent}: no output, scratch write or CPU; {then}")
            notify(
                "spawn", kind="spawn_quiet", child_id=child_id, wave=int(wave),
                field=str(order.get("id") or ""), silent_s=int(seen.silence()),
            )
        elif now_state == ChildWatch.HUNG:
            say(now_state, f"hung: no sign of life for {silent}; stopping it")
        elif now_state == ChildWatch.LINGER:
            say(now_state, f"valid residual landed, process silent {silent}; closing it")
        else:
            say(now_state, f"active again ({seen.sign})")

    def on_progress(seen: ChildWatch) -> None:
        text = (
            f"running {fmt_age(time.time() - seen.started)}, last sign "
            f"{fmt_age(seen.silence())} ago ({seen.sign})"
        )
        say("heartbeat", f"{text}: {last_progress}" if last_progress else text)

    def save_activity(doc: dict[str, Any]) -> None:
        refresh_layout()
        meta["activity"] = doc
        dump_json(meta_path, meta, skip_dir_fsync=True)

    landed_sha: str | None = None

    def residual_landed() -> bool:
        """A new valid residual. The gate runs once per new content."""
        nonlocal landed_sha
        if not residual_abs.is_file():
            return False
        sha = ResidualPin.digest(residual_abs)
        if sha in (landed_sha, launch_residual_sha):
            return False
        landed_sha = sha
        return SpawnRecord.residual_valid(root, packet, residual_abs)

    launch_residual_sha = (
        ResidualPin.digest(residual_abs) if residual_abs.is_file() else None
    )
    watch = ChildWatch(
        hang_s=hang_s,
        scratch_mtime=newest_scratch,
        landed=residual_landed,
        on_change=on_change,
        on_progress=on_progress,
        save=save_activity,
    )
    StopRequest.take(meta_path)  # a stop asked of a prior attempt
    field_before = ScopeWrite.snapshot(root) if worktree is not None else None
    try:
        proc = run_child(
            argv,
            checkout,
            child_env,
            timeout_s,
            watch=watch,
            gate=flight.gate,
            on_stdout_line=on_stdout_line,
            on_start=lambda child: SpawnRecord.stamp_pid(
                meta_path, meta, int(getattr(child, "pid", 0) or 0)
            ),
        )
    except FileNotFoundError:
        HostMcp.cleanup(mcp_overlay)
        write_log("", f"binary not found: {argv[0]}")
        fail("missing_binary", f"binary not found for adapter={adapter}", exit=None)
    except ChildStopped as exc:
        HostMcp.cleanup(mcp_overlay)
        write_log(exc.stdout, exc.stderr)
        SpawnResidual.write(
            SpawnResidual.payload(last_residual, exc.output or exc.stdout),
            packet,
            root,
            residual_abs,
            residual_rel,
        )
        ScopeWrite.record_exit(root, packet)
        if residual_abs.is_file():
            # residual_present=True below requires a pin (collect fails closed).
            ResidualPin.pin(wdir, str(child_id), residual_abs, by="spawn")
        # Keep the session the child minted, even when the ceiling killed it:
        # a re-spawn of the same packet continues that session instead of
        # starting over. Only when the residual did not land (its own
        # session_id would take precedence at re-spawn).
        reported_sid = last_session_id or AdapterResume.from_stdout(
            exc.output or getattr(exc, "stdout", "") or ""
        )
        if reported_sid and not AdapterResume.session_id(
            AdapterResume.load(residual_abs)
        ):
            meta["session_id"] = reported_sid
            meta["session_adapter"] = adapter
            dump_json(meta_path, meta, skip_dir_fsync=True)
        captured = (
            f"{exc.output or getattr(exc, 'stdout', None) or ''}\n{exc.stderr or ''}"
        )
        stopped, _ok = SpawnRecord.outcome_for(
            exc.returncode,
            SpawnRecord.residual_valid(root, packet, residual_abs),
            residual_present=residual_abs.exists(),
            adapter=adapter,
            output=captured,
            timed_out=True,
        )
        if stopped == SpawnRecord.QUOTA_EXHAUSTED:
            finalize(
                stopped,
                ok=False,
                exit=exc.returncode,
                log=str(log_path),
                residual_present=residual_abs.exists(),
                **({} if timeout_s is None else {"timeout_s": timeout_s}),
            )
            settle_session()
            emit_event(
                "spawn",
                adapter=adapter,
                child_id=child_id,
                exit=exc.returncode,
                outcome=stopped,
                ok=False,
                **OperatorAction.event_fields(operator_actions),
                **WriteFloor.event_fields(adapter, profile),
            )
            print(
                f"exit={exc.returncode} "
                f"outcome={stopped} log={log_path}"
            )
            ChildReport.emit(root, packet, meta)
            raise SystemExit(1)
        hung = exc.outcome == SpawnRecord.HUNG
        fail(
            exc.outcome,
            (
                f"hung child_id={child_id}: no output, scratch write or CPU for "
                f"{fmt_age(watch.silence())}; stopped. log={log_path}. Re-run the "
                "same packet to continue its session, or raise "
                "of spawn --hang-seconds"
                if hung
                else BudgetSeconds.timeout_fail_message(
                    child_id, int(timeout_s or 0), log_path
                )
            ),
            **({"hang_s": hang_s} if hung else {"timeout_s": timeout_s}),
            residual_present=residual_abs.exists(),
            exit=exc.returncode,
        )
    except KeyboardInterrupt:
        # run_child already ended the child's process group.
        HostMcp.cleanup(mcp_overlay)
        ScopeWrite.record_exit(root, packet)
        if residual_abs.is_file():
            ResidualPin.pin(wdir, str(child_id), residual_abs, by="spawn")
        if last_session_id:
            meta["session_id"] = last_session_id
            meta["session_adapter"] = adapter
        finalize(
            "interrupted", ok=False, residual_present=residual_abs.is_file()
        )
        print(
            f"of: spawn interrupted; child {child_id} was stopped too. "
            "Re-run the same packet to continue",
            file=sys.stderr,
        )
        raise
    except SystemExit:
        HostMcp.cleanup(mcp_overlay)
        finalize("error", ok=False)
        raise
    except Exception as exc:  # PermissionError, ENOEXEC, E2BIG, OSError ...
        HostMcp.cleanup(mcp_overlay)
        write_log("", f"{exc.__class__.__name__}: {exc}")
        fail("error", f"spawn failed for adapter={adapter}: {exc.__class__.__name__}: {exc}")
    HostMcp.cleanup(mcp_overlay)
    stop_reason = StopRequest.take(meta_path)
    if stop_reason is not None and watch.tree is not None:
        watch.tree.reap()  # tools of stop could no longer see
    write_log(proc.stdout, proc.stderr)
    if proc.returncode != 0:
        emit_wave_warning(
            "spawn_exit",
            f"spawn exit={proc.returncode} log={log_path}",
            plain=f"spawn exit={proc.returncode} log={log_path}",
            exit=proc.returncode,
        )
        if stop_reason is None and proc.returncode is not None and (
            proc.returncode < 0 or proc.returncode >= 128
        ):
            # A kernel stop is recorded as timeout, hung, interrupted or
            # stopped. Any other signal exit means the launching
            # terminal/session took it down (dogfood #455 F2: exit 143 twice
            # at patch moments with no kernel kill path). Python reports the
            # signal as a negative returncode (-15); wrappers may report 128+n.
            signum = (
                -proc.returncode if proc.returncode < 0 else proc.returncode - 128
            )
            try:
                signame = signal.Signals(signum).name
            except ValueError:
                signame = str(signum)
            meta["signal"] = signum
            speak_warning(
                "spawn_signal",
                f"child {child_id} exited by signal {signum} ({signame}); "
                f"no of stop asked for it — a launching "
                f"terminal/session likely killed it. re-run the packet: "
                f"it continues its session",
            )
    # The child's file is the channel; harness output is a named fallback.
    ResidualLanding.settle(
        packet, root, residual_abs, residual_rel,
        SpawnResidual.payload(last_residual, proc.stdout),
    )
    # Compare the child's bytes before session, denial or SHA stamps change them.
    reused_result = review_result_unchanged()
    if not residual_abs.exists():
        hint = SpawnResidual.harness_refuse_hint(
            f"{proc.stdout or ''}\n{proc.stderr or ''}"
        )
        if hint:
            print(hint)
        print(f"no residual yet. log={log_path}")
    ScopeWrite.record_exit(root, packet)
    if worktree is not None:
        # The scope gate reads the worktree. The leader or a sibling may have
        # made these changes, so this is a note and not a violation.
        drift = ScopeWrite.drift(field_before, ScopeWrite.snapshot(root))
        if drift:
            meta["field_checkout_changed"] = drift[:50]
            speak_warning(
                "field_checkout_changed",
                f"{len(drift)} path(s) of the field checkout changed while "
                f"{child_id} ran in its worktree: {', '.join(drift[:5])}. "
                "Check that the child did not write there",
            )
    data, _ = try_load_json(residual_abs)

    def accept_merged(merged: Any) -> bool:
        """Keep the first valid merge. session_adapter lands only where the
        residual schema has it; the child's file is the channel."""
        from of.pack import validate_residual_for_packet
        nonlocal data
        if merged is data or validate_residual_for_packet(merged, packet, root):
            return False
        data = merged
        dump_json(residual_abs, data, skip_dir_fsync=True)
        return True

    reported_sid = last_session_id or AdapterResume.from_stdout(proc.stdout or "")
    if reported_sid and isinstance(data, dict):
        for merged in (
            AdapterResume.merge(data, reported_sid, adapter),
            AdapterResume.merge(data, reported_sid),
        ):
            if accept_merged(merged):
                break
    denied = AgyDeniedActions.reported(adapter, profile, proc.stdout or "")
    if denied:
        if isinstance(data, dict):
            accept_merged(AgyDeniedActions.merge(data, denied))
        print(f"denied_actions={','.join(denied)}")
        meta["denied_actions"] = denied
    valid = False
    if residual_abs.is_file():
        errs, stamped = KernelSha.validate(
            data, packet, root, validate_residual_for_packet
        )
        valid = not errs
        if stamped:
            dump_json(residual_abs, data, skip_dir_fsync=True)
        ResidualPin.pin(
            wdir, str(child_id), residual_abs, by="spawn",
            data=data if stamped else None,
        )
    outcome, ok = SpawnRecord.outcome_for(
        proc.returncode,
        valid,
        residual_present=residual_abs.exists(),
        adapter=adapter,
        output=f"{proc.stdout or ''}\n{proc.stderr or ''}",
    )
    if stop_reason is not None and not valid:
        outcome, ok = StopRequest.OUTCOME, False
        meta["stop_reason"] = stop_reason
    if review_start is not None and residual_abs.is_file():
        review_start["completed"] = ok and data.get("status") == "done"
    finalize(
        outcome,
        reused_result=reused_result,
        ok=ok,
        exit=proc.returncode,
        log=str(log_path),
        residual_present=residual_abs.exists(),
    )
    settle_session()
    emit_event(
        "spawn",
        adapter=adapter,
        child_id=child_id,
        exit=proc.returncode,
        outcome=meta["outcome"],
        ok=ok,
        **OperatorAction.event_fields(operator_actions),
        **WriteFloor.event_fields(adapter, profile),
    )
    print(f"exit={proc.returncode} outcome={meta['outcome']} log={log_path}")
    ChildReport.emit(root, packet, meta)
    _emit_drive_after_spawn(root, order, load_state(root), int(wave))
    if not ok:
        # The shell status is the child's result, like every other outcome.
        raise SystemExit(1)


def _commit_open_generation() -> None:
    """Commit the command's open WAL generation now (no-op without one)."""
    from of.wal import commit_open_generation

    commit_open_generation()


def _emit_drive_after_spawn(
    root: Path,
    order: dict[str, Any],
    state: dict[str, Any],
    wave: int,
) -> None:
    """Idle + residuals landed: print next COLLECT. Do not collect here."""
    if json_events_enabled():
        return
    from of.cli.ops import DriveAfterIntegrate

    DriveAfterIntegrate.emit_from_disk(
        root,
        order,
        state,
        wave,
        key_width=12,
        file=sys.stderr,
        with_next=True,
    )


def _kernel_verify_lines(
    root: Path, pkt: dict[str, Any], data: Any
) -> list[str]:
    """Collect lines for a done packet with ``verify_cmd`` (#356).

    Only ``--verify-req`` IDs are promoted from the kernel receipt. Every
    other owned ID is named: the receipt is evidence for it, not a stamp.
    """
    from of.receipt import KernelVerify
    from of.receipt import EvidenceReceipt

    if not isinstance(data, dict) or data.get("status") != "done":
        return []
    if not str(pkt.get("verify_cmd") or "").strip():
        return []
    rem_ev = str((data.get("residual") or {}).get("evidence") or "")
    cited = EvidenceReceipt.verifier_inputs(rem_ev).get("receipts") or []
    receipt_rel = str(cited[-1]) if cited else ""
    if not receipt_rel:
        return []
    child = str(pkt.get("child_id") or "?")
    stamped = KernelVerify.auto_verify_requirements(root, pkt, receipt_rel)
    stamped_set = set(stamped)
    bound = set(KernelVerify._bound_requirements(pkt))
    owned = [str(rid) for rid in (pkt.get("owns_requirements") or [])]
    # "not --verify-req" only for ids the packet did not bind. A bound id
    # that this receipt did not stamp (PAIR, superseded) must not wear that label.
    left = [rid for rid in owned if rid not in stamped_set and rid not in bound]
    held = [rid for rid in owned if rid not in stamped_set and rid in bound]
    lines: list[str] = []
    if stamped:
        lines.append(f"verified_by_kernel {child}: {', '.join(stamped)}")
    if left:
        lines.append(
            f"receipt_only {child}: {' '.join(left)} "
            f"(not --verify-req; {receipt_rel} is evidence, not a stamp)"
        )
    if held:
        lines.append(
            f"receipt_only {child}: {' '.join(held)} "
            f"(bound --verify-req, not stamped; {receipt_rel} is evidence, not a stamp)"
        )
    return lines


def cmd_collect(args: argparse.Namespace) -> None:
    from of.doctor import DoctorSkew
    from of.notify import notify
    from of.pack import ScopeWrite, Unclaimed, complete_stale_wave_recoverable, die_on_stale_packets, enforce_wave_child_caps, packed_children, packet_residual_file
    from of.regime import PlanWriteBack
    from of.residual_pin import ResidualPin
    refuse_child_forge("of collect")
    root = find_root()
    order = load_order(root)
    state = load_state(root)
    wave = args.wave or state["wave"]
    packets = packed_children(root, int(wave))
    if not packets:
        die(f"no packets in wave {wave}")
    if not complete_stale_wave_recoverable(root, packets, order):
        die_on_stale_packets(packets, order, int(wave))
    enforce_wave_child_caps(order, len(packets))
    by_id = {str(p.get("child_id") or ""): p for p in packets}
    for child in getattr(args, "accept_unclaimed", None) or []:
        if child not in by_id:
            die(f"--accept-unclaimed {child}: no such packet in wave {wave}")
        ChildClaim.write(root, by_id[child], mode=Unclaimed.ACCEPTED, harness="leader")
        print(f"accepted    {child} (leader owns its residual: rule={Unclaimed.RULE})")
    ok = 0
    bad = 0
    lost = 0
    collected_ids: list[str] = []
    scope_cache: dict[str, Any] = {}
    scope_skips: dict[str, list[str]] = {}
    for pkt in packets:
        child = str(pkt.get("child_id") or "?")
        rel = pkt.get("residual_path")
        if SpawnRecord.review_pending(SpawnRecord.load(root, pkt)):
            lost += 1
            print(f"PENDING {child}: review spawn has not settled")
            continue
        try:
            path = packet_residual_file(root, pkt) if rel else None
            present = path is not None
        except SystemExit:
            present = False  # malformed path: count as lost, do not abort the wave
            path = None
        if not present or path is None:
            # One dead child must not freeze the wave: report and keep walking.
            lost += 1
            trust_note = ""
            meta_path = wave_dir(int(wave), root) / "spawns" / f"{child}.json"
            if meta_path.is_file():
                trust_note = CollectDiagnostic.spawn_note(load_json(meta_path))
            looked = (
                physical_field_rel(root, str(rel)) if rel else "(no residual_path)"
            )
            print(
                f"MISSING {child}: missing residual at {looked} "
                f"(pending/unavailable; of unpack --child-id {child} releases it)"
                f"{trust_note}"
            )
            continue
        pin_dir = wave_dir(int(pkt.get("wave") or wave), root)
        # An unwatched child's changed set first: the gate judges it.
        skip = ScopeWrite.evaluate(root, pkt, scope_cache)
        if skip:
            scope_skips.setdefault(skip, []).append(child)
        operator_note = ScopeWrite.operator_note(root, pkt)
        if operator_note:
            print(operator_note)
        if getattr(args, "revert_out_of_scope", False):
            reverted_paths, patch_rel, skips = ScopeWrite.quarantine_and_revert(
                root, pkt, scope_cache
            )
            for skip in skips:
                print(f"skipped     {child}: {skip}")
            if reverted_paths:
                print(
                    f"quarantined {child}: reverted {len(reverted_paths)} "
                    f"out-of-scope path(s) -> {patch_rel}"
                )
        errs, data, stamped, pin_warn, pin_held = CollectGate.judge(
            root, pkt, path, run_verify=True
        )
        if pin_warn:
            print(pin_warn)
        if stamped:
            dump_json(path, data, skip_dir_fsync=True)
            print(f"artifact_sha {path.name}: computed by kernel at collect")
        if errs:
            bad += 1
            reason = "; ".join(errs)
            print(f"INVALID {path.name}: {reason}")
            # Sidecar (not residual JSON — schema forbids unknown residual keys).
            sidecar = path.with_suffix(path.suffix + ".invalid.txt")
            try:
                write_field_bytes(field_home(root), sidecar, (reason + "\n").encode("utf-8"))
            except (OSError, SystemExit):
                pass
        else:
            ok += 1
            collected_ids.append(child)
            # A repaired residual drops the last attempt's INVALID sidecar.
            path.with_suffix(path.suffix + ".invalid.txt").unlink(missing_ok=True)
            denied = data.get("denied_actions") if isinstance(data, dict) else None
            denied_note = ""
            if isinstance(denied, list) and denied:
                denied_note = f" denied={len(denied)}"
            print(
                f"OK {path.name} status={data.get('status')} wants="
                f"{data.get('residual', {}).get('wants_to_change')}{denied_note}"
            )
            PlanWriteBack.collect(root, pkt, data, order)
            for line in _kernel_verify_lines(root, pkt, data):
                print(line)
            from of.cli.ops import ObservationPack
            from of.cli.spec_cmd import ReviewWitness

            ReviewWitness.stamp(root, pkt)
            ObservationPack.emit(root, pkt)
        if pin_held:
            # Re-pin after kernel writes (stamp / write-back) so the next
            # collect compares against the kernel's own bytes.
            ResidualPin.pin(
                pin_dir, child, path, by="collect",
                invalid="; ".join(errs) if errs else None,
                data=data if stamped else None,
            )
    snapshot_session(root, "collect")
    scope_note = "; ".join(
        f"{why}: {', '.join(kids)}" for why, kids in sorted(scope_skips.items())
    )
    if scope_note:
        print(f"note: {ScopeWrite.RULE} skipped ({scope_note})")
    emit_event(
        "collect",
        wave=int(wave),
        ok=ok,
        invalid=bad,
        missing=lost,
        total=len(packets),
        **({"scope_write_skipped": scope_note} if scope_note else {}),
    )
    print(f"wave={wave} ok={ok} invalid={bad} missing={lost} total={len(packets)}")
    if bad or lost:
        # A partial wave is still progress: commit this generation (OK
        # children's bookkeeping, sidecars, pins agree with CURRENT), then
        # report exit 2. Aborting would leak the live writes (CS-7).
        _commit_open_generation()
        raise SystemExit(2)
    notify(
        "collect",
        kind="collect_ok",
        field=str(order.get("id") or ""),
        order_id=str(order.get("id") or ""),
        wave=int(wave),
        ok=True,
        child_id=collected_ids[0] if len(collected_ids) == 1 else None,
        child_ids=collected_ids,
        collected=ok,
        invalid=bad,
        missing=lost,
        total=len(packets),
    )
    DoctorSkew.emit_teardown(
        root,
        [str(pkt.get("child_id") or "").strip() for pkt in packets],
    )

