"""Host ops: retain/gc/doctor/migrate/worktree, status/detect/validate, resume/pulse/checkpoint.

`of issue` HITL lives in of.cli.issue_cmd so this file stays the
status/resume/doctor owner. Public CLI and `import of` names unchanged.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from pathlib import Path


from of.roster import bind_active_field, print_field_roster
from of.retain import (
    AuditPressure,
    ClosedFieldArchive,
    OrphanPacked,
    apply_field_retention,
    drop_field_home,
    plan_field_retention,
    print_audit_block,
    print_retention_plan,
    record_keep_field,
    write_gc_stamp,
)
from of.constants import (
    PACKET_REV_STALE_ACTION,
    WAVE_BLOCK_DRIFT,
    WAVE_BLOCK_IN_FLIGHT,
    WAVE_BLOCK_NO_BLOCKED_REV,
    WAVE_BLOCK_NOT_INTEGRATED,
    WAVE_BLOCK_REV_NOT_BUMPED,
    WAVE_BLOCK_REVIEW,
)
from of.field import (
    CHECKPOINT_MAX_CHARS,
    CHECKPOINT_MAX_LINES,
    PROTOCOL_SLAVE_MD,
    PROTOCOL_WRITABLE_KEY,
    PUBLIC_SCHEMA_FILES,
    PULSE_QUIET_SECONDS,
    PULSE_STALE_MINUTES,
    child_pulse_age,
    child_pulse_verdict,
    ChildState,
    refused_drift,
    field_lock,
    CollectGate,
    CollectReady,
    DeadStartedOnly,
    LiveQuietStuck,
    QuotaExhausted,
    SpawnRecord,
    PYTHON_FLOOR,
    _read_json_object,
    FieldSignal,
    NestedField,
    RootStub,
    PackedAge,
    WaveRoster,
    default_worktree_path,
    die,
    field_is_file,
    field_read_bytes,
    begin_read_command,
    end_read_command,
    emit_event,
    json_events_enabled,
    refuse_child_forge,
    field_rel,
    find_root,
    format_origin_line,
    fmt_age,
    git_repo_root,
    installed_version,
    list_field_homes,
    load_json,
    load_order,
    load_session,
    load_state,
    load_worktrees,
    EscalateUnblock,
    next_legal_action,
    of_dir,
    order_path,
    parse_utc,
    physical_artifact_path,
    physical_field_rel,
    probe_lock_capability,
    proc_pcpu,
    pulse_verdict,
    require_nonsymlink_kernel_root,
    run_git,
    save_worktrees,
    worktree_unlanded,
    set_field_home,
    skill_root,
    snapshot_session,
    spec_log_dir,
    state_path,
    utc_now,
    validate_order,
    wave_dir,
    worktree_path_inside_project,
    writable_status,
)





def print_learnings(
    grouped: dict[str, list[dict[str, Any]]],
    *,
    empty: bool = False,
    show_all: bool = True,
    cursor: str = "",
) -> dict[str, Any]:
    from of.learn import format_list_continuation, page_listed
    rows: list[tuple[str, dict[str, Any]]] = []
    for kind in ("protocol", "field"):
        for item in grouped.get(kind) or []:
            rows.append((kind, item))
    page, next_cursor, remaining = page_listed(
        rows,
        show_all=show_all,
        cursor=cursor,
        id_of=lambda row: str(row[1].get("id") or ""),
    )
    meta = {
        "shown": len(page),
        "total": len(rows),
        "next_cursor": next_cursor,
        "remaining": remaining,
    }
    if not page:
        if empty:
            print("learnings    none")
        cont = format_list_continuation(next_cursor, remaining)
        if cont:
            print(cont)
        return meta
    print("learnings")
    current = ""
    for kind, item in page:
        if kind != current:
            print(f"  {kind}")
            current = kind
        print(f"    {item.get('id')}  {item.get('text')}")
    cont = format_list_continuation(next_cursor, remaining)
    if cont:
        print(cont)
    return meta


@contextlib.contextmanager
def _learn_session(root: Path, has_order: bool = True) -> Any:
    """session.json is a WAL snapshot file: write it in a locked generation
    (a bare live write reads as LIVE!=CURRENT on the next resume). The lock
    wraps the store write too, so a refused writer prelude changes nothing."""
    if not has_order:
        yield
        return
    with field_lock(root, "learn"):
        yield
        snapshot_session(root, "learn")


def _print_check_rows(rows: list[dict[str, Any]]) -> None:
    if not rows:
        print(f"{'checks':12} none")
        return
    for row in rows:
        fields = ",".join(row["fields"])
        print(f"{row['kind']:12} {row['id']}  {fields}  {row['message']}")


def cmd_learn(args: argparse.Namespace) -> None:
    from of.learn import forget_learning, list_learnings, promote_learning, save_learning
    root = find_root()
    has_order = order_path(root).is_file()
    order = load_order(root) if has_order else None
    checks = bool(getattr(args, "checks", False))
    accept = str(getattr(args, "accept", None) or "").strip()
    if checks or accept:
        if checks and accept:
            die("use --checks or --accept, not both")
        if any(
            (
                str(getattr(args, "text", None) or "").strip(),
                str(getattr(args, "forget", None) or "").strip(),
                str(getattr(args, "promote", None) or "").strip(),
                bool(getattr(args, "list", False)),
                bool(getattr(args, "protocol", False)),
                bool(getattr(args, "field", False)),
            )
        ):
            die("of learn --checks does not take a lesson, --list, --forget, or --promote")
        from of.learn_checks import LearnChecks

        refuse_child_forge("--checks" if checks else "--accept")
        if checks:
            rows = LearnChecks.proposals(root)
            _print_check_rows(rows)
            emit_event("learn", action="checks", ok=True, count=len(rows))
            return
        with _learn_session(root, has_order):
            row = LearnChecks.accept(root, accept)
        _print_check_rows([row])
        emit_event(
            "learn",
            action="accept",
            ok=True,
            id=str(row["id"]),
            kind=str(row["kind"]),
            path=str(row["path"]),
        )
        return
    if getattr(args, "list", False):
        meta = print_learnings(
            list_learnings(root if has_order else None),
            empty=True,
            show_all=bool(getattr(args, "list_all", False)),
            cursor=str(getattr(args, "list_cursor", "") or ""),
        )
        emit_event(
            "learn",
            action="list",
            ok=True,
            shown=meta["shown"],
            total=meta["total"],
            next_cursor=meta["next_cursor"],
        )
        return
    forget = str(getattr(args, "forget", None) or "").strip()
    if forget:
        refuse_child_forge("--forget")
        with _learn_session(root, has_order):
            gone = forget_learning(root if has_order else None, forget)
        emit_event("learn", action="forget", id=str(gone.get("id")), ok=True)
        print(f"forgot      {gone.get('id')}  {gone.get('text')}")
        return
    promote = str(getattr(args, "promote", None) or "").strip()
    if promote:
        refuse_child_forge("--promote")
        if not order:
            die("of learn --promote needs an ORDER (of init first)")
        with _learn_session(root):
            item = promote_learning(root, promote, order)
        if item.pop("_already_present", False):
            emit_event("learn", action="promote", kind="protocol", id=str(item["id"]), already=True, ok=True)
            print(f"{'protocol':11} {item['id']}  {item['text']}  (already in protocol store; nothing promoted)")
            return
        emit_event("learn", action="promote", kind="protocol", id=str(item["id"]), ok=True)
        print(f"{'protocol':11} {item['id']}  {item['text']}  (promoted from {promote})")
        return
    text = str(getattr(args, "text", None) or "").strip()
    if not text:
        die("of learn TEXT   (or --protocol TEXT / --promote ID / --list / --forget ID)")
    want_field = bool(getattr(args, "field", False))
    want_protocol = bool(getattr(args, "protocol", False))
    if want_field and want_protocol:
        die("use --protocol or --field, not both")
    if want_protocol:
        refuse_child_forge("--protocol")
    # Field-local by default: cross-project memory is an explicit --protocol.
    kind = "protocol" if want_protocol else "field"
    if kind == "field" and not order:
        die(
            "of learn TEXT is field-local and needs an ORDER (of init first); "
            "of learn --protocol TEXT for cross-project memory"
        )
    with _learn_session(root, has_order):
        item = save_learning(root, text, kind=kind, order=order)
    emit_event("learn", action="save", kind=kind, id=str(item["id"]), ok=True)
    print(f"{kind:11} {item['id']}  {item['text']}")


def _load_order_state_or_empty(root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    if not order_path(root).exists():
        return {}, {}
    return load_order(root), load_state(root)


def cmd_retain(args: argparse.Namespace) -> None:
    root = find_root()
    order, state = _load_order_state_or_empty(root)
    actions = plan_field_retention(root, order, state)
    print_audit_block(root)
    print_retention_plan(actions, applied=False)


def cmd_gc(args: argparse.Namespace) -> None:
    refuse_child_forge("of gc")
    root = find_root()
    keep_id = getattr(args, "keep_field", None)
    archive_id = getattr(args, "archive_field", None)
    drop_id = getattr(args, "drop_field", None)
    hitl = [x for x in (keep_id, archive_id, drop_id) if x]
    if len(hitl) > 1:
        die("gc: use one of --keep-field / --archive-field / --drop-field")
    if keep_id:
        record_keep_field(root, keep_id)
        emit_event("gc", action="keep-field", field=keep_id, ok=True)
        return
    if archive_id:
        ClosedFieldArchive.archive(
            root,
            archive_id,
            dry_run=bool(getattr(args, "dry_run", False)),
        )
        emit_event("gc", action="archive-field", field=archive_id, ok=True)
        return
    if drop_id:
        drop_field_home(
            root,
            drop_id,
            force=bool(getattr(args, "force", False)),
            reason=str(getattr(args, "reason", None) or ""),
            dry_run=bool(getattr(args, "dry_run", False)),
        )
        emit_event("gc", action="drop-field", field=drop_id, ok=True)
        return
    order, state = _load_order_state_or_empty(root)
    preview = getattr(args, "audit", False) or getattr(args, "dry_run", False)
    actions = plan_field_retention(root, order, state, prepare_siblings=not preview)
    print_audit_block(root)
    if preview:
        print_retention_plan(actions, applied=False)
        emit_event("gc", dumped=0, ok=True, audit=True)
        return
    apply_field_retention(root, order, state, actions)
    dumped = sum(1 for a in actions if a["action"] != "keep")
    orphans = OrphanPacked.rows_from_actions(actions)
    write_gc_stamp(root, dumped, orphans=orphans)
    if order_path(root).exists():
        snapshot_session(root, "gc")
    print_retention_plan(actions)
    emit_event("gc", dumped=dumped, orphans=len(orphans), ok=True)


def _skill_surface_doctor(root: Path) -> tuple[list[str], bool]:
    # Absent script: silent. Not field FAIL.
    path = root / "scripts" / "skill_surface.py"
    if not path.is_file():
        return [], False
    import importlib.util

    spec = importlib.util.spec_from_file_location("_of_skill_surface", path)
    if spec is None or spec.loader is None:
        return [], False
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SkillSurface.doctor_lines(root)


def unarchived_closed_fields(root: Path) -> list[str]:
    """Closed field homes still in fields/ (not moved to archive/)."""
    from of.doctor import DoctorSkew
    from of.retain import ClosedFieldArchive

    archived = {fid for fid, _home, _order in ClosedFieldArchive.homes(root)}
    rows: list[str] = []
    for fid, home, order in list_field_homes(root):
        if fid in archived:
            continue
        if DoctorSkew.home_closed(home, order):
            rows.append(fid)
    return sorted(set(rows))


DOCTOR_ADAPTER_PROBE_TIMEOUT_S = 0.25
_VERSION_CACHE_TTL_S = 86400.0
_NEGATIVE_CACHE_TTL_S = 600.0


def _adapter_version_cache_path() -> Path:
    return Path.home() / ".cache" / "orderfield" / "adapter-versions.json"


def _adapter_probe_key(bin_path: str):
    try:
        info = os.stat(bin_path)
    except OSError:
        return None
    return f"{bin_path}|{info.st_mtime_ns}|{info.st_ctime_ns}|{info.st_size}"


def _load_adapter_version_cache() -> dict:
    path = _adapter_version_cache_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    items = data.get("items") if isinstance(data, dict) else None
    return items if isinstance(items, dict) else {}


def _cache_lookup(items: dict, key: str | None):
    if key is None:
        return None
    raw = items.get(key)
    value = at = None
    if isinstance(raw, dict):
        value, at = raw.get("value"), raw.get("at")
    elif isinstance(raw, str):
        value = raw
    if not isinstance(value, str) or not value:
        return None
    ttl = _NEGATIVE_CACHE_TTL_S if value == "-" else _VERSION_CACHE_TTL_S
    if at is not None:
        try:
            if time.time() - float(at) > ttl:
                return None
        except (TypeError, ValueError):
            return None
    return value


def _save_adapter_versions(updates: dict) -> None:
    if not updates:
        return
    path = _adapter_version_cache_path()
    items = _load_adapter_version_cache()
    now = time.time()
    for key, value in updates.items():
        items[key] = {"value": value, "at": now}
    if len(items) > 64:
        items = dict(list(items.items())[-64:])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"v": 1, "items": items}), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        return


def _probe_line(text: str):
    raw = str(text or "").strip()
    if not raw:
        return None
    line = raw.splitlines()[0].strip()
    if not line or "unknown" in line.lower():
        return None
    from of.redact import redact_text

    return redact_text(line)[:80]


def _start_adapter_probes(detected: dict) -> dict:
    """Start best-effort --version probes concurrently (no thread pool)."""
    import subprocess

    cache = _load_adapter_version_cache()
    state = {
        "pending": {},
        "results": {},
        "updates": {},
        "deadline": time.monotonic() + DOCTOR_ADAPTER_PROBE_TIMEOUT_S,
    }
    for name, bin_path in detected.items():
        if not bin_path:
            state["results"][name] = "-"
            continue
        if not os.path.isabs(str(bin_path)):
            import shutil

            bin_path = shutil.which(str(bin_path)) or str(bin_path)
        key = _adapter_probe_key(bin_path)
        cached = _cache_lookup(cache, key)
        if cached is not None:
            state["results"][name] = cached
            continue
        try:
            proc = subprocess.Popen(
                [bin_path, "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                text=True,
            )
        except OSError:
            state["results"][name] = "-"
            state["updates"][key] = "-"
            continue
        state["pending"][name] = (proc, key, bin_path)
    return state


def _finish_adapter_probes(state: dict) -> dict:
    import subprocess

    pending = state["pending"]
    deadline = state["deadline"]
    results = state["results"]
    updates = state["updates"]
    leftovers = []
    for name, (proc, key, bin_path) in pending.items():
        remaining = max(0.0, deadline - time.monotonic())
        try:
            out, err = proc.communicate(timeout=remaining)
            value = _probe_line(out or err)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.communicate(timeout=0.1)
            except Exception:
                pass
            results[name] = "-"
            if key:
                updates[key] = "-"
            continue
        except OSError:
            value = None
        if value is not None:
            results[name] = value
            if key:
                updates[key] = value
        else:
            leftovers.append((name, key, bin_path))
    if leftovers:
        deadline2 = time.monotonic() + DOCTOR_ADAPTER_PROBE_TIMEOUT_S
        procs = {}
        for name, key, bin_path in leftovers:
            try:
                procs[name] = (
                    subprocess.Popen(
                        [bin_path, "-v"],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        stdin=subprocess.DEVNULL,
                        text=True,
                    ),
                    key,
                )
            except OSError:
                results[name] = "-"
        for name, (proc, key) in procs.items():
            try:
                out, err = proc.communicate(
                    timeout=max(0.0, deadline2 - time.monotonic())
                )
                value = _probe_line(out or err)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.communicate(timeout=0.1)
                except Exception:
                    pass
                value = None
            except OSError:
                value = None
            results[name] = value if value is not None else "-"
            if key:
                updates[key] = results[name]
    _save_adapter_versions(updates)
    return results


def _read_scoped(fn: Any) -> Any:
    """Give a direct in-process command call its own per-invocation read cache."""
    import functools

    @functools.wraps(fn)
    def wrapper(args: argparse.Namespace) -> Any:
        token = begin_read_command()
        try:
            return fn(args)
        finally:
            end_read_command(token)

    return wrapper


@_read_scoped
def cmd_doctor(args: argparse.Namespace) -> None:
    """Local prereqs. PATH presence is not auth, credentials, session authority, or readiness."""
    # Doctor-only weight stays off the every-invocation import path
    # (repo_metrics pulls asyncio; model_catalog pulls its sheet).
    from of.regime import PlanCoverage, PlanDocSync, PlanIngress
    from of.doctor import DoctorSkew
    from of_adapters import AdapterDetect, AdapterHints, DEFAULT_TRUST_PROFILE, HARNESS_PROMISES, HostMcp, KERNEL_VERIFIES, OperatorAction, SpawnAdapterMissing, TRUST_ENV, TRUST_PROFILES, WriteFloor, default_adapter, detect_adapters, session_harness

    from of.host_ram import AgentBand, HostRam
    from of.model_catalog import ModelCatalog

    online = bool(getattr(args, "online", False))
    failed = False
    py = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info[:2] >= PYTHON_FLOOR
    if not py_ok:
        failed = True
    print("prereqs")
    print(f"  python        {py}  {'ok' if py_ok else 'FAIL'} (>= {PYTHON_FLOOR[0]}.{PYTHON_FLOOR[1]})")
    ver = installed_version() or "-"
    print(f"  kernel        {ver}  {'ok' if ver != '-' else 'FAIL'}")
    if ver == "-":
        failed = True

    print("skills")
    skill_lines, skill_skew = DoctorSkew.skills()
    for line in skill_lines:
        print(line)
    surface_lines, appendix_warn = _skill_surface_doctor(skill_root())
    for line in surface_lines:
        print(line)
    if skill_skew:
        print("  note          skill SKEW is advisory (not field FAIL)")
        print("  refresh       bash install.sh --global")

    root = find_root()
    field = DoctorSkew.inspect_home(root) or of_dir(root)
    has_order = (field / "ORDER.json").is_file()
    if has_order:
        # Field checks below read through field_home(); bind the inspected
        # home so a sibling layout is not read as the legacy root.
        set_field_home(field)

    homes = list_field_homes(root)
    detected = detect_adapters()
    probe_state = _start_adapter_probes(detected)

    print("field")
    drift: list[str] = []
    if has_order:
        print(f"  path          {field_rel(root, field)}  writable={writable_status(field)}")
        scratch = field / "work" / "scratch"
        print(
            f"  scratch       {field_rel(root, scratch)}  "
            f"writable={writable_status(scratch)}"
        )
        if writable_status(field) == "no" or writable_status(scratch) == "no":
            failed = True
        try:
            require_nonsymlink_kernel_root(root)
            print("  symlink       ok")
        except SystemExit as exc:
            print(f"  symlink       FAIL {exc}")
            failed = True
        from of.field import FieldWal

        live_drift = FieldWal.drift(root)
        for rel in live_drift:
            print(f"  LIVE!=CURRENT {rel}")
        drift = refused_drift(root, live_drift)
        if drift:
            print("  next          RESTORE  of patch --from-current (leader act)")
    elif list_field_homes(root):
        print("  path          -  unbound  (of fields)")
        print("  scratch       -  unbound")
    else:
        print("  path          -  missing (of init --mission '...')")
        print("  scratch       -  missing")
    skew_lines, field_skew = DoctorSkew.field(root)
    for line in skew_lines:
        print(line)
    if field_skew:
        failed = True
    _, open_warn = DoctorSkew.open_siblings(root)
    for fid in unarchived_closed_fields(root):
        print(
            f"  unarchived    {fid}  closed, not archived  "
            f"next: of gc --archive-field {fid}"
        )
    audit_warn = False
    if has_order or homes:
        audit_lines, audit_warn = AuditPressure.doctor_lines(root)
        for line in audit_lines:
            print(line)
    docs_warn = False
    cover_warn = False
    fid_warn = False
    if has_order:
        docs_lines, docs_warn = PlanDocSync.doctor_lines(root)
        for line in docs_lines:
            print(line)
        cover_lines, cover_warn = PlanCoverage.doctor_lines(root)
        for line in cover_lines:
            print(line)
        fid_lines, fid_warn = PlanIngress.doctor_lines(root)
        for line in fid_lines:
            print(line)
    wt_lines, wt_warn = DoctorSkew.worktrees(root) if has_order else ([], False)
    for line in wt_lines:
        print(line)
    ob_lines, ob_warn = DoctorSkew.stuck(root) if has_order else ([], False)
    for line in ob_lines:
        print(line)

    schema_ok = 0
    schema_fail: list[str] = []
    schema_dir = skill_root() / "schemas"
    for name in PUBLIC_SCHEMA_FILES:
        path = schema_dir / name
        data = _read_json_object(path) if path.is_file() else None
        if data is None:
            schema_fail.append(name)
        else:
            schema_ok += 1
    total = len(PUBLIC_SCHEMA_FILES)
    print(f"  schemas       {schema_ok}/{total} {'ok' if not schema_fail else 'FAIL'}")
    for name in schema_fail:
        print(f"    missing     {name}")
    if schema_fail:
        failed = True

    lock = probe_lock_capability(root)
    lock_line = f"  lock          {lock['path']}  {lock['status']}"
    if lock.get("owner"):
        lock_line += f" ({lock['owner']})"
    print(lock_line)
    if lock["status"] in {"not-writable"}:
        failed = True

    session = session_harness()
    picked = default_adapter(session, detected)
    versions = _finish_adapter_probes(probe_state)
    print("adapters  (PATH is not auth, credentials, or session authority; not readiness)")
    for row in AdapterDetect.inventory(detected, picked):
        found = detected.get(str(row["name"]))
        if found:
            print(
                AdapterDetect.doctor_line(
                    row, version=versions.get(str(row["name"]), "-")
                )
            )
        else:
            hint = "set OF_AGENT" if row["name"] == "generic" else "not on PATH"
            print(AdapterDetect.doctor_line(row, version="-", hint=hint))
    if SpawnAdapterMissing.of(AdapterDetect.inventory(detected, picked)):
        print(f"  next          {SpawnAdapterMissing.LABEL}")
        print(f"  {SpawnAdapterMissing.DETAIL}")
    print(f"  session       {session or 'unknown'}")
    print("trust")
    print(f"  default       {DEFAULT_TRUST_PROFILE}  ({TRUST_ENV} override)")
    print(f"  profiles      {', '.join(TRUST_PROFILES)}")
    for line in WriteFloor.doctor_lines():
        print(f"  {line}")
    for line in OperatorAction.doctor_lines():
        print(f"  {line}")
    for line in HostMcp.doctor_lines():
        print(f"  {line}")
    print(f"  kernel_verifies  {', '.join(KERNEL_VERIFIES)}")
    print(f"  harness_promises {', '.join(HARNESS_PROMISES)}")
    print(
        "  boundary      kernel verifies PATH/argv/residual; "
        "harness promises approval/auth/ready"
    )
    print("host")
    host_doc = HostRam.measure()
    for line in HostRam.doctor_lines(host_doc):
        print(f"  {line}")
    if has_order:
        try:
            stored_band = AgentBand.format_line(load_order(root).get("agent_band"))
        except (OSError, SystemExit):
            stored_band = ""
        if stored_band:
            print(f"  agent_band   {stored_band}  (stored once; do not re-ask)")
    print("model_hints")
    for line in AdapterHints.doctor_lines():
        print(f"  {line}")
    print("catalog")
    for line in ModelCatalog.doctor_lines():
        print(f"  {line}")
    print("headroom")
    print("  read of models --headroom --json before fan-out "
          "(smallest-window margin, earliest reset; sin dato never blocks)")
    if online:
        from of.repo_metrics import repo_report

        repo_lines, repo_fields = repo_report(root)
        for line in repo_lines:
            print(line)
    else:
        repo_fields = {
            "repo": "skipped",
            "pr": "skipped",
            "pr_note": "PR data was skipped (local-only; of doctor --online)",
        }
    emit_event(
        "doctor",
        ok=not failed,
        ok_field=not failed,
        ok_skills=not skill_skew,
        leftover_worktrees=len(DoctorSkew.orphaned_worktrees(root))
        if has_order
        else 0,
        audit_over=audit_warn,
        **HostRam.event_fields(host_doc),
        **repo_fields,
    )
    if failed:
        print("doctor        FAIL")
        raise SystemExit(2)
    if (
        skill_skew
        or appendix_warn
        or drift
        or wt_warn
        or open_warn
        or audit_warn
        or docs_warn
        or cover_warn
        or fid_warn
        or ob_warn
    ):
        print("doctor        WARN")
        return
    print("doctor        ok")


def _refuse_unmigrated_drift(root: Path, actions: list[dict]) -> None:
    """migrate plans from live bytes and signs the generation it commits. A file
    that is LIVE!=CURRENT but that migrate is NOT rewriting would be inherited and
    signed as-is -- a child could tamper a hash-consistent packet (or ORDER/SPEC)
    that migrate leaves unchanged. Refuse that drift; a migrated file is expected
    to differ and is exempt. Skipped for a pre-WAL field (no CURRENT to compare)."""
    from of.field import field_home, refused_drift
    from of.wal import wal_current_path

    if not wal_current_path(root).is_file():
        return
    home = field_home(root)

    def _rel(action: dict) -> str | None:
        path = action.get("path")
        if not isinstance(path, Path):
            return None
        try:
            return path.relative_to(home).as_posix()
        except ValueError:
            return None

    planned = {rel for rel in (_rel(a) for a in actions) if rel}
    unexpected = [rel for rel in refused_drift(root) if rel not in planned]
    if unexpected:
        die(
            "LIVE!=CURRENT " + ", ".join(sorted(unexpected)[:5]) + "; of migrate refuses "
            "snapshot drift it is not migrating. RESTORE: of patch --from-current"
        )


def cmd_migrate(args: argparse.Namespace) -> None:
    """Versioned artifact rewrite. Does not invent telemetry or rename SLAVE.md."""
    from of.migrations import apply_field_migrations, plan_field_migrations, print_migration_catalog, print_migration_plan
    refuse_child_forge("of migrate")
    if getattr(args, "list", False):
        print_migration_catalog()
        return
    root = find_root()
    if not order_path(root).exists():
        die("no ORDER. of init --mission '...'")
    actions = plan_field_migrations(root)
    _refuse_unmigrated_drift(root, actions)
    print_migration_plan(actions)
    if getattr(args, "dry_run", False):
        print("dry-run (no writes)")
        return
    apply_field_migrations(actions)
    if actions:
        snapshot_session(root, "migrate")
    emit_event("migrate", applied=len(actions), ok=True)
    print(f"migrate      applied={sum(1 for a in actions if a.get('write', True))}")
    print(f"protocol     workspace.{PROTOCOL_WRITABLE_KEY}  {PROTOCOL_SLAVE_MD}")


def _verified_worktree_dest(root: Path, child_id: str, recorded: dict) -> Path:
    """Resolve a recorded worktree path, bound to leader-created state.

    worktrees.json is child-writable, so land/remove must not act on a path a
    child rewrote to point at a sibling worktree or the project root. Require the
    recorded path to be the one `of worktree add` created (default_worktree_path,
    unless add stored an explicit custom path), to be a git-registered linked
    worktree of this repository, and never the project root or main worktree."""
    dest = Path(recorded["path"]).expanduser().resolve()
    expected = default_worktree_path(root, child_id).resolve()
    if not recorded.get("custom_path") and dest != expected:
        die(f"worktree record for {child_id} was edited (expected {expected}); refusing")
    if dest == root.resolve():
        die(f"worktree record for {child_id} points at the project root; refusing")
    listed = run_git(root, "worktree", "list", "--porcelain").stdout or ""
    roots = {
        Path(line[len("worktree "):]).resolve()
        for line in listed.splitlines()
        if line.startswith("worktree ")
    }
    if dest not in roots:
        die(f"{dest} is not a linked worktree of this repository; refusing")
    main = run_git(root, "rev-parse", "--show-toplevel").stdout.strip()
    if main and dest == Path(main).resolve():
        die(f"worktree record for {child_id} is the main worktree; refusing")
    return dest


def cmd_worktree(args: argparse.Namespace) -> None:
    """Opt-in git worktree helper. Does not spawn, kill, or supervise children."""
    refuse_child_forge("of worktree")
    action = getattr(args, "worktree_cmd", None)
    if action == "list":
        cmd_worktree_list(args)
        return
    mutate = {"add": cmd_worktree_add, "land": cmd_worktree_land, "remove": cmd_worktree_remove}.get(action)
    if mutate is None:
        die("of worktree requires add|land|remove|list")
    with field_lock(find_root(), "worktree", generation=False):
        mutate(args)


def cmd_worktree_add(args: argparse.Namespace) -> None:
    from of.pack import require_child_id
    root = find_root()
    if git_repo_root(root) is None:
        die("of worktree requires a git repository; it is not a process manager")
    child_id = require_child_id(args.child_id)
    dest = (
        Path(args.path).expanduser()
        if getattr(args, "path", None)
        else default_worktree_path(root, child_id)
    )
    if not dest.is_absolute():
        dest = (root / dest).resolve()
    else:
        dest = dest.resolve()
    if worktree_path_inside_project(root, dest):
        die(
            "worktree path must be outside the project; git refuses nested "
            "worktrees. This helper is opt-in, not a process manager"
        )
    if dest.exists():
        die(f"worktree path already exists {dest}")
    records = load_worktrees(root)
    if child_id in records["trees"]:
        die(f"worktree already recorded for {child_id}; of worktree remove first")
    proc = run_git(root, "worktree", "add", "--detach", str(dest))
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "git worktree add failed").strip()
        die(err)
    head = (run_git(root, "rev-parse", "HEAD").stdout or "").strip() or "-"
    records["trees"][child_id] = {
        "path": str(dest),
        "added_at": utc_now(),
        "head": head,
        "custom_path": bool(getattr(args, "path", None)),
    }
    save_worktrees(root, records)
    print(f"worktree     {dest}")
    print(f"child_id     {child_id}")
    print(f"head         {head}")
    print("field        remains the leader .orderfield (do not symlink it here)")
    print(
        "note         opt-in helper; not a process manager; "
        "install inside the worktree; do not symlink node_modules"
    )


# Last-resort committer for `of worktree land` when git has no author.
# Passed as `git -c` on that invocation only. Never written to git config.
_LAND_IDENTITY = (
    "-c",
    "user.name=orderfield",
    "-c",
    "user.email=orderfield@localhost",
)


def _land_identity_args(repo: Path) -> tuple[str, ...]:
    """`-c` identity for a commit-creating land call when git has none.

    Empty when both author and committer already resolve (env or config),
    so a configured operator keeps their name. Does not write git config.
    """
    author = run_git(repo, "var", "GIT_AUTHOR_IDENT")
    committer = run_git(repo, "var", "GIT_COMMITTER_IDENT")
    if (
        author.returncode == 0
        and committer.returncode == 0
        and (author.stdout or "").strip()
        and (committer.stdout or "").strip()
    ):
        return ()
    return _LAND_IDENTITY


def _land_kept(dest: Path, child_id: str, why: str) -> None:
    """Land failed. The worktree stays; discard is not the next step."""
    die(
        f"{why} work kept at {dest}; nothing discarded. "
        f"retry without discarding: of worktree land --child-id {child_id}"
    )


def cmd_worktree_land(args: argparse.Namespace) -> None:
    from of.pack import require_child_id
    root = find_root()
    if git_repo_root(root) is None:
        die("of worktree requires a git repository; it is not a process manager")
    child_id = require_child_id(args.child_id)
    records = load_worktrees(root)
    recorded = records["trees"].get(child_id)
    if not isinstance(recorded, dict) or not recorded.get("path"):
        die(f"no recorded worktree for child {child_id}; of worktree add first")
    dest = _verified_worktree_dest(root, child_id, recorded)
    if not dest.is_dir():
        die(f"worktree path does not exist {dest}")

    # Commit-creating calls (auto-commit and cherry-pick) need an author.
    # A box with no user.email must still land; do not ask the operator to
    # edit global git config.
    ident = _land_identity_args(dest)
    status_proc = run_git(dest, "status", "--porcelain")
    if status_proc.returncode != 0:
        _land_kept(
            dest,
            child_id,
            f"git status failed in worktree {dest}: {status_proc.stderr}",
        )
    uncommitted = status_proc.stdout.strip()
    if uncommitted:
        add_proc = run_git(dest, "add", "-A")
        if add_proc.returncode != 0:
            _land_kept(
                dest,
                child_id,
                f"git add failed in worktree {dest}: {add_proc.stderr}",
            )
        commit_proc = run_git(
            dest,
            *ident,
            "commit",
            "-m",
            f"chore(of): land uncommitted work from child {child_id}",
        )
        if commit_proc.returncode != 0:
            err = (commit_proc.stderr or commit_proc.stdout or "git commit failed").strip()
            _land_kept(dest, child_id, f"git commit failed in worktree {dest}: {err}")

    base_head = str(recorded.get("head") or "-")
    wt_head = (run_git(dest, "rev-parse", "HEAD").stdout or "").strip()

    rev_list: list[str] = []
    if base_head and base_head != "-" and wt_head:
        rev_proc = run_git(dest, "rev-list", "--reverse", f"{base_head}..{wt_head}")
        if rev_proc.returncode == 0:
            rev_list = [
                line.strip() for line in rev_proc.stdout.splitlines() if line.strip()
            ]

    if not rev_list:
        print(f"worktree     {dest}")
        print(f"child_id     {child_id}")
        print("commits      0 (no new commits to land)")
        records["trees"][child_id].update(landed=True, landed_head=wt_head)
        save_worktrees(root, records)
        return

    # Cherry-pick commits onto current branch. This creates commits, so it
    # needs the same identity fallback as the auto-commit above.
    cherry = run_git(root, *ident, "cherry-pick", *rev_list)
    if cherry.returncode != 0:
        abort = run_git(root, "cherry-pick", "--abort")
        err = (cherry.stderr or cherry.stdout or "cherry-pick failed").strip()
        detail = f"worktree landing failed with git conflicts: {err}"
        if abort.returncode != 0:
            detail += (
                " cherry-pick --abort also failed; "
                "field checkout may still be mid-merge."
            )
        _land_kept(dest, child_id, detail)

    # The next land of this worktree starts here, not at the first base.
    records["trees"][child_id].update(
        landed=True, landed_at=utc_now(), head=wt_head, landed_head=wt_head
    )
    save_worktrees(root, records)
    print(f"landed       {dest}")
    print(f"child_id     {child_id}")
    print(f"commits      {len(rev_list)} landed into HEAD")


def cmd_worktree_remove(args: argparse.Namespace) -> None:
    from of.pack import require_child_id
    root = find_root()
    child_id = require_child_id(args.child_id)
    records = load_worktrees(root)
    recorded = records["trees"].get(child_id)
    prune_record = bool(getattr(args, "prune_record", False))
    if isinstance(recorded, dict) and recorded.get("path"):
        recorded_path = Path(str(recorded["path"])).expanduser()
        if not recorded_path.exists():
            # Externally pruned (git worktree prune / manual rm): no linked
            # worktree left to verify. Only the ledger record remains
            # (dogfood #455 F8: WARN-forever with no path out).
            if not prune_record:
                die(
                    f"recorded worktree path is gone: {recorded_path}. "
                    f"Nothing to remove. next: of worktree remove "
                    f"--child-id {child_id} --prune-record (drops the record)"
                )
            records["trees"].pop(child_id, None)
            save_worktrees(root, records)
            print(f"pruned       record {child_id} (path gone: {recorded_path})")
            print("note         opt-in helper; did not delete files")
            return
        dest = _verified_worktree_dest(root, child_id, recorded)
    else:
        dest = default_worktree_path(root, child_id)
    force = bool(getattr(args, "force", False))
    unlanded = (
        dest.is_dir()
        and isinstance(recorded, dict)
        and worktree_unlanded(dest, recorded)
    )
    if not force and unlanded:
        die(
            f"worktree has unlanded changes at {dest}; nothing discarded. "
            f"run 'of worktree land --child-id {child_id}' first "
            f"(or 'of worktree remove --child-id {child_id} --force' to discard)"
        )
    if force and unlanded:
        from of.receipt import KernelVerify
        from of.wal import FieldWal

        FieldWal.recover(root)
        FieldWal.refuse_live_spec_tamper(root)
        FieldWal.refuse_live_order_tamper(root)
        FieldWal.materialize_current(root, overwrite=True)
        with FieldWal.generation(root):
            withdrawn = KernelVerify.withdraw_discarded(root, child_id)
        for rid in withdrawn:
            print(
                f"unstamped    {rid} "
                f"(discarded unlanded worktree {child_id})"
            )
    if git_repo_root(root) is not None:
        proc = run_git(root, "worktree", "remove", "--force", str(dest))
        if proc.returncode != 0 and dest.exists():
            err = (proc.stderr or proc.stdout or "git worktree remove failed").strip()
            die(err)
    records["trees"].pop(child_id, None)
    save_worktrees(root, records)
    print(f"removed      {dest}")
    print("note         opt-in helper; did not kill a process")


def cmd_worktree_list(args: argparse.Namespace) -> None:
    from of.learn import format_list_continuation, page_listed
    root = find_root()
    records = load_worktrees(root)
    trees = records.get("trees") or {}
    rows = sorted(trees.items())
    if not rows:
        print("worktrees    none")
        print("note         opt-in helper; not a process manager")
        return
    page, next_cursor, remaining = page_listed(
        rows,
        show_all=bool(getattr(args, "list_all", False)),
        cursor=str(getattr(args, "list_cursor", "") or ""),
        id_of=lambda row: str(row[0]),
    )
    if not page:
        print("worktrees    none")
    for child_id, meta in page:
        path = meta.get("path") if isinstance(meta, dict) else meta
        stale = ""
        if path:
            try:
                stale = "" if Path(str(path)).expanduser().exists() else "  stale (path gone; remove --prune-record)"
            except OSError:
                stale = ""
        print(f"{child_id:16} {path}{stale}")
    cont = format_list_continuation(next_cursor, remaining)
    if cont:
        print(cont)
    print("note         opt-in helper; not a process manager")


class PulseProgress:
    """Last milestone lines from scratch/<id>/PULSE. Same file for child
    heartbeat and spawn stream-json. Not a diary. Not a supervisor."""

    NAME = "PULSE"
    MAX_LINES = 3
    MAX_CHARS = 120
    MAX_WORDS = 10

    @staticmethod
    def path(root: Path, packet: dict[str, Any]) -> Path | None:
        rel = packet.get("scratch_dir")
        if not rel:
            return None
        scratch = physical_artifact_path(root, str(rel), "packet scratch_dir", reject_symlinks=True)
        return scratch / PulseProgress.NAME

    @staticmethod
    def format_line(text: str, when: str | None = None) -> str:
        words = " ".join(str(text).split())
        parts = words.split()
        if len(parts) > PulseProgress.MAX_WORDS:
            words = " ".join(parts[: PulseProgress.MAX_WORDS])
        ts = when or utc_now()
        return f"{ts} {words}".strip()

    @staticmethod
    def append(root: Path, packet: dict[str, Any], text: str) -> None:
        """Append one SLAVE-shaped line. Dedupes the last body. Not a diary."""
        target = PulseProgress.path(root, packet)
        if target is None or not str(text).strip():
            return
        line = PulseProgress.format_line(text)
        body = " ".join(line.split()[1:])
        if not body:
            return
        existing: list[str] = []
        if target.is_file():
            try:
                existing = target.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except OSError:
                existing = []
        if existing:
            last_body = " ".join(existing[-1].split()[1:])
            if last_body == body:
                return
        from of.field import append_field_text, physical_artifact_path

        scratch = physical_artifact_path(
            root, str(packet.get("scratch_dir")), "packet scratch_dir", reject_symlinks=True
        )
        append_field_text(scratch, target, line + "\n")

    @staticmethod
    def lines(root: Path, packet: dict[str, Any]) -> list[str]:
        target = PulseProgress.path(root, packet)
        if target is None or not target.is_file():
            return []
        try:
            raw = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        out: list[str] = []
        for line in raw.splitlines():
            text = " ".join(line.split())
            if not text:
                continue
            if len(text) > PulseProgress.MAX_CHARS:
                text = text[: PulseProgress.MAX_CHARS - 3] + "..."
            out.append(text)
        return out[-PulseProgress.MAX_LINES :]

    @staticmethod
    def render(lines: list[str], *, indent: str = "      ") -> list[str]:
        return [f"{indent}{line}" for line in lines if str(line).strip()]


class InFlightSignal:
    """Read-path banner: residual MISSING under a spawn is still running.

    Packed-only (no spawn record / no scratch) is not spawned — not a
    live child. Not a supervisor.
    """

    CHROME = "residual MISSING; harness chrome is not the field"
    PACKED_CHROME = "not spawned; next SPAWN — do not wait as if running"
    PACKED_KEY = "packed"
    ORDER = (
        "ALIVE",
        "QUIET",
        "STALE",
        SpawnRecord.ENDED_WITHOUT_RESIDUAL,
        SpawnRecord.LABEL,
    )
    # Turn-end directive: the PULSE lines are already printed above, so the
    # leader quotes one to the user instead of running `of pulse` by hand.
    SPEAK = "quote a PULSE line above to the user; do not claim done while running"

    @staticmethod
    def packed_only(verdicts: dict[str, str]) -> bool:
        return bool(verdicts) and all(
            v == SpawnRecord.LABEL for v in verdicts.values()
        )

    @staticmethod
    def speak_applies(verdicts: dict[str, str]) -> bool:
        """Quote-PULSE is for spawned flying, not packed-never-spawned."""
        return bool(verdicts) and not InFlightSignal.packed_only(verdicts)

    @staticmethod
    def speak_line(*, key: str = "speak", key_width: int = 12) -> str:
        return f"{key.ljust(key_width)}{InFlightSignal.SPEAK}"

    @staticmethod
    def tally(verdicts: dict[str, str]) -> str:
        parts: list[str] = []
        for label in InFlightSignal.ORDER:
            n = sum(1 for v in verdicts.values() if v == label)
            if n:
                parts.append(f"{n} {label}")
        n = len(verdicts)
        if not parts:
            return f"{n} in-flight" if n else "0"
        return ", ".join(parts)

    @staticmethod
    def chrome(verdicts: dict[str, str]) -> str:
        if InFlightSignal.packed_only(verdicts):
            return InFlightSignal.PACKED_CHROME
        return InFlightSignal.CHROME

    @staticmethod
    def banner(
        verdicts: dict[str, str],
        *,
        key: str | None = None,
        key_width: int = 12,
    ) -> str:
        if key is None:
            key = (
                InFlightSignal.PACKED_KEY
                if InFlightSignal.packed_only(verdicts)
                else "running"
            )
        return (
            f"{key.ljust(key_width)}{InFlightSignal.tally(verdicts)} — "
            f"{InFlightSignal.chrome(verdicts)}"
        )

    @staticmethod
    def count_banner(
        n: int, *, packed_only: bool = False, key_width: int = 12
    ) -> str:
        if packed_only:
            fake = {str(i): SpawnRecord.LABEL for i in range(max(n, 1))}
            return InFlightSignal.banner(fake, key_width=key_width)
        return f"{'running'.ljust(key_width)}{n} in-flight — {InFlightSignal.CHROME}"

    @staticmethod
    def child_row(root: Path, pkt: dict[str, Any], verdict: str) -> dict[str, Any]:
        from of.pack import scratch_nonempty
        cid = str(pkt.get("child_id") or "?")
        row: dict[str, Any] = {
            "child_id": cid,
            "pulse": verdict,
            "residual": "MISSING",
            "scratch": "present" if scratch_nonempty(root, pkt) else "missing",
            "parked_reason": parked_reason(root, pkt),
            "progress": PulseProgress.lines(root, pkt),
        }
        now = time.time()
        meta = SpawnRecord.load(root, pkt)
        stuck = SpawnRecord.stuck(
            meta,
            now=now,
            age_s=child_pulse_age(root, pkt, now),
        )
        if stuck is not None:
            row["stuck"] = stuck["kind"]
        if (
            isinstance(meta, dict)
            and str(meta.get("outcome") or "") == SpawnRecord.QUOTA_EXHAUSTED
        ):
            row["outcome"] = SpawnRecord.QUOTA_EXHAUSTED
        return row

    @staticmethod
    def child_line(row: dict[str, Any]) -> str:
        cid = str(row.get("child_id") or "?")
        pulse = str(row.get("pulse") or "")
        parked = str(row.get("parked_reason") or "")
        extra = ""
        kind = str(row.get("stuck") or "").strip()
        if kind:
            extra = f"  stuck={kind}"
        outcome = str(row.get("outcome") or "").strip()
        if outcome:
            extra += f"  outcome={outcome}"
        return f"  {cid}  pulse={pulse}  residual=MISSING  parked={parked}{extra}"

    @staticmethod
    def progress_lines(row: dict[str, Any]) -> list[str]:
        raw = row.get("progress") or []
        if not isinstance(raw, list):
            return []
        return PulseProgress.render([str(item) for item in raw if str(item).strip()])


class ObservationPack:
    """Oversized residual speak is a handle. Full bytes stay on disk. #283.

    SoL-Pi ObservationPack adapted to OF's disk contract. Not a Pi clone.
    Compose: #284 receipts stay in the excerpt (never strip markers).
    Wave-end roles (#303 / #280) read paths, not pasted blobs.
    """

    THRESHOLD = 10 * 1024  # 10 KiB; SoL-Pi archive trigger; OF-honest
    HEAD = 240
    TAIL = 240
    RECEIPT_MAX = 4
    RECEIPT_MARKERS = (
        "OF_EVIDENCE_RECEIPT",
        "evidence_receipt",
        "---RECEIPT---",
    )

    @staticmethod
    def oversized(size: int) -> bool:
        return int(size) >= ObservationPack.THRESHOLD

    @staticmethod
    def flatten(text: str, limit: int) -> str:
        collapsed = " ".join(str(text or "").split())
        if len(collapsed) > limit:
            return collapsed[: limit - 3] + "..."
        return collapsed

    @staticmethod
    def receipt_lines(text: str) -> list[str]:
        """Windows around receipt markers. Pretty-printed JSON is one long line."""
        hits: list[str] = []
        body = str(text or "")
        for marker in ObservationPack.RECEIPT_MARKERS:
            start = 0
            while len(hits) < ObservationPack.RECEIPT_MAX:
                idx = body.find(marker, start)
                if idx < 0:
                    break
                lo = max(0, idx - 8)
                hi = min(len(body), idx + len(marker) + 96)
                hits.append(body[lo:hi])
                start = idx + len(marker)
        return hits

    @staticmethod
    def spoken_rel(root: Path, packet: dict[str, Any], path: Path) -> str:
        rel = str(packet.get("residual_path") or "").strip()
        if rel:
            return physical_field_rel(root, rel)
        return field_rel(root, path)

    @staticmethod
    def lines(
        rel: str,
        size: int,
        text: str = "",
        *,
        key_width: int = 8,
    ) -> list[str]:
        rows = [f"{'handle'.ljust(key_width)}{rel}  {size}B"]
        if not ObservationPack.oversized(size):
            return rows
        body = str(text or "")
        rows.append(
            f"{'head'.ljust(key_width)}"
            f"{ObservationPack.flatten(body[: ObservationPack.HEAD], ObservationPack.HEAD)}"
        )
        if len(body) > ObservationPack.HEAD:
            rows.append(
                f"{'tail'.ljust(key_width)}"
                f"{ObservationPack.flatten(body[-ObservationPack.TAIL :], ObservationPack.TAIL)}"
            )
        for rec in ObservationPack.receipt_lines(body):
            rows.append(
                f"{'receipt'.ljust(key_width)}"
                f"{ObservationPack.flatten(rec, ObservationPack.HEAD)}"
            )
        return rows

    @staticmethod
    def of_packet(
        root: Path,
        packet: dict[str, Any],
        *,
        key_width: int = 8,
    ) -> list[str]:
        from of.pack import packet_residual_file
        try:
            path = packet_residual_file(root, packet)
        except SystemExit:
            return []
        if path is None:
            return []
        size = path.stat().st_size
        text = ""
        if ObservationPack.oversized(size):
            text = path.read_bytes().decode("utf-8", errors="replace")
        return ObservationPack.lines(
            ObservationPack.spoken_rel(root, packet, path),
            size,
            text,
            key_width=key_width,
        )

    @staticmethod
    def emit(
        root: Path,
        packet: dict[str, Any],
        *,
        key_width: int = 8,
        indent: str = "",
    ) -> None:
        for line in ObservationPack.of_packet(
            root, packet, key_width=key_width
        ):
            print(f"{indent}{line}")


class DriveAfterIntegrate:
    """Idle + actionable next is not a stop. Not a supervisor.

    Reuse: ``InFlightSignal.speak_line`` owns flying; ``next_legal_action``
    already names NEXT-WAVE / PACK / COLLECT. The remaining gap is a
    leader who dumps the integrate JSON (or a status report) and waits
    for ok/pulse while ``in_flight=0`` and ``next`` is work (#191).
    """

    SPEAK = (
        "report is not a stop; execute printed next this turn "
        "(do not wait for ok/pulse)"
    )
    ACTIONABLE = frozenset(
        {
            "next-wave",
            "pack",
            "collect",
            CollectReady.ACTION,
            "integrate --recompute",
            "patch then next-wave",
        }
    )

    @staticmethod
    def applies(
        *,
        spec_closed: bool,
        flying: list[Any],
        action: str,
    ) -> bool:
        if spec_closed or flying:
            return False
        return action in DriveAfterIntegrate.ACTIONABLE

    @staticmethod
    def speak_line(*, key: str = "speak", key_width: int = 12) -> str:
        return f"{key.ljust(key_width)}{DriveAfterIntegrate.SPEAK}"

    @staticmethod
    def action_of(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        wave: int,
    ) -> tuple[str, list[dict[str, Any]]]:
        """The NextPlan action (state.wave) and its not-landed packets."""
        plan = NextPlan.compute(root, order, {**state, "wave": int(wave)})
        return plan["action"], plan["flying"]

    @staticmethod
    def gate(
        action: str,
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        wave: int,
        packets: list[dict[str, Any]] | None = None,
    ) -> str:
        """Compose wave-end review with idle settle. Lazy import."""
        consent = str(order.get("evaluator_consent") or "").strip().lower()
        review_children = True
        if packets is not None:
            review_children = any(
                str(p.get("role") or "") in ("adversary", "verifier")
                for p in packets
            )
        may_due = False
        if action in ("collect", "integrate", "pack"):
            if consent == "yes":
                may_due = True
            elif consent != "no":
                try:
                    from of.spec import ContractSurface

                    may_due = bool(ContractSurface.mission_large(root))
                except Exception:
                    may_due = True
        may_block = False
        if action == "next-wave" and consent not in ("yes", "no") and not order.get(
            "spec_closed"
        ):
            try:
                from of.spec import ContractSurface

                may_block = bool(ContractSurface.mission_large(root))
            except Exception:
                may_block = True
        if not review_children and not may_due and not may_block:
            return action
        from of.cli.spec_cmd import EvaluatorPacket

        return EvaluatorPacket.gate_action(action, root, order, state, int(wave))

    @staticmethod
    def emit(
        *,
        spec_closed: bool,
        flying: list[Any],
        action: str,
        key_width: int = 12,
        file: Any = None,
        with_next: bool = False,
        root: Path | None = None,
        state: dict[str, Any] | None = None,
    ) -> bool:
        if not DriveAfterIntegrate.applies(
            spec_closed=spec_closed,
            flying=flying,
            action=action,
        ):
            return False
        dest = file if file is not None else sys.stdout
        if with_next:
            label, detail = resume_next_lines(
                action, root=root, flying=flying, state=state
            )
            extra = f" — {detail}" if detail else ""
            print(f"{'next'.ljust(key_width)}{label}{extra}", file=dest)
        print(DriveAfterIntegrate.speak_line(key_width=key_width), file=dest)
        return True

    @staticmethod
    def emit_from_disk(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        wave: int,
        *,
        key_width: int = 12,
        file: Any = None,
        with_next: bool = False,
    ) -> bool:
        action, flying = DriveAfterIntegrate.action_of(root, order, state, wave)
        return DriveAfterIntegrate.emit(
            spec_closed=bool(order.get("spec_closed")),
            flying=flying,
            action=action,
            key_width=key_width,
            file=file,
            with_next=with_next,
            root=root,
            state=state,
        )


class ActivityReport:
    """Honest progress signals for one read-only screen. No bar, no percent.

    - contract: close-gate checklist of binding requirements (verified/total)
      and where the remainder sits (in flight, unowned, failed). It is a
      count of checkpoints, not effort: a wave lands as a staircase and
      ``of spec --amend`` moves the denominator.
    - evidence: seconds since the freshest spawn/scratch write across flying
      children. A dead-man signal, not process health. Default silence
      threshold is PULSE_QUIET_SECONDS (the same 300s pulse edge).
    - budget: packet ``budget.seconds`` against the spawn clock for the
      soonest in-flight child. The leader's estimate; it stops nothing.

    Read-only. No second ledger, no daemon, no invented denominator.
    """

    SILENCE_AFTER_SECONDS = float(PULSE_QUIET_SECONDS)

    @staticmethod
    def silence_after(value: Any) -> float:
        if value is None:
            return ActivityReport.SILENCE_AFTER_SECONDS
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            die(f"--silence-after needs positive seconds (got {value!r})")
        if not seconds > 0:
            die("--silence-after needs positive seconds")
        return seconds

    @staticmethod
    def contract(root: Path, flying: list[dict[str, Any]]) -> dict[str, int]:
        from of.spec import is_active_requirement, load_requirements, requirement_close_ok, requirement_counts
        data = load_requirements(root)
        counts = requirement_counts(data)
        items = [
            item
            for item in (data.get("requirements") or [])
            if is_active_requirement(item)
        ]
        flying_ids = {
            str(pkt.get("child_id") or "?")
            for pkt in flying
            if isinstance(pkt, dict)
        }
        verified = int(counts.get("verified_contract") or 0)
        failed = int(counts.get("failed") or 0)
        unowned = int(counts.get("unowned") or 0)
        in_flight = sum(
            1
            for item in items
            if not requirement_close_ok(item)
            and str(item.get("status") or "") != "failed"
            and any(
                str(owner) in flying_ids
                for owner in (item.get("owned_by") or [])
            )
        )
        total = int(counts.get("total") or 0)
        return {
            "total": total,
            "verified": verified,
            "in_flight": in_flight,
            "unowned": unowned,
            "failed": failed,
            "remaining": max(0, total - verified),
        }

    @staticmethod
    def evidence(
        root: Path,
        flying: list[dict[str, Any]],
        now: float,
        silence_after: float | None = None,
    ) -> dict[str, Any]:
        threshold = ActivityReport.silence_after(silence_after)
        ages: list[float] = []
        for pkt in flying if isinstance(flying, list) else []:
            if not isinstance(pkt, dict):
                continue
            age = child_pulse_age(root, pkt, now)
            if age is not None:
                ages.append(age)
        last = int(min(ages)) if ages else None
        return {
            "last_evidence_age_s": last,
            "silence_after_s": int(threshold),
            "silent": bool(last is not None and last >= threshold),
        }

    @staticmethod
    def budget(
        root: Path,
        flying: list[dict[str, Any]],
        now: float,
    ) -> dict[str, Any] | None:
        rows: list[dict[str, Any]] = []
        for pkt in flying if isinstance(flying, list) else []:
            if not isinstance(pkt, dict):
                continue
            started = SpawnRecord.started_ts(root, pkt)
            if started is None:
                continue
            raw = pkt.get("budget") if isinstance(pkt.get("budget"), dict) else {}
            seconds = raw.get("seconds")
            if (
                not isinstance(seconds, int)
                or isinstance(seconds, bool)
                or seconds <= 0
            ):
                continue
            used = max(0, int(now - started))
            rows.append(
                {
                    "child_id": str(pkt.get("child_id") or "?"),
                    "budget_s": int(seconds),
                    "used_s": used,
                    "left_s": max(0, int(started + seconds - now)),
                    "over": bool(now >= started + seconds),
                }
            )
        if not rows:
            return None
        soonest = min(rows, key=lambda row: row["left_s"])
        return {"in_flight": len(rows), **soonest}

    @staticmethod
    def activity(
        root: Path,
        flying: list[dict[str, Any]],
        now: float,
        silence_after: float | None = None,
    ) -> dict[str, Any]:
        return {
            "contract": ActivityReport.contract(root, flying),
            "evidence": ActivityReport.evidence(root, flying, now, silence_after),
            "budget": ActivityReport.budget(root, flying, now),
        }

    @staticmethod
    def normalized(raw: Any) -> dict[str, Any]:
        data = raw if isinstance(raw, dict) else {}
        contract = (
            data.get("contract") if isinstance(data.get("contract"), dict) else {}
        )
        evidence = (
            data.get("evidence") if isinstance(data.get("evidence"), dict) else {}
        )
        budget = data.get("budget") if isinstance(data.get("budget"), dict) else None
        age = evidence.get("last_evidence_age_s")
        if not isinstance(age, int) or isinstance(age, bool):
            age = None
        return {
            "contract": {
                "total": int(contract.get("total") or 0),
                "verified": int(contract.get("verified") or 0),
                "in_flight": int(contract.get("in_flight") or 0),
                "unowned": int(contract.get("unowned") or 0),
                "failed": int(contract.get("failed") or 0),
                "remaining": int(contract.get("remaining") or 0),
            },
            "evidence": {
                "last_evidence_age_s": age,
                "silence_after_s": int(evidence.get("silence_after_s") or 0),
                "silent": bool(evidence.get("silent")),
            },
            "budget": (
                {
                    "child_id": str(budget.get("child_id") or "?"),
                    "in_flight": int(budget.get("in_flight") or 0),
                    "budget_s": int(budget.get("budget_s") or 0),
                    "used_s": int(budget.get("used_s") or 0),
                    "left_s": int(budget.get("left_s") or 0),
                    "over": bool(budget.get("over")),
                }
                if isinstance(budget, dict)
                else None
            ),
        }

    @staticmethod
    def lines(
        activity: dict[str, Any],
        *,
        key_width: int = 12,
    ) -> list[str]:
        data = ActivityReport.normalized(activity)
        out: list[str] = []
        contract = data["contract"]
        total = contract["total"]
        if total > 0:
            parts = [
                f"{contract['verified']}/{total} verified",
                f"{contract['in_flight']} in flight",
                f"{contract['unowned']} unowned",
            ]
            if contract["failed"]:
                parts.append(f"{contract['failed']} failed")
            text = " · ".join(parts)
        else:
            text = "0/0 verified — no binding requirements"
        out.append(f"{'contract'.ljust(key_width)}{text}")
        evidence = data["evidence"]
        age = evidence["last_evidence_age_s"]
        threshold = evidence["silence_after_s"]
        if age is not None:
            if evidence["silent"]:
                text = (
                    f"last evidence {fmt_age(age)} ago · SILENT past "
                    f"{fmt_age(threshold)} — quote the last PULSE line or "
                    "of pulse --watch"
                )
            elif threshold > 0:
                text = (
                    f"last evidence {fmt_age(age)} ago · silent past "
                    f"{fmt_age(threshold)}"
                )
            else:
                text = f"last evidence {fmt_age(age)} ago"
            out.append(f"{'evidence'.ljust(key_width)}{text}")
        budget = data["budget"]
        if isinstance(budget, dict):
            used = budget["used_s"]
            total_s = budget["budget_s"]
            left = budget["left_s"]
            if budget["over"]:
                text = (
                    f"{fmt_age(used)} elapsed · past its {fmt_age(total_s)} "
                    "estimate (not a limit)"
                )
            else:
                text = (
                    f"{fmt_age(used)} elapsed of an estimated "
                    f"{fmt_age(total_s)} · {fmt_age(left)} left"
                )
            if budget["in_flight"] > 1:
                text = f"soonest {budget['child_id']}: {text}"
            out.append(f"{'budget'.ljust(key_width)}{text}")
        return out


class FieldView:
    """One computed view of a field for status, resume, handoff, and pulse.

    ``status`` and ``handoff`` are projections: shared facts are built once,
    and each renderer adds only its own keys.
    """

    def __init__(
        self,
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        packets: list[Any],
        flying: list[dict[str, Any]],
        *,
        completed: list[dict[str, Any]] | None = None,
        session: dict[str, Any] | None = None,
        homes: list[Any] | None = None,
        now: float | None = None,
        silence_after: float | None = None,
    ) -> None:
        self.root = root
        self.order = order
        self.state = state
        self.packets = packets
        self.flying = flying
        self.completed = completed or []
        self.session = session if isinstance(session, dict) else {}
        self.now = now if now is not None else time.time()
        self.silence_after = ActivityReport.silence_after(silence_after)
        self.homes = homes
        self.plan = NextPlan.compute(
            root, order, state, session=self.session, homes=homes, now=self.now
        )
        self.action = str(self.plan.get("action") or "")
        self.nxt_lines = [self.plan.get("label") or self.action.upper(), self.plan.get("detail") or ""]

    def activity(self) -> dict[str, Any]:
        return ActivityReport.activity(
            self.root, self.flying, self.now, self.silence_after
        )

    def base(self) -> dict[str, Any]:
        return {
            **self.activity(),
            "v": 1,
            "ok": True,
            "id": self.order["id"],
            "rev": int(self.order["rev"]),
            "phase": self.order["phase"],
            "mission": self.order["mission"],
            "wave": int(self.state.get("wave") or 1),
            "field": "closed" if self.order.get("spec_closed") else "open",
            "parent": NestedField.id_of(self.order) or None,
            "harness": self.order.get("harness") or None,
            "origin": StatusReport.origin(self.order),
            "spawn_blocked": bool(self.state.get("spawn_blocked")),
            "next": self.action,
            "next_label": self.nxt_lines[0],
            "next_detail": self.nxt_lines[1],
            "next_plan": NextPlan.machine(self.plan),
            "packed_age": StatusReport.packed_age_rows(self.flying, now=self.now),
            "signal": FieldSignal.of(
                self.order, self.state, self.packets, self.session, now=self.now
            ),
            "spec_hash": str(self.order.get("spec_hash") or ""),
        }

    def verdicts(self) -> dict[str, str]:
        return {
            str(pkt.get("child_id") or "?"): child_pulse_verdict(
                self.root, pkt, self.now
            )
            for pkt in self.flying
        }


class StatusReport:
    """Live-field snapshot for humans and dashboards. No second ledger."""

    KIND_STATUS = "status"
    KIND_ROSTER = "roster"
    KIND_NO_ORDER = "no_order"

    @staticmethod
    def roster() -> dict[str, Any]:
        return {"v": 1, "ok": False, "kind": StatusReport.KIND_ROSTER, "next": "PICK"}

    @staticmethod
    def no_order() -> dict[str, Any]:
        return {"v": 1, "ok": False, "kind": StatusReport.KIND_NO_ORDER}

    @staticmethod
    def origin(order: dict[str, Any]) -> dict[str, str] | None:
        raw = order.get("origin")
        if not isinstance(raw, dict):
            return None
        harness = str(raw.get("harness") or "").strip()
        if not harness:
            return None
        out = {"harness": harness}
        session_id = str(raw.get("session_id") or "").strip()
        if session_id:
            out["session_id"] = session_id
        return out

    @staticmethod
    def packed_age_rows(
        flying: list[dict[str, Any]], *, now: float | None = None
    ) -> list[dict[str, Any]]:
        return [
            {"child_id": cid, "age_s": int(age)}
            for cid, age in PackedAge.overdue(flying, now=now)
        ]

    @staticmethod
    def root_stub_kind(root: Path) -> str | None:
        info = RootStub.inspect(root)
        kind = str(info.get("kind") or "")
        if kind in {RootStub.KIND_STALE, RootStub.KIND_AMBIGUOUS}:
            return kind
        return None

    @staticmethod
    def requirement_counts(raw: Any) -> dict[str, int]:
        data = raw if isinstance(raw, dict) else {}
        keys = (
            "total",
            "owned",
            "verified",
            "verified_internal",
            "verified_contract",
            "in_flight",
            "failed",
            "unowned",
            "unverified",
            "superseded",
        )
        return {key: int(data.get(key) or 0) for key in keys}

    @staticmethod
    def phase_override_row(state: dict[str, Any]) -> dict[str, Any] | None:
        overrides = state.get("phase_overrides") or []
        if not overrides or not isinstance(overrides[-1], dict):
            return None
        last = overrides[-1]
        return {
            "from_phase": last.get("from_phase"),
            "to_phase": last.get("to_phase"),
            "reason": last.get("reason"),
        }

    @staticmethod
    def reported_usage(root: Path, packets: list[Any]) -> list[dict[str, Any]]:
        """Copy optional harness-reported residual.usage as provenance only.

        Not a budget, score, or ledger. Omit rows when the harness reported
        no usage; never invent tokens or a model.
        """
        from of.pack import try_load_packet_residual
        rows: list[dict[str, Any]] = []
        for pkt in packets:
            if not isinstance(pkt, dict):
                continue
            try:
                data = try_load_packet_residual(root, pkt)
            except (OSError, ValueError, SystemExit):
                continue
            if not isinstance(data, dict):
                continue
            usage = data.get("usage")
            if not isinstance(usage, dict):
                continue
            row: dict[str, Any] = {"child_id": str(pkt.get("child_id") or "?")}
            tokens = usage.get("tokens")
            if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0:
                row["tokens"] = tokens
            model = usage.get("model")
            if isinstance(model, str) and model.strip():
                row["model"] = model
            if len(row) > 1:
                rows.append(row)
        return rows

    @staticmethod
    def document(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        packets: list[Any],
        flying: list[dict[str, Any]],
        session: dict[str, Any] | None = None,
        *,
        now: float | None = None,
        silence_after: float | None = None,
    ) -> dict[str, Any]:
        from of.regime import done_when_closed
        from of.spec import load_requirements, requirement_counts, spec_bytes_hash
        from of.field import ActiveField
        from of.host_ram import AgentBand

        view = FieldView(
            root,
            order,
            state,
            packets,
            flying,
            session=session,
            now=now,
            silence_after=silence_after,
        )
        stored = str(order.get("spec_hash") or "")
        live = spec_bytes_hash(root)
        caps = order.get("caps") if isinstance(order.get("caps"), dict) else {}
        verdicts = view.verdicts()
        base = view.base()
        req_counts = StatusReport.requirement_counts(
            requirement_counts(load_requirements(root))
        )
        req_counts["in_flight"] = int(
            (base.get("contract") or {}).get("in_flight") or 0
        )
        return {
            **base,
            "kind": StatusReport.KIND_STATUS,
            "spec_closed": bool(order.get("spec_closed")),
            "done_when_closed": done_when_closed(order),
            "active": ActiveField.read(root),
            "agent_band": AgentBand.of(order),
            "root_stub": StatusReport.root_stub_kind(root),
            "spawned": SpawnRecord.count(root, packets),
            "max_children": int((caps or {}).get("max_children") or 0),
            "in_flight": len(flying),
            "in_flight_ids": [str(pkt.get("child_id") or "?") for pkt in flying],
            "in_flight_detail": [
                InFlightSignal.child_row(
                    root, pkt, verdicts.get(str(pkt.get("child_id") or "?"), "")
                )
                for pkt in flying
            ],
            "last_regime": state.get("last_regime"),
            "spec_mismatch": bool(stored and live and live != stored),
            "requirements": req_counts,
            "phase_override": StatusReport.phase_override_row(state),
            "reported_usage": StatusReport.reported_usage(root, packets),
        }

    @staticmethod
    def live(
        root: Path,
        *,
        now: float | None = None,
        silence_after: float | None = None,
    ) -> dict[str, Any]:
        from of.pack import in_flight_children, packed_children
        order = load_order(root)
        state = load_state(root)
        wave = int(state.get("wave") or 1)
        packets = packed_children(root, wave)
        flying = [] if order.get("spec_closed") else in_flight_children(root, wave)
        return StatusReport.document(
            root,
            order,
            state,
            packets,
            flying,
            load_session(root),
            now=now,
            silence_after=silence_after,
        )

    @staticmethod
    def machine(doc: dict[str, Any]) -> dict[str, Any]:
        kind = str(doc.get("kind") or StatusReport.KIND_STATUS)
        if kind != StatusReport.KIND_STATUS:
            out: dict[str, Any] = {
                "v": 1,
                "ok": bool(doc.get("ok")),
                "kind": kind,
            }
            nxt = doc.get("next")
            if nxt:
                out["next"] = str(nxt)
            return out
        packed = [
            {"age_s": int(row.get("age_s") or 0), "child_id": str(row.get("child_id") or "?")}
            for row in (doc.get("packed_age") or [])
            if isinstance(row, dict)
        ]
        detail = [
            {
                "child_id": str(row.get("child_id") or "?"),
                "pulse": str(row.get("pulse") or ""),
                "residual": "MISSING",
                "scratch": str(row.get("scratch") or ""),
                "parked_reason": str(row.get("parked_reason") or ""),
                "progress": [
                    str(item)
                    for item in (row.get("progress") or [])
                    if str(item).strip()
                ],
                **(
                    {"stuck": str(row.get("stuck"))}
                    if str(row.get("stuck") or "").strip()
                    else {}
                ),
                **(
                    {"outcome": str(row.get("outcome"))}
                    if str(row.get("outcome") or "").strip()
                    else {}
                ),
            }
            for row in (doc.get("in_flight_detail") or [])
            if isinstance(row, dict)
        ]
        activity = ActivityReport.normalized(doc)
        return {
            "v": 1,
            "ok": bool(doc.get("ok")),
            "kind": StatusReport.KIND_STATUS,
            "id": str(doc.get("id") or ""),
            "rev": int(doc.get("rev") or 0),
            "phase": str(doc.get("phase") or ""),
            "mission": str(doc.get("mission") or ""),
            "wave": int(doc.get("wave") or 0),
            "field": str(doc.get("field") or ""),
            "spec_closed": bool(doc.get("spec_closed")),
            "done_when_closed": bool(doc.get("done_when_closed")),
            "active": doc.get("active"),
            "harness": doc.get("harness"),
            "agent_band": doc.get("agent_band"),
            "origin": doc.get("origin"),
            "parent": doc.get("parent"),
            "root_stub": doc.get("root_stub"),
            "spawned": int(doc.get("spawned") or 0),
            "max_children": int(doc.get("max_children") or 0),
            "in_flight": int(doc.get("in_flight") or 0),
            "in_flight_ids": [str(cid) for cid in (doc.get("in_flight_ids") or [])],
            "in_flight_detail": detail,
            "next": str(doc.get("next") or ""),
            "next_label": str(doc.get("next_label") or ""),
            "next_detail": str(doc.get("next_detail") or ""),
            "next_plan": doc.get("next_plan"),
            "last_regime": doc.get("last_regime"),
            "spawn_blocked": bool(doc.get("spawn_blocked")),
            "signal": doc.get("signal"),
            "packed_age": packed,
            "contract": activity["contract"],
            "evidence": activity["evidence"],
            "budget": activity["budget"],
            "spec_hash": str(doc.get("spec_hash") or ""),
            "spec_mismatch": bool(doc.get("spec_mismatch")),
            "requirements": StatusReport.requirement_counts(doc.get("requirements")),
            "phase_override": doc.get("phase_override"),
            "reported_usage": [
                {
                    "child_id": str(row.get("child_id") or "?"),
                    **(
                        {"tokens": int(row["tokens"])}
                        if isinstance(row.get("tokens"), int)
                        and not isinstance(row.get("tokens"), bool)
                        else {}
                    ),
                    **(
                        {"model": str(row.get("model"))}
                        if isinstance(row.get("model"), str) and row.get("model")
                        else {}
                    ),
                }
                for row in (doc.get("reported_usage") or [])
                if isinstance(row, dict)
            ],
        }

    @staticmethod
    def emit_running(doc: dict[str, Any], *, key_width: int = 12) -> None:
        rows = [
            row
            for row in (doc.get("in_flight_detail") or [])
            if isinstance(row, dict)
        ]
        if not rows:
            return
        verdicts = {
            str(row.get("child_id") or "?"): str(row.get("pulse") or "")
            for row in rows
        }
        print(InFlightSignal.banner(verdicts, key_width=key_width))
        for row in rows:
            print(InFlightSignal.child_line(row))
            for line in InFlightSignal.progress_lines(row):
                print(line)
        label = str(doc.get("next_label") or doc.get("next") or "")
        detail = str(doc.get("next_detail") or "")
        if label:
            extra = f" — {detail}" if detail else ""
            print(f"{'next'.ljust(key_width)}{label}{extra}")

    @staticmethod
    def event_fields(doc: dict[str, Any]) -> dict[str, Any]:
        payload = StatusReport.machine(doc)
        payload.pop("v", None)
        return payload

    @staticmethod
    def emit_bound(doc: dict[str, Any]) -> None:
        print(json.dumps(StatusReport.machine(doc), sort_keys=True))

    @staticmethod
    def emit_event(
        root: Path | None = None,
        doc: dict[str, Any] | None = None,
        *,
        silence_after: float | None = None,
    ) -> None:
        if not json_events_enabled():
            return
        payload = (
            StatusReport.live(root, silence_after=silence_after)
            if doc is None
            else doc
        )
        emit_event("status", **StatusReport.event_fields(payload))


class HandoffReport:
    """Mid-epic field packet for a human or next harness. No unpack. No ledger."""

    KIND_FIELD = "field"
    KIND_ROSTER = "roster"
    KIND_NO_ORDER = "no_order"
    KIND_CHILD = "child"
    DO_NOT = "do not unpack the field; continue the same packets"

    @staticmethod
    def roster() -> dict[str, Any]:
        return {
            "v": 1,
            "ok": False,
            "kind": HandoffReport.KIND_ROSTER,
            "next": "PICK",
            "do_not": HandoffReport.DO_NOT,
        }

    @staticmethod
    def no_order() -> dict[str, Any]:
        return {
            "v": 1,
            "ok": False,
            "kind": HandoffReport.KIND_NO_ORDER,
            "do_not": HandoffReport.DO_NOT,
        }

    @staticmethod

    @staticmethod
    def flying_row(
        root: Path,
        pkt: dict[str, Any],
        wave: int,
        verdict: str,
    ) -> dict[str, Any]:
        from of.pack import canonical_packet_rel, canonical_residual_rel, scratch_nonempty, truncate_slice
        cid = str(pkt.get("child_id") or "?")
        residual_path = str(
            pkt.get("residual_path") or canonical_residual_rel(wave, cid)
        )
        return {
            "child_id": cid,
            "packet": canonical_packet_rel(wave, cid),
            "residual": "MISSING",
            "residual_path": residual_path,
            "role": str(pkt.get("role") or ""),
            "pulse": verdict,
            "scratch": "present" if scratch_nonempty(root, pkt) else "missing",
            "parked_reason": parked_reason(root, pkt),
            "slice": truncate_slice(pkt.get("slice") or ""),
        }

    @staticmethod
    def document(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        packets: list[Any],
        flying: list[dict[str, Any]],
        completed: list[dict[str, Any]],
        session: dict[str, Any] | None = None,
        *,
        now: float | None = None,
        silence_after: float | None = None,
    ) -> dict[str, Any]:
        wave = int(state.get("wave") or 1)
        view = FieldView(
            root,
            order,
            state,
            packets,
            flying,
            completed=completed,
            session=session,
            now=now,
            silence_after=silence_after,
        )
        verdicts = view.verdicts()
        summary = view.session.get("summary")
        summary_text = (
            summary.strip() if isinstance(summary, str) and summary.strip() else ""
        )
        return {
            **view.base(),
            "kind": HandoffReport.KIND_FIELD,
            "in_flight": [
                HandoffReport.flying_row(
                    root, pkt, wave, verdicts.get(str(pkt.get("child_id") or "?"), "")
                )
                for pkt in flying
            ],
            "completed_ids": [
                str(pkt.get("child_id") or "?") for pkt in completed
            ],
            "summary": summary_text,
            "do_not": HandoffReport.DO_NOT,
        }

    @staticmethod
    def live(
        root: Path,
        *,
        now: float | None = None,
        silence_after: float | None = None,
    ) -> dict[str, Any]:
        from of.pack import completed_children, in_flight_children, packed_children
        order = load_order(root)
        state = load_state(root)
        wave = int(state.get("wave") or 1)
        packets = packed_children(root, wave)
        flying = in_flight_children(root, wave)
        completed = completed_children(root, wave)
        return HandoffReport.document(
            root,
            order,
            state,
            packets,
            flying,
            completed,
            load_session(root),
            now=now,
            silence_after=silence_after,
        )

    @staticmethod
    def machine(doc: dict[str, Any]) -> dict[str, Any]:
        kind = str(doc.get("kind") or HandoffReport.KIND_FIELD)
        if kind != HandoffReport.KIND_FIELD:
            out: dict[str, Any] = {
                "v": 1,
                "ok": bool(doc.get("ok")),
                "kind": kind,
                "do_not": str(doc.get("do_not") or HandoffReport.DO_NOT),
            }
            nxt = doc.get("next")
            if nxt:
                out["next"] = str(nxt)
            return out
        flying = [
            {
                "child_id": str(row.get("child_id") or "?"),
                "packet": str(row.get("packet") or ""),
                "residual": str(row.get("residual") or "MISSING"),
                "residual_path": str(row.get("residual_path") or ""),
                "role": str(row.get("role") or ""),
                "pulse": str(row.get("pulse") or ""),
                "scratch": str(row.get("scratch") or ""),
                "parked_reason": str(row.get("parked_reason") or ""),
                "slice": str(row.get("slice") or ""),
            }
            for row in (doc.get("in_flight") or [])
            if isinstance(row, dict)
        ]
        packed = [
            {"age_s": int(row.get("age_s") or 0), "child_id": str(row.get("child_id") or "?")}
            for row in (doc.get("packed_age") or [])
            if isinstance(row, dict)
        ]
        activity = ActivityReport.normalized(doc)
        return {
            "v": 1,
            "ok": bool(doc.get("ok")),
            "kind": HandoffReport.KIND_FIELD,
            "id": str(doc.get("id") or ""),
            "rev": int(doc.get("rev") or 0),
            "phase": str(doc.get("phase") or ""),
            "mission": str(doc.get("mission") or ""),
            "wave": int(doc.get("wave") or 0),
            "field": str(doc.get("field") or ""),
            "parent": doc.get("parent"),
            "harness": doc.get("harness"),
            "origin": doc.get("origin"),
            "spawn_blocked": bool(doc.get("spawn_blocked")),
            "next": str(doc.get("next") or ""),
            "next_label": str(doc.get("next_label") or ""),
            "next_detail": str(doc.get("next_detail") or ""),
            "next_plan": doc.get("next_plan"),
            "in_flight": flying,
            "completed_ids": [str(cid) for cid in (doc.get("completed_ids") or [])],
            "packed_age": packed,
            "contract": activity["contract"],
            "evidence": activity["evidence"],
            "budget": activity["budget"],
            "signal": doc.get("signal"),
            "spec_hash": str(doc.get("spec_hash") or ""),
            "summary": str(doc.get("summary") or ""),
            "do_not": str(doc.get("do_not") or HandoffReport.DO_NOT),
        }

    @staticmethod
    def event_fields(doc: dict[str, Any]) -> dict[str, Any]:
        payload = HandoffReport.machine(doc)
        payload.pop("v", None)
        return payload

    @staticmethod
    def human(doc: dict[str, Any]) -> str:
        kind = str(doc.get("kind") or HandoffReport.KIND_FIELD)
        if kind == HandoffReport.KIND_ROSTER:
            return "next          PICK --field <id> | of new\n"
        if kind == HandoffReport.KIND_NO_ORDER:
            return "no ORDER. of init --mission '...'\n"
        lines = [
            f"kind          {kind}",
            f"id            {doc.get('id') or ''}",
            f"rev           {doc.get('rev') or 0}",
            f"phase         {doc.get('phase') or ''}",
            f"mission       {doc.get('mission') or ''}",
            f"wave          {doc.get('wave') or 0}",
            f"field         {doc.get('field') or ''}",
        ]
        parent = doc.get("parent")
        if parent:
            lines.append(f"parent        {parent}")
        lines.append(f"next          {doc.get('next_label') or doc.get('next') or ''}")
        detail = str(doc.get("next_detail") or "")
        if detail:
            lines.append(f"              {detail}")
        plan = doc.get("next_plan")
        if isinstance(plan, dict):
            lines.extend(
                "    " + line for line in NextPlan.lines(plan, indent="")[1 + bool(plan["detail"]):]
            )
        flying = list(doc.get("in_flight") or [])
        lines.append(f"in_flight     {len(flying)}")
        for row in flying:
            if not isinstance(row, dict):
                continue
            lines.append(f"  {row.get('child_id') or '?'}")
            lines.append(f"    packet      {row.get('packet') or ''}")
            lines.append(f"    residual    {row.get('residual') or 'MISSING'}")
            pulse = str(row.get("pulse") or "")
            if pulse:
                lines.append(f"    pulse       {pulse}")
            lines.append(f"    scratch     {row.get('scratch') or ''}")
        summary = str(doc.get("summary") or "").strip()
        if summary:
            lines.append("summary")
            lines.append(summary)
        lines.append(f"do_not        {doc.get('do_not') or HandoffReport.DO_NOT}")
        return "\n".join(lines) + "\n"

    @staticmethod
    def emit_bound(doc: dict[str, Any]) -> None:
        print(json.dumps(HandoffReport.machine(doc), sort_keys=True))

    @staticmethod
    def emit(doc: dict[str, Any], *, machine: bool = False) -> None:
        if machine:
            HandoffReport.emit_bound(doc)
        else:
            print(HandoffReport.human(doc), end="")
        emit_event("handoff", **HandoffReport.event_fields(doc))

    @staticmethod
    def emit_cmd(*, machine: bool = False) -> None:
        root = find_root()
        from of.field import (
            ROSTER_EXIT,
            bound_field_home,
            list_field_homes,
            )

        homes = list_field_homes(root)
        if bound_field_home() is None and len(homes) > 1:
            doc = HandoffReport.roster()
            if machine:
                HandoffReport.emit_bound(doc)
            else:
                print_field_roster(homes)
                print(HandoffReport.human(doc), end="")
            emit_event("handoff", **HandoffReport.event_fields(doc))
            raise SystemExit(ROSTER_EXIT)
        if not order_path(root).exists():
            doc = HandoffReport.no_order()
            HandoffReport.emit(doc, machine=machine)
            return
        HandoffReport.emit(HandoffReport.live(root), machine=machine)


@_read_scoped
def cmd_status(args: argparse.Namespace) -> None:
    from of.pack import completed_children, in_flight_children, packed_children
    from of.regime import closed_phases, done_when_closed, done_when_for, mission_done_when, phase_done_when
    from of.spec import load_requirements, requirement_counts, spec_bytes_hash
    from of.learn import list_learnings
    from of_adapters import AdapterHints, detect_adapters, session_harness
    machine = bool(getattr(args, "status_json", False))
    silence_after = ActivityReport.silence_after(getattr(args, "silence_after", None))
    root = find_root()
    from of.host_ram import AgentBand
    from of.field import (
        ActiveField,
        ROSTER_EXIT,
        bound_field_home,
        list_field_homes,
    )

    homes = list_field_homes(root)
    if bound_field_home() is None and len(homes) > 1:
        doc = StatusReport.roster()
        if machine:
            StatusReport.emit_bound(doc)
        else:
            print_field_roster(homes)
            print("next          PICK --field <id> | of new")
        StatusReport.emit_event(doc=doc)
        raise SystemExit(ROSTER_EXIT)
    if not order_path(root).exists():
        doc = StatusReport.no_order()
        if machine:
            StatusReport.emit_bound(doc)
        else:
            print("no ORDER. of init --mission '...'")
            detect = detect_adapters()
            print("adapters:")
            for k, v in detect.items():
                print(f"  {k}: {v or '-'}")
            print(f"session: {session_harness() or 'unknown'}")
        StatusReport.emit_event(doc=doc)
        return
    if machine:
        doc = StatusReport.live(root, silence_after=silence_after)
        StatusReport.emit_bound(doc)
        StatusReport.emit_event(doc=doc)
        return
    order = load_order(root)
    state = load_state(root)
    packets = packed_children(root, int(state.get("wave") or 1))
    print(f"root        {root}")
    print(f"id          {order['id']}")
    from of.field import FieldWal

    drift = FieldWal.drift(root)
    for rel in drift:
        print(f"LIVE!=CURRENT {rel}")
    if refused_drift(root, drift):
        print(
            "next        RESTORE — of patch --from-current restores live from "
            "WAL CURRENT (leader act; writers refuse until then)"
        )
    pointed = ActiveField.read(root)
    if pointed:
        print(f"active      {pointed}")
    RootStub.emit(root, key_width=12)
    print(f"rev         {order['rev']}")
    print(f"phase       {order['phase']}")
    print(f"mission     {order['mission']}")
    print(f"done_when   {done_when_for(order)}")
    print(f"done_when_mission {mission_done_when(order)}")
    print(f"done_when_phase {phase_done_when(order)}")
    print(f"done_when_all {order['done_when']}")
    print(f"constraints {order['constraints']}")
    if order.get("harness"):
        print(f"harness     {order['harness']}")
    hints_line = AdapterHints.format_line(order.get("adapter_hints"))
    if hints_line:
        print(f"model_hints {hints_line}")
    band_line = AgentBand.format_line(order.get("agent_band"))
    if band_line:
        print(f"agent_band  {band_line}")
    origin_line = format_origin_line(order)
    if origin_line:
        print(origin_line)
    parent_line = NestedField.format_line(order, key_width=12)
    if parent_line:
        print(parent_line)
    backlog = order.get("backlog") or []
    if backlog:
        print("backlog")
        for i, b in enumerate(backlog, 1):
            mark = "x" if b.get("done") else " "
            print(f"  [{mark}] {i}. {b.get('text')}")
    grouped = list_learnings(root)
    n_proto = len(grouped["protocol"])
    n_field = len(grouped["field"])
    if n_proto or n_field:
        print(f"learnings   protocol={n_proto} field={n_field}")
    print(f"wave        {state['wave']}")
    signal = FieldSignal.of(order, state, packets, load_session(root))
    if signal:
        print(f"signal      {signal}")
    overrides = state.get("phase_overrides") or []
    if overrides and isinstance(overrides[-1], dict):
        last = overrides[-1]
        print(
            f"phase_override {last.get('from_phase')}→{last.get('to_phase')} "
            f"{last.get('reason')}"
        )
    print(f"spawned     {SpawnRecord.count(root, packets)} / {order['caps']['max_children']}")
    flying = [] if order.get("spec_closed") else in_flight_children(
        root, int(state["wave"])
    )
    print(f"in_flight   {len(flying)}")
    session = load_session(root)
    status_doc = StatusReport.document(
        root,
        order,
        state,
        packets,
        flying,
        session,
        silence_after=silence_after,
    )
    for line in ActivityReport.lines(status_doc, key_width=12):
        print(line)
    PackedAge.emit(flying)
    for pkt in completed_children(root, int(state["wave"])):
        ObservationPack.emit(root, pkt, key_width=12)
    StatusReport.emit_running(status_doc)
    status_verdicts = {
        str(row.get("child_id") or "?"): str(row.get("pulse") or "")
        for row in (status_doc.get("in_flight_detail") or [])
        if isinstance(row, dict)
    }
    if InFlightSignal.speak_applies(status_verdicts):
        print(InFlightSignal.speak_line(key_width=12))
    else:
        DriveAfterIntegrate.emit(
            spec_closed=bool(order.get("spec_closed")),
            flying=flying,
            action=str(status_doc.get("next") or ""),
            key_width=12,
            with_next=True,
            root=root,
            state=state,
        )
    print(f"last_regime {state.get('last_regime')}")
    print(f"spawn_blocked {bool(state.get('spawn_blocked'))}")
    print(f"mission_streak {state.get('mission_change_streak')}")
    print(f"done_when_closed {done_when_closed(order)}")
    print(f"closed_phases {closed_phases(order)}")
    print(f"regimes     {order['enabled_regimes']}")
    if order.get("spec_ref"):
        stored = str(order.get("spec_hash") or "")
        live = spec_bytes_hash(root)
        extra = ""
        if stored and live and live != stored:
            extra = "  HASH MISMATCH — of spec --revise-file"
        print(f"spec        {order.get('spec_ref')}  hash={stored[:12]}…{extra}")
        slog = spec_log_dir(root)
        if slog.is_dir():
            snaps = [p for p in slog.glob("*.md") if p.is_file()]
            if snaps:
                print(f"spec-log    {len(snaps)} snapshot(s)")
    else:
        print("spec        missing (of spec --amend / --source)")
    counts = requirement_counts(load_requirements(root))
    print(
        f"requirements  {counts['total']} total  "
        f"owned {counts['owned']}  verified {counts['verified']}  "
        f"contract {counts.get('verified_contract', 0)}  "
        f"internal {counts.get('verified_internal', 0)}  "
        f"failed {counts['failed']}  unowned {counts['unowned']}  "
        f"unverified {counts['unverified']}"
    )
    if counts["unowned"]:
        print(
            f"next        pack --owns-requirement (unowned {counts['unowned']}); "
            "do not implement in the leader tree; of contrast before close"
        )
    print_audit_block(root)
    StatusReport.emit_event(root, silence_after=silence_after)


def cmd_detect(args: argparse.Namespace) -> None:
    from of_adapters import AdapterDetect, default_adapter, detect_adapters, session_harness
    detected = detect_adapters()
    session = session_harness()
    picked = default_adapter(session, detected)
    for line in AdapterDetect.detect_lines(
        AdapterDetect.inventory(detected, picked), session=session
    ):
        print(line)


def cmd_validate(args: argparse.Namespace) -> None:
    from of.pack import validate_packet, validate_residual
    path = Path(args.file)
    if getattr(args, "packet", None):
        validate_against_packet(Path(args.packet), path)
        return
    data = load_json(path)
    kind = args.kind
    if kind == "auto":
        if "mission" in data and "phase" in data:
            kind = "order"
        elif "slice" in data and "role" in data:
            kind = "packet"
        elif "status" in data and "residual" in data:
            kind = "residual"
        else:
            die("could not infer type; pass --kind")
    if kind == "order":
        errs = validate_order(data)
    elif kind == "residual":
        errs = validate_residual(data)
    elif kind == "packet":
        errs = validate_packet(data)
    else:
        die(f"unknown kind: {kind}")
    if errs:
        print("INVALID")
        for e in errs:
            print(f"  - {e}")
        raise SystemExit(2)
    print(f"OK {kind} {path}")


def validate_against_packet(packet_path: Path, residual: Path) -> None:
    """``of validate --packet P R``: the collect gate on R for packet P, no writes.

    Schema-only ``of validate`` passes residuals collect rejects (identity,
    CloseEvidence, OwnedWrite, receipts, ScopeWrite). A child self-checks
    here before exit; exit 2 + the same reasons collect would print.
    """
    from of.pack import load_packet
    root = find_root()
    packet = load_packet(packet_path)
    if not residual.is_file():
        print("INVALID")
        print(f"  - missing residual at {residual}")
        raise SystemExit(2)
    errs = CollectGate.errors(root, packet, residual, scope=True)
    if errs:
        print("INVALID")
        for err in errs:
            print(f"  - {err}")
        raise SystemExit(2)
    print(f"OK residual {residual} (collect gate, packet {packet.get('child_id')})")


class ProtocolCompiler:
    """Just-In-Time (JIT) protocol compiler for ``of resume``.

    Emits the exact state-transition protocol hint for the current ``action``
    and ``reason_code`` so arriving agents get state-specific flags and rules
    without re-reading the entire reference manual on every turn.
    """

    HINTS: dict[str, str] = {
        "pack": (
            "1 phase at a time; exclusive --owns-path + --owns-requirement per child. "
            "Optional --verify-cmd '<cmd>' --verify-timeout N for kernel-attested receipt "
            "(--verify-req ID names the owned IDs it proves). "
            "Pin shared interfaces with of patch --pin-contract <path>"
        ),
        "spawn": (
            "launch packed children via targets[*].argv (of spawn --packet ...); "
            "leader never implements the slice"
        ),
        "collect": (
            "run of collect (add --revert-out-of-scope to quarantine/revert rogue edits); "
            "it runs the verify command of the packet (of pack --verify-cmd)"
        ),
        CollectReady.ACTION: (
            "run of integrate --wave N; inspect wants_to_change and ObservationPack handles; "
            "if regime is escalate_up, patch ORDER before next-wave"
        ),
        "integrate --recompute": (
            "wave report digest drifted; run of integrate --wave N --recompute"
        ),
        "next-wave": (
            "advance wave with of next-wave, or if ready to close: "
            "of contrast -> of spec --verified-contract -> of close"
        ),
        EscalateUnblock.ACTION: (
            "escalate_up blocked spawn: patch ORDER (of patch --constraints-add / "
            "--constraints-rm / --done-when / --mission, or of phase) "
            "so rev > spawn_blocked_at_rev, then run of next-wave"
        ),
        PACKET_REV_STALE_ACTION: (
            "packets are stale against ORDER.rev; clear each via targets[*].argv "
            "(of unpack --force --child-id <id>)"
        ),
        "repair": (
            "invalid residual: re-run child on same packet (targets[*].argv) and check with "
            "of validate --packet <pkt> <residual>; do not collect until valid"
        ),
        "restore": (
            "LIVE!=CURRENT drift detected: run of patch --from-current to restore live files "
            "from WAL CURRENT (writers refuse until restored)"
        ),
        "close-unproven": (
            "spec_closed lacks valid CLOSE.json/signature: re-run of contrast and of close, "
            "or run of patch --from-current"
        ),
        "handoff": (
            "claim lease expired: re-dispatch via targets[*].argv "
            "(of handoff --packet <pkt> or of spawn --packet <pkt>)"
        ),
        "hold": (
            "children in flight: wait for residuals or check of pulse; "
            "do not repack or invent a consent ask"
        ),
        "closed": (
            "field is closed and cryptographically verified; do not pack or spawn"
        ),
    }

    @staticmethod
    def hint(
        action: str,
        reason_code: str,
        order: dict[str, Any] | None = None,
        state: dict[str, Any] | None = None,
    ) -> str:
        base = ProtocolCompiler.HINTS.get(action, f"execute {action} ({reason_code})")
        if action == "hold" and reason_code == ChildState.QUOTA:
            return (
                "quota or rate limit stopped the child; packet unchanged; "
                "do not relaunch until the leader runs of spawn --packet "
                "or switches harness"
            )
        if action == "hold" and reason_code == ChildState.DEAD:
            return (
                "started-only child pid died without residual: re-spawn via targets[*].argv "
                "(--force-spawn --reason 'started-only pid gone')"
            )
        if action == "hold" and reason_code == "escalate_in_flight":
            return ProtocolCompiler.HINTS[EscalateUnblock.ACTION]
        return base


class NextPlan:
    """The one ``next``: resume, status, handoff, pulse --watch and --json.

    ``{action, reason_code, label, detail, targets:[{child_id, packet, argv}],
    inputs_digest}``. A function of disk bytes (ORDER, state, report,
    session.last_cmd, packets, residuals, spawn records, claims, WAL drift,
    CLOSE.json) plus pid liveness and lease clocks; never mtime. The
    arriving agent runs each non-empty ``targets[*].argv`` verbatim; an
    empty argv is a child to wait on. ``inputs_digest`` lets two agents
    confirm they computed the same next.
    """

    RESTORE = "restore"  # on refused_drift (writers refuse; field.py)
    CLOSE_UNPROVEN = "close-unproven"
    REPAIR = "repair"
    HOLD_GENERIC = "continue existing packets; do not repack"
    ENDED_DETAIL = (
        "the child ended with no residual. Read its log (of progress names the "
        "outcome), correct the cause, then of spawn the same packet"
    )
    # Waiting children, most urgent first. DEAD/OVER/escalate keep their
    # named classes (DeadStartedOnly / LiveQuietStuck / EscalateUnblock).
    HOLD_WAIT = (
        (ChildState.UNKNOWN, "spawn record from another host (or an ambiguous "
         "v0.8.34 start time): liveness UNKNOWN, never dead; confirm on that "
         "host before of spawn --force-spawn --reason"),
        (ChildState.CLAIMED, "a handoff/native claim holds the lease; wait for "
         "its residual, or lease_expires with no fresh PULSE heartbeat"),
        (ChildState.UNCLAIMED, "scratch work with no claim or spawn record. A "
         "native child may still be working (no clock expires it). Wait for "
         "its residual, or a human takes over with of spawn --force-spawn --reason"),
        (ChildState.RUNNING, "spawn pid alive; wait for its residual"),
    )
    WAVE_REASON = {
        "collect": "residuals_landed",
        CollectReady.ACTION: "collected",
        "next-wave": "wave_done",
        "pack": "no_packets",
        "closed": "close_verified",
        "integrate --recompute": "report_digest_drift",
        PACKET_REV_STALE_ACTION: "packet_rev_stale",
        EscalateUnblock.ACTION: "escalate_up",
        "handoff": ChildState.EXPIRED,
    }

    UNNAMED_DETAIL = (
        "No harness is named, so of spawn refuses: ask the user, then "
        "of patch --harness NAME or add --adapter NAME"
    )

    @staticmethod
    def harness_named(order: dict[str, Any]) -> bool:
        """Whether ``of spawn`` without --adapter would launch something."""
        if order.get("harness"):
            return True  # of patch --harness takes only a known adapter
        from of_adapters import detect_adapters, named_adapter

        named = named_adapter(None, order.get("harness"))
        return named is not None or not any(detect_adapters().values())

    @staticmethod
    def child_argv(row: dict[str, Any], fa: list[str]) -> list[str]:
        state = row["state"]
        pkt = row["packet"]
        if state == ChildState.QUOTA:
            return []
        if state in (ChildState.PACKED, ChildState.ENDED):
            return ["of", *fa, "spawn", "--packet", pkt]
        if state == ChildState.DEAD:
            return ["of", *fa, "spawn", "--packet", pkt, "--force-spawn",
                    "--reason", "started-only pid gone"]
        if state == ChildState.HUNG:
            return ["of", *fa, "stop", "--child-id", row["child_id"]]
        if state == ChildState.EXPIRED:
            return ["of", *fa, "handoff", "--packet", pkt]
        if state == ChildState.INVALID:
            if row["lease"] != "none":
                return ["of", *fa, "handoff", "--packet", pkt]
            force = ["--force-spawn", "--reason", "repair invalid residual"]
            return ["of", *fa, "spawn", "--packet", pkt, *(force if row["spawn"] == "started" else [])]
        return []

    # The refusal `of next-wave` would print, mapped to the verb that clears it.
    WAVE_BLOCK_ACTION = (
        (WAVE_BLOCK_IN_FLIGHT, PACKET_REV_STALE_ACTION),
        (WAVE_BLOCK_NOT_INTEGRATED, CollectReady.ACTION),
        (WAVE_BLOCK_DRIFT, "integrate --recompute"),
        (WAVE_BLOCK_REV_NOT_BUMPED, EscalateUnblock.ACTION),
        (WAVE_BLOCK_NO_BLOCKED_REV, EscalateUnblock.ACTION),
        (WAVE_BLOCK_REVIEW, "hold"),
    )

    @staticmethod
    def wave_gate(root: Path, order: dict[str, Any], state: dict[str, Any]) -> str:
        """NEXT-WAVE only when next-wave's own predicate passes (else it loops).

        In flight here means packed leftovers ChildState settles but the
        mutator still counts (e.g. never spawned before escalate_up blocked
        spawn): unpack --force is the only verb that clears them.
        """
        from of.regime import wave_transition_blockers
        codes = {code for code, _msg in wave_transition_blockers(root, order, state)}
        for code, action in NextPlan.WAVE_BLOCK_ACTION:
            if code in codes:
                if code == WAVE_BLOCK_DRIFT and NextPlan.recompute_refused(root, order, state):
                    return PACKET_REV_STALE_ACTION
                return action
        return "next-wave"

    @staticmethod
    def recompute_refused(root: Path, order: dict[str, Any], state: dict[str, Any]) -> bool:
        """`of integrate --recompute` would die on stale packets (same test as
        cmd_integrate): they can never land, so unpack is the way out."""
        from of.pack import complete_stale_wave_recoverable, packed_children, stale_packet_ids
        from of.regime import existing_integration_report, partial_apply_recovery_allowed
        wave = int(state.get("wave") or 1)
        packets = packed_children(root, wave)
        if not stale_packet_ids(packets, order):
            return False
        return not (
            partial_apply_recovery_allowed(packets, order, existing_integration_report(root, wave))
            or complete_stale_wave_recoverable(root, packets, order)
        )

    @staticmethod
    def wave_argv(action: str, wave: int, fa: list[str]) -> list[str]:
        words = {
            "collect": ["collect"],
            CollectReady.ACTION: ["integrate", "--wave", str(wave)],
            "integrate --recompute": ["integrate", "--wave", str(wave), "--recompute"],
            "next-wave": ["next-wave"],
            NextPlan.RESTORE: ["patch", "--from-current"],
        }.get(action)
        return ["of", *fa, *words] if words else []

    @staticmethod
    def digest(
        root: Path,
        wave: int,
        session: dict[str, Any],
        packets: list[dict[str, Any]],
        facts: dict[str, Any],
    ) -> str:
        import hashlib

        def sha(path: Path) -> str | None:
            raw = field_read_bytes(path)
            return hashlib.sha256(raw).hexdigest() if raw is not None else None

        blob = {
            "order": sha(order_path(root)),
            "state": sha(state_path(root)),
            "report": sha(wave_dir(wave, root) / "report.json"),
            "last_cmd": session.get("last_cmd"),
            "packets": sorted(str(p.get("packet_hash") or "") for p in packets),
            **facts,
        }
        text = json.dumps(blob, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    @staticmethod
    def compute(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        *,
        session: dict[str, Any] | None = None,
        homes: list[Any] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        from of.pack import PacketRevStale, packed_children, stale_packet_ids
        from of.field import FIELD_ID_RE, FieldWal, field_is_open

        clock = now if now is not None else time.time()
        sess = session if session is not None else load_session(root)
        wave = int(state.get("wave") or 1)
        packets = packed_children(root, wave)
        homes = homes if homes is not None else list_field_homes(root)
        open_n = sum(1 for _fid, _home, o in homes if field_is_open(o))
        fid = str(order.get("id") or "")
        fa = ["--field", fid] if open_n > 1 and FIELD_ID_RE.match(fid) else []
        drift = FieldWal.drift(root)
        problems = []
        closed = False
        if order.get("spec_closed"):
            from of.cli.spec_cmd import CloseProof

            problems = CloseProof.verify(root)
            closed = problems in ([], [CloseProof.LEGACY])
        rows = [] if closed else [ChildState.of(root, p, now=clock) for p in packets]
        by_id = {str(p.get("child_id") or "?"): p for p in packets}
        waiting = [r for r in rows if r["state"] not in ChildState.SETTLED_OK]
        flying = [by_id[r["child_id"]] for r in waiting]
        states = {r["state"] for r in waiting}
        if refused_drift(root, drift):
            action = NextPlan.RESTORE
        elif order.get("spec_closed") and not closed:
            action = NextPlan.CLOSE_UNPROVEN
        else:
            integrated = field_is_file(wave_dir(wave, root) / "report.json")
            if integrated:
                from of.regime import IntegrationDigest

                covering = IntegrationDigest.covers(root, state)
            else:
                covering = True
            action = next_legal_action(
                state,
                flying,
                packets,
                integrated=integrated,
                covering=covering,
                stale=bool(packets)
                and len(stale_packet_ids(packets, order)) == len(packets),
                children_stale=ChildState.EXPIRED in states,
                children_packed=bool(states & {ChildState.PACKED, ChildState.ENDED}),
                children_invalid=ChildState.INVALID in states,
                spec_closed=closed,
                collected=CollectReady.of(root, packets, sess),
                order_rev=int(order.get("rev") or 0),
                spawned_flying=EscalateUnblock.launched_flying(root, flying),
            )
            if action == "next-wave":
                action = NextPlan.wave_gate(root, order, state)
            action = DriveAfterIntegrate.gate(action, root, order, state, wave, packets)
        reason = NextPlan.WAVE_REASON.get(action, action.replace(" ", "_"))
        lines: list[str] | None = None
        if action == NextPlan.RESTORE:
            reason = "live_drift"
            lines = [
                "RESTORE",
                "LIVE!=CURRENT " + ", ".join(drift) + "; of patch --from-current "
                "restores live from WAL CURRENT (leader act; writers refuse until then)",
            ]
        elif action == NextPlan.CLOSE_UNPROVEN:
            reason = "close_unproven"
            lines = [
                "CLOSE UNPROVEN",
                "spec_closed but CLOSE.json does not verify: " + "; ".join(problems[:3])
                + "; the field stays open: re-prove (of contrast, of close) or "
                "of patch --from-current if ORDER was rewritten",
            ]
        elif action == NextPlan.REPAIR:
            reason = ChildState.INVALID
            bad = [r for r in waiting if r["state"] == ChildState.INVALID]
            lines = [
                "REPAIR",
                "; ".join(f"{r['child_id']}: {r['reason']}" for r in bad)
                + " — re-run that child on the same packet (it rewrites the "
                "residual; of validate --packet checks it); do not collect",
            ]
        elif action == "spawn":
            reason = ChildState.PACKED if ChildState.PACKED in states else ChildState.ENDED
        elif action == "hold":
            if ChildState.DEAD in states:
                reason, lines = ChildState.DEAD, DeadStartedOnly.next_lines()
            elif state.get("spawn_blocked"):
                reason = "escalate_in_flight"
                lines = EscalateUnblock.next_lines(root, state, flying)
            elif ChildState.HUNG in states:
                reason, lines = ChildState.HUNG, LiveQuietStuck.next_lines()
            else:
                consent = str(order.get("evaluator_consent") or "").strip().lower()
                has_review = any(
                    str(p.get("role") or "") in ("adversary", "verifier")
                    for p in packets
                )
                may_hold = False
                if consent not in ("yes", "no"):
                    try:
                        from of.spec import ContractSurface

                        may_hold = bool(ContractSurface.mission_large(root))
                    except Exception:
                        may_hold = True
                if has_review or may_hold:
                    from of.cli.spec_cmd import EvaluatorPacket

                    if EvaluatorPacket.refused(root, state, wave):
                        reason = "evaluator_refused"
                    elif EvaluatorPacket.review_due_hold(root, order, state):
                        reason = "review_pack"
                        lines = ["HOLD", EvaluatorPacket.SPEAK_HOLD]
                    else:
                        reason = None
                else:
                    reason = None
                if reason is None:
                    reason = "in_flight"
                    for code, why in NextPlan.HOLD_WAIT:
                        if code in states:
                            reason = code
                            lines = ["HOLD", f"{NextPlan.HOLD_GENERIC}; {why}"]
                            break
                    if lines is None and ChildState.QUOTA in states:
                        reason = ChildState.QUOTA
                        lines = QuotaExhausted.next_lines()
        if lines is None:
            lines = resume_next_lines(action, root=root, flying=flying, state=state)
        if action == "spawn" and reason == ChildState.ENDED:
            lines = ["SPAWN", NextPlan.ENDED_DETAIL]
        if action == "spawn" and not NextPlan.harness_named(order):
            lines = [lines[0], f"{lines[1]}. {NextPlan.UNNAMED_DETAIL}"]
        if action == PACKET_REV_STALE_ACTION:
            # No waiting row: the stale packets that keep recompute refused.
            stale = set(stale_packet_ids(packets, order))
            targets = [
                {"child_id": r["child_id"], "packet": r["packet"],
                 "argv": ["of", *fa, "unpack", "--force", "--child-id", r["child_id"]]}
                for r in (waiting or [r for r in rows if r["child_id"] in stale])
            ]
        elif waiting and action in ("spawn", "handoff", "hold", NextPlan.REPAIR):
            targets = [
                {"child_id": r["child_id"], "packet": r["packet"],
                 "argv": NextPlan.child_argv(r, fa)}
                for r in waiting
            ]
            runnable = [t for t in targets if t["argv"]]
            targets = runnable or targets
        else:
            argv = NextPlan.wave_argv(action, wave, fa)
            targets = [{"child_id": None, "packet": None, "argv": argv}] if argv else []
        facts = {
            "children": rows,
            "drift": drift,
            "close": problems,
            "open_fields": open_n,
            "spawn_blocked": bool(state.get("spawn_blocked")),
        }
        return {
            "action": action,
            "reason_code": reason,
            "label": lines[0] if lines else action.upper(),
            "detail": lines[1] if len(lines) > 1 else "",
            "protocol_hint": ProtocolCompiler.hint(action, reason, order, state),
            "targets": targets,
            "inputs_digest": NextPlan.digest(root, wave, sess, packets, facts),
            "children": rows,
            "drift": drift,
            "close_problems": problems,
            "closed": closed,
            "flying": flying,
        }

    @staticmethod
    def machine(plan: dict[str, Any]) -> dict[str, Any]:
        keys = (
            "action",
            "reason_code",
            "label",
            "detail",
            "protocol_hint",
            "targets",
            "inputs_digest",
            "drift",
        )
        return {key: plan[key] for key in keys}

    @staticmethod
    def lines(plan: dict[str, Any], *, indent: str = "  ") -> list[str]:
        """Text form of the same object (label, detail, reason, hint, targets, digest)."""
        import shlex

        out = [f"{indent}{plan['label']}"]
        if plan["detail"]:
            out.append(f"{indent}{plan['detail']}")
        out.append(f"{indent}reason      {plan['reason_code']}")
        if plan.get("protocol_hint"):
            out.append(f"{indent}hint        {plan['protocol_hint']}")
        for target in plan["targets"]:
            who = target["child_id"] or "field"
            argv = shlex.join(target["argv"]) if target["argv"] else "(wait)"
            out.append(f"{indent}target      {who}  {argv}")
        out.append(f"{indent}digest      {plan['inputs_digest']}")
        return out


def resume_next_lines(
    action: str,
    *,
    root: Path | None = None,
    flying: list[Any] | None = None,
    state: dict[str, Any] | None = None,
) -> list[str]:
    from of.pack import PacketRevStale
    if (
        action == DeadStartedOnly.ACTION
        and root is not None
        and DeadStartedOnly.of(root, flying or [])
    ):
        return DeadStartedOnly.next_lines()
    if state and state.get("spawn_blocked") and action in (
        EscalateUnblock.ACTION,
        "hold",
    ):
        return EscalateUnblock.next_lines(root, state, flying)
    if (
        action == LiveQuietStuck.ACTION
        and root is not None
        and LiveQuietStuck.of(root, flying or [])
    ):
        return LiveQuietStuck.next_lines()
    if root is not None:
        st = state if state is not None else load_state(root)
        live = WaveRoster.live_wave(st)
        if action in ("hold", "pack"):
            order = load_order(root)
            consent = str(order.get("evaluator_consent") or "").strip().lower()
            has_review = False
            if action == "hold":
                try:
                    pkts = packed_children(root, live)
                    has_review = any(
                        str(p.get("role") or "") in ("adversary", "verifier")
                        for p in pkts
                    )
                except Exception:
                    has_review = True
            may_review = False
            if action == "pack" and consent == "yes":
                may_review = True
            elif consent not in ("yes", "no"):
                try:
                    from of.spec import ContractSurface

                    may_review = bool(ContractSurface.mission_large(root))
                except Exception:
                    may_review = True
            if has_review or may_review:
                from of.cli.spec_cmd import EvaluatorPacket

                if action == "hold" and EvaluatorPacket.refused(root, st, live):
                    return ["HOLD", EvaluatorPacket.HOLD_DETAIL]
                if action == "hold" and EvaluatorPacket.review_due_hold(
                    root, order, st
                ):
                    return ["HOLD", EvaluatorPacket.SPEAK_HOLD]
                if action == "pack" and EvaluatorPacket.due(
                    root, order, st, live
                ):
                    return ["PACK", EvaluatorPacket.pack_line(root, order, st, live)]
        if action in ("next-wave", "pack") and not (
            action == "next-wave"
            and str(st.get("last_regime") or "") == "escalate_up"
        ):
            from of.replay import DiscoveryReplay

            replayed = DiscoveryReplay.lines(root)
            if replayed:
                return replayed
    guidance: dict[str, tuple[str, str]] = {
        "hold": ("HOLD", "continue existing packets; do not repack"),
        "spawn": (
            "SPAWN",
            "not spawned; packed children have no spawn record / no live pid. "
            "Use of spawn if detect present. "
            "of handoff --packet is not a spawned child wave; do not wait as if running",
        ),
        "handoff": (
            "HANDOFF",
            "stale children this wave; of handoff / of spawn on the same packet; do not unpack by default",
        ),
        PACKET_REV_STALE_ACTION: (
            PacketRevStale.LABEL,
            PacketRevStale.DETAIL,
        ),
        "collect": ("COLLECT", "all residuals landed; run collect"),
        CollectReady.ACTION: (CollectReady.LABEL, CollectReady.DETAIL),
        "next-wave": ("NEXT-WAVE", "wave is closed or stale; run next-wave"),
        "integrate --recompute": (
            "INTEGRATE --RECOMPUTE",
            "wave report digest drifted; of integrate --wave N --recompute",
        ),
        "pack": ("PACK", "no packets on this wave; pack slices"),
        EscalateUnblock.ACTION: (
            EscalateUnblock.LABEL,
            EscalateUnblock.detail(None, None, None),
        ),
        "closed": (
            "CLOSED",
            "field closed; do not pack or spawn",
        ),
    }
    label, detail = guidance.get(
        action, (action.upper().replace(" ", "-"), action)
    )
    return [label, detail]


def print_resume_child_owns(root: Path, packet: dict[str, Any]) -> None:
    from of.pack import owned_path_presence, packet_owns_paths
    owned = packet.get("owns_requirements") or []
    if owned:
        print("    owns_requirements")
        for req in owned:
            print(f"      {req}")
    paths = packet_owns_paths(packet)
    if paths:
        print("    owns_paths")
        for owned_path in paths:
            presence = owned_path_presence(root, owned_path)
            print(f"      {owned_path:<24} {presence}")


def print_resume_completed(
    root: Path,
    completed: list[dict[str, Any]],
    rows: dict[str, dict[str, Any]] | None = None,
) -> None:
    from of.pack import try_load_packet_residual
    if not completed:
        return
    print("completed")
    for pkt in completed:
        cid = str(pkt.get("child_id") or "?")
        print(f"  {cid}")
        print("    residual    present")
        if (rows or {}).get(cid, {}).get("state") == ChildState.ORPHAN:
            print(f"    spawn       {ChildState.ORPHAN} (pid gone; residual passes the gate)")
        ObservationPack.emit(root, pkt, key_width=12, indent="    ")
        residual = try_load_packet_residual(root, pkt)
        if residual:
            print(f"    status      {residual.get('status') or '-'}")
            result_ref = residual.get("result_ref")
            if result_ref:
                print(f"    result_ref  {result_ref}")
                from of.retain import Deliverable

                note = Deliverable.cited_after_close(root, str(result_ref), cid)
                if note:
                    print(f"    {note}")
        print_resume_child_owns(root, pkt)


def parked_reason(root: Path, packet: dict[str, Any]) -> str:
    """Why an in-flight child is parked (Eve-style resumable agent handle)."""
    from of.pack import scratch_nonempty
    if scratch_nonempty(root, packet):
        return "scratch_active"
    if not SpawnRecord.present(root, packet):
        return "not_spawned"
    return "awaiting_residual"


def format_agents_note(root: Path, flying: list[dict[str, Any]]) -> str:
    if not flying:
        return ""
    parts: list[str] = []
    for pkt in flying:
        cid = str(pkt.get("child_id") or "?")
        parts.append(f"{cid} ({parked_reason(root, pkt)})")
    return f"{len(flying)} parked — " + "; ".join(parts)


def print_resume_in_flight(
    root: Path,
    flying: list[dict[str, Any]],
    *,
    now: float | None = None,
    verdicts: dict[str, str] | None = None,
    rows: dict[str, dict[str, Any]] | None = None,
) -> None:
    from of.pack import scratch_nonempty, truncate_slice
    if not flying:
        return
    print("in_flight")
    ts_now = now if now is not None else time.time()
    for pkt in flying:
        cid = str(pkt.get("child_id") or "?")
        role = str(pkt.get("role") or "?")
        scratch = "present" if scratch_nonempty(root, pkt) else "missing"
        reason = parked_reason(root, pkt)
        row = (rows or {}).get(cid) or {}
        print(f"  {cid}")
        if row.get("residual") == "invalid":
            print(f"    residual    INVALID — {row.get('reason') or '?'}")
        elif row.get("residual") == "valid":
            print("    residual    present (spawn record unsettled)")
        else:
            extra = " (not spawned)" if reason == "not_spawned" else ""
            print(f"    residual    MISSING{extra}")
        if row.get("state"):
            print(f"    state       {row['state']}  pid={row.get('liveness')}  lease={row.get('lease')}")
        print(f"    role        {role}")
        print(f"    scratch     {scratch}")
        print(f"    parked_reason {reason}")
        if verdicts and cid in verdicts:
            print(f"    pulse       {verdicts[cid]}")
        for line in PulseProgress.lines(root, pkt):
            print(f"    progress    {line}")
        print_resume_child_owns(root, pkt)
        print(f"    slice       {truncate_slice(pkt.get('slice') or '')}")
        packed_ts = parse_utc(pkt.get("packed_at"))
        if packed_ts is not None:
            print(
                f"    packed      {pkt.get('packed_at')} "
                f"({fmt_age(ts_now - packed_ts)} ago)"
            )
    print("parked")
    for pkt in flying:
        cid = str(pkt.get("child_id") or "?")
        print(f"  {cid}")
        print(f"    reason      {parked_reason(root, pkt)}")
    note = format_agents_note(root, flying)
    if note:
        print(f"agents_note   {note}")


def resume_auto_continue_lines(
    order: dict[str, Any],
    *,
    open_field_count: int = 1,
    close_problems: list[str] | None = None,
) -> list[str]:
    """``close_problems`` = CloseProof.verify; spec_closed alone is a claim.
    None keeps the bare-flag reading for callers without a bound field."""
    if order.get("spec_closed"):
        from of.cli.spec_cmd import CloseProof

        if close_problems is None or close_problems in ([], [CloseProof.LEGACY]):
            return ["no", "field closed (spec_closed); do not pack or spawn"]
        return [
            "yes",
            "spec_closed does not verify (" + close_problems[0] + "); "
            "execute printed next this turn",
        ]
    session = (os.environ.get("OF_SESSION_ID") or "").strip()
    origin = order.get("origin") if isinstance(order.get("origin"), dict) else {}
    oid = str((origin or {}).get("session_id") or "").strip()
    # Origin is provenance, not resume authority. A later session of the
    # unique open field must auto-continue (multi-day return). Foreign
    # only when several open fields exist and this session id does not
    # match the bound field — otherwise attach/new theater wins.
    if oid and session and oid != session and int(open_field_count) > 1:
        return [
            "no",
            "foreign field (origin session_id mismatch); attach with --field or of new",
        ]
    return [
        "yes",
        "execute printed next this turn; interleaved chats/compaction are not pause",
    ]


def _wave_bound_root() -> Path | None:
    """Bind like status. None means no-ORDER or roster already printed."""
    from of.field import (
        ROSTER_EXIT,
        bound_field_home,
        list_field_homes,
    )

    root = find_root()
    homes = list_field_homes(root)
    if bound_field_home() is None and len(homes) > 1:
        print_field_roster(homes)
        print("next          PICK --field <id> | of new")
        raise SystemExit(ROSTER_EXIT)
    if not order_path(root).exists():
        print("no ORDER. of init --mission '...'")
        return None
    return root


def cmd_wave(args: argparse.Namespace) -> None:
    """Read-only wave roster. Does not mutate ORDER, state, or wave artifacts."""
    action = getattr(args, "wave_cmd", None)
    if action == "list":
        cmd_wave_list(args)
    elif action == "show":
        cmd_wave_show(args)
    else:
        die("of wave requires list|show")


def cmd_wave_list(args: argparse.Namespace) -> None:
    root = _wave_bound_root()
    if root is None:
        return
    state = load_state(root)
    WaveRoster.print_list(root, state)
    print_audit_block(root)
    emit_event(
        "wave.list",
        count=len(WaveRoster.numbers(root, state)),
        live=WaveRoster.live_wave(state),
        ok=True,
    )


def cmd_wave_show(args: argparse.Namespace) -> None:
    root = _wave_bound_root()
    if root is None:
        return
    state = load_state(root)
    live = WaveRoster.live_wave(state)
    wave = getattr(args, "wave_n", None)
    if wave is None:
        wave = live
    else:
        try:
            wave = int(wave)
        except (TypeError, ValueError):
            die("of wave show N needs a positive integer; of wave list")
    known = WaveRoster.numbers(root, state)
    if wave not in known:
        die(f"no wave {wave}; of wave list")
    WaveRoster.print_show(root, state, wave)
    print_audit_block(root)
    emit_event(
        "wave.show",
        wave=int(wave),
        live=int(wave) == int(live),
        ok=True,
    )


def cmd_fields(args: argparse.Namespace) -> None:
    root = find_root()
    from of.roster import FieldRoster, PackRoster
    from of.field import list_field_homes

    homes = list_field_homes(root)
    use = str(getattr(args, "use_field", None) or "").strip()
    if use:
        from of.field import ActiveField

        refuse_child_forge("of fields --use")
        if use not in {fid for fid, _home, _order in homes}:
            die(f"unknown field {use}; of fields lists them")
        ActiveField.write(root, use)
        print(f"active        {use}  (read default; writers still need --field with 2+ open fields)")
        emit_event("fields", active=use, ok=True)
        return
    doc = PackRoster.document(root, homes)
    if bool(getattr(args, "fields_json", False)):
        print(json.dumps(PackRoster.machine(doc), sort_keys=True))
        emit_event("fields", **PackRoster.event_fields(doc))
        return
    if not homes:
        print("fields        0  open 0  closed 0")
        archived_n = int(doc.get("archived") or 0)
        if archived_n:
            print(ClosedFieldArchive.roster_line(root, archived_n))
        for line in PackRoster.format_lines(homes, root=root):
            print(line)
        print("next          of init --mission '...'")
        emit_event("fields", **PackRoster.event_fields(doc))
        return
    FieldRoster.print(
        homes,
        root=root,
        open_only=bool(getattr(args, "open_only", False)),
        show_all=bool(getattr(args, "list_all", False)),
        cursor=str(getattr(args, "list_cursor", "") or ""),
    )
    for fid in unarchived_closed_fields(root):
        print(
            f"{'unarchived':12} {fid}  closed, not archived  "
            f"next: of gc --archive-field {fid}"
        )
    RootStub.emit(root)
    print_audit_block(root)
    emit_event("fields", **PackRoster.event_fields(doc))


RESUME_COMPACT_THRESHOLD = 10
RESUME_COMPACT_MAX_BYTES = 4096


def _compact_child_action(row: dict[str, Any]) -> str:
    argv = NextPlan.child_argv(row, [])
    if not argv:
        return "wait"
    if len(argv) >= 2 and argv[0] == "of":
        return argv[1]
    return argv[0]


def _compact_residual(row: dict[str, Any]) -> str:
    return str(row.get("residual") or "MISSING").upper()


def _resume_compact_text(
    *,
    order: dict[str, Any],
    state: dict[str, Any],
    wave: int,
    session: dict[str, Any],
    plan: dict[str, Any],
    flying: list[dict[str, Any]],
    completed: list[dict[str, Any]],
    verdicts: dict[str, str],
    rows: dict[str, dict[str, Any]],
    homes: list[Any],
    packets: list[Any],
    ac_label: str,
    ac_detail: str,
    repaired: list[str],
    closed: bool,
    now: float,
    home_rel: Any,
    activity: dict[str, Any] | None = None,
) -> str:
    """Compact resume: summary + one row per in-flight child, <=4KB at N=50."""
    lines: list[str] = []
    if repaired:
        shown = ", ".join(repaired[:5]) + (" …" if len(repaired) > 5 else "")
        lines.append(f"repaired live from CURRENT (crash after commit): {shown}")
    lines.append(f"id            {order['id']}")
    lines.append(f"home          {home_rel}")
    lines.append(f"rev           {order['rev']}")
    lines.append(f"phase         {order['phase']}")
    mission = str(order.get("mission") or "")
    if len(mission) > 96:
        mission = mission[:93] + "..."
    lines.append(f"mission       {mission}")
    lines.append(f"wave          {wave}")
    lines.append(f"last_regime   {state.get('last_regime')}")
    lines.append(f"spawn_blocked {bool(state.get('spawn_blocked'))}")
    lines.append(f"last_cmd      {session.get('last_cmd') or '-'}")
    if closed or not order.get("spec_closed"):
        lines.append(f"field         {'closed' if closed else 'open'}")
    else:
        lines.append("field         open (spec_closed does not verify)")
    drift = list(plan.get("drift") or [])
    for rel in drift[:5]:
        lines.append(f"LIVE!=CURRENT {rel}")
    if len(drift) > 5:
        lines.append(f"LIVE!=CURRENT +{len(drift) - 5} more")
    signal = FieldSignal.of(order, state, packets, session)
    if signal:
        lines.append(f"signal        {signal}")
    origin_line = format_origin_line(order)
    if origin_line:
        lines.append(origin_line)
    parent_line = NestedField.format_line(order, key_width=14)
    if parent_line:
        lines.append(parent_line)
    lines.append(f"auto_continue {ac_label} — {ac_detail}")
    if not flying:
        status = "idle"
    elif InFlightSignal.packed_only(verdicts):
        status = "packed (not spawned)"
    else:
        status = "in-flight"
    lines.append(f"status        {status}")
    lines.append(f"in_flight     {len(flying)}")
    if activity is not None:
        lines.extend(ActivityReport.lines(activity, key_width=14))
    if completed:
        ids = ", ".join(
            str(p.get("child_id") or "?") for p in completed[:8]
        )
        extra = f" +{len(completed) - 8}" if len(completed) > 8 else ""
        lines.append(
            f"completed     {len(completed)}  ({ids}{extra}; of resume --json)"
        )
    if flying:
        lines.append(InFlightSignal.banner(verdicts, key_width=14))
    tail: list[str] = []
    if InFlightSignal.speak_applies(verdicts):
        tail.append(InFlightSignal.speak_line(key_width=14))
    tail.append("next")
    tail.extend(NextPlan.lines(plan))
    if len(plan.get("targets") or []) > 3:
        tail = [
            line
            for line in tail
            if not line.strip().startswith("target ")
        ]
        target_count = len(plan.get("targets") or [])
        # Keep next label/detail/reason/hint/digest; point at --json for rows.
        tail.insert(
            len(tail) - 1,
            f"  targets     {target_count} action rows (of resume --json)",
        )
    summary = session.get("summary")
    if isinstance(summary, str) and summary.strip():
        text = " ".join(summary.split())
        if len(text) > 160:
            text = text[:157] + "..."
        tail.extend(["summary", text])
    tail.extend(["detail        of resume --json"])
    head_text = "\n".join(lines)
    tail_text = "\n".join(tail)
    base = head_text + "\n" + tail_text + "\n"
    remaining = RESUME_COMPACT_MAX_BYTES - len(base.encode("utf-8"))
    row_lines: list[str] = []
    if flying and remaining > 0:
        rows_for = []
        for pkt in flying:
            cid = str(pkt.get("child_id") or "?")
            row = rows.get(cid) or {}
            pulse = verdicts.get(cid, "?")
            action = _compact_child_action(row)
            rows_for.append(
                f"  {cid}  {pulse}  {_compact_residual(row)}  {action}"
            )
        overflow = 0
        for idx, row_line in enumerate(rows_for):
            left = len(rows_for) - idx - 1
            reserve = 64 if left > 0 else 0
            if len(row_line.encode("utf-8")) + 1 + reserve > remaining:
                overflow = len(rows_for) - idx
                break
            row_lines.append(row_line)
            remaining -= len(row_line.encode("utf-8")) + 1
        if overflow:
            note = f"  ... +{overflow} more children (of resume --json)"
            if len(note.encode("utf-8")) + 1 <= remaining:
                row_lines.append(note)
    if row_lines:
        return head_text + "\n" + "\n".join(row_lines) + "\n" + tail_text + "\n"
    return head_text + "\n" + tail_text + "\n"


@_read_scoped
def cmd_resume(args: argparse.Namespace) -> None:
    from of.pack import completed_children, packed_children
    from of.learn import resume_learnings
    silence_after = ActivityReport.silence_after(getattr(args, "silence_after", None))
    root = find_root()
    from of.field import (
        ROSTER_EXIT,
        field_home,
        field_is_open,
        list_field_homes,
    )

    from of.field import bound_field_home

    homes = list_field_homes(root)
    bound = bound_field_home()
    if bound is None:
        bound = bind_active_field(
            root,
            getattr(args, "field_id", None),
            cmd="resume",
        )
    if not homes:
        print("no ORDER. of init --mission '...'")
        return
    if bound is None and len(homes) > 1:
        # Roster diet: rows name open fields only — closed fields are history
        # and the header line counts them. `of fields` prints every home.
        open_n = sum(1 for _fid, _home, order in homes if field_is_open(order))
        print_field_roster(homes, open_only=True)
        print("auto_continue no — multiple fields; this session matches none")
        if open_n:
            print("next          PICK --field <id> | of new")
        else:
            print("next          of new — no open fields")
        emit_event("resume", field="roster", ok=False, next="PICK" if open_n else "NEW")
        raise SystemExit(ROSTER_EXIT)
    if not order_path(root).exists():
        print("no ORDER. of init --mission '...'")
        return
    # Read-only: no auto-gc, no ACTIVE write, no orphan stamp (writers do).
    order = load_order(root)
    state = load_state(root)
    wave = int(state.get("wave") or 1)
    packets = packed_children(root, wave)
    now = time.time()
    session = load_session(root)
    view = FieldView(
        root, order, state, packets, [], session=session, homes=homes, now=now
    )
    plan = view.plan
    nxt = plan["action"]
    closed = plan["closed"]
    flying = plan["flying"]
    activity = ActivityReport.activity(root, flying, now, silence_after)
    rows = {row["child_id"]: row for row in plan["children"]}
    completed = (
        completed_children(root, wave)
        if closed
        else [p for p in packets if str(p.get("child_id") or "?") not in
              {str(f.get("child_id") or "?") for f in flying}]
    )
    verdicts: dict[str, str] = {}
    for pkt in flying:
        cid = str(pkt.get("child_id") or "?")
        verdicts[cid] = child_pulse_verdict(root, pkt, now)
    open_n = sum(1 for _fid, _home, o in homes if field_is_open(o))
    ac_label, ac_detail = resume_auto_continue_lines(
        order, open_field_count=open_n, close_problems=plan["close_problems"]
    )
    from of.wal import repaired_live

    # The one write resume makes: live restored from CURRENT after a crash
    # past the CURRENT flip (MATERIALIZED != CURRENT). Said, never silent.
    repaired = repaired_live()
    try:
        home_rel = field_home(root).resolve().relative_to(root.resolve())
    except ValueError:
        home_rel = field_home(root)
    payload = {
        "wave": wave,
        "field": "closed" if closed else "open",
        "in_flight": len(flying),
        "parked": len(flying),
        "next": nxt,
        "auto_continue": ac_label,
        "repaired": repaired,
        "children": plan.get("children") or [],
        "pulse_verdicts": verdicts,
        **activity,
        **NextPlan.machine(plan),
    }
    if bool(getattr(args, "resume_json", False)):
        print(json.dumps({"v": 1, "ok": True, "id": order["id"], **payload}, sort_keys=True))
        emit_event("resume", ok=True, **payload)
        return
    if bool(getattr(args, "brief", False)):
        print("next")
        for line in NextPlan.lines(plan):
            print(line)
        emit_event("resume", ok=True, **payload)
        return
    if len(flying) > RESUME_COMPACT_THRESHOLD:
        text = _resume_compact_text(
            order=order,
            state=state,
            wave=wave,
            session=session,
            plan=plan,
            flying=flying,
            completed=completed,
            verdicts=verdicts,
            rows=rows,
            homes=homes,
            packets=packets,
            ac_label=ac_label,
            ac_detail=ac_detail,
            repaired=repaired,
            closed=closed,
            now=now,
            home_rel=home_rel,
            activity=activity,
        )
        sys.stdout.write(text)
        emit_event("resume", ok=True, **payload)
        return
    if repaired:
        shown = ", ".join(repaired[:5]) + (" …" if len(repaired) > 5 else "")
        print(f"repaired live from CURRENT (crash after commit): {shown}")
    print(f"id            {order['id']}")
    print(f"home          {home_rel}")
    RootStub.emit(root)
    print(f"rev           {order['rev']}")
    print(f"phase         {order['phase']}")
    print(f"mission       {order['mission']}")
    print(f"wave          {wave}")
    print(f"last_regime   {state.get('last_regime')}")
    print(f"spawn_blocked {bool(state.get('spawn_blocked'))}")
    print(f"last_cmd      {session.get('last_cmd') or '-'}")
    if closed or not order.get("spec_closed"):
        print(f"field         {'closed' if closed else 'open'}")
    else:
        print("field         open (spec_closed does not verify)")
    for rel in plan["drift"]:
        print(f"LIVE!=CURRENT {rel}")
    signal = FieldSignal.of(order, state, packets, session)
    if signal:
        print(f"signal        {signal}")
    origin_line = format_origin_line(order)
    if origin_line:
        print(origin_line)
    parent_line = NestedField.format_line(order, key_width=14)
    if parent_line:
        print(parent_line)
    print(f"auto_continue {ac_label} — {ac_detail}")
    if not flying:
        status = "idle"
    elif InFlightSignal.packed_only(verdicts):
        status = "packed (not spawned)"
    else:
        status = "in-flight"
    print(f"status        {status}")
    print(f"in_flight     {len(flying)}")
    for line in ActivityReport.lines(activity, key_width=14):
        print(line)
    PackedAge.emit(flying, now=now, key_width=14)
    if flying:
        print(InFlightSignal.banner(verdicts, key_width=14))
    print_resume_completed(root, completed, rows)
    print_resume_in_flight(root, flying, now=now, verdicts=verdicts, rows=rows)
    if InFlightSignal.speak_applies(verdicts):
        print(InFlightSignal.speak_line(key_width=14))
    print("next")
    for line in NextPlan.lines(plan):
        print(line)
    DriveAfterIntegrate.emit(
        spec_closed=closed,
        flying=flying,
        action=nxt,
        key_width=14,
    )
    print_learnings(resume_learnings(root), show_all=True)
    summary = session.get("summary")
    if isinstance(summary, str) and summary.strip():
        print("summary")
        print(summary.strip())
    print_audit_block(root)
    emit_event("resume", ok=True, **payload)


PULSE_WAIT_POLL_SECONDS = 0.25
PULSE_WAIT_DEFAULT_SECONDS = 60.0


def _pulse_scratch_newest(path: Path) -> tuple[float, str] | None:
    """Newest scratch file mtime without invoking git or scanning the repo."""
    if not path.is_dir():
        return None
    best: tuple[float, str] | None = None
    try:
        for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
            dirnames[:] = [
                d
                for d in dirnames
                if not os.path.islink(os.path.join(dirpath, d))
            ]
            for name in filenames:
                f = Path(dirpath) / name
                try:
                    m = f.stat().st_mtime
                except OSError:
                    continue
                if best is None or m > best[0]:
                    best = (m, str(f.relative_to(path)))
    except OSError:
        return best
    return best


def _pulse_scratch(root: Path, packet: dict[str, Any]) -> tuple[float, str] | None:
    rel = packet.get("scratch_dir")
    if not rel:
        return None
    return _pulse_scratch_newest(
        root / physical_field_rel(root, str(rel))
    )


def _pulse_verdict_for(
    root: Path,
    packet: dict[str, Any],
    meta: dict[str, Any] | None,
    now: float,
    stale_minutes: float,
    scratch: tuple[float, str] | None,
) -> str:
    """Same verdict rules as child_pulse_verdict without repo git walks."""
    from of.pack import packet_residual_missing

    if SpawnRecord.settled(meta) and packet_residual_missing(root, packet):
        return SpawnRecord.ENDED_WITHOUT_RESIDUAL
    signals: list[float] = []
    started = SpawnRecord.started_ts(root, packet)
    if started is not None:
        signals.append(started)
    if scratch:
        signals.append(scratch[0])
    if not signals:
        return SpawnRecord.LABEL
    return pulse_verdict(
        now - max(signals),
        stale_minutes,
        live_pid=SpawnRecord.live_pid(meta),
    )


def pulse_once(
    root: Path,
    order: dict[str, Any],
    state: dict[str, Any],
    wave: int,
    stale_minutes: float,
) -> tuple[int, bool]:
    """One read-only activity screen.

    Returns ``(exit_code, idle)``. ``idle`` is True when ``in_flight=0``
    (open idle or closed). Exit 2 when any flying child is STALE.
    Idle and ALIVE both used to return 0 — watch could not stop.

    Child verdicts use spawn metadata and scratch activity only; no repo walk.
    A closed field is terminal: leftover scratch is not ALIVE.
    """
    from of.pack import load_packet, packet_json_files, truncate_slice
    print(
        f"ORDER {order['id']}  phase={order['phase']}  wave={wave}  "
        f"regime={state.get('last_regime') or '-'}"
    )
    print(
        "activity    mtime heuristic; child scratch and spawn meta decide verdict"
    )
    if order.get("spec_closed"):
        print("in_flight   0 — closed (not a live spawn surface)")
        return 0, True
    pdir = wave_dir(wave, root) / "packets"
    flying: list[tuple[Path, dict[str, Any]]] = []
    if pdir.is_dir():
        for f in packet_json_files(pdir):
            pkt = load_packet(f)
            if SpawnRecord.flying(root, pkt):
                flying.append((f, pkt))
    if not flying:
        print("in_flight   0 — idle (nothing to watch)")
        return 0, True
    now = time.time()
    rows: list[
        tuple[
            Path,
            dict[str, Any],
            dict[str, Any] | None,
            tuple[float, str] | None,
            str,
        ]
    ] = []
    for pkt_file, pkt in flying:
        meta = SpawnRecord.load(root, pkt)
        scratch = _pulse_scratch(root, pkt)
        verdict = _pulse_verdict_for(
            root, pkt, meta, now, stale_minutes, scratch
        )
        rows.append((pkt_file, pkt, meta, scratch, verdict))
    pulse_verdicts = {
        str(pkt.get("child_id") or "?"): verdict
        for _f, pkt, _meta, _scratch, verdict in rows
    }
    print(
        InFlightSignal.count_banner(
            len(flying),
            packed_only=InFlightSignal.packed_only(pulse_verdicts),
        )
    )
    exit_code = 0
    for pkt_file, pkt, meta, scratch, verdict in rows:
        child = str(pkt.get("child_id") or "?")
        role = str(pkt.get("role") or "?")
        packed_ts = parse_utc(pkt.get("packed_at"))
        if packed_ts is None:
            # pre-0.4.0 packet: the file's own mtime is the pack moment
            try:
                packed_ts = pkt_file.stat().st_mtime
            except OSError:
                packed_ts = now
        print(f"  {child}  role={role}  packed {fmt_age(now - packed_ts)} ago")
        print(f"    slice:   {truncate_slice(pkt.get('slice') or '')}")
        # Spawn metadata floors a just-started child. packed_at alone is PACKED.
        signals: list[tuple[float, str]] = []
        started = SpawnRecord.started_ts(root, pkt)
        if started is not None:
            signals.append((started, "spawned (no writes yet)"))
        if scratch:
            print(f"    scratch: last write {fmt_age(now - scratch[0])} ago ({scratch[1]})")
            signals.append((scratch[0], f"scratch/{scratch[1]}"))
        else:
            print("    scratch: empty")
        for line in PulseProgress.lines(root, pkt):
            print(f"    progress: {line}")
        if not signals:
            signals.append((packed_ts, "packed (no writes yet)"))
        freshest_ts, freshest_src = max(signals, key=lambda s: s[0])
        age = now - freshest_ts
        live = SpawnRecord.live_pid(meta)
        if verdict == SpawnRecord.LABEL:
            line = (
                f"    -> {verdict} (not spawned; freshest evidence "
                f"{fmt_age(age)} ago: {freshest_src})"
            )
        else:
            line = (
                f"    -> {verdict} (freshest evidence "
                f"{fmt_age(age)} ago: {freshest_src})"
            )
        if live is not None:
            line += f" pid={live}"
            if "no writes yet" in freshest_src:
                cpu = proc_pcpu(live)
                if cpu:
                    line += f" cpu={cpu}"
        if verdict == "STALE":
            exit_code = 2
            line += f"\n       signal only, not an action. of unpack --child-id {child} releases it (scratch kept)."
        print(line)
        emit_event(
            "pulse",
            child_id=child,
            verdict=verdict,
            age_s=int(age),
            wave=wave,
        )
    return exit_code, False


def _pulse_has_flying(root: Path, order: dict[str, Any], wave: int) -> bool:
    from of.pack import load_packet, packet_json_files
    if order.get("spec_closed"):
        return False
    pdir = wave_dir(wave, root) / "packets"
    if not pdir.is_dir():
        return False
    for f in packet_json_files(pdir):
        if SpawnRecord.flying(root, load_packet(f)):
            return True
    return False


def cmd_pulse(args: argparse.Namespace) -> None:
    root = find_root()
    from of.field import (
        ROSTER_EXIT,
        bound_field_home,
        list_field_homes,
    )

    homes = list_field_homes(root)
    if bound_field_home() is None and len(homes) > 1:
        print_field_roster(homes)
        print("next          PICK --field <id> | of new")
        raise SystemExit(ROSTER_EXIT)
    if not order_path(root).exists():
        print("no ORDER. of init --mission '...'")
        return
    stale_minutes = float(getattr(args, "stale_min", None) or PULSE_STALE_MINUTES)
    interval = max(5, int(getattr(args, "interval", 30) or 30))
    wait = bool(getattr(args, "wait", False))
    raw_timeout = getattr(args, "timeout", PULSE_WAIT_DEFAULT_SECONDS)
    timeout = (
        PULSE_WAIT_DEFAULT_SECONDS
        if raw_timeout is None
        else float(raw_timeout)
    )
    if wait and timeout <= 0:
        die("of pulse --wait needs a positive --timeout in seconds")
    deadline = time.monotonic() + timeout if wait else 0.0
    first_tick = True
    while True:
        # re-read every tick: pulse is a lens, the disk is the truth
        order = load_order(root)
        state = load_state(root)
        wave = int(args.wave or state.get("wave") or 1)
        if wait and not first_tick and _pulse_has_flying(root, order, wave):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print(f"wait         timeout after {timeout:g}s; still in flight")
                raise SystemExit(2)
            time.sleep(min(PULSE_WAIT_POLL_SECONDS, remaining))
            continue
        code, idle = pulse_once(root, order, state, wave, stale_minutes)
        first_tick = False
        if wait:
            if idle:
                raise SystemExit(code)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print(f"wait         timeout after {timeout:g}s; still in flight")
                raise SystemExit(2)
            time.sleep(min(PULSE_WAIT_POLL_SECONDS, remaining))
            continue
        if not getattr(args, "watch", False):
            raise SystemExit(code)
        if idle:
            # Do not sleep. Print next and return — watch is not a supervisor.
            action, flying = DriveAfterIntegrate.action_of(
                root, order, state, wave
            )
            if not DriveAfterIntegrate.emit(
                spec_closed=bool(order.get("spec_closed")),
                flying=flying,
                action=action,
                with_next=True,
                root=root,
                state=state,
            ):
                label, detail = resume_next_lines(
                    action, root=root, flying=flying, state=state
                )
                extra = f" — {detail}" if detail else ""
                print(f"{'next'.ljust(12)}{label}{extra}")
            raise SystemExit(code)
        print(f"--- watching activity (every {interval}s, Ctrl+C to stop) ---")
        sys.stdout.flush()
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            return


def cmd_checkpoint(args: argparse.Namespace) -> None:
    from of.pack import in_flight_children
    refuse_child_forge("of checkpoint")
    root = find_root()
    load_order(root)
    text = str(args.summary or "")
    if not text.strip():
        die("--summary is empty")
    nlines = text.count("\n") + 1
    if len(text) > CHECKPOINT_MAX_CHARS or nlines > CHECKPOINT_MAX_LINES:
        die(
            f"summary is {len(text)} chars / {nlines} lines; "
            f"refuse huge dumps (max {CHECKPOINT_MAX_CHARS} chars, "
            f"{CHECKPOINT_MAX_LINES} lines)"
        )
    state = load_state(root)
    wave = int(state.get("wave") or 1)
    flying = in_flight_children(root, wave)
    verdicts: dict[str, str] | None = None
    if flying:
        now = time.time()
        verdicts = {}
        for pkt in flying:
            cid = str(pkt.get("child_id") or "?")
            verdicts[cid] = child_pulse_verdict(root, pkt, now)
    snapshot_session(root, "checkpoint", summary=text.strip(), pulse_verdicts=verdicts)
    emit_event("checkpoint", ok=True)
    print("checkpoint saved")
    if verdicts:
        for cid, v in verdicts.items():
            print(f"  {cid} pulse={v}")
