"""SPEC commands: spec, spec-diff, contrast, close.

`of eval` fixtures live in of.cli.eval_cmd so this file stays the
SPEC/contrast/close owner. Public CLI and `import of` names unchanged.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from of.timeutil import sha256_text
from of.constants import spec_mutating as _spec_mutating


def packed_children(root: Path, wave: int) -> list[dict[str, Any]]:
    """Lazy re-export: tests patch this module attribute; callers use it."""
    from of.pack import packed_children as impl

    return impl(root, wave)


import of.lazyattr as _lazyattr

__getattr__ = _lazyattr.module_getattr(
    __name__,
    globals(),
    ("of.regime", "of.pack", "of.receipt", "of.replay", "of.retain",
     "of.doctor", "of.notify", "of.citation", "of.spec", "of.field"),
)
from of.field import (
    FIELD_SPEC_MD,
    GIT_HARDEN,
    ActiveField,
    NestedField,
    SpawnRecord,
    WaveRoster,
    die,
    dump_json,
    emit_event,
    field_generation,
    field_home,
    field_is_file,
    field_lock,
    field_read_bytes,
    find_root,
    load_order,
    load_state,
    refuse_child_forge,
    save_order,
    save_state,
    snapshot_session,
    spec_path,
    utc_now,
    wave_dir,
    wave_numbers,
    _read_json_object,
)
from of.spec import (
    append_amendment,
    append_binding_line,
    contrast_rows,
    decorate_requirement,
    discard_disposable_ingest,
    extract_requirements_from_spec,
    failure_hold,
    is_active_requirement,
    find_requirement,
    load_requirements,
    load_user_json,
    PrimarySource,
    merge_extracted_requirements,
    read_brief_file,
    read_spec_text,
    refuse_add_text_not_in_contract,
    require_req_id,
    require_spec_intact,
    requirement_close_ok,
    requirement_counts,
    requirement_coverage_errors,
    requirement_is_pair,
    OutsideVerifier,
    requirement_source_cite,
    requirement_surface,
    ContractSurface,
    RequirementSurface,
    save_requirements,
    snapshot_spec,
    SpecDiff,
    spec_diff_lines,
    spec_id_line_span,
    spec_mentions_req_id,
    sync_order_spec_fields,
    warn_if_deictic_brief,
    write_spec,
)


def cmd_spec(args: argparse.Namespace) -> None:
    """Binding-requirements ledger. Kernel does not LLM-extract; --extract is heuristic."""
    root = find_root()
    mutating = _spec_mutating(args)
    if mutating:
        refuse_child_forge("of spec")
    # LOCK-002: SPEC.md, REQUIREMENTS and ORDER are the authority ledger.
    # `spec` is in MUTATING_COMMANDS, so the CLI path already holds the lock;
    # this nested (re-entrant, no-op) acquisition guards direct callers/tests.
    if not (root / ".orderfield").is_dir():
        load_order(root)  # dies "no ORDER" without creating a stray field.lock
    if not mutating and getattr(args, "_view_ready", False):
        _cmd_spec_locked(args, root)
        return
    with field_lock(root, "spec"):
        _cmd_spec_locked(args, root)


def _failure_holds(
    root: Path, data: dict[str, Any], ids: list[str]
) -> list[tuple[str, str]]:
    holds: list[tuple[str, str]] = []
    for raw in ids:
        rid = require_req_id(raw)
        item = find_requirement(data, rid)
        if item is None:
            die(f"unknown requirement {rid}")
        hold = failure_hold(root, item)
        if hold is not None:
            holds.append((rid, hold))
    return holds


def _refuse_failure_holds(holds: list[tuple[str, str]]) -> None:
    parts = [
        f"{rid} failed by {child}" if child else f"{rid} is failed"
        for rid, child in holds
    ]
    nxt = " ".join(
        f"of spec --verified-contract {rid} --takeover" for rid, _child in holds
    )
    die("; ".join(parts) + "; next: " + nxt + " --cite <file> or --run '<cmd>'")


def _stamp_checkout(
    root: Path, data: dict[str, Any], ids: list[str], takeover: bool
) -> Path:
    """Field checkout for a leader takeover; the owner's worktree otherwise."""
    if takeover or not ids:
        return root
    owners: list[tuple[str, ...]] = []
    for raw in ids:
        item = find_requirement(data, require_req_id(raw))
        if item is None:
            return root
        owned = tuple(
            str(owner)
            for owner in (item.get("owned_by") or [])
            if str(owner) and str(owner) != "leader"
        )
        owners.append(owned)
    if len(set(owners)) == 1 and len(owners[0]) == 1:
        from of.field import stamp_checkout

        return stamp_checkout(root, owners[0][0])
    return root


def refuse_one_sided_pair(
    data: dict[str, Any], ids: list[str], both_sides: bool
) -> None:
    """Die on an unknown ID or a PAIR without ``--both-sides``. Writes nothing."""
    for rid in ids:
        item = find_requirement(data, require_req_id(rid))
        if item is None:
            die(f"unknown requirement {rid}")
        if requirement_is_pair(item) and not both_sides:
            die(
                f"{rid} is a PAIR requirement; --verified-contract needs --both-sides "
                "(exercise both sides at the public surface first)"
            )


def _spec_amend_revise(
    args: argparse.Namespace,
    root: Path,
    order: dict[str, Any],
    data: dict[str, Any],
    amend_file: Any,
    amend_text: Any,
    revise_file: Any,
    revise_text: Any,
) -> tuple[dict[str, Any], dict[str, Any], bool, Path | None]:
    changed = False
    spec_updates: dict[str, Any] = {}
    ingest_source: Path | None = None
    if amend_file or amend_text:
        if amend_file:
            incoming = read_brief_file(str(amend_file), flag="--amend-file")
            warn_if_deictic_brief(incoming, flag="--amend-file")
            if str(amend_file) != "-":
                ingest_source = Path(amend_file)
        else:
            incoming = str(amend_text)
            warn_if_deictic_brief(incoming, flag="--amend")
        creating = not spec_path(root).is_file()
        if creating:
            new_hash = write_spec(root, incoming, revise=True)
            extracted = extract_requirements_from_spec(incoming)
            merge_extracted_requirements(data, extracted)
            print(f"spec created {FIELD_SPEC_MD}  hash={new_hash[:12]}…")
            print(f"requirements {len(extracted)} extracted from original brief")
        else:
            require_spec_intact(root, order)
            snap = snapshot_spec(root)
            current = read_spec_text(root)
            merged = append_amendment(current, incoming)
            new_hash = write_spec(root, merged, revise=True)
            extracted = extract_requirements_from_spec(
                incoming, existing=data.get("requirements") or []
            )
            added = merge_extracted_requirements(data, extracted)
            if snap:
                print(f"spec-log    {snap.relative_to(root)}")
            print(f"spec amended {new_hash[:12]}…")
            if added:
                print(
                    f"requirements +{len(extracted)} from amendment "
                    "(IDs continue; original still binding)"
                )
        data["spec_hash"] = new_hash
        spec_updates.update(
            {"spec_ref": FIELD_SPEC_MD, "spec_hash": new_hash, "spec_closed": False}
        )
        changed = True
    elif revise_file or revise_text:
        creating = not spec_path(root).is_file()
        old_hash = str(order.get("spec_hash") or "")
        if not creating:
            old_hash = old_hash or sha256_text(read_spec_text(root))
            snap = snapshot_spec(root)
            if snap:
                print(f"spec-log    {snap.relative_to(root)}")
        if revise_file:
            source_text = read_brief_file(str(revise_file), flag="--revise-file")
            warn_if_deictic_brief(source_text, flag="--revise-file")
            if str(revise_file) != "-":
                ingest_source = Path(revise_file)
        else:
            source_text = str(revise_text)
            warn_if_deictic_brief(source_text, flag="--revise")
        new_hash = write_spec(root, source_text, revise=True)
        data["spec_hash"] = new_hash
        spec_updates.update(
            {"spec_ref": FIELD_SPEC_MD, "spec_hash": new_hash, "spec_closed": False}
        )
        changed = True
        if creating:
            extracted = extract_requirements_from_spec(source_text)
            merge_extracted_requirements(data, extracted)
            print(f"spec created {FIELD_SPEC_MD}  hash={new_hash[:12]}…")
            print(
                f"requirements {len(extracted)} extracted from brief  "
                "(of pack --owns-requirement ID; do not implement without a packet)"
            )
        else:
            print(f"spec revised {old_hash[:12]}… -> {new_hash[:12]}…")
            print(
                "existing requirement IDs stay until of spec --supersede ID; "
                "of spec --extract for new ones"
            )
    else:
        require_spec_intact(root, order)
    return data, spec_updates, changed, ingest_source


