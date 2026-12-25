"""Field mutations after collect: integrate, phase, patch, next-wave."""
from __future__ import annotations

import json
import sys
from pathlib import Path


from of.field import (
    PHASES,
    CollectGate,
    die,
    dump_json,
    emit_event,
    field_generation,
    field_home,
    field_rel,
    find_root,
    json_events_enabled,
    load_order,
    load_state,
    order_path,
    patch_origin,
    SpawnRecord,
    physical_field_rel,
    print_owned_unverified,
    refuse_child_forge,
    remove_constraint,
    restore_live_from_current,
    require_public_schema,
    save_order,
    save_state,
    snapshot_session,
    try_load_json,
    utc_now,
    wave_dir,
    write_phase_md,
)


import of.lazyattr as _lazyattr

__getattr__ = _lazyattr.module_getattr(
    __name__,
    globals(),
    ("of_adapters", "of.host_ram", "of.learn_checks", "of.pack",
     "of.regime", "of.spec", "of.field"),
)


def _emit_owned_unverified(root: Path) -> None:
    if json_events_enabled():
        return
    print_owned_unverified(root, file=sys.stderr)


def _report_observations(wave_path: Path, report: dict | None) -> dict:
    from of.learn_checks import matching_observations
    from of.regime import ChildLane
    if not report or report["wave"] != int(wave_path.name):
        return {}
    observations, _ = try_load_json(wave_path / "integrations" / ChildLane.OBSERVATIONS)
    digest = (report.get("integration") or {}).get("input_hash")
    return matching_observations(observations, report["wave"], digest)


def _emit_drive_after_integrate(
    root: Path,
    order: dict[str, Any],
    state: dict[str, Any],
    wave: int,
) -> None:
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