def _cmd_spec_locked(args: argparse.Namespace, root: Path) -> None:
    order = load_order(root)
    data = load_requirements(root)
    mutating = _spec_mutating(args)
    rev_printed = False
    amend_file = getattr(args, "amend_file", None)
    amend_text = getattr(args, "amend", None)
    revise_file = getattr(args, "revise_file", None)
    revise_text = getattr(args, "revise", None)
    modes = [bool(amend_file), bool(amend_text), bool(revise_file), bool(revise_text)]
    if sum(modes) > 1:
        die("pass only one of --amend / --amend-file / --revise / --revise-file")
    ledger_edits = [
        flag
        for flag, present in (
            ("--from-file", getattr(args, "from_file", None)),
            ("--extract", getattr(args, "extract", False)),
            ("--add", getattr(args, "add", None)),
            ("--supersede", getattr(args, "supersede", None)),
        )
        if present
    ]
    if sum(modes) == 1 and ledger_edits:
        # SPEC.md is written first; a later ledger failure would leave ORDER
        # behind the spec hash. Two commands keep SPEC and ORDER moving together.
        die(
            "--amend/--revise cannot be combined with "
            + "/".join(ledger_edits)
            + "; amend or revise first, then edit requirements in a second command"
        )
    surface_arg = RequirementSurface.parse(getattr(args, "surface", None))
    req_ids = [
        str(x).strip()
        for x in (getattr(args, "req_ids", None) or [])
        if str(x).strip()
    ]
    add_id_early = getattr(args, "add", None)
    if req_ids and not surface_arg:
        die(RequirementSurface.IDS_ONLY)
    if surface_arg and add_id_early and req_ids:
        die(RequirementSurface.ADD_NO_IDS)
    if surface_arg and not add_id_early and not req_ids:
        die(RequirementSurface.NEED_ID)
    data, spec_updates, changed, ingest_source = _spec_amend_revise(
        args, root, order, data, amend_file, amend_text, revise_file, revise_text
    )
    if getattr(args, "extract", False):
        spec = spec_path(root)
        if not spec.is_file():
            die("no SPEC.md; of init --source or of spec --amend")
        text = read_spec_text(root)
        extracted = extract_requirements_from_spec(
            text, existing=data.get("requirements") or []
        )
        if merge_extracted_requirements(data, extracted):
            changed = True
        data["spec_hash"] = sha256_text(text)
    if getattr(args, "from_file", None):
        path = Path(args.from_file)
        if not path.is_file():
            die(f"--from-file not found: {args.from_file}")
        incoming = load_user_json(path, flag="--from-file")
        items = incoming if isinstance(incoming, list) else incoming.get("requirements")
        if not isinstance(items, list):
            die("--from-file must be a list or {requirements: [...]}")
        for raw in items:
            if not isinstance(raw, dict):
                die("requirement entries must be objects")
            rid = require_req_id(str(raw.get("id") or ""))
            text = str(raw.get("text") or "").strip()
            if not text:
                die(f"requirement {rid} missing text")
            item = find_requirement(data, rid)
            if item is None:
                incoming_item = decorate_requirement(
                    {
                        "id": rid,
                        "text": text,
                        "binding": bool(raw.get("binding", True)),
                        "owned_by": list(raw.get("owned_by") or []),
                        "status": str(raw.get("status") or "unowned"),
                        "origin": str(raw.get("origin") or "from-file"),
                    }
                )
                if raw.get("surface") in {"contract", "internal"}:
                    incoming_item["surface"] = raw["surface"]
                if ContractSurface.cannot_hide(incoming_item):
                    incoming_item["surface"] = "contract"
                incoming_item["surface"] = requirement_surface(incoming_item)
                if "pair" in raw:
                    incoming_item["pair"] = bool(raw["pair"])
                data.setdefault("requirements", []).append(incoming_item)
            else:
                item["text"] = text
                if "binding" in raw:
                    item["binding"] = bool(raw["binding"])
            changed = True
    add_id = getattr(args, "add", None)
    add_text = getattr(args, "text", None)
    text_file = getattr(args, "text_file", None)
    if text_file:
        if add_text:
            die("pass only one of --text and --text-file")
        add_text = read_brief_file(str(text_file), flag="--text-file")
    if add_id or add_text:
        if not add_id or not add_text:
            die("of spec --add ID requires --text or --text-file")
        rid = require_req_id(add_id)
        if find_requirement(data, rid) is not None:
            die(f"requirement {rid} already exists")
        added_text = str(add_text).strip()
        spec_file = spec_path(root)
        current_spec = read_spec_text(root) if spec_file.is_file() else ""
        refuse_add_text_not_in_contract(
            root,
            order,
            current_spec,
            added_text,
            via_text_file=bool(text_file),
            paraphrase_ok=bool(getattr(args, "paraphrase_ok", False)),
            why=str(getattr(args, "why", "") or ""),
        )
        added = decorate_requirement(
            {
                "id": rid,
                "text": added_text,
                "binding": not bool(getattr(args, "non_binding", False)),
                "owned_by": [],
                "status": "unowned",
                "origin": "added",
            }
        )
        surface_arg = str(getattr(args, "surface", None) or "").strip().lower()
        if surface_arg == "internal" and ContractSurface.cannot_hide(added):
            why = RequirementSurface.CANNOT_HIDE.format(
                id=rid, cause=ContractSurface.hide_cause(added)
            )
            print(f"of: note — {why}; recorded as contract", file=sys.stderr)
            surface_arg = "contract"
        if surface_arg in {"contract", "internal"}:
            added["surface"] = surface_arg
        added["surface"] = requirement_surface(added)
        if not spec_mentions_req_id(current_spec, rid):
            merged = append_binding_line(current_spec, rid, added_text)
            new_hash = write_spec(root, merged, revise=True)
            spec_updates.update(
                {
                    "spec_ref": FIELD_SPEC_MD,
                    "spec_hash": new_hash,
                    "spec_closed": False,
                }
            )
            span = spec_id_line_span(merged, rid)
            if span:
                added["source"] = {
                    "spec_line_start": span[0],
                    "spec_line_end": span[1],
                }
            print(f"spec        bound {rid} in {FIELD_SPEC_MD}")
        data.setdefault("requirements", []).append(added)
        changed = True
    if surface_arg and not add_id:
        for raw_id in req_ids:
            rid = require_req_id(raw_id)
            item = find_requirement(data, rid)
            if item is None:
                die(f"unknown requirement {rid}")
            old, new, wrote = RequirementSurface.apply(item, surface_arg)
            if wrote:
                changed = True
                print(f"surface     {rid} {old} -> {new}")
            else:
                print(f"surface     {rid} {new} (unchanged)")
    both_sides = bool(getattr(args, "both_sides", False))
    bind_all = bool(getattr(args, "bind_all", False))
    cite = str(getattr(args, "cite", "") or "").strip()
    run_cmd = str(getattr(args, "run_cmd", "") or "").strip()
    run_timeout = getattr(args, "run_timeout", None)
    verified_ids = list(getattr(args, "verified_contract", None) or [])
    takeover = bool(getattr(args, "takeover", False))
    if takeover and not verified_ids:
        die("of spec --takeover requires --verified-contract ID")
    if run_timeout is not None and not run_cmd:
        die("of spec --timeout requires --run")
    if isinstance(run_timeout, int) and run_timeout < 1:
        die("of spec --timeout must be a positive number of seconds")
    if run_cmd and not verified_ids:
        die("of spec --run requires --verified-contract ID")
    # #356: refuse a PAIR without --both-sides before --run executes anything.
    refuse_one_sided_pair(data, verified_ids, both_sides)
    holds: list[tuple[str, str]] = []
    if verified_ids:
        holds = _failure_holds(root, data, verified_ids)
        if takeover:
            held_ids = {rid for rid, _child in holds}
            clean = [
                require_req_id(raw)
                for raw in verified_ids
                if require_req_id(raw) not in held_ids
            ]
            if clean:
                die(" ".join(clean) + " is not failed; drop --takeover")
        elif holds:
            _refuse_failure_holds(holds)
    stamp_checkout = (
        _stamp_checkout(root, data, verified_ids, takeover) if verified_ids else None
    )
    if verified_ids and run_cmd and len(verified_ids) > 1 and not bind_all:
        die(OutsideVerifier.BIND_ALL_REFUSE.format(n=len(verified_ids)))
    if verified_ids and run_cmd:
        from of.receipt import KernelVerify

        if OutsideVerifier.trivial(run_cmd):
            denied: list[str] = []
            for raw in verified_ids:
                item = find_requirement(data, require_req_id(raw))
                if item is None:
                    continue
                if OutsideVerifier.writers(root, item) and OutsideVerifier.hard_signal(
                    item
                ):
                    why = OutsideVerifier.reason(root, item)
                    if why:
                        denied.append(why)
            if denied:
                die("; ".join(denied))
        bound = run_timeout if isinstance(run_timeout, int) else KernelVerify.DEFAULT_TIMEOUT_S
        receipt_rel, exit_code = KernelVerify.run_for_spec(
            root,
            verified_ids,
            run_cmd,
            timeout_s=bound,
            checkout=stamp_checkout,
        )
        if exit_code != 0:
            from of.receipt import EvidenceReceipt

            loaded = EvidenceReceipt.load_receipt(root / receipt_rel) or {}
            die(
                KernelVerify.spec_failure(run_cmd, exit_code, loaded, receipt_rel)
            )
        cite = receipt_rel
        print(f"attested    {receipt_rel}  exit=0")
    if verified_ids and run_cmd and not cite:
        die("of spec --run did not emit a receipt")
    if verified_ids and not cite:
        die(
            "of spec --verified-contract requires --cite <file> "
            "(receipt or log of the public-surface exercise)"
        )
    proof_sha = ""
    if verified_ids:
        # INT-02: the cite is a file whose bytes CLOSE.json binds. Free text
        # ("trust me", a bare command) is not proof.
        cited = CloseProof.cite_file(root, cite)
        if cited is None:
            die(
                f"of spec --cite {cite!r}: not an existing file inside the project; "
                "save the surface run (log or evidence receipt) and cite its path"
            )
        cite = cited.relative_to(root.resolve()).as_posix()
        from of.retain import EvidenceStore

        proof_sha = EvidenceStore.digest(cited.read_bytes())
    if verified_ids and cite and run_cmd:
        OutsideVerifier.refuse_run_binding(
            root,
            data,
            verified_ids,
            run_cmd,
            cite,
            bind_all=bind_all,
            takeover=takeover,
            checkout=stamp_checkout,
        )
    elif verified_ids and cite:
        denied = []
        for raw in verified_ids:
            item = find_requirement(data, require_req_id(raw))
            if item is None:
                continue
            why = None if takeover else OutsideVerifier.cite_refusal(root, item, cite)
            why = why or OutsideVerifier.reason(root, item, proof=cite)
            if why:
                denied.append(why)
        if denied:
            die("; ".join(denied))
    for rid in (getattr(args, "verified_internal", None) or []) + (getattr(args, "verified", None) or []):
        # --verified is a legacy alias: both spellings mark VERIFIED_INTERNAL.
        item = find_requirement(data, require_req_id(rid))
        if item is None:
            die(f"unknown requirement {rid}")
        item["status"] = "verified_internal"
        changed = True
        if requirement_surface(item) == "contract":
            print(
                f"of: note — {rid} has a public surface; "
                "of spec --verified-contract after exercising the CLI/API "
                "(unit tests are VERIFIED_INTERNAL, not close).",
                file=sys.stderr,
            )
    hold_by = {rid: child for rid, child in holds}
    for rid in verified_ids:
        item = find_requirement(data, require_req_id(rid))
        if item is None:
            die(f"unknown requirement {rid}")
        if takeover:
            child = hold_by.get(require_req_id(rid), "")
            item["owned_by"] = ["leader"]
            item["takeover"] = (
                f"leader takeover from {child}" if child else "leader takeover"
            )
        else:
            item.pop("takeover", None)
        item["status"] = "verified_contract"
        item["proof_cite"] = cite
        item["proof_sha"] = proof_sha
        tree = stamp_checkout or root
        product = OutsideVerifier.product_state(root, item, tree)
        away = "" if tree == root else str((item.get("owned_by") or [""])[0])
        for key, value in (("proof_product", product), ("proof_worktree", away)):
            if value:
                item[key] = value
            else:
                item.pop(key, None)
        if both_sides:
            item["pair_checked"] = True
        changed = True
    for status_value, rids in (
        ("failed", getattr(args, "failed", None) or []),
        ("superseded", getattr(args, "supersede", None) or []),
    ):
        for rid in rids:
            item = find_requirement(data, require_req_id(rid))
            if item is None:
                die(f"unknown requirement {rid}")
            item["status"] = status_value
            changed = True
            if status_value == "superseded":
                print(f"superseded  {rid}")
    if changed:
        from of.replay import DiscoveryReplay

        DiscoveryReplay.sync_checks(root, data.get("requirements") or [])
        spec = spec_path(root)
        if spec.is_file():
            data["spec_hash"] = sha256_text(read_spec_text(root))
        # REQUIREMENTS then ORDER in one field generation (WAL-001). A crash
        # before publish leaves the previous generation readable.
        save_requirements(data, root)
        identity = bool(
            getattr(args, "extract", False)
            or getattr(args, "from_file", None)
            or getattr(args, "add", None)
            or getattr(args, "revise_file", None)
            or getattr(args, "revise", None)
            or getattr(args, "amend_file", None)
            or getattr(args, "amend", None)
            or getattr(args, "supersede", None)
        )
        if identity:
            # LOCK-002: re-read ORDER under the lock right before mutating
            # revision/spec_hash; carry only this command's spec deltas.
            order = load_order(root)
            order.update(spec_updates)
            sync_order_spec_fields(order, root)
            state = load_state(root)
            wave = int(state.get("wave") or 1)
            order["rev"] = int(order["rev"]) + 1
            from of.pack import PacketRevStale
            from of.regime import PlanCoverage, PlanIngress

            PlanIngress.apply(root, order, source_file=ingest_source)
            PlanCoverage.ingest(root, order)
            save_order(order, root)
            print(f"rev={order['rev']}")
            rev_printed = True
            PacketRevStale.emit_note(
                len(PacketRevStale.would_stale(root, wave, order)), wave
            )
        snapshot_session(root, "spec")
        discard_disposable_ingest(root, ingest_source, order=order if identity else None)
        if identity:
            from of.regime import PlanCoverage, PlanDocSync, PlanIngress

            PlanDocSync.emit(root, order)
            PlanCoverage.emit_ingest(root, order)
            PlanIngress.emit(root, order)
            PlanCoverage.emit(root, order)
    counts = requirement_counts(data)
    if mutating and not rev_printed:
        print(f"rev={order['rev']}")
    print(
        f"requirements  {counts['total']} total  "
        f"owned {counts['owned']}  verified {counts['verified']}  "
        f"verified_contract {counts['verified_contract']}  "
        f"verified_internal {counts['verified_internal']}  "
        f"failed {counts['failed']}  unowned {counts['unowned']}  "
        f"unverified {counts['unverified']}  superseded {counts['superseded']}"
    )
    if mutating and not bool(getattr(args, "verbose", False)):
        return
    for item in data.get("requirements") or []:
        owners = ",".join(item.get("owned_by") or []) or "-"
        bind = "binding" if item.get("binding", True) else "advisory"
        surf = requirement_surface(item)
        pair = "pair" if requirement_is_pair(item) else "single"
        print(
            f"  {item.get('id'):12} {item.get('status'):20} {surf:8} {pair:6} "
            f"{bind:8} owners={owners}  {item.get('text')}"
        )


def cmd_spec_diff(args: argparse.Namespace) -> None:
    root = find_root()
    order = load_order(root)
    require_spec_intact(root, order)
    lines = spec_diff_lines(root, order)
    if not lines:
        print("spec-diff    none (no binding gaps vs ORDER / coverage)")
        return
    print("Binding requirements absent from ORDER / active coverage:")
    for line in lines:
        print(line)
    raise SystemExit(2)


class ContrastReport:
    """One contrast document; human one-pager + machine JSON. No second ledger."""

    NEXT_BLOCKED = (
        "pack gaps, or of spec --verified-contract ID [--both-sides] "
        "after exercising the public surface (not unit tests). "
        "Or of spec --surface internal ID when the requirement was never public"
    )
    NEXT_RESOLVED = "done belongs to the slice; closed belongs to the SPEC (of close)"
    SKIP_LINE = "CLOSE SKIP (no SPEC; legacy field)"

    @staticmethod
    def document(root: Path, order: dict[str, Any]) -> dict[str, Any]:
        from of.pack import truncate_slice
        spec = spec_path(root)
        data = load_requirements(root)
        counts = requirement_counts(data)
        by_id = {
            str(item.get("id")): item
            for item in (data.get("requirements") or [])
            if isinstance(item, dict)
        }
        # Staleness is the pre-close question. A closed field's cite may
        # already have been wiped; CLOSE.json is the proof after that.
        proof_rows = (
            [] if order.get("spec_closed") else CloseProof.proof_problems(root)
        )
        proof_ids = {rid for rid, _msg in proof_rows}
        proof = [msg for _rid, msg in proof_rows]
        rows: list[dict[str, Any]] = []
        for verdict, rid, text in contrast_rows(root):
            item = by_id.get(rid) or {}
            owners = ",".join(
                str(owner) for owner in (item.get("owned_by") or []) if str(owner)
            ) or "-"
            rows.append(
                {
                    "id": rid,
                    "verdict": verdict,
                    "cite": requirement_source_cite(item),
                    "text": text[:80],
                    "owners": owners,
                    "blocking": (not requirement_close_ok(item)) or rid in proof_ids,
                }
            )
        errors = [*requirement_coverage_errors(root), *proof]
        spec_ok = spec.is_file()
        digest = sha256_text(read_spec_text(root)) if spec_ok else ""
        if not spec_ok and counts["total"] == 0:
            gate = "CLOSE_SKIP"
            verdict = "RESOLVED"
            ok = True
            nxt = ""
        elif errors:
            gate = "CLOSE_BLOCKED"
            verdict = "OPEN"
            ok = False
            parts: list[str] = []
            if any(err not in proof for err in errors):
                parts.append(ContrastReport.NEXT_BLOCKED)
            parts.extend(proof)
            nxt = "; ".join(parts) if parts else ContrastReport.NEXT_BLOCKED
        else:
            gate = "RESOLVED"
            verdict = "RESOLVED"
            ok = True
            nxt = ContrastReport.NEXT_RESOLVED
        return {
            "spec": FIELD_SPEC_MD if spec_ok else "",
            "spec_hash": digest,
            "intent": truncate_slice(order.get("mission") or "", 80),
            "gate": gate,
            "verdict": verdict,
            "ok": ok,
            "coverage": counts,
            "rows": rows,
            "errors": errors,
            "proof": proof,
            "next": nxt,
        }

    @staticmethod
    def machine(doc: dict[str, Any]) -> dict[str, Any]:
        rows = list(doc.get("rows") or [])
        blocking = [str(r.get("id") or "") for r in rows if r.get("blocking")]
        for err in doc.get("errors") or []:
            text = str(err or "")
            if text.startswith("SPEC-EMPTY"):
                if "SPEC-EMPTY" not in blocking:
                    blocking.append("SPEC-EMPTY")
            elif text and text not in blocking:
                # Keep named errors visible when no requirement rows exist.
                if not rows:
                    blocking.append(text.split(";", 1)[0].strip())
        return {
            "v": 1,
            "blocking": blocking,
            "coverage": doc.get("coverage") or {},
            "errors": list(doc.get("errors") or []),
            "gate": str(doc.get("gate") or ""),
            "intent": str(doc.get("intent") or ""),
            "next": str(doc.get("next") or ""),
            "ok": bool(doc.get("ok")),
            "rows": rows,
            "spec": str(doc.get("spec") or ""),
            "spec_hash": str(doc.get("spec_hash") or ""),
            "verdict": str(doc.get("verdict") or ""),
        }

    @staticmethod
    def event_fields(doc: dict[str, Any]) -> dict[str, Any]:
        payload = ContrastReport.machine(doc)
        payload.pop("v", None)
        return payload

    @staticmethod
    def human(doc: dict[str, Any]) -> str:
        lines = ["Intent vs Delivered", ""]
        digest = str(doc.get("spec_hash") or "")
        spec = str(doc.get("spec") or "")
        if spec:
            lines.append(f"spec        {spec}  hash={digest[:12]}…")
        else:
            lines.append("spec        missing — of init --source-file (verbatim brief)")
        lines.append(f"intent      {doc.get('intent') or ''}")
        gate = str(doc.get("gate") or "")
        gate_label = {
            "CLOSE_BLOCKED": "CLOSE BLOCKED",
            "CLOSE_SKIP": "CLOSE SKIP",
            "RESOLVED": "RESOLVED",
        }.get(gate, gate)
        lines.append(f"gate        {gate_label}")
        blocking = [
            str(r.get("id") or "")
            for r in (doc.get("rows") or [])
            if r.get("blocking")
        ]
        lines.append(f"blocking    {' '.join(blocking) if blocking else 'none'}")
        lines.append("")
        rows = list(doc.get("rows") or [])
        if rows:
            for row in rows:
                cite = str(row.get("cite") or "")
                extra = f"{cite} " if cite else ""
                rid = str(row.get("id") or "")
                verdict = str(row.get("verdict") or "")
                text = str(row.get("text") or "")
                owners = str(row.get("owners") or "-")
                lines.append(
                    f"{verdict:20} {rid:12} {extra}owners={owners} {text}"
                )
            lines.append("")
        counts = doc.get("coverage") or {}
        lines.append(
            f"coverage: {counts.get('owned', 0)}/{counts.get('total', 0)} assigned  "
            f"verified_contract: {counts.get('verified_contract', 0)}/{counts.get('total', 0)}  "
            f"verified_internal: {counts.get('verified_internal', 0)}/{counts.get('total', 0)}"
        )
        if gate == "CLOSE_SKIP":
            lines.append(ContrastReport.SKIP_LINE)
        elif gate == "CLOSE_BLOCKED":
            lines.append("CLOSE BLOCKED")
            nxt = str(doc.get("next") or "")
            if nxt:
                lines.append(f"next: {nxt}")
            for err in doc.get("errors") or []:
                lines.append(f"error       {err}")
        else:
            lines.append("RESOLVED")
            nxt = str(doc.get("next") or "")
            if nxt:
                lines.append(nxt)
        return "\n".join(lines) + "\n"

    @staticmethod
    def brief(doc: dict[str, Any]) -> str:
        """Compact gate view: no per-requirement rows."""
        machine = ContrastReport.machine(doc)
        gate = str(doc.get("gate") or "")
        gate_label = {
            "CLOSE_BLOCKED": "CLOSE BLOCKED",
            "CLOSE_SKIP": "CLOSE SKIP",
            "RESOLVED": "RESOLVED",
        }.get(gate, gate)
        blocking = [str(x) for x in (machine.get("blocking") or []) if str(x)]
        lines = [
            "Intent vs Delivered",
            "",
            f"gate        {gate_label}",
            f"blocking    {' '.join(blocking) if blocking else 'none'}",
        ]
        counts = doc.get("coverage") or {}
        lines.append(
            f"coverage: {counts.get('owned', 0)}/{counts.get('total', 0)} assigned  "
            f"verified_contract: {counts.get('verified_contract', 0)}/{counts.get('total', 0)}  "
            f"verified_internal: {counts.get('verified_internal', 0)}/{counts.get('total', 0)}"
        )
        if gate == "CLOSE_SKIP":
            lines.append(ContrastReport.SKIP_LINE)
        elif gate == "CLOSE_BLOCKED":
            lines.append("CLOSE BLOCKED")
            nxt = str(doc.get("next") or "")
            if nxt:
                lines.append(f"next: {nxt}")
            for err in doc.get("errors") or []:
                lines.append(f"error       {err}")
        else:
            lines.append("RESOLVED")
            nxt = str(doc.get("next") or "")
            if nxt:
                lines.append(nxt)
        return "\n".join(lines) + "\n"

    @staticmethod
    def open(doc: dict[str, Any]) -> bool:
        return str(doc.get("gate") or "") == "CLOSE_BLOCKED"

    @staticmethod
    def emit(
        doc: dict[str, Any], *, machine: bool = False, brief: bool = False
    ) -> bool:
        if brief:
            print(ContrastReport.brief(doc), end="")
            return ContrastReport.open(doc)
        print(ContrastReport.human(doc), end="")
        if machine:
            print(json.dumps(ContrastReport.machine(doc), sort_keys=True))
        return ContrastReport.open(doc)