def cmd_integrate(args: argparse.Namespace) -> None:
    from of.learn_checks import LearnChecks
    from of.pack import complete_stale_wave_recoverable, die_on_stale_packets, enforce_wave_child_caps, packed_children, require_packet_residual
    from of.regime import ChildLane, PlanCoverage, PlanDocSync, PlanIngress, advance_wave, apply_patches, closed_phases, decide_regime, done_when_closed, existing_integration_report, hold_if_partial_in_flight, integration_input_digest, partial_apply_recovery_allowed, reconcile_integration_state, wave_transition_errors
    from of.spec import apply_requirement_patches, require_spec_intact, sync_order_spec_fields
    refuse_child_forge("of integrate")
    root = find_root()
    order = load_order(root)
    require_spec_intact(root, order)
    state = load_state(root)
    wave = args.wave or state["wave"]
    packets = packed_children(root, int(wave))
    residuals: list[dict[str, Any]] = []
    landed: list[dict[str, Any]] = []
    skipped: list[str] = []
    partial = bool(getattr(args, "partial", False))
    if partial and args.next_wave:
        die("--partial cannot be combined with --next-wave")
    if args.next_wave and int(wave) != int(state.get("wave") or 1):
        die("--next-wave requires integrating the current wave")
    input_hash = integration_input_digest(
        root,
        int(wave),
        packets,
        partial=partial,
        apply=bool(args.apply),
        order=order,
    )
    previous_report = existing_integration_report(root, int(wave))
    previous_integration = (
        previous_report.get("integration")
        if isinstance(previous_report, dict)
        and isinstance(previous_report.get("integration"), dict)
        else None
    )
    previous_hash = (
        str(previous_integration.get("input_hash"))
        if previous_integration and previous_integration.get("input_hash")
        else None
    )
    if previous_hash == input_hash:
        if reconcile_integration_state(state, previous_report):
            save_state(state, root)
            snapshot_session(root, "integrate")
        print(json.dumps(previous_report, indent=2, ensure_ascii=False))
        _emit_owned_unverified(root)
        _emit_drive_after_integrate(root, order, state, int(wave))
        return
    if previous_report is not None and not bool(getattr(args, "recompute", False)):
        die(
            "integration inputs changed after report creation; rerun with "
            "--recompute to create an auditable replacement"
        )
    if packets:
        if not (
            partial_apply_recovery_allowed(packets, order, previous_report)
            or complete_stale_wave_recoverable(root, packets, order)
        ):
            die_on_stale_packets(packets, order, int(wave))
        enforce_wave_child_caps(order, len(packets))
        for pkt in packets:
            if partial and SpawnRecord.flying(root, pkt):
                # --partial: reduce what landed; the child stays in flight.
                skipped.append(str(pkt.get("child_id") or "?"))
                continue
            path = require_packet_residual(root, pkt)
            # Judge through the same gate collect uses: this enforces the spawn-exit
            # ResidualPin (and the missing-pin rule), so a sibling child cannot
            # overwrite another packet's residual and land done_when_closed here.
            errs, data, _stamped, _pin_warn, held = CollectGate.judge(root, pkt, path)
            if errs or not held or data is None:
                die(f"invalid residual {path.name}: {'; '.join(errs) or 'pin refused'}")
            residuals.append(data)
            landed.append(pkt)
        if partial and not residuals:
            die(
                f"--partial found no residuals in wave {wave}; "
                "nothing to integrate yet"
            )
    regime, reason = decide_regime(order, state, residuals, packet_count=len(packets))
    order_rev_at_decision = int(order["rev"])
    applied = None
    observed = ChildLane.observations(
        residuals, landed, root, escalated=regime == "escalate_up"
    )
    wave_path = wave_dir(int(wave), root)
    failures = LearnChecks.landed_failures(order, residuals, landed)
    previously_failed = LearnChecks.carry_failures(
        failures, _report_observations(wave_path, previous_report)
    )
    before = order["rev"]
    if args.apply:
        order = apply_patches(
            order,
            residuals,
            root,
            packets=landed,
            escalated=regime == "escalate_up",
        )
    # A child-reported failure is not an ORDER proposal. It lands with or
    # without --apply, so integrate cannot drop it.
    req_changed = apply_requirement_patches(root, residuals, landed, previously_failed)
    if req_changed:
        sync_order_spec_fields(order, root)
    if order["rev"] != before or req_changed:
        if order["rev"] == before and req_changed:
            order["rev"] = int(order["rev"]) + 1
        save_order(order, root)
        applied = {
            "rev": order["rev"],
            "constraints": order["constraints"],
            "done_when_closed": done_when_closed(order),
            "done_when_closed_phases": closed_phases(order),
        }
    if args.apply:
        # Must not call decide_regime again after apply.
        if done_when_closed(order) and "done_when still open" in reason:
            reason = (
                "wave closed; done_when_closed applied; of phase is still explicit"
            )
        # mission patches never auto-apply
        if any("mission" in (r.get("residual") or {}).get("wants_to_change", []) for r in residuals):
            note = (
                "mission proposed_patch is not auto-applied. Use of patch --mission"
            )
            if json_events_enabled():
                emit_event(
                    "warning",
                    ok=True,
                    kind="mission_not_applied",
                    message=note,
                )
            else:
                print("note: " + note, file=sys.stderr)
    if skipped:
        regime, reason = hold_if_partial_in_flight(
            regime, reason, skipped, residuals
        )
    integrated_waves = {
        int(item.get("wave"))
        for item in state.get("integration_history", [])
        if isinstance(item, dict) and isinstance(item.get("wave"), int)
    }
    mission_hit = any(
        "mission" in (r.get("residual") or {}).get("wants_to_change", [])
        for r in residuals
    )
    if int(wave) not in integrated_waves:
        if mission_hit:
            state["mission_change_streak"] = state.get("mission_change_streak", 0) + 1
            state.setdefault("mission_streak_waves", []).append(int(wave))
        else:
            state["mission_change_streak"] = 0
    if regime != "escalate_up":
        from of.replay import DiscoveryReplay

        broken = DiscoveryReplay.unstable(root)
        if broken:
            regime = "escalate_up"
            reason = (
                f"{broken} did not relax after two waves; "
                "do not open another requirement"
            )
    if regime == "escalate_up":
        state["spawn_blocked"] = True
        state["blocked_at_order_rev"] = order_rev_at_decision
    state["last_regime"] = regime
    report = {
        "wave": int(wave),
        "order_rev": order["rev"],
        "regime": regime,
        "reason": reason,
        "residuals": [
            {
                "status": r.get("status"),
                "wants": ChildLane.wants(r),
                "uncertainty": (r.get("metrics") or {}).get("uncertainty"),
            }
            for r in residuals
        ],
        "caps_remaining": {
            "children": order["caps"]["max_children"] - len(packets),
        },
        "applied_patch": applied,
        "integration": {
            "input_hash": input_hash,
            "integrated_at": utc_now(),
            "partial": partial,
            "apply": bool(args.apply),
            "recompute": previous_report is not None,
            "decision_order_rev": order_rev_at_decision,
            "previous_input_hash": previous_hash,
            "record_path": (
                f".orderfield/waves/{int(wave):03d}/integrations/{input_hash}.json"
            ),
        },
    }
    if skipped:
        report["skipped_in_flight"] = skipped
    require_public_schema(report, "wave-report.schema.json", "wave report")
    history_entry = {
        "wave": int(wave),
        "input_hash": input_hash,
        "integrated_at": report["integration"]["integrated_at"],
        "partial": partial,
        "recompute": previous_report is not None,
        "record_path": report["integration"]["record_path"],
    }
    state.setdefault("integration_history", []).append(history_entry)
    dump_json(
        root / physical_field_rel(root, report["integration"]["record_path"]), report
    )
    dump_json(wave_dir(int(wave), root) / "report.json", report)
    obs_path = wave_path / "integrations" / ChildLane.OBSERVATIONS
    if not (observed or failures):
        obs_path.unlink(missing_ok=True)
    else:
        observations = {"wave": int(wave), "input_hash": input_hash, "children": observed}
        if failures:
            observations["learning_failures"] = failures
        dump_json(obs_path, observations)
    if observed:
        note = (
            "child proposals not applied to ORDER (leader applies with of patch): "
            + field_rel(root, obs_path)
        )
        if json_events_enabled():
            emit_event("warning", ok=True, kind="child_lane", message=note)
        else:
            print("note: " + note, file=sys.stderr)
    save_state(state, root)
    if args.next_wave:
        errors = wave_transition_errors(root, order, state)
        if errors:
            snapshot_session(root, "integrate")
            die("next-wave refused: " + "; ".join(errors))
        advance_wave(state, root=root, order=order)
        save_state(state, root)
    snapshot_session(root, "integrate")
    emit_event(
        "integrate",
        wave=int(wave),
        regime=report.get("regime"),
        ok=True,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    PlanDocSync.emit(root, order, file=sys.stderr)
    PlanCoverage.emit(root, order, file=sys.stderr)
    PlanIngress.emit(root, order, file=sys.stderr)
    _emit_owned_unverified(root)
    _emit_drive_after_integrate(root, order, state, int(wave))


def cmd_phase(args: argparse.Namespace) -> None:
    from of.learn_checks import LearnChecks
    from of.regime import ChildLane, PhaseDigest, closed_phases, existing_integration_report, mark_done_when_closed, phase_deliver_errors, phase_transition_errors, reconcile_integration_state
    from of.spec import load_requirements, requirement_counts
    refuse_child_forge("of phase")
    root = find_root()
    order = load_order(root)
    state = load_state(root)
    if args.phase not in PHASES:
        die(f"invalid phase: {args.phase}")
    reason = str(getattr(args, "reason", None) or "").strip()
    if args.force and not reason:
        die("phase --force requires a nonempty --reason")
    if args.phase == order["phase"] and not args.force:
        snapshot_session(root, "phase")
        print(f"already in {args.phase}")
        return
    if not args.force:
        errors = phase_transition_errors(root, order, state, args.phase)
        if errors:
            die("phase transition refused: " + "; ".join(errors))
    elif args.phase == "deliver":
        errors = phase_deliver_errors(root, order)
        if errors:
            die(
                "phase --force cannot skip SPEC close: " + "; ".join(errors)
            )
    from_phase = str(order["phase"])
    before_rev = int(order["rev"])
    if order.get("done_when_closed"):
        # legacy boolean spoke only for the phase we are leaving
        mark_done_when_closed(order, order["phase"])
    order["phase"] = args.phase
    order["done_when_closed"] = args.phase in closed_phases(order)
    order["rev"] = int(order["rev"]) + 1
    refreshed = PhaseDigest.refreshed_report(root, order, state)
    override = None
    if args.force:
        override = {
            "at": utc_now(),
            "wave": int(state.get("wave") or 1),
            "from_phase": from_phase,
            "to_phase": str(args.phase),
            "reason": reason,
            "order_rev_before": before_rev,
            "order_rev_after": int(order["rev"]),
        }
        state.setdefault("phase_overrides", []).append(override)
    with field_generation(root):
        LearnChecks.preserve_phase_completions(field_home(root), from_phase, args.phase)
        save_order(order, root)
        write_phase_md(root, order)
        if refreshed is not None:
            require_public_schema(
                refreshed, "wave-report.schema.json", "wave report"
            )
            integration = refreshed["integration"]
            wave_path = wave_dir(refreshed["wave"], root)
            previous = existing_integration_report(root, refreshed["wave"])
            observations = _report_observations(wave_path, previous)
            if observations and observations["input_hash"] != integration["input_hash"]:
                observations["input_hash"] = integration["input_hash"]
                dump_json(wave_path / "integrations" / ChildLane.OBSERVATIONS, observations)
            dump_json(
                root / physical_field_rel(root, integration["record_path"]),
                refreshed,
            )
            dump_json(
                wave_path / "report.json",
                refreshed,
            )
            reconcile_integration_state(state, refreshed)
        if override is not None or refreshed is not None:
            save_state(state, root)
    if override is not None:
        emit_event("phase_override", **override)
        print("override=" + json.dumps(override, ensure_ascii=False, sort_keys=True))
        counts = requirement_counts(load_requirements(root))
        if counts["unowned"]:
            print(
                f"of: note — {counts['unowned']} unowned binding requirements; "
                "skip-phase does not assign owners or close SPEC. "
                "of pack --owns-requirement ID; of contrast before close.",
                file=sys.stderr,
            )
    snapshot_session(root, "phase")
    print(f"phase={order['phase']} rev={order['rev']}")


def patch_from_current(root: Path) -> None:
    if not order_path(root).exists():
        die("no ORDER. of init --mission '...'")
    restored = restore_live_from_current(root)
    for rel in restored:
        print(f"restored      {rel}  (live copy kept under wal/orphans/)")
    if not restored:
        print("restored      0  (live already matches WAL CURRENT)")
    emit_event("patch", from_current=True, restored=restored, ok=True)


def cmd_patch(args: argparse.Namespace) -> None:
    from of.host_ram import AgentBand
    from of.pack import PacketRevStale, truncate_slice
    from of.regime import DoneWhenLint, constraint_norm, done_when_closed, done_when_for, done_when_tag, mark_done_when_closed, mission_done_when, phase_done_when, reopen_done_when, replace_done_when, tag_for_phase
    from of_adapters import ADAPTER_ORDER, AdapterHints
    refuse_child_forge("of patch")
    root = find_root()
    order = load_order(root)
    changed = False
    if args.mission:
        order["mission"] = args.mission
        changed = True
        # A new mission cannot inherit the old one's closure: reopen everything.
        reopen_done_when(order, all_phases=True)
    source_file = getattr(args, "source_file", None)
    source_inline = getattr(args, "source", None)
    if source_file or source_inline:
        die(
            "SPEC.md is immutable after init; "
            "of spec --revise-file PATH to change the brief"
        )
    if args.constraints_add:
        existing = {constraint_norm(c) for c in order["constraints"]}
        for c in args.constraints_add:
            key = constraint_norm(c)
            if key and key not in existing:
                order["constraints"].append(c)
                existing.add(key)
                changed = True
    if getattr(args, "constraints_rm", None):
        for spec in args.constraints_rm:
            removed = remove_constraint(order, spec)
            print(f"removed constraint: {truncate_slice(removed)}")
            changed = True
    if getattr(args, "pin_contract", None):
        from of.pack import require_owns_paths

        pins = require_owns_paths(root, [str(x) for x in args.pin_contract if str(x).strip()])
        current_pins = list(order.get("pinned_contracts") or [])
        for pin in pins:
            if pin not in current_pins:
                current_pins.append(pin)
                changed = True
        if current_pins:
            order["pinned_contracts"] = current_pins
    if getattr(args, "unpin_contract", None):
        from of.pack import posix_owns_path

        raw_unpins = [str(x).strip() for x in args.unpin_contract if str(x).strip()]
        if "-" in raw_unpins or "none" in raw_unpins:
            if order.pop("pinned_contracts", None) is not None:
                changed = True
        else:
            current_pins = list(order.get("pinned_contracts") or [])
            for raw_u in raw_unpins:
                norm_u = posix_owns_path(raw_u)
                if norm_u in current_pins:
                    current_pins.remove(norm_u)
                    changed = True
            if current_pins:
                order["pinned_contracts"] = current_pins
            else:
                order.pop("pinned_contracts", None)
    if getattr(args, "harness", None):
        value = str(args.harness).strip().lower()
        if value in ("-", "none", ""):
            if "harness" in order:
                del order["harness"]
                changed = True
        elif value in ADAPTER_ORDER:
            if order.get("harness") != value:
                order["harness"] = value
                changed = True
        else:
            die(f"--harness must be one of {ADAPTER_ORDER} (or '-' to clear)")
    if getattr(args, "evaluator_consent", None) is not None:
        from of.cli.spec_cmd import EvaluatorPacket

        if EvaluatorPacket.apply_patch(order, args.evaluator_consent):
            changed = True
    if AdapterHints.apply_patch(
        order,
        int(load_state(root).get("wave") or 1),
        consent=getattr(args, "model_hints", None),
        tier=getattr(args, "model_tier", None),
        model=getattr(args, "model", None),
    ):
        changed = True
    if AgentBand.apply_args(order, args):
        changed = True
    if getattr(args, "review_attackers", None) is not None:
        from of.cli.spec_cmd import ReviewAttackers

        if ReviewAttackers.apply_patch(order, args.review_attackers):
            changed = True
    if getattr(args, "origin", None) is not None or getattr(
        args, "session_id", None
    ) is not None:
        if patch_origin(
            order,
            getattr(args, "origin", None),
            getattr(args, "session_id", None),
        ):
            changed = True
    if getattr(args, "backlog_add", None):
        backlog = order.get("backlog") or []
        for text in args.backlog_add:
            item = str(text).strip()
            if item and not any(b.get("text") == item for b in backlog):
                backlog.append({"text": item, "done": False})
                changed = True
        order["backlog"] = backlog
    if getattr(args, "backlog_done", None):
        backlog = order.get("backlog") or []
        for n in args.backlog_done:
            i = int(n) - 1
            if not 0 <= i < len(backlog):
                die(f"--backlog-done: index {n} out of range (1..{len(backlog)})")
            if not backlog[i].get("done"):
                backlog[i]["done"] = True
                changed = True
        order["backlog"] = backlog
    if getattr(args, "backlog_undone", None):
        backlog = order.get("backlog") or []
        for n in args.backlog_undone:
            i = int(n) - 1
            if not 0 <= i < len(backlog):
                die(f"--backlog-undone: index {n} out of range (1..{len(backlog)})")
            if backlog[i].get("done"):
                backlog[i]["done"] = False
                changed = True
        order["backlog"] = backlog
    if args.done_when:
        # scoped to the current phase; the mission list survives untouched
        ph = order["phase"]
        tagged = [tag_for_phase(c, ph) for c in args.done_when]
        foreign = [c for c in tagged if done_when_tag(c) != ph]
        if foreign:
            die(
                "--done-when writes the current phase ("
                f"{ph}); got a criterion tagged for another phase: {foreign[0]}"
            )
        DoneWhenLint.refuse(tagged)
        if replace_done_when(order, tagged, lambda c: done_when_tag(c) != ph):
            changed = True
            # replaced criteria cannot arrive pre-closed
            reopen_done_when(order)
    if args.done_when_mission:
        for c in args.done_when_mission:
            if done_when_tag(c):
                die(
                    "--done-when-mission writes the untagged mission list; "
                    f"use --done-when for phase criteria: {c}"
                )
        mission_rows = [str(c).strip() for c in args.done_when_mission]
        DoneWhenLint.refuse(mission_rows)
        if replace_done_when(
            order,
            mission_rows,
            lambda c: done_when_tag(c) is not None,
        ):
            changed = True
            reopen_done_when(order, all_phases=True)
    if args.notes:
        order["notes"] = ((order.get("notes") or "") + "\n" + args.notes).strip()
        changed = True
    if getattr(args, "reopen", False):
        if reopen_done_when(order):
            changed = True
    if getattr(args, "done_when_closed", False):
        DoneWhenLint.refuse_close(order, root=root)
        if mark_done_when_closed(order):
            changed = True
    if not changed:
        die("nothing to patch")
    state = load_state(root)
    wave = int(state.get("wave") or 1)
    PacketRevStale.refuse_patch(root, wave, order)
    order["rev"] = int(order["rev"]) + 1
    save_order(order, root)
    write_phase_md(root, order)
    snapshot_session(root, "patch")
    if not getattr(args, "quiet", False):
        summary: dict[str, Any] = {
            "mission": order["mission"],
            "phase": order["phase"],
            "constraints": order["constraints"],
            "done_when": done_when_for(order),
            "done_when_mission": mission_done_when(order),
            "done_when_phase": phase_done_when(order),
            "done_when_closed": done_when_closed(order),
        }
        if order.get("harness"):
            summary["harness"] = order["harness"]
        if order.get("evaluator_consent"):
            summary["evaluator_consent"] = order["evaluator_consent"]
        if order.get("review_attackers") is not None:
            summary["review_attackers"] = order["review_attackers"]
        if order.get("adapter_hints"):
            summary["adapter_hints"] = order["adapter_hints"]
        if order.get("agent_band"):
            summary["agent_band"] = order["agent_band"]
        if order.get("origin"):
            summary["origin"] = order["origin"]
        if order.get("backlog"):
            summary["backlog"] = order["backlog"]
        if order.get("pinned_contracts"):
            summary["pinned_contracts"] = order["pinned_contracts"]
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    # last line, so `... | tail -1` always answers "did it land, at what rev"
    print(f"rev={order['rev']}")
    PacketRevStale.emit_note(
        len(PacketRevStale.would_stale(root, wave, order)), wave
    )


def cmd_next_wave(args: argparse.Namespace) -> None:
    from of.regime import advance_wave
    refuse_child_forge("of next-wave")
    root = find_root()
    order = load_order(root)
    state = load_state(root)
    before = int(state.get("wave") or 1)
    advance_wave(state, root=root, order=order)
    save_state(state, root)
    snapshot_session(root, "next-wave")
    emit_event(
        "wave.advanced",
        from_wave=before,
        to_wave=int(state["wave"]),
        ok=True,
    )
    print(f"wave={state['wave']}")