class ContrastDiff:
    """Human narrative of SPEC vs coverage. Same facts as spec-diff + ContrastReport.

    Read-path only. No CONTRAST.json. RESOLVED is not CLOSED. ORDER_OMISSION
    can remain after the close gate is RESOLVED — the narrative names that split.
    """

    KIND = "contrast.diff"
    HEADER = "Contrast diff"
    NONE = "no binding gaps vs ORDER / coverage"
    SKIP = "no SPEC; legacy field — contrast does not invent requirements"
    GATE_RESOLVED_GAPS = (
        "close gate is RESOLVED; spec-diff still names the gaps above"
    )
    THEATER = (
        "mission complete",
        "all delivered",
        "all requirements delivered",
        "ready to ship",
        "all tests passed",
        "CLOSED",
    )
    GATE_LABEL = {
        "CLOSE_BLOCKED": "CLOSE BLOCKED",
        "CLOSE_SKIP": "CLOSE SKIP",
        "RESOLVED": "RESOLVED",
    }
    VERDICT_LINE = {
        "MISSING": "{id} is MISSING (unowned or not started){cite}.",
        "DELIVERED": "{id} is DELIVERED (owned; not close-ok){cite}.",
        "VERIFIED_INTERNAL": (
            "{id} is VERIFIED_INTERNAL (not the public contract){cite}."
        ),
        "VERIFIED_CONTRACT": "{id} is VERIFIED_CONTRACT{cite}.",
        "PAIR": "{id} is PAIR (both sides unchecked){cite}.",
        "FAILED": "{id} is FAILED{cite}.",
    }
    FLAG_LINE = {
        "UNOWNED": "{id} is unowned. Pack with --owns-requirement {id}.",
        "UNVERIFIED": (
            "{id} is unverified. A public surface cannot close until "
            "of spec --verified-contract {id}."
        ),
        "UNVERIFIED_INTERNAL": (
            "{id} is unverified. Internal close is of spec --verified-internal {id}."
        ),
        "VERIFIED_INTERNAL": (
            "{id} is VERIFIED_INTERNAL only. That is not the public contract. "
            "If it was never public: of spec --surface internal {id}."
        ),
        "PAIR": (
            "{id} is pair-shaped; both sides are unchecked. "
            "of spec --verified-contract {id} --both-sides."
        ),
        "FAILED": "{id} is FAILED.",
        "ORDER_OMISSION": (
            "{id} is an ORDER omission — the requirement text is not in "
            "mission, constraints, or done_when."
        ),
    }

    @staticmethod
    def theater(text: str) -> list[str]:
        hits: list[str] = []
        for phrase in ContrastDiff.THEATER:
            if phrase in text:
                hits.append(phrase)
        return hits

    @staticmethod
    def document(
        root: Path,
        order: dict[str, Any],
        contrast: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        report = contrast if contrast is not None else ContrastReport.document(
            root, order
        )
        rows = list(report.get("rows") or [])
        return {
            "v": 1,
            "kind": ContrastDiff.KIND,
            "gate": str(report.get("gate") or ""),
            "verdict": str(report.get("verdict") or ""),
            "ok": bool(report.get("ok")),
            "intent": str(report.get("intent") or ""),
            "blocking": [
                str(r.get("id") or "") for r in rows if r.get("blocking")
            ],
            "rows": rows,
            "gaps": SpecDiff.rows(root, order),
            "next": str(report.get("next") or ""),
        }

    @staticmethod
    def _cite(row: dict[str, Any]) -> str:
        cite = str(row.get("cite") or "").strip()
        text = str(row.get("text") or "").strip()
        parts: list[str] = []
        if cite:
            parts.append(cite)
        if text:
            parts.append(text)
        if not parts:
            return ""
        return " — " + " — ".join(parts)

    @staticmethod
    def human(doc: dict[str, Any]) -> str:
        gate = str(doc.get("gate") or "")
        gate_label = ContrastDiff.GATE_LABEL.get(gate, gate)
        vocabulary = (
            ContrastDiff.HEADER, ContrastDiff.NONE, ContrastDiff.SKIP,
            ContrastDiff.GATE_RESOLVED_GAPS, *ContrastDiff.GATE_LABEL.values(),
            *ContrastDiff.VERDICT_LINE.values(), *ContrastDiff.FLAG_LINE.values(),
            ContrastReport.NEXT_BLOCKED, ContrastReport.NEXT_RESOLVED,
        )
        hits = ContrastDiff.theater("\n".join(vocabulary))
        if hits:
            die(f"contrast --diff theater: {', '.join(hits)}")
        blocking = [str(x) for x in (doc.get("blocking") or []) if str(x)]
        lines = [
            ContrastDiff.HEADER,
            "",
            f"intent      {doc.get('intent') or ''}",
            f"gate        {gate_label}",
            f"blocking    {' '.join(blocking) if blocking else 'none'}",
            "",
        ]
        for row in doc.get("rows") or []:
            rid = str(row.get("id") or "?")
            verdict = str(row.get("verdict") or "")
            tmpl = ContrastDiff.VERDICT_LINE.get(verdict)
            cite = ContrastDiff._cite(row)
            if tmpl:
                lines.append(tmpl.format(id=rid, cite=cite))
            else:
                lines.append(f"{rid} is {verdict}{cite}.")
        seen: set[tuple[str, str]] = set()
        for gap in doc.get("gaps") or []:
            rid = str(gap.get("id") or "?")
            for flag in gap.get("flags") or []:
                seen_key = (rid, str(flag))
                if seen_key in seen:
                    continue
                seen.add(seen_key)
                line_key = str(flag)
                if (
                    line_key == "UNVERIFIED"
                    and str(gap.get("surface") or "") == "internal"
                ):
                    line_key = "UNVERIFIED_INTERNAL"
                tmpl = ContrastDiff.FLAG_LINE.get(line_key)
                if tmpl:
                    lines.append(tmpl.format(id=rid))
        gaps = list(doc.get("gaps") or [])
        if not gaps:
            if gate == "CLOSE_SKIP":
                lines.append(ContrastDiff.SKIP)
            else:
                lines.append(ContrastDiff.NONE)
        elif gate == "RESOLVED":
            lines.append(ContrastDiff.GATE_RESOLVED_GAPS)
        nxt = str(doc.get("next") or "")
        if nxt:
            lines.append(f"next: {nxt}")
        return "\n".join(lines) + "\n"


def print_contrast_report(
    root: Path, order: dict[str, Any], *, machine: bool = False
) -> bool:
    """Print Intent vs Delivered. Return True if the SPEC loop is still open."""
    return ContrastReport.emit(ContrastReport.document(root, order), machine=machine)


def cmd_contrast(args: argparse.Namespace) -> None:
    """Review gate: original brief vs coverage. Does not edit product or ORDER."""
    root = find_root()
    order = load_order(root)
    require_spec_intact(root, order)
    doc = ContrastReport.document(root, order)
    brief = bool(getattr(args, "brief", False))
    diff = bool(getattr(args, "diff", False))
    if brief and diff:
        die("pass only one of --diff / --brief")
    if diff:
        print(ContrastDiff.human(ContrastDiff.document(root, order, doc)), end="")
        print(json.dumps(ContrastReport.machine(doc), sort_keys=True))
        blocked = ContrastReport.open(doc)
    elif brief:
        blocked = ContrastReport.emit(doc, brief=True)
    else:
        blocked = ContrastReport.emit(doc, machine=True)
    emit_event("contrast", **ContrastReport.event_fields(doc))
    if blocked:
        raise SystemExit(2)


class ReviewAttackers:
    """Adversary count plus the one judge bucket that escalates.

    Not a close gate and not a verb. ``EvaluatorPacket`` still decides
    when a settled wave packs ``--role adversary`` and ``--role verifier``.
    Optional ``ORDER.review_attackers`` is how many adversary packets.
    Absent uses the band default: 2 on ``1-4`` or unset N<=4, else 3.
    The ceiling is 3 (a band of ``10-50`` cannot ask for 10). One
    ``--role verifier`` classifies findings into the CHILD.md buckets.
    Only that judge's ``act`` escalates. An adversary residual does not.
    """

    KEY = "review_attackers"
    CEILING = 3
    REVIEW = frozenset({"adversary", "verifier"})
    ACT = frozenset({"threshold", "escalate_up"})
    BUCKETS = ("act", "consider", "noted", "dismissed", "open")
    TIER = {"adversary": "cheap", "verifier": "frontier"}
    _NOTED = re.compile(r"\bnoted\b")

    @staticmethod
    def cap(band: str | None) -> int:
        if band == "1-4":
            return 2
        return ReviewAttackers.CEILING

    @staticmethod
    def default(band: str | None, non_review: int) -> int:
        if band == "1-4":
            return 2
        if band in ("5-10", "10-50"):
            return ReviewAttackers.CEILING
        return 2 if int(non_review) <= 4 else ReviewAttackers.CEILING

    @staticmethod
    def parse(raw: Any) -> int | None:
        if raw is None or isinstance(raw, bool):
            return None
        if isinstance(raw, int):
            return raw
        text = str(raw).strip()
        if not text:
            return None
        try:
            return int(text)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def clamp(asked: int, band: str | None) -> tuple[int, str]:
        limit = ReviewAttackers.cap(band)
        if asked < 1:
            die(f"--review-attackers must be an integer >= 1; got {asked}")
        if asked > limit:
            where = f", agent_band {band}" if band else ""
            note = (
                f"review_attackers {asked} above cap {limit} "
                f"(ceiling {ReviewAttackers.CEILING}{where}); clamped to {limit}"
            )
            return limit, note
        return asked, ""

    @staticmethod
    def count(
        order: dict[str, Any] | None,
        *,
        band: str | None,
        non_review: int,
    ) -> int:
        limit = ReviewAttackers.cap(band)
        raw = None if not isinstance(order, dict) else order.get(ReviewAttackers.KEY)
        asked = ReviewAttackers.parse(raw)
        if asked is None:
            return ReviewAttackers.default(band, non_review)
        if asked < 1:
            return 1
        return min(asked, limit)

    @staticmethod
    def count_from(order: dict[str, Any] | None, facts: dict[str, Any]) -> int:
        from of.pack import ReviewScope

        band = ReviewScope.band_of(order if isinstance(order, dict) else None)
        non_review = sum(
            1
            for child in (facts.get("children") or [])
            if str(child.get("role") or "") not in ReviewAttackers.REVIEW
        )
        return ReviewAttackers.count(order, band=band, non_review=non_review)

    @staticmethod
    def tally(children: list[dict[str, Any]]) -> tuple[int, int]:
        adv = 0
        ver = 0
        for child in children:
            role = str(child.get("role") or "")
            if role == "adversary":
                adv += 1
            elif role == "verifier":
                ver += 1
        return adv, ver

    @staticmethod
    def satisfied(order: dict[str, Any] | None, facts: dict[str, Any]) -> bool:
        needed = ReviewAttackers.count_from(order, facts)
        adv, ver = ReviewAttackers.tally(list(facts.get("children") or []))
        return adv >= needed and ver >= 1

    @staticmethod
    def apply_patch(order: dict[str, Any], raw: Any) -> bool:
        if raw is None:
            return False
        from of.pack import ReviewScope

        asked = ReviewAttackers.parse(raw)
        if asked is None:
            die(f"--review-attackers must be an integer >= 1; got {raw!r}")
        value, note = ReviewAttackers.clamp(int(asked), ReviewScope.band_of(order))
        if note:
            print(note, file=sys.stderr)
        if order.get(ReviewAttackers.KEY) == value:
            return False
        order[ReviewAttackers.KEY] = value
        return True

    @staticmethod
    def nested(residual: dict[str, Any] | None) -> dict[str, Any]:
        body_in = residual if isinstance(residual, dict) else {}
        nested = body_in.get("residual")
        return nested if isinstance(nested, dict) else {}

    @staticmethod
    def evidence_text(residual: dict[str, Any] | None) -> str:
        return str(ReviewAttackers.nested(residual).get("evidence") or "")

    @staticmethod
    def patch_notes(residual: dict[str, Any] | None) -> str:
        patch = ReviewAttackers.nested(residual).get("proposed_patch")
        if isinstance(patch, dict):
            return str(patch.get("notes") or "").strip()
        if isinstance(patch, str):
            return patch.strip()
        return ""

    @staticmethod
    def bucket(residual: dict[str, Any] | None) -> str:
        """``act`` / ``consider`` / ``noted`` / ``dismissed``, else ``open``.

        Unrecognized evidence is ``open``. It is not ``noted``. The word
        ``noted`` or ``dismissed`` is that bucket. Whether ``dismissed``
        is terminal is ``ReviewWitness.state``.
        """
        body_in = residual if isinstance(residual, dict) else {}
        status = str(body_in.get("status") or "")
        if status in ReviewAttackers.ACT:
            return "act"
        if ReviewAttackers.patch_notes(residual):
            return "consider"
        folded = ReviewAttackers.evidence_text(residual).casefold()
        if "dismissed" in folded:
            return "dismissed"
        if ReviewAttackers._NOTED.search(folded):
            return "noted"
        return "open"

    @staticmethod
    def escalates(
        role: str,
        residual: dict[str, Any] | None = None,
        *,
        status: str = "",
    ) -> bool:
        """Verifier ``act`` escalates. Adversary findings wait for that judge."""
        if str(role or "") != "verifier":
            return False
        if isinstance(residual, dict) and residual:
            return ReviewAttackers.bucket(residual) == "act"
        return str(status or "") in ReviewAttackers.ACT


class ReviewWitness:
    """Project review buckets onto ``CLOSE.json`` ``review``.

    Callers read ``state == "open"`` and ``claims``. A cited dismissal
    and an explicit ``noted`` are the only terminal states. Anything
    else is open. A child with no open finding is a claim by its author.
    """

    DIR = "review"
    V = 1
    ATTEMPT_KEY = "attempt_id"
    NO_WITNESS = "no witness"
    CLAIM = "no open findings"
    UNDECIDED_EXIT = 3
    _SHA = re.compile(
        r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{64}|[0-9A-Fa-f]{40})(?![0-9A-Fa-f])"
    )
    _STAMP_LINE = re.compile(
        r"(?i)^(?:artifact_sha\s*[:=]\s*[0-9a-f]{64}\b.*|rollback\s*:.*)$"
    )
    _TEST = re.compile(r"(?<![A-Za-z0-9_])test_[A-Za-z0-9_]+")
    _TOKEN = re.compile(
        r"[A-Za-z0-9_.+-]+(?:[/\\][A-Za-z0-9_.+-]+)+"
        r"|[A-Za-z0-9_.+-]+\.[A-Za-z0-9]{1,8}"
    )
    _EXT = frozenset(
        {
            "py",
            "json",
            "md",
            "txt",
            "sh",
            "toml",
            "yml",
            "yaml",
            "ts",
            "tsx",
            "js",
            "jsx",
            "go",
            "rs",
            "ini",
            "cfg",
            "html",
            "css",
            "xml",
            "csv",
            "lock",
        }
    )

    @staticmethod
    def path(root: Path, packet: dict[str, Any]) -> Path:
        wave = int(packet.get("wave") or 1)
        child = str(packet.get("child_id") or "")
        return wave_dir(wave, root) / ReviewWitness.DIR / f"{child}.json"

    @staticmethod
    def drop(wdir: Path, child: str) -> None:
        try:
            (wdir / ReviewWitness.DIR / f"{child}.json").unlink()
        except FileNotFoundError:
            pass

    @staticmethod
    def child_text(evidence: str) -> str:
        """Drop kernel ``artifact_sha`` / ``rollback`` lines. Those are not the child's cite."""
        kept = [
            line
            for line in str(evidence or "").splitlines()
            if not ReviewWitness._STAMP_LINE.match(line.strip())
        ]
        return "\n".join(kept)

    @staticmethod
    def cited(evidence: str) -> bool:
        """A path, a test id, or a 40/64 hex SHA. Free prose is not a cite."""
        text = ReviewWitness.child_text(evidence)
        if (
            ReviewWitness._SHA.search(text)
            or "::" in text
            or ReviewWitness._TEST.search(text)
        ):
            return True
        for token in ReviewWitness._TOKEN.findall(text):
            if "/" in token or "\\" in token:
                return True
            ext = token.rsplit(".", 1)[-1].lower()
            if ext in ReviewWitness._EXT:
                return True
        return False

    @staticmethod
    def state(bucket: str, evidence: str = "") -> str:
        """Terminal only for ``noted`` and a ``dismissed`` that cites something.

        Unrecognized buckets, ``act``, ``consider``, and an uncited
        dismissal are ``open``.
        """
        if bucket == "noted":
            return "noted"
        if bucket == "dismissed" and ReviewWitness.cited(evidence):
            return "dismissed"
        return "open"

    @staticmethod
    def bare(residual: dict[str, Any] | None, bucket: str) -> bool:
        """No finding: ``open`` only because nothing was classified or cited.

        ``LGTM`` and ``no issues found`` land here. A path, test, SHA,
        non-done status, or ``wants_to_change`` is a finding and stays open.
        """
        if bucket != "open":
            return False
        body_in = residual if isinstance(residual, dict) else {}
        if str(body_in.get("status") or "") not in ("", "done"):
            return False
        wants = ReviewAttackers.nested(residual).get("wants_to_change") or []
        if isinstance(wants, list) and any(str(item).strip() for item in wants):
            return False
        return not ReviewWitness.cited(ReviewAttackers.evidence_text(residual))

    @staticmethod
    def claim(child: str, role: str, wave: int) -> dict[str, Any]:
        return {
            "author": child,
            "role": role,
            "wave": int(wave),
            "claim": ReviewWitness.CLAIM,
        }

    @staticmethod
    def undecided(review: dict[str, Any] | None) -> list[str]:
        """Review children whose witness is missing or stale.

        No review children → empty. A child with no residual yet (``pending``,
        in flight or never run) is the residual gate's business, not this
        list. Open findings are not this list.
        """
        body = review if isinstance(review, dict) else {}
        names: list[str] = []
        for row in body.get("witness") or []:
            if not isinstance(row, dict) or row.get("pending"):
                continue
            if not row.get("stale"):
                continue
            child = str(row.get("child_id") or "")
            if child:
                names.append(child)
        return names

    @staticmethod
    def refuse(review: dict[str, Any] | None) -> None:
        names = ReviewWitness.undecided(review)
        if not names:
            return
        die(
            "of close refused: review witness undecided "
            + " ".join(names)
            + " (missing or stale)",
            code=ReviewWitness.UNDECIDED_EXIT,
            kind="review-undecided",
        )

    @staticmethod
    def _binding(root: Path) -> tuple[str, str]:
        binding = CloseProof.git_binding(root)
        if isinstance(binding, dict):
            return str(binding.get("head") or ""), str(binding.get("tree") or "")
        return CloseProof.NO_GIT, CloseProof.NO_GIT

    @staticmethod
    def _sha(root: Path, rel: str) -> str:
        from of.citation import digest as citation_digest, resolve as resolve_citation
        src = resolve_citation(root, rel)
        if src is None:
            return ""
        try:
            return citation_digest(src)
        except OSError:
            return ""

    @staticmethod
    def cites(packet: dict[str, Any]) -> list[str]:
        from of.pack import ReviewScope
        scope = packet.get("review_scope")
        if not isinstance(scope, dict):
            return []
        return ReviewScope.allowed_paths(scope)

    @staticmethod
    def snapshot(root: Path, packet: dict, checkout: Path) -> dict[str, Any]:
        from of.pack import ReviewScope
        head, tree = ReviewWitness._binding(checkout)
        published = ReviewScope.publication_paths(root, packet.get("review_scope") or {})
        paths = []
        for rel in ReviewWitness.cites(packet):
            base = root if rel in published else checkout
            digest = ReviewWitness._sha(base, published.get(rel, rel))
            paths.append({"path": rel, "sha256": digest})
        return {"head": head, "tree": tree, "paths": paths}

    @staticmethod
    def load(root: Path, packet: dict[str, Any]) -> dict[str, Any] | None:
        doc = _read_json_object(ReviewWitness.path(root, packet))
        return doc if isinstance(doc, dict) else None

    @staticmethod
    def _rec_stale(root: Path, packet: dict[str, Any], rec: dict[str, Any]) -> bool:
        """The witness' cited bytes no longer match the current files."""
        from of.pack import ReviewScope
        published = ReviewScope.publication_paths(root, packet.get("review_scope") or {})
        for cite in rec.get("paths") or []:
            if not isinstance(cite, dict):
                continue
            rel = str(cite.get("path") or "")
            if not rel:
                continue
            source = published.get(rel, rel)
            current = ReviewWitness._sha(root, source)
            if cite.get("sha256") == current:
                continue
            if ("checkout" not in rec and cite.get("sha256") == ""
                    and source != rel and current):
                # Older nested witnesses read the absent logical path.
                continue
            return True
        return False

    @staticmethod
    def _spawn_snapshot(
        spawn: dict[str, Any] | None, *, completed: bool = False
    ) -> dict[str, Any] | None:
        """A real spawn review_start snapshot, never a failed/dry-run record."""
        if not isinstance(spawn, dict) or spawn.get("dry_run"):
            return None
        if str(spawn.get("outcome") or "") in {
            "missing_binary", "error", "nonzero_exit", "residual_invalid",
            "interrupted", "done_without_residual", "quota_exhausted",
        }:
            return None
        snapshot = SpawnRecord.review_snapshot(spawn)
        if not isinstance(snapshot, dict):
            return None
        if completed and snapshot.get("completed") is not True:
            return None
        return snapshot

    @staticmethod
    def _refresh_snapshot(
        spawn: dict[str, Any] | None, rec: dict[str, Any]
    ) -> dict[str, Any] | None:
        snapshot = ReviewWitness._spawn_snapshot(spawn, completed=True)
        if snapshot is None:
            return None
        failed = (
            isinstance(spawn, dict)
            and (spawn.get("ok") is False
                 or str(spawn.get("outcome") or "") == "timeout")
        )
        if failed:
            # A failed attempt may restamp its prior binding, never new bytes.
            for key in ("head", "tree", "paths", "checkout"):
                if snapshot.get(key) != rec.get(key):
                    return None
        return snapshot

    @staticmethod
    def _new_attempt(
        root: Path,
        packet: dict[str, Any],
        path: Path,
        rec: dict[str, Any] | None = None,
        spawn: dict[str, Any] | None = None,
    ) -> bool:
        """A new spawn attempt of this packet began after the witness was bound.

        Only a real new review attempt may refresh a stale witness; a bare
        ``stamp``/recollect call keeps it (leaders cannot silently launder a
        stale witness). The spawn ``attempt_id`` distinguishes same-second
        attempts even when ``started_at`` is preserved. No timestamp fallback:
        a failed/dry-run record without a completed ``review_start`` is not a
        new review attempt.
        """
        if spawn is None:
            spawn = SpawnRecord.load(root, packet) or {}
        if rec is None:
            rec = _read_json_object(path)
        rec = rec if isinstance(rec, dict) else {}
        token = str(spawn.get(ReviewWitness.ATTEMPT_KEY) or "").strip()
        bound = str(rec.get(ReviewWitness.ATTEMPT_KEY) or "").strip()
        if token and bound:
            return token != bound
        review = spawn.get("review_start")
        if isinstance(review, dict):
            for key in ("head", "tree", "paths", "checkout"):
                if key in review and review.get(key) != rec.get(key):
                    return True
            if token and not bound and review.get("completed") is True:
                return True
        return False

    @staticmethod
    def stamp(root: Path, packet: dict[str, Any]) -> None:
        role = str(packet.get("role") or "")
        if role not in ReviewAttackers.REVIEW:
            return
        spawn = SpawnRecord.load(root, packet) or {}
        path = ReviewWitness.path(root, packet)
        if path.is_file():
            rec = _read_json_object(path)
            snapshot = (
                ReviewWitness._refresh_snapshot(spawn, rec)
                if isinstance(rec, dict)
                else None
            )
            if not (
                isinstance(rec, dict)
                and snapshot is not None
                and ReviewWitness._new_attempt(root, packet, path, rec, spawn)
                and ReviewWitness._rec_stale(root, packet, rec)
            ):
                # Keep the bound witness: a stale one is refreshed only by a
                # NEW completed review_start snapshot. Failed/dry-run records
                # never refresh it with current bytes.
                return
        else:
            if SpawnRecord.review_pending(spawn):
                # Collect can race the launcher's exit. Stamp on the settled collect.
                return
            snapshot = SpawnRecord.review_snapshot(spawn)
            if snapshot is None:
                # Handoffs, including one after a spawn without output, report as before.
                snapshot = ReviewWitness.snapshot(root, packet, root)
        rec = {
            "v": ReviewWitness.V,
            "child_id": str(packet.get("child_id") or ""),
            "role": role,
            "wave": int(packet.get("wave") or 1),
            **snapshot,
        }
        token = str(spawn.get(ReviewWitness.ATTEMPT_KEY) or "").strip()
        if token:
            rec[ReviewWitness.ATTEMPT_KEY] = token
        path.parent.mkdir(parents=True, exist_ok=True)
        dump_json(path, rec, skip_dir_fsync=True)

    @staticmethod
    def _bound_record(root: Path, packet: dict[str, Any]) -> dict[str, Any] | None:
        rec = ReviewWitness.load(root, packet)
        if rec is None or any(rec.get(k) != packet.get(k) for k in ("role", "wave", "child_id")):
            return None
        paths = rec.get("paths")
        if not isinstance(paths, list) or not all(isinstance(p, dict) for p in paths):
            return None
        if [p.get("path") for p in paths] != ReviewWitness.cites(packet):
            return None
        return rec

    @staticmethod
    def _resolve_paths(root: Path, witnesses: list[dict],
                       sources: dict[tuple[int, str], tuple[bool, dict[str, str]]]) -> None:
        current: dict[str, str] = {}
        latest: dict[tuple[str, str], dict] = {}
        for row in reversed(witnesses):
            if row.get("reason"):
                continue
            wave, child = row["wave"], row["child_id"]
            independent, published = sources[wave, child]
            pending, covered = [], {}
            for cite in row["paths"]:
                rel = cite["path"]
                source = published.get(rel, rel)
                if source not in current:
                    current[source] = ReviewWitness._sha(root, source)
                key = (row["role"], source)
                if current[source] and cite.get("sha256") == current[source]:
                    if independent:
                        latest.setdefault(key, {"wave": wave, "child_id": child})
                elif ("checkout" not in row and cite.get("sha256") == ""
                      and source != rel and current[source]):
                    # Older nested witnesses read the absent logical path. They
                    # cannot provide a digest for another witness's review.
                    continue
                elif key in latest and latest[key]["wave"] > wave:
                    covered[rel] = latest[key]
                else:
                    pending.append(rel)
            row["stale"] = bool(pending)
            if pending or covered:
                row["stale_paths"] = pending
            if covered:
                row["covered_by"] = covered

    @staticmethod
    def document(root: Path) -> dict[str, Any]:
        from of.pack import ReviewScope, packet_residual_file
        findings: list[dict[str, Any]] = []
        claims: list[dict[str, Any]] = []
        witness: list[dict[str, Any]] = []
        sources = {}
        for wave in wave_numbers(root):
            try:
                packets = packed_children(root, int(wave))
            except SystemExit:
                continue
            for packet in packets:
                role = str(packet.get("role") or "")
                if role not in ReviewAttackers.REVIEW:
                    continue
                child = str(packet.get("child_id") or "")
                row = {"child_id": child, "role": role, "wave": int(wave),
                       "head": "", "tree": "", "stale": True, "paths": []}
                witness.append(row)
                try:
                    path = packet_residual_file(root, packet)
                except SystemExit:
                    path = None
                if path is None or path.with_suffix(path.suffix + ".invalid.txt").is_file():
                    # No residual yet: in flight or never run. The residual /
                    # in-flight gate owns it; not an undecided witness.
                    row["pending"] = True
                    row["reason"] = ReviewWitness.NO_WITNESS
                    continue
                data = _read_json_object(path)
                if not isinstance(data, dict):
                    row["reason"] = ReviewWitness.NO_WITNESS
                    continue
                bucket = ReviewAttackers.bucket(data)
                evidence = ReviewAttackers.evidence_text(data)
                terminal = True
                if ReviewWitness.bare(data, bucket):
                    claims.append(ReviewWitness.claim(child, role, int(wave)))
                else:
                    finding_state = ReviewWitness.state(bucket, evidence)
                    terminal = finding_state != "open"
                    findings.append(
                        {
                            "child_id": child,
                            "role": role,
                            "wave": int(wave),
                            "bucket": bucket,
                            "state": finding_state,
                        }
                    )
                    if terminal:
                        claims.append(ReviewWitness.claim(child, role, int(wave)))
                rec = ReviewWitness._bound_record(root, packet)
                if rec is None:
                    row["reason"] = ReviewWitness.NO_WITNESS
                    continue
                if rec.get("checkout"):
                    row["checkout"] = rec["checkout"]
                independent = (bool(rec.get("checkout")) and rec.get("completed") is True
                               and data.get("status") == "done" and not packet.get("owns_paths")
                               and terminal)
                sources[int(wave), child] = independent, ReviewScope.publication_paths(
                    root, packet.get("review_scope") or {}
                )
                row.update(head=str(rec.get("head") or ""), tree=str(rec.get("tree") or ""),
                           paths=rec["paths"])
        ReviewWitness._resolve_paths(root, witness, sources)
        return {
            "findings": findings,
            "open": [
                str(row["child_id"]) for row in findings if row["state"] == "open"
            ],
            "claims": claims,
            "witness": witness,
        }

    @staticmethod
    def line(review: dict[str, Any]) -> str:
        bits: list[str] = []
        for row in review.get("findings") or []:
            if not isinstance(row, dict):
                continue
            child = str(row.get("child_id") or "")
            state = str(row.get("state") or "")
            if state == "open":
                bits.append(f"open {child}:{row.get('bucket')}")
            elif child:
                bits.append(f"{state} {child}")
        for claim in review.get("claims") or []:
            if isinstance(claim, dict) and claim.get("author"):
                bits.append(f"claim {claim['author']} (not proof)")
        for row in review.get("witness") or []:
            if isinstance(row, dict) and row.get("stale") and row.get("child_id"):
                bits.append(f"stale {row['child_id']}")
        text = "; ".join(bits) if bits else "(no review record)"
        return f"review       {text}"

    @staticmethod
    def lists(review: dict[str, Any]) -> dict[str, list[str]]:
        return {
            "review_open": [
                f"{row.get('child_id')}:{row.get('bucket')}"
                for row in review.get("findings") or []
                if isinstance(row, dict) and row.get("state") == "open"
            ],
            "review_claims": [
                str(row.get("author") or "")
                for row in review.get("claims") or []
                if isinstance(row, dict) and row.get("author")
            ],
            "review_stale": [
                str(row.get("child_id") or "")
                for row in review.get("witness") or []
                if isinstance(row, dict) and row.get("stale") and row.get("child_id")
            ],
        }


class EvaluatorPacket:
    """Fresh-context review packet scheduler. Not the close gate.

    Consent lives on ORDER.evaluator_consent (yes|no). Absent is
    unset — not ask. After an implementer wave settles
    (in_flight=0, published residual, not yet integrated), stored
    yes packs both roles on that wave residual before next-wave.
    ``ReviewAttackers`` is how many adversary packets (default 2–3).
    Stored no skips. A wave whose every active ID is a primary-source
    fact (``PrimarySource``) does not pack adversary. Only the verifier
    judge's ``act`` is HOLD. A Large field (binding ContractSurface) with
    missing consent HOLDs that same review pack instead of skipping. Small
    stays unset. Checklist prints whether those packets exist. Reuses
    WaveRoster roles. No new role, no of merge, no supervisor.
    CloseChecklist.ok stays contrast + residual. The close gate is
    outside this scheduler. #280 reads ORDER.evaluator_consent.
    """

    KIND = "evaluator"
    KEY = "evaluator_consent"
    VALUES = ("yes", "no")
    REVIEW_ROLES = ("adversary", "verifier")
    CONSENT_YES = "yes"
    CONSENT_NO = "no"
    CONSENT_UNSET = "unset"
    REFUSE_STATUSES = frozenset(
        {"threshold", "escalate_up", "failed", "blocked"}
    )
    STATUS_ASK = "ask"
    STATUS_SKIP = "skip"
    STATUS_SOURCE = "source"
    STATUS_UNSET = "unset"
    STATUS_HOLD = "hold"
    STATUS_REFUSE = "refuse"
    STATUS_LANDED = "landed"
    STATUS_IN_FLIGHT = "in-flight"
    ASK_NEXT = "of pack --role adversary and --role verifier"
    PATCH_NEXT = "of patch --evaluator-consent yes|no"
    HOLD_DETAIL = "review refused; do not next-wave"
    SPEAK_ASK = "stored yes: pack+spawn both on this wave residual before next-wave"
    SPEAK_SKIP = "stored no: contrast then close --checklist"
    SPEAK_UNSET = "missing evaluator_consent; of patch --evaluator-consent yes|no"
    SPEAK_HOLD = OutsideVerifier.NEXT_WAVE_REFUSE
    SPEAK_REFUSE = "review refused; HOLD — do not next-wave"
    SPEAK_IN_FLIGHT = "review packet in flight; flying is not closed"
    SPEAK_LANDED = "review packet landed; self-praise is not review"
    SETTLE_ACTIONS = frozenset({"collect", "integrate", "pack"})

    @staticmethod
    def consent_of(order: dict[str, Any] | None) -> str:
        raw = "" if not isinstance(order, dict) else order.get(EvaluatorPacket.KEY)
        value = str(raw or "").strip().lower()
        return value if value in EvaluatorPacket.VALUES else ""

    @staticmethod
    def normalize(raw: str) -> str:
        value = str(raw or "").strip().lower()
        if value not in EvaluatorPacket.VALUES:
            die(f"--evaluator-consent must be yes or no; got {raw!r}")
        return value

    @staticmethod
    def apply_patch(order: dict[str, Any], raw: str | None) -> bool:
        if raw is None:
            return False
        value = EvaluatorPacket.normalize(raw)
        if order.get(EvaluatorPacket.KEY) == value:
            return False
        order[EvaluatorPacket.KEY] = value
        return True

    @staticmethod
    def review_errors(order: dict[str, Any] | None) -> list[str]:
        """Missing start consent is a documented fail for the evaluator path."""
        if EvaluatorPacket.consent_of(order):
            return []
        return [
            f"missing {EvaluatorPacket.KEY}; {EvaluatorPacket.PATCH_NEXT}"
        ]

    @staticmethod
    def should_pack(order: dict[str, Any] | None) -> bool:
        return EvaluatorPacket.consent_of(order) == EvaluatorPacket.CONSENT_YES

    @staticmethod
    def review_due_hold(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
    ) -> bool:
        """Large + missing consent is a HOLD, not a silent collect or next-wave."""
        if EvaluatorPacket.consent_of(order):
            return False
        live = WaveRoster.live_wave(state)
        return EvaluatorPacket.due(
            root, order, state, live
        ) or OutsideVerifier.blocks_next_wave(root, order, state)

    @staticmethod
    def wants_review(root: Path, order: dict[str, Any] | None) -> bool:
        """Stored yes, or Large with the key missing. Stored no and Small do not."""
        from of.spec import ContractSurface

        consent = EvaluatorPacket.consent_of(order)
        if consent == EvaluatorPacket.CONSENT_YES:
            return True
        if consent == EvaluatorPacket.CONSENT_NO:
            return False
        return ContractSurface.mission_large(root)

    @staticmethod
    def children(
        root: Path,
        state: dict[str, Any],
        wave: int | None = None,
    ) -> list[dict[str, str]]:
        live = WaveRoster.live_wave(state)
        numbers = (
            [int(wave)] if wave is not None else list(WaveRoster.numbers(root, state))
        )
        out: list[dict[str, str]] = []
        for n in numbers:
            facts = WaveRoster.facts(root, n, live)
            for child in facts["children"]:
                role = str(child.get("role") or "")
                if role not in EvaluatorPacket.REVIEW_ROLES:
                    continue
                cid = str(child.get("child_id") or "").strip()
                if not cid:
                    continue
                out.append(
                    {
                        "child_id": cid,
                        "role": role,
                        "status": str(child.get("status") or ""),
                        "residual_status": str(child.get("residual_status") or ""),
                    }
                )
        return out

    @staticmethod
    def due(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        wave: int | None = None,
    ) -> bool:
        if order.get("spec_closed"):
            return False
        if not EvaluatorPacket.wants_review(root, order):
            return False
        if PrimarySource.skips_adversary(
            load_requirements(root).get("requirements") or []
        ):
            return False
        live = WaveRoster.live_wave(state)
        target = live if wave is None else int(wave)
        if field_is_file(wave_dir(int(target), root) / "report.json"):
            return False
        facts = WaveRoster.facts(root, int(target), live)
        if ReviewAttackers.satisfied(order, facts):
            return False
        review = set(EvaluatorPacket.REVIEW_ROLES)
        implementer_landed = any(
            child.get("status") == "done"
            and str(child.get("role") or "") not in review
            for child in facts["children"]
        )
        if not implementer_landed:
            return False
        flying_product = any(
            child.get("status") == "in-flight"
            and str(child.get("role") or "") not in review
            for child in facts["children"]
        )
        return not flying_product

    @staticmethod
    def refused(
        root: Path,
        state: dict[str, Any],
        wave: int | None = None,
    ) -> bool:
        children = EvaluatorPacket.children(root, state, wave)
        if not children:
            return False
        if any(row.get("status") == "in-flight" for row in children):
            return False
        return any(
            ReviewAttackers.escalates(
                str(row.get("role") or ""),
                status=str(row.get("residual_status") or ""),
            )
            for row in children
        )

    @staticmethod
    def gate_action(
        action: str,
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        wave: int,
    ) -> str:
        """Idle settle: refuse HOLD; due packs both roles. No new verb."""
        if EvaluatorPacket.refused(root, state, int(wave)):
            return "hold"
        if (
            EvaluatorPacket.due(root, order, state, int(wave))
            and action in EvaluatorPacket.SETTLE_ACTIONS
        ):
            if EvaluatorPacket.consent_of(order) != EvaluatorPacket.CONSENT_YES:
                return "hold"
            return "pack"
        if action == "next-wave" and OutsideVerifier.blocks_next_wave(
            root, order, state
        ):
            return "hold"
        return action

    @staticmethod
    def status_of(
        children: list[dict[str, str]],
        consent: str = "",
    ) -> str:
        flying = any(row.get("status") == "in-flight" for row in children)
        if (
            (not flying)
            and children
            and any(
                ReviewAttackers.escalates(
                    str(row.get("role") or ""),
                    status=str(row.get("residual_status") or ""),
                )
                for row in children
            )
        ):
            return EvaluatorPacket.STATUS_REFUSE
        if flying:
            return EvaluatorPacket.STATUS_IN_FLIGHT
        if children:
            return EvaluatorPacket.STATUS_LANDED
        if consent == EvaluatorPacket.CONSENT_NO:
            return EvaluatorPacket.STATUS_SKIP
        if consent == EvaluatorPacket.CONSENT_YES:
            return EvaluatorPacket.STATUS_ASK
        return EvaluatorPacket.STATUS_UNSET

    @staticmethod
    def speak_for(status: str) -> str:
        if status == EvaluatorPacket.STATUS_IN_FLIGHT:
            return EvaluatorPacket.SPEAK_IN_FLIGHT
        if status == EvaluatorPacket.STATUS_LANDED:
            return EvaluatorPacket.SPEAK_LANDED
        if status == EvaluatorPacket.STATUS_SKIP:
            return EvaluatorPacket.SPEAK_SKIP
        if status == EvaluatorPacket.STATUS_REFUSE:
            return EvaluatorPacket.SPEAK_REFUSE
        if status == EvaluatorPacket.STATUS_HOLD:
            return EvaluatorPacket.SPEAK_HOLD
        if status == EvaluatorPacket.STATUS_UNSET:
            return EvaluatorPacket.SPEAK_UNSET
        if status == EvaluatorPacket.STATUS_SOURCE:
            return PrimarySource.SPEAK
        return EvaluatorPacket.SPEAK_ASK

    @staticmethod
    def pack_line(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any],
        wave: int | None = None,
    ) -> str:
        """Printed PACK detail. Keeps the both-roles phrase and names K."""
        live = WaveRoster.live_wave(state)
        target = live if wave is None else int(wave)
        facts = WaveRoster.facts(root, int(target), live)
        needed = ReviewAttackers.count_from(order, facts)
        return (
            f"{EvaluatorPacket.ASK_NEXT} "
            f"(review_attackers={needed}, adversary --model-tier cheap)"
        )

    @staticmethod
    def speak_line(status: str = "", *, key: str = "speak", key_width: int = 12) -> str:
        text = EvaluatorPacket.speak_for(status or EvaluatorPacket.STATUS_ASK)
        return f"{key.ljust(key_width)}{text}"

    @staticmethod
    def document(
        root: Path,
        state: dict[str, Any] | None = None,
        order: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if state is None:
            state = load_state(root)
        if order is None:
            order = load_order(root)
        from of.spec import ContractSurface

        children = EvaluatorPacket.children(root, state)
        consent = EvaluatorPacket.consent_of(order)
        status = EvaluatorPacket.status_of(children, consent)
        if status == EvaluatorPacket.STATUS_UNSET and ContractSurface.mission_large(root):
            status = EvaluatorPacket.STATUS_HOLD
        due = EvaluatorPacket.due(root, order, state)
        if status == EvaluatorPacket.STATUS_ASK and PrimarySource.skips_adversary(
            load_requirements(root).get("requirements") or []
        ):
            status = EvaluatorPacket.STATUS_SOURCE
        if status == EvaluatorPacket.STATUS_ASK:
            nxt = EvaluatorPacket.pack_line(root, order, state)
        elif status == EvaluatorPacket.STATUS_HOLD:
            nxt = EvaluatorPacket.pack_line(root, order, state)
        elif status == EvaluatorPacket.STATUS_SOURCE:
            nxt = ""
        elif status == EvaluatorPacket.STATUS_UNSET:
            nxt = EvaluatorPacket.PATCH_NEXT
        elif status == EvaluatorPacket.STATUS_REFUSE:
            nxt = EvaluatorPacket.HOLD_DETAIL
        else:
            nxt = ""
        return {
            "v": 1,
            "kind": EvaluatorPacket.KIND,
            "consent": consent,
            "due": due,
            "evaluator": status,
            "evaluator_ids": [row["child_id"] for row in children],
            "evaluator_roles": sorted({row["role"] for row in children}),
            "evaluator_children": children,
            "next": nxt,
            "speak": EvaluatorPacket.speak_for(status),
        }

    @staticmethod
    def machine(doc: dict[str, Any]) -> dict[str, Any]:
        return {
            "v": 1,
            "consent": str(doc.get("consent") or ""),
            "due": bool(doc.get("due")),
            "evaluator": str(doc.get("evaluator") or EvaluatorPacket.STATUS_UNSET),
            "evaluator_ids": [str(cid) for cid in (doc.get("evaluator_ids") or [])],
            "evaluator_roles": [
                str(role) for role in (doc.get("evaluator_roles") or [])
            ],
            "kind": EvaluatorPacket.KIND,
            "next": str(doc.get("next") or ""),
            "speak": str(doc.get("speak") or EvaluatorPacket.SPEAK_UNSET),
        }

    @staticmethod
    def named(doc: dict[str, Any]) -> str:
        status = str(doc.get("evaluator") or EvaluatorPacket.STATUS_UNSET)
        if status == EvaluatorPacket.STATUS_ASK:
            return str(doc.get("next") or "") or EvaluatorPacket.ASK_NEXT
        if status == EvaluatorPacket.STATUS_SOURCE:
            return "one cite; no adversary"
        if status == EvaluatorPacket.STATUS_UNSET:
            return EvaluatorPacket.PATCH_NEXT
        if status == EvaluatorPacket.STATUS_HOLD:
            return str(doc.get("next") or "") or EvaluatorPacket.ASK_NEXT
        if status == EvaluatorPacket.STATUS_REFUSE:
            return EvaluatorPacket.HOLD_DETAIL
        if status == EvaluatorPacket.STATUS_SKIP:
            return "stored no"
        pairs: list[str] = []
        for row in doc.get("evaluator_children") or []:
            role = str(row.get("role") or "").strip()
            cid = str(row.get("child_id") or "").strip()
            if role and cid:
                pairs.append(f"{role}:{cid}")
            elif cid:
                pairs.append(cid)
        if pairs:
            return " ".join(pairs)
        ids = [str(cid) for cid in (doc.get("evaluator_ids") or []) if cid]
        return " ".join(ids) if ids else "-"

    @staticmethod
    def human_line(doc: dict[str, Any], *, key_width: int = 12) -> str:
        status = str(doc.get("evaluator") or EvaluatorPacket.STATUS_UNSET)
        extra = EvaluatorPacket.named(doc)
        return f"{'evaluator'.ljust(key_width)}{status}  {extra}"


class CloseChecklist:
    """Proof checklist for multi-wave close. Contrast + residual empty.

    Reuses ContrastReport + SpawnRecord.flying (started-only dominates leftover residual).
    No second ledger, no supervisor. `of close --checklist` is the dry-run;
    the write path refuses the same gaps. EvaluatorPacket is printed here as
    ask-only status — not part of ok.
    """

    KIND = "checklist"
    NEXT_READY = "of close"
    RESIDUAL_EMPTY = "empty"
    RESIDUAL_MISSING = "MISSING"
    # Claim-shipped directive: contrast + residual rows are already printed
    # above. Pair with InFlightSignal.speak_line (quote-PULSE while flying).
    SPEAK = "do not claim shipped unless contrast RESOLVED and residual empty"

    @staticmethod
    def speak_line(*, key: str = "speak", key_width: int = 12) -> str:
        return f"{key.ljust(key_width)}{CloseChecklist.SPEAK}"

    @staticmethod
    def flying(root: Path, state: dict[str, Any]) -> list[str]:
        """Packed children that are SpawnRecord.flying. Started-only dominates leftover residual."""
        ids: list[str] = []
        seen: set[str] = set()
        for n in WaveRoster.numbers(root, state):
            pdir = wave_dir(int(n), root) / "packets"
            if not pdir.is_dir():
                continue
            try:
                paths = sorted(pdir.glob("*.json"))
            except OSError:
                continue
            for path in paths:
                pkt = _read_json_object(path)
                if not isinstance(pkt, dict):
                    continue
                cid = str(pkt.get("child_id") or path.stem).strip()
                if not cid or cid in seen:
                    continue
                if SpawnRecord.flying(root, pkt):
                    seen.add(cid)
                    ids.append(cid)
        return ids

    @staticmethod
    def next_line(
        *,
        contrast_ok: bool,
        residual_empty: bool,
        live: int,
        contrast_next: str,
        lost: list[str] | None = None,
        gaps: list[str] | None = None,
        review_stale: list[str] | None = None,
    ) -> str:
        parts: list[str] = []
        if not residual_empty:
            parts.append(
                f"residual MISSING — of collect --wave {live} "
                "after the child writes; flying is not closed"
            )
        if review_stale:
            parts.append(
                "review witness stale "
                + " ".join(review_stale)
                + " — re-run each packet (of spawn --adapter <harness> "
                "--packet waves/<n>/packets/<id>.json; it continues its "
                "session), then of collect, then of close"
            )
        if not contrast_ok:
            parts.append(contrast_next or ContrastReport.NEXT_BLOCKED)
        if lost:
            parts.append(
                f"inputs LOST {' '.join(lost)} — re-run "
                "of spec --verified-contract ID --run '<cmd>'"
            )
        if gaps:
            parts.extend(gaps)
        if not parts:
            return CloseChecklist.NEXT_READY
        return "; ".join(parts)

    @staticmethod
    def _lost_inputs(root: Path) -> tuple[list[str], list[str]]:
        """``receipt:path`` of scratch inputs gone and not preserved (#363):
        every one, and the gate ones ``of close`` refuses."""
        from of.retain import ReceiptInputs
        lost = ReceiptInputs.lost(root, field_home(root))
        named = [f"{row['receipt']}:{row['path']}" for row in lost]
        blocked = [f"{row['receipt']}:{row['path']}" for row in lost if row["gate"]]
        return named, blocked

    @staticmethod
    def document(
        root: Path,
        order: dict[str, Any],
        state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from of.regime import DoneWhenEvidence
        if state is None:
            state = load_state(root)
        contrast = ContrastReport.document(root, order)
        flying = CloseChecklist.flying(root, state)
        residual_empty = not flying
        contrast_ok = not ContrastReport.open(contrast)
        live = WaveRoster.live_wave(state)
        waves = WaveRoster.numbers(root, state)
        gate = str(contrast.get("gate") or "")
        evaluator = EvaluatorPacket.document(root, state, order)
        named, blocked = CloseChecklist._lost_inputs(root)
        review = ReviewWitness.document(root)
        undecided = ReviewWitness.undecided(review)
        gaps = DoneWhenEvidence.gaps(order)
        return {
            "v": 1,
            "ok": contrast_ok and residual_empty and not blocked and not gaps
            and not undecided,
            "lost_inputs": named,
            "kind": CloseChecklist.KIND,
            "contrast": gate,
            "contrast_ok": contrast_ok,
            "residual": (
                CloseChecklist.RESIDUAL_EMPTY
                if residual_empty
                else CloseChecklist.RESIDUAL_MISSING
            ),
            "residual_empty": residual_empty,
            "blocking": [
                str(row.get("id") or "")
                for row in (contrast.get("rows") or [])
                if row.get("blocking")
            ],
            "in_flight": len(flying),
            "in_flight_ids": flying,
            "wave": live,
            "waves": len(waves),
            "consent": evaluator.get("consent"),
            "evaluator": evaluator.get("evaluator"),
            "evaluator_ids": list(evaluator.get("evaluator_ids") or []),
            "evaluator_roles": list(evaluator.get("evaluator_roles") or []),
            "evaluator_children": list(evaluator.get("evaluator_children") or []),
            "evaluator_speak": evaluator.get("speak"),
            "review": review,
            "next": CloseChecklist.next_line(
                contrast_ok=contrast_ok,
                residual_empty=residual_empty,
                live=live,
                contrast_next=str(contrast.get("next") or ""),
                lost=blocked,
                gaps=gaps,
                review_stale=undecided,
            ),
        }

    @staticmethod
    def machine(doc: dict[str, Any]) -> dict[str, Any]:
        return {
            "v": 1,
            "blocking": [str(rid) for rid in (doc.get("blocking") or [])],
            "contrast": str(doc.get("contrast") or ""),
            "contrast_ok": bool(doc.get("contrast_ok")),
            "in_flight": int(doc.get("in_flight") or 0),
            "in_flight_ids": [str(cid) for cid in (doc.get("in_flight_ids") or [])],
            "kind": CloseChecklist.KIND,
            "lost_inputs": [str(x) for x in (doc.get("lost_inputs") or [])],
            "next": str(doc.get("next") or ""),
            "ok": bool(doc.get("ok")),
            "residual": str(doc.get("residual") or ""),
            "residual_empty": bool(doc.get("residual_empty")),
            "consent": str(doc.get("consent") or ""),
            "evaluator": str(doc.get("evaluator") or EvaluatorPacket.STATUS_UNSET),
            "evaluator_ids": [str(cid) for cid in (doc.get("evaluator_ids") or [])],
            "evaluator_roles": [
                str(role) for role in (doc.get("evaluator_roles") or [])
            ],
            "wave": int(doc.get("wave") or 0),
            "waves": int(doc.get("waves") or 0),
            **ReviewWitness.lists(
                doc.get("review") if isinstance(doc.get("review"), dict) else {}
            ),
        }

    @staticmethod
    def event_fields(doc: dict[str, Any]) -> dict[str, Any]:
        payload = CloseChecklist.machine(doc)
        payload.pop("v", None)
        return payload

    @staticmethod
    def human(doc: dict[str, Any]) -> str:
        gate = str(doc.get("contrast") or "")
        gate_label = {
            "CLOSE_BLOCKED": "CLOSE BLOCKED",
            "CLOSE_SKIP": "CLOSE SKIP",
            "RESOLVED": "RESOLVED",
        }.get(gate, gate or "-")
        residual = str(doc.get("residual") or "")
        flying = [str(cid) for cid in (doc.get("in_flight_ids") or [])]
        if residual == CloseChecklist.RESIDUAL_MISSING and flying:
            residual_line = f"{CloseChecklist.RESIDUAL_MISSING}  {' '.join(flying)}"
        elif residual == CloseChecklist.RESIDUAL_EMPTY:
            residual_line = CloseChecklist.RESIDUAL_EMPTY
        else:
            residual_line = residual or "-"
        blocking = [str(rid) for rid in (doc.get("blocking") or []) if rid]
        lines = [
            "close checklist",
            f"contrast     {gate_label}",
            f"residual     {residual_line}",
            f"wave         {int(doc.get('wave') or 0)}  "
            f"waves {int(doc.get('waves') or 0)}  "
            f"in_flight {int(doc.get('in_flight') or 0)}",
            f"blocking     {' '.join(blocking) if blocking else 'none'}",
        ]
        lost = [str(x) for x in (doc.get("lost_inputs") or [])]
        if lost:
            lines.append(f"inputs       LOST {' '.join(lost)}")
        nxt = str(doc.get("next") or "")
        if nxt:
            lines.append(f"next         {nxt}")
        lines.append(EvaluatorPacket.human_line(doc, key_width=12))
        review = doc.get("review") if isinstance(doc.get("review"), dict) else {}
        lines.append(ReviewWitness.line(review))
        lines.append(CloseChecklist.speak_line(key_width=12))
        status = str(doc.get("evaluator") or EvaluatorPacket.STATUS_UNSET)
        lines.append(EvaluatorPacket.speak_line(status, key_width=12))
        return "\n".join(lines) + "\n"

    @staticmethod
    def open(doc: dict[str, Any]) -> bool:
        return not bool(doc.get("ok"))

    @staticmethod
    def emit(doc: dict[str, Any], *, machine: bool = False) -> bool:
        print(CloseChecklist.human(doc), end="")
        if machine:
            print(json.dumps(CloseChecklist.machine(doc), sort_keys=True))
        return CloseChecklist.open(doc)

    @staticmethod
    def refuse_residual(doc: dict[str, Any]) -> None:
        ids = [str(cid) for cid in (doc.get("in_flight_ids") or []) if cid]
        named = " ".join(ids) if ids else CloseChecklist.RESIDUAL_MISSING
        die(
            f"of close refused: residual MISSING {named} "
            "(flying is not closed)"
        )


class CloseRecheck:
    """Prove again, at close, that the product in the field checkout works.

    A stamp proves the product at the time of the stamp. A later write can
    break it. ``of close`` runs each distinct proof command again, in the
    field checkout. A cited file cannot run again: close compares the files
    its children own with the ones it proved. Work that is still in a child
    worktree is not in the product.
    """

    BROKEN = (
        "{ids} proof command {cmd!r} exits {code} now; {line} "
        "fix the product, then of spec --verified-contract ID --run <cmd>. "
        "Close runs a proof command again: one that works only once must first "
        "remove its own output"
    )
    UNLANDED = (
        "{child} has unlanded work in its worktree {path}. "
        "Run of worktree land --child-id {child}, "
        "or of worktree remove --child-id {child} --force to discard it"
    )
    MOVED = (
        "{id} product files changed after its cited proof {cite}; run the surface "
        "again, then of spec --verified-contract {id} --run <cmd> (or a new --cite)"
    )

    @staticmethod
    def unlanded(root: Path) -> list[str]:
        from of.field import load_worktrees, proof_checkout, worktree_unlanded

        trees = load_worktrees(root)["trees"]
        problems = []
        for child in sorted({c["child_id"] for c in OutsideVerifier._children(root)}):
            recorded = trees.get(child)
            tree = proof_checkout(root, child)
            if (
                isinstance(recorded, dict)
                and tree != root.resolve()
                and tree.is_dir()
                and worktree_unlanded(tree, recorded)
            ):
                problems.append(CloseRecheck.UNLANDED.format(child=child, path=tree))
        return problems

    @staticmethod
    def command(root: Path, cite: str) -> tuple[str, int]:
        """``(command, timeout)`` of a leader-signed receipt; empty otherwise."""
        from of.receipt import EvidenceReceipt, KernelVerify

        path = CloseProof.cite_file(root, cite)
        receipt = EvidenceReceipt.load_receipt(path) if path is not None else None
        if receipt is None or KernelVerify.signed_input_rows(root, receipt) is None:
            return "", 0
        limit = receipt.get("timeout_s")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            limit = KernelVerify.DEFAULT_TIMEOUT_S
        return str(receipt.get("command") or "").strip(), limit

    @staticmethod
    def run(
        root: Path, order: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], list[str], list[str]]:
        """``(runs, ids that nothing could check, refusals)``."""
        from of.receipt import KernelVerify
        from of.regime import DoneWhenEvidence, done_when_for

        commands: dict[str, dict[str, Any]] = {}
        unchecked: list[str] = []
        problems = CloseRecheck.unlanded(root)
        if problems:
            return [], [], problems
        for item in load_requirements(root).get("requirements") or []:
            if not is_active_requirement(item) or item.get("status") != "verified_contract":
                continue
            rid = str(item.get("id") or "")
            cite = str(item.get("proof_cite") or "")
            command, limit = CloseRecheck.command(root, cite)
            proved = item.get("proof_product")
            proved = proved if isinstance(proved, dict) else None
            moved = proved is not None and (
                OutsideVerifier.product_state(root, item, root, proved) != proved
            )
            if command:
                row = commands.setdefault(command, {"ids": [], "limit": limit, "moved": []})
                row["ids"].append(rid)
                row["limit"] = max(row["limit"], limit)
                row["moved"] += [rid] if moved else []
                continue
            if proved is None:
                unchecked.append(rid)
            elif moved:
                problems.append(CloseRecheck.MOVED.format(id=rid, cite=cite))
        # done_when runs its own commands right after this; do not run them twice.
        gate = {DoneWhenEvidence.classify(str(c))[0] for c in done_when_for(order)}
        scratch = field_home(root) / "work" / "scratch" / "_leader_verify"
        runs: list[dict[str, Any]] = []
        for command, row in commands.items():
            if command in gate:
                continue
            print(f"recheck     {','.join(row['ids'])}  {command}", flush=True)
            receipt, rel, code = KernelVerify.execute(
                root,
                scratch,
                command,
                command_id=f"close-{sha256_text(command)[:12]}",
                timeout_s=row["limit"],
            )
            runs.append(
                {
                    "command": command,
                    "exit": code,
                    "requirements": row["ids"],
                    # Changed since the stamp; the command passed again.
                    "product_changed": row["moved"],
                    "source_sha256": str(receipt.get("source_hash") or ""),
                }
            )
            if code != 0:
                source = root / str(receipt.get("source_path") or "")
                try:
                    said = source.read_text("utf-8", "replace").strip().splitlines()
                except OSError:
                    said = []
                problems.append(
                    CloseRecheck.BROKEN.format(
                        ids=",".join(row["ids"]), cmd=command, code=code,
                        line=f"{said[-1][:160]} [{rel}];" if said else f"[{rel}];",
                    )
                )
        return runs, unchecked, problems


class CloseProof:
    """Durable close artifact. Written in the same WAL generation as ORDER.

    v2 is a verifiable bundle (INT-02): git HEAD + tree (or ``no-git``),
    every residual ``{path, sha256}``, every cited evidence receipt
    ``{path, sha256, exit, source}``, and every requirement
    ``{id, status, kind, proof_sha}``. Each bound file has a content-addressed
    copy under ``deliverables/evidence/`` (EvidenceStore). ``verify(root)``
    re-hashes all of it from disk alone, on any harness.
    """

    FILENAME = "CLOSE.json"
    V = 2
    NO_GIT = "no-git"
    LEGACY = "CLOSE.json v1 legacy (closed before evidence binding; unbound, nothing to re-verify)"
    DOWNGRADE = (
        "CLOSE.json v1 is not the pre-chain close adopted at WAL upgrade "
        "(a v1 close cannot first appear in a chained generation)"
    )

    @staticmethod
    def path(root: Path) -> Path:
        return field_home(root) / CloseProof.FILENAME

    @staticmethod
    def document(
        order: dict[str, Any], bundle: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        doc = {
            "v": CloseProof.V,
            "verdict": "RESOLVED",
            "spec_closed": True,
            "done_when_closed": True,
            "spec_hash": str(order.get("spec_hash") or ""),
            "order_id": str(order.get("id") or ""),
            "rev": int(order.get("rev") or 0),
            "phase": str(order.get("phase") or ""),
            "closed_at": utc_now(),
        }
        doc.update(bundle or {})
        return doc

    @staticmethod
    def load(root: Path) -> dict[str, Any] | None:
        raw = field_read_bytes(CloseProof.path(root))
        try:
            doc = json.loads(raw) if raw is not None else None
        except ValueError:
            return None
        return doc if isinstance(doc, dict) else None

    @staticmethod
    def version(doc: dict[str, Any] | None) -> int:
        """0 = no readable CLOSE.json; 1 = pre-INT-02 legacy (binds nothing)."""
        if doc is None:
            return 0
        try:
            return int(doc.get("v") or 1)
        except (TypeError, ValueError):
            return 1

    @staticmethod
    def complete(root: Path, order: dict[str, Any]) -> bool:
        from of.regime import done_when_closed
        bound = CloseProof.version(CloseProof.load(root)) >= CloseProof.V
        return bool(order.get("spec_closed")) and done_when_closed(order) and bound

    @staticmethod
    def legacy(root: Path, order: dict[str, Any]) -> bool:
        """Closed by a pre-INT-02 kernel: terminal, unbound, not re-bindable.

        Its scratch was wiped by that close, so binding now would refuse
        forever. ``of close`` reports it instead of re-stamping. Only the
        v1 close adopted from a pre-chain WAL head counts (``verify``).
        """
        closed = bool(order.get("spec_closed"))
        return closed and CloseProof.verify(root) == [CloseProof.LEGACY]

    @staticmethod
    def proof_matches(data: bytes, stored: str) -> bool:
        """``stored`` is the bytes digest, or the 0.8.34 text-mode digest.

        0.8.34 hashed the cite read in text mode (universal newlines), so a
        CRLF proof stamped then still matches while its bytes are unchanged.
        """
        from of.retain import EvidenceStore
        if not stored:
            return False
        if EvidenceStore.digest(data) == stored:
            return True
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return sha256_text(text.replace("\r\n", "\n").replace("\r", "\n")) == stored

    @staticmethod
    def stamp(
        root: Path, order: dict[str, Any], bundle: dict[str, Any] | None = None
    ) -> None:
        from of.regime import DoneWhenLint, mark_done_when_closed
        DoneWhenLint.refuse_close(order, root=root)
        mark_done_when_closed(order)
        order["spec_closed"] = True
        order["rev"] = int(order["rev"]) + 1
        state = load_state(root)
        state["spawn_blocked"] = False
        with field_generation(root):
            save_order(order, root)
            save_state(state, root)
            dump_json(CloseProof.path(root), CloseProof.document(order, bundle))

    @staticmethod
    def cite_file(root: Path, value: Any) -> Path | None:
        from of.citation import resolve as resolve_citation
        return resolve_citation(root, value)

    @staticmethod
    def _git(root: Path, *argv: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", "-C", str(root), *GIT_HARDEN, *argv],
                capture_output=True,
                text=True,
                timeout=30,
                env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None

    @staticmethod
    def git_binding(root: Path) -> dict[str, Any] | str:
        head = CloseProof._git(root, "rev-parse", "--verify", "-q", "HEAD")
        tree = head and CloseProof._git(
            root, "rev-parse", "--verify", "-q", f"{head}^{{tree}}"
        )
        if not head or not tree:
            return CloseProof.NO_GIT
        dirty = CloseProof._git(
            root, "status", "--porcelain", "--untracked-files=no",
            "--", ".", ":(exclude).orderfield",
        )
        return {"head": head, "tree": tree, "dirty": bool(dirty)}

    @staticmethod
    def _bind_file(
        root: Path, src: Path, sources: list[tuple[Path, str]]
    ) -> dict[str, Any]:
        from of.retain import EvidenceStore
        sha = EvidenceStore.digest(src.read_bytes())
        sources.append((src, sha))
        return {
            "path": src.resolve().relative_to(root.resolve()).as_posix(),
            "sha256": sha,
            "evidence": EvidenceStore.rel_for(sha, src),
        }

    @staticmethod
    def _bind_receipt(
        root: Path,
        rel: str,
        sources: list[tuple[Path, str]],
    ) -> tuple[dict[str, Any] | None, str | None]:
        from of.receipt import EvidenceReceipt
        from of.retain import ReceiptInputs
        src = CloseProof.cite_file(root, rel)
        if src is None:
            return None, f"evidence receipt {rel} missing"
        receipt = EvidenceReceipt.load_receipt(src)
        if receipt is None or EvidenceReceipt.schema_errors(receipt):
            return None, f"evidence receipt {rel} is not a receipt"
        source = CloseProof.cite_file(root, receipt.get("source_path"))
        if source is None:
            return None, f"evidence receipt {rel} source missing"
        entry = CloseProof._bind_file(root, src, sources)
        entry["exit"] = int(receipt["exit"])
        entry["source"] = CloseProof._bind_file(root, source, sources)
        if entry["source"]["sha256"] != str(receipt["source_hash"]).lower():
            return None, f"evidence receipt {rel} source hash mismatch"
        inputs = ReceiptInputs.bind(
            root, receipt, lambda path: CloseProof._bind_file(root, path, sources)
        )
        if inputs:
            entry["inputs"] = inputs
        return entry, None

    @staticmethod
    def _gate_problems(rel: str, entry: dict[str, Any]) -> list[str]:
        """A gate receipt must exit 0 and keep the scratch bytes it ran (#363)."""
        problems: list[str] = []
        if entry["exit"] != 0:
            problems.append(
                f"evidence receipt {rel} exit={entry['exit']} "
                "(a failing run is not RESOLVED)"
            )
        lost = [str(row["path"]) for row in entry.get("inputs") or [] if row.get("lost")]
        if lost:
            problems.append(
                f"evidence receipt {rel} ran {', '.join(lost)}, gone from scratch "
                "and not preserved (re-run of spec --verified-contract ID --run)"
            )
        return problems

    @staticmethod
    def proof_problem(root: Path, rid: str, cite: str, stored: str) -> str | None:
        """The sentence ``of close`` refuses with when a stamp's bytes moved.

        ``None`` when the cite is still the file that was stamped.
        """
        redo = f"of spec --verified-contract {rid} --cite <file>"
        src = CloseProof.cite_file(root, cite)
        if not stored or src is None:
            return f"{rid} proof {cite!r} is not a file ({redo})"
        try:
            ok = CloseProof.proof_matches(src.read_bytes(), stored)
        except OSError:
            return f"{rid} proof {cite!r} is not a file ({redo})"
        if not ok:
            return f"{rid} proof {cite} changed since stamped ({redo})"
        return None

    @staticmethod
    def proof_problems(root: Path) -> list[tuple[str, str]]:
        """``(id, sentence)`` for every ``verified_contract`` whose cite is stale."""
        out: list[tuple[str, str]] = []
        for item in load_requirements(root).get("requirements") or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("status") or "") != "verified_contract":
                continue
            rid = str(item.get("id") or "")
            msg = CloseProof.proof_problem(
                root,
                rid,
                str(item.get("proof_cite") or ""),
                str(item.get("proof_sha") or ""),
            )
            if msg:
                out.append((rid, msg))
        return out

    @staticmethod
    def bind(
        root: Path,
    ) -> tuple[dict[str, Any], list[tuple[Path, str]], list[str]]:
        """CLOSE.json evidence bundle, files to archive, refusals. Writes nothing.

        Gate receipts (requirement proofs, and receipts cited by a valid
        ``status=done`` residual) must exist, hash, and exit 0: a failing
        run is not RESOLVED.
        """
        from of.receipt import EvidenceReceipt
        from of.regime import DoneWhenEvidence
        from of.retain import EvidenceStore
        sources: list[tuple[Path, str]] = []
        problems: list[str] = []
        receipts: dict[str, dict[str, Any]] = {}

        def receipt(rel: str, gate: bool) -> dict[str, Any] | None:
            entry = receipts.get(rel)
            if entry is None:
                entry, err = CloseProof._bind_receipt(root, rel, sources)
                if err:
                    if gate:
                        problems.append(err)
                    return None
                assert entry is not None
                entry["gate"] = False
                receipts[rel] = entry
            if gate:
                entry["gate"] = True
                problems.extend(CloseProof._gate_problems(rel, entry))
            return entry

        residuals: list[dict[str, Any]] = []
        for path, res, done, rels in EvidenceStore.residuals(field_home(root)):
            entry = CloseProof._bind_file(root, path, sources)
            valid = res is not None and not path.with_suffix(
                path.suffix + ".invalid.txt"
            ).exists()
            entry.update(status=str((res or {}).get("status") or ""), valid=valid)
            residuals.append(entry)
            for rel in rels:
                receipt(rel, done)
        requirements: list[dict[str, Any]] = []
        for item in load_requirements(root).get("requirements") or []:
            if not isinstance(item, dict):
                continue
            rid = str(item.get("id") or "")
            status = str(item.get("status") or "")
            row: dict[str, Any] = {
                "id": rid, "status": status, "kind": "none", "proof_sha": "",
            }
            requirements.append(row)
            if status != "verified_contract":
                continue
            cite = str(item.get("proof_cite") or "")
            stored = str(item.get("proof_sha") or "")
            problem = CloseProof.proof_problem(root, rid, cite, stored)
            if problem:
                problems.append(problem)
                continue
            src = CloseProof.cite_file(root, cite)
            if src is None:
                continue
            row.update(CloseProof._bind_file(root, src, sources))
            row["proof_sha"] = stored
            loaded = EvidenceReceipt.load_receipt(src)
            if loaded is not None and not EvidenceReceipt.schema_errors(loaded):
                row["kind"] = "receipt"
                receipt(row["path"], True)
            else:
                row["kind"] = "file"
        order = load_order(root)
        done_rows: list[dict[str, Any]] = []
        recheck: list[dict[str, Any]] = []
        unchecked: list[str] = []
        if problems:
            problems.extend(DoneWhenEvidence.gaps(order))
        else:
            contrast = ContrastReport.human(ContrastReport.document(root, order))
            recheck, unchecked, problems = CloseRecheck.run(root, order)
            done_rows, gaps = DoneWhenEvidence.bind(
                root, order, contrast_output=contrast
            )
            problems.extend(gaps)
            if problems:
                done_rows = []
        bundle = {
            "git": CloseProof.git_binding(root),
            "residuals": residuals,
            "receipts": [receipts[k] for k in sorted(receipts)],
            "requirements": requirements,
            "review": ReviewWitness.document(root),
            "done_when": done_rows,
            "recheck": {"runs": recheck, "not_run": unchecked},
        }
        return bundle, sources, problems

    @staticmethod
    def verify(root: Path) -> list[str]:
        """Problems with the committed CLOSE.json; empty == the close re-verifies.

        Re-hashes every archived file, re-reads ORDER/SPEC/REQUIREMENTS and
        the git tree. Read-only; never dies (resume calls it). A pre-INT-02
        close returns exactly ``[CloseProof.LEGACY]``: terminal, nothing to
        re-verify and nothing to fix (callers report it, not as a defect).
        """
        from of.retain import EvidenceStore
        from of.wal import legacy_close_adopted

        raw = field_read_bytes(CloseProof.path(root))
        if raw is None:
            if legacy_close_adopted(root, None):
                return [CloseProof.LEGACY]
            return ["CLOSE.json absent"]
        doc = CloseProof.load(root)
        if doc is None:
            return ["CLOSE.json unreadable"]
        if CloseProof.version(doc) < CloseProof.V:
            if legacy_close_adopted(root, raw):
                return [CloseProof.LEGACY]
            return [CloseProof.DOWNGRADE]
        problems: list[str] = []
        try:
            order = load_order(root)
            # No SPEC.md (init without --source) binds the empty hash; a
            # SPEC deleted after a close that bound one still mismatches.
            spec_hash = (
                sha256_text(read_spec_text(root))
                if field_read_bytes(spec_path(root)) is not None
                else ""
            )
            reqs = load_requirements(root).get("requirements") or []
        except SystemExit:
            return ["ORDER/SPEC/REQUIREMENTS unreadable"]
        if not order.get("spec_closed"):
            problems.append("ORDER.spec_closed is false")
        if str(order.get("id") or "") != str(doc.get("order_id") or ""):
            problems.append("CLOSE.json order_id differs from ORDER")
        if not str(doc.get("spec_hash") or "") == str(order.get("spec_hash") or "") == spec_hash:
            problems.append("SPEC.md changed since close")
        resolved = str(doc.get("verdict") or "") == "RESOLVED"
        home = field_home(root)
        gates = {
            str(r.get("path"))
            for r in doc.get("receipts") or []
            if isinstance(r, dict) and r.get("gate")
        }
        if resolved:
            bound = {
                str(r.get("id")): r
                for r in doc.get("requirements") or []
                if isinstance(r, dict)
            }
            for item in reqs:
                if not isinstance(item, dict):
                    continue
                rid = str(item.get("id") or "")
                row = bound.pop(rid, None)
                status = str(item.get("status") or "")
                if row is None or str(row.get("status") or "") != status or (
                    status == "verified_contract"
                    and str(row.get("proof_sha") or "") != str(item.get("proof_sha") or "")
                ):
                    problems.append(f"requirement {rid} changed since close")
                elif status == "verified_contract" and not CloseProof._proof_bound(
                    home, row, gates
                ):
                    problems.append(f"requirement {rid} proof not bound to evidence")
            for rid in bound:
                problems.append(f"requirement {rid} removed since close")
        for row in EvidenceStore.entries(doc):
            rel = str(row.get("evidence") or "")
            sha = str(row.get("sha256") or "")
            path = home / rel
            try:
                ok = (
                    Path(rel).name.startswith(sha)
                    and path.is_file()
                    and not path.is_symlink()
                    and EvidenceStore.digest(path.read_bytes()) == sha
                )
            except OSError:
                ok = False
            if not ok:
                problems.append(f"evidence {row.get('path')} ({rel}) missing or altered")
        for row in doc.get("receipts") or []:
            if not isinstance(row, dict):
                continue
            code = row.get("exit")
            if resolved and row.get("gate") and (type(code) is not int or code != 0):
                problems.append(f"evidence receipt {row.get('path')} exit={code}")
            receipt = _read_json_object(home / str(row.get("evidence") or ""))
            source = row.get("source") if isinstance(row.get("source"), dict) else {}
            if receipt is not None and (
                str(receipt.get("source_hash") or "").lower() != source.get("sha256")
                or receipt.get("exit") != row.get("exit")
            ):
                problems.append(f"evidence receipt {row.get('path')} disagrees with its source")
        git = doc.get("git")
        if isinstance(git, dict):
            # An unreachable commit (squash-merge, amend+gc, no .git) is
            # unverifiable here, not altered; a reachable one must match.
            head = str(git.get("head") or "")
            tree = head and CloseProof._git(
                root, "rev-parse", "--verify", "-q", f"{head}^{{tree}}"
            )
            if not head:
                problems.append("CLOSE.json git head missing")
            elif tree and tree != str(git.get("tree") or ""):
                problems.append(f"git {head[:12]} tree differs")
        elif git != CloseProof.NO_GIT:
            problems.append("CLOSE.json git binding missing")
        review = doc.get("review")
        if isinstance(review, dict):
            findings = [
                row for row in (review.get("findings") or []) if isinstance(row, dict)
            ]
            listed = [str(item) for item in (review.get("open") or [])]
            expected = [
                str(row.get("child_id") or "")
                for row in findings
                if row.get("state") == "open"
            ]
            if listed != expected:
                problems.append("CLOSE.json review open list disagrees with findings")
        elif review is not None:
            problems.append("CLOSE.json review is not an object")
        if resolved:
            problems.extend(CloseProof._done_when_problems(order, doc))
        return problems

    @staticmethod
    def _done_when_problems(order: dict[str, Any], doc: dict[str, Any]) -> list[str]:
        from of.regime import done_when_for
        if "done_when" not in doc:
            return []
        want = [str(item) for item in done_when_for(order)]
        rows = doc.get("done_when")
        if not isinstance(rows, list) or not rows:
            return [
                "CLOSE.json done_when has no real-run evidence "
                "(of patch --done-when-mission '`<cmd>`', then of close)"
            ]
        got = [str(row.get("text") or "") if isinstance(row, dict) else "" for row in rows]
        if got != want:
            return ["CLOSE.json done_when differs from ORDER"]
        problems: list[str] = []
        for row in rows:
            if not isinstance(row, dict):
                problems.append("CLOSE.json done_when row is not an object")
                continue
            command = row.get("command")
            output = row.get("output")
            exit_code = row.get("exit")
            digest = row.get("source_sha256")
            label = command if isinstance(command, str) and command else "done_when"
            if not isinstance(command, str) or not command:
                problems.append("CLOSE.json done_when command missing")
                continue
            if type(exit_code) is not int or exit_code != 0:
                problems.append(f"CLOSE.json done_when {label!r} exit={exit_code}")
            if not isinstance(output, str) or output == "":
                problems.append(f"CLOSE.json done_when {label!r} has no output")
                continue
            if not isinstance(digest, str) or sha256_text(output) != digest:
                problems.append(f"CLOSE.json done_when {label!r} output hash mismatch")
        return problems

    @staticmethod
    def _proof_bound(home: Path, row: dict[str, Any], gates: set[str]) -> bool:
        """A verified_contract row names an archived file whose bytes are its proof."""
        kind = row.get("kind")
        rel = str(row.get("evidence") or "")
        proof = str(row.get("proof_sha") or "")
        if kind not in ("file", "receipt") or not rel or not row.get("sha256"):
            return False
        if kind == "receipt" and str(row.get("path")) not in gates:
            return False
        if row.get("sha256") == proof:
            return True
        try:
            return CloseProof.proof_matches((home / rel).read_bytes(), proof)
        except OSError:
            return False

    @staticmethod
    def stamp_abandoned(root: Path, order: dict[str, Any], reason: str) -> None:
        """Terminal stop. Not contrast. Not done_when. Archive can move the home."""
        text = str(reason or "").strip()
        if not text:
            die("of close --abandoned requires --reason <text>")
        order["spec_closed"] = True
        order["rev"] = int(order["rev"]) + 1
        state = load_state(root)
        state["spawn_blocked"] = True
        doc = CloseProof.document(order, {"git": CloseProof.git_binding(root)})
        doc["verdict"] = "ABANDONED"
        doc["reason"] = text
        doc["done_when_closed"] = False
        with field_generation(root):
            save_order(order, root)
            save_state(state, root)
            dump_json(CloseProof.path(root), doc)


def cmd_close(args: argparse.Namespace) -> None:
    """Stamp SPEC closed. Refused while contrast is OPEN or residual MISSING."""
    from of.doctor import DoctorSkew
    from of.notify import notify
    from of.pack import in_flight_children
    from of.regime import DoneWhenLint, PlanCoverage, PlanDocSync, PlanIngress
    from of.retain import AuditPressure, ClosedScratch, Deliverable, EvidenceStore
    refuse_child_forge("of close")
    root = find_root()
    order = load_order(root)
    require_spec_intact(root, order)
    state = load_state(root)
    checklist = CloseChecklist.document(root, order, state)
    AuditPressure.emit(root)
    PlanDocSync.emit(root, order)
    PlanCoverage.emit(root, order)
    PlanIngress.emit(root, order)
    DoctorSkew.emit_teardown(root)
    if getattr(args, "abandoned", False):
        if getattr(args, "checklist", False):
            die("of close --abandoned does not take --checklist")
        reason = str(getattr(args, "reason", "") or "").strip()
        if not reason:
            die("of close --abandoned requires --reason <text>")
        wave = int(order.get("wave") or state.get("wave") or 1)
        flying = in_flight_children(root, wave)
        if flying:
            names = ", ".join(str(item.get("child_id") or "?") for item in flying)
            die(f"of close --abandoned refuses in-flight children: {names}")
        if order.get("spec_closed"):
            print("close       already spec_closed")
            return
        CloseProof.stamp_abandoned(root, order, reason)
        fid = str(order.get("id") or "")
        print(
            f"ABANDONED   rev={order['rev']}  proof={CloseProof.FILENAME}  "
            f"reason={reason}"
        )
        if fid:
            print(f"next          of gc --archive-field {fid}")
        return
    if not getattr(args, "checklist", False):
        hold = PlanCoverage.hold_close(root, order)
        if hold:
            die(hold)
        fidelity = PlanIngress.hold_close(root, order)
        if fidelity:
            die(fidelity)
    if getattr(args, "checklist", False):
        blocked = CloseChecklist.emit(checklist, machine=True)
        emit_event(
            "close",
            checklist=True,
            written=False,
            **CloseChecklist.event_fields(checklist),
        )
        # A stale witness is its own exit contract (review-undecided), not the
        # generic blocked=2: the checklist now names it in `next` too (#455 F1).
        ReviewWitness.refuse(
            checklist.get("review") if isinstance(checklist.get("review"), dict) else {}
        )
        if blocked:
            raise SystemExit(2)
        return
    if print_contrast_report(root, order):
        doc = ContrastReport.document(root, order)
        errors = [str(e) for e in (doc.get("errors") or []) if e]
        proof = [str(p) for p in (doc.get("proof") or []) if p]
        if proof:
            die(
                "of close refused: evidence — "
                + "; ".join(proof[:6])
                + ("…" if len(proof) > 6 else "")
            )
        if errors and all(str(e).startswith("SPEC-EMPTY") for e in errors):
            die(
                "of close refused: SPEC-EMPTY — "
                "of spec --add ID --text '…' before close"
            )
        labels: list[str] = []
        for row in doc.get("rows") or []:
            if not isinstance(row, dict) or not row.get("blocking"):
                continue
            rid = str(row.get("id") or "")
            verdict = str(row.get("verdict") or "")
            if rid and verdict:
                labels.append(f"{rid} ({verdict})")
            elif rid:
                labels.append(rid)
        machine = ContrastReport.machine(doc)
        if not labels:
            labels = [str(b) for b in (machine.get("blocking") or []) if b]
        if labels:
            die(
                "of close refused: binding remain — "
                + ", ".join(labels[:12])
                + ("…" if len(labels) > 12 else "")
            )
        die(
            "of close refused: contrast OPEN — "
            + (errors[0] if errors else ContrastReport.NEXT_BLOCKED)
        )
    if not checklist["residual_empty"]:
        CloseChecklist.refuse_residual(checklist)
    ReviewWitness.refuse(
        checklist.get("review") if isinstance(checklist.get("review"), dict) else {}
    )
    if not spec_path(root).is_file():
        print("close       skipped (no SPEC)")
        return
    if CloseProof.complete(root, order):
        print("close       already spec_closed")
        Deliverable.emit(root, Deliverable.promote(root))
        ClosedScratch.emit(ClosedScratch.wipe(root))
        return
    if CloseProof.legacy(root, order):
        print("close       already spec_closed (v1 legacy, unbound)")
        Deliverable.emit(root, Deliverable.promote(root))
        ClosedScratch.emit(ClosedScratch.wipe(root))
        return
    repaired = bool(order.get("spec_closed"))
    # Lint before archiving: a refused stamp leaves no orphan evidence copies.
    DoneWhenLint.refuse_close(order, root=root)
    bundle, sources, problems = CloseProof.bind(root)
    if problems:
        die(
            "of close refused: evidence — "
            + "; ".join(problems[:6])
            + ("…" if len(problems) > 6 else "")
        )
    # Promote and archive before the stamp: lost evidence refuses the close.
    promoted = Deliverable.promote(root)
    home = field_home(root)
    for src, sha in sources:
        EvidenceStore.archive(home, src, sha)
    CloseProof.stamp(root, order, bundle)
    wiped = ClosedScratch.wipe(root)
    returned = NestedField.return_active(root, order)
    snapshot_session(root, "close")
    emit_event(
        "close",
        rev=int(order["rev"]),
        spec_hash=str(order.get("spec_hash") or "")[:12],
        done_when_closed=True,
        parent=returned,
        ok=True,
        checklist=False,
        written=True,
        residual_empty=True,
        in_flight=0,
        scratch_wiped=wiped,
    )
    notify(
        "close",
        kind="close_ok",
        field=str(order.get("id") or ""),
        order_id=str(order.get("id") or ""),
        rev=int(order["rev"]),
        spec_hash=str(order.get("spec_hash") or "")[:12],
        ok=True,
        done_when_closed=True,
        checklist=False,
        written=True,
        parent=returned,
        scratch_wiped=wiped,
    )
    label = "REPAIRED" if repaired else "CLOSED"
    print(
        f"{label}      spec_hash={str(order.get('spec_hash') or '')[:12]}…  "
        f"rev={order['rev']}  proof={CloseProof.FILENAME}"
    )
    if bundle["recheck"]["not_run"]:
        print(
            "of: note — cited proof, no command to run again: "
            + ", ".join(bundle["recheck"]["not_run"]),
            file=sys.stderr,
        )
    review = bundle.get("review") if isinstance(bundle.get("review"), dict) else {}
    print(ReviewWitness.line(review))
    if sources:
        print(f"evidence    n={len({sha for _, sha in sources})}  {EvidenceStore.DIR}/")
    ClosedScratch.emit(wiped)
    Deliverable.emit(root, promoted)
    if returned:
        print(NestedField.format_return_line(returned))
    else:
        note = ActiveField.fallback_note(root, str(order.get("id") or ""))
        if note:
            print(note)

