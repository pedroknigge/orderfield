"""Packets, residuals, path ownership, spawn/handoff helpers."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import time
from pathlib import Path, PurePosixPath

from of.constants import PACKET_REV_STALE_ACTION
from of.home import dir_exists
from of.field import (
    FIELD_SLAVE_MD,
    GIT_HARDEN,
    PHASES,
    PROTOCOL_WRITABLE_KEY,
    ROLE_CONTRACTS,
    _load_public_schema,
    _read_json_object,
    die,
    dump_text,
    emit_event,
    field_home,
    field_is_file,
    json_events_enabled,
    load_json,
    load_worktrees,
    of_dir,
    order_path,
    physical_artifact_path,
    physical_field_rel,
    proof_checkout,
    safe_relative_path,
    skill_root,
    SpawnRecord,
    validate_public_schema,
    wal_staged_items,
    wave_dir,
    wave_numbers,
    write_field_bytes,
)

from of.wal import read_cache_get, read_cache_set, read_scope_active

SLICE_WARN_CHARS = 800
SLICE_BRIEF_CHARS = 80


class SliceLint:
    """Pack sizing. Length stays advisory. Whole-phase slogans die."""

    WARN_CHARS = SLICE_WARN_CHARS
    KIND = "slice.phase"
    WARN_KIND = "slice_long"
    FIX = (
        "split into multiple of pack --slice with exclusive "
        "--owns-requirement/--owns-path; shared procedure: "
        "of patch --constraints-add"
    )
    SLOGANS = frozenset(
        {
            "do the whole phase",
            "do the entire phase",
            "do this whole phase",
            "do this entire phase",
            "the whole phase",
            "the entire phase",
            "this whole phase",
            "this entire phase",
            "complete the phase",
            "complete this phase",
            "complete the whole phase",
            "complete the entire phase",
            "implement the whole phase",
            "implement the entire phase",
            "implement this whole phase",
            "implement this entire phase",
            "run the whole phase",
            "run the entire phase",
            "pack the whole phase",
            "pack the entire phase",
            "pack a whole phase",
            "do all of this phase",
            "do all of the phase",
            "one slice for the whole phase",
            "one pack for the whole phase",
            "one pack is the whole phase",
            "the whole phase as one slice",
            "the entire phase as one slice",
        }
    )

    @staticmethod
    def body(text: str) -> str:
        return " ".join(str(text or "").split()).casefold().rstrip(".!?;:")

    @staticmethod
    def slogans(phase: str | None = None) -> frozenset[str]:
        extra: set[str] = set()
        names = [str(item) for item in PHASES]
        if phase:
            name = str(phase).strip().casefold()
            if name and name not in names:
                names.append(name)
        for name in names:
            extra.update(
                {
                    f"do the whole {name}",
                    f"do the entire {name}",
                    f"do the whole {name} phase",
                    f"do the entire {name} phase",
                    f"do all of the {name} phase",
                    f"complete the {name} phase",
                    f"complete the whole {name} phase",
                    f"complete the entire {name} phase",
                    f"implement the whole {name} phase",
                    f"implement the entire {name} phase",
                    f"the whole {name} phase",
                    f"the entire {name} phase",
                    f"pack the whole {name} phase",
                    f"pack the entire {name} phase",
                }
            )
        return SliceLint.SLOGANS | extra

    @staticmethod
    def is_whole_phase(text: str, phase: str | None = None) -> bool:
        body = SliceLint.body(text)
        return bool(body) and body in SliceLint.slogans(phase)

    @staticmethod
    def too_long(text: str) -> bool:
        return len(str(text or "")) >= SliceLint.WARN_CHARS

    @staticmethod
    def refuse_whole_phase(text: str, phase: str | None = None) -> None:
        if not SliceLint.is_whole_phase(text, phase):
            return
        die(
            "whole-phase slice refused: one pack is not a whole phase; "
            + SliceLint.FIX,
            kind=SliceLint.KIND,
        )

    @staticmethod
    def long_note(text: str) -> str | None:
        if not SliceLint.too_long(text):
            return None
        return (
            f"slice is {len(text)} chars (>= {SliceLint.WARN_CHARS}); "
            "one pack is not a whole phase. "
            + SliceLint.FIX[0].upper()
            + SliceLint.FIX[1:]
            + ". The packet was still written; of unpack --child-id <id> releases it."
        )

    @staticmethod
    def document(text: str, phase: str | None = None) -> dict[str, Any]:
        """In-memory sizing document. Does not write. No second ledger."""
        raw = str(text or "")
        whole = SliceLint.is_whole_phase(raw, phase)
        long = SliceLint.too_long(raw)
        chars = len(raw)
        reasons: list[str] = []
        if whole:
            reasons.append(f"whole-phase slogan matched {SliceLint.body(raw)!r}")
        if long:
            reasons.append(
                f"slice is {chars} chars (>= {SliceLint.WARN_CHARS})"
            )
        if not reasons:
            reasons.append(
                f"slice is {chars} chars (< {SliceLint.WARN_CHARS}); "
                "not a whole-phase slogan"
            )
        if whole:
            verdict = "refuse"
            kind = SliceLint.KIND
        elif long:
            verdict = "advisory"
            kind = SliceLint.WARN_KIND
        else:
            verdict = "ok"
            kind = ""
        return {
            "v": 1,
            "ok": not whole,
            "explain": True,
            "written": False,
            "verdict": verdict,
            "kind": kind,
            "chars": chars,
            "warn_chars": SliceLint.WARN_CHARS,
            "too_long": long,
            "whole_phase": whole,
            "phase": str(phase or ""),
            "reasons": reasons,
            "fix": SliceLint.FIX if (whole or long) else "",
        }

    @staticmethod
    def human(doc: dict[str, Any]) -> str:
        chars = int(doc.get("chars") or 0)
        warn = int(doc.get("warn_chars") or SliceLint.WARN_CHARS)
        size = f"{chars} (>= {warn})" if doc.get("too_long") else f"{chars} (< {warn})"
        lines = [
            "slice explain (not written)",
            "",
            f"verdict     {doc.get('verdict') or ''}",
            f"chars       {size}",
            f"whole_phase {'yes' if doc.get('whole_phase') else 'no'}",
            "reasons",
        ]
        for reason in doc.get("reasons") or []:
            lines.append(f"  {reason}")
        fix = str(doc.get("fix") or "")
        lines.append(
            f"fix         {fix}" if fix else "fix         none — slice is sized to pack"
        )
        return "\n".join(lines) + "\n"

    @staticmethod
    def event_fields(doc: dict[str, Any]) -> dict[str, Any]:
        """Observe-only pack event. Same verb; written=false."""
        return {
            "explain": True,
            "written": False,
            "ok": bool(doc.get("ok")),
            "verdict": str(doc.get("verdict") or ""),
            "kind": str(doc.get("kind") or ""),
            "chars": int(doc.get("chars") or 0),
            "too_long": bool(doc.get("too_long")),
            "whole_phase": bool(doc.get("whole_phase")),
        }


PROMPT_ORDER_KEYS = ("id", "rev", "mission", "phase", "spec_ref")
PROMPT_ORDER_READ = "read ORDER.json for constraints, backlog, workspace"
# #392: persona costumes are subtracted. Structural roles stay partitions.
PROMPT_NO_PERSONA = (
    "Do not roleplay a persona or expert costume. "
    "Ask which tools and techniques a professional would use. "
    "explorer, implementer, adversary, synthesizer, and verifier "
    "are ownership and review partitions, not specialist hats."
)
VERIFIER_EVIDENCE_MIN = 24
VERIFIER_PLATITUDE = frozenset(
    {
        "all tests passed",
        "looks good",
        "ok",
        "passed",
        "done",
        "n/a",
        "tests pass",
        "verified",
    }
)
CHILD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
PACKET_ID_RE = re.compile(r"^pkt_[0-9a-f]{32}$")
PACKET_IDENTITY_FIELDS = (
    "packet_id",
    "packet_hash",
    "order_id",
    "order_rev",
    "wave",
    "child_id",
    "role",
)


def require_child_id(value: Any, label: str = "child_id") -> str:
    child_id = str(value or "")
    if not CHILD_ID_RE.fullmatch(child_id):
        die(
            f"invalid {label} {child_id!r}; use 1-64 ASCII letters, digits, "
            "underscore, or hyphen, starting with a letter or digit"
        )
    return child_id


def canonical_packet_rel(wave: int, child_id: str) -> str:
    return f".orderfield/waves/{int(wave):03d}/packets/{child_id}.json"


def canonical_residual_rel(wave: int, child_id: str) -> str:
    return f".orderfield/waves/{int(wave):03d}/residuals/{child_id}.json"


def canonical_scratch_rel(child_id: str) -> str:
    return f".orderfield/work/scratch/{child_id}"


def canonical_template_rel(wave: int, child_id: str) -> str:
    """Residual skeleton next to the prompt (WAL-committed with the packet).

    Not in scratch: scratch content is the child's liveness evidence.
    """
    return f".orderfield/waves/{int(wave):03d}/prompts/{child_id}.RESIDUAL.template.json"


def residual_template(packet: dict[str, Any]) -> dict[str, Any]:
    """Identity collect requires, prefilled; the child fills the rest.

    ``status`` is empty on purpose: an unedited copy is INVALID, not done.
    """
    out: dict[str, Any] = {
        key: packet.get(key) for key in PACKET_IDENTITY_FIELDS if key in packet
    }
    out.update(
        {
            "status": "",
            "result_ref": "",
            "residual": {"wants_to_change": [], "evidence": "", "proposed_patch": None},
            "metrics": {
                "uncertainty": 0.0,
                "divergence": 0.0,
                "tool_failures": 0,
                "novelty": False,
            },
        }
    )
    return out


def order_bind_digest(order: dict[str, Any]) -> str:
    """Hash of fields that constrain a child. Notes/hints/band must not stale."""
    payload: dict[str, Any] = {
        "mission": order.get("mission"),
        "phase": order.get("phase"),
        "constraints": order.get("constraints") or [],
        "workspace": order.get("workspace") or {},
        "done_when": order.get("done_when") or [],
        "spec_hash": order.get("spec_hash") or "",
        "id": order.get("id"),
    }
    if order.get("pinned_contracts"):
        payload["pinned_contracts"] = list(order.get("pinned_contracts") or [])
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()


def packet_digest(packet: dict[str, Any]) -> str:
    payload = dict(packet)
    payload.pop("packet_hash", None)
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def packet_has_identity(packet: dict[str, Any]) -> bool:
    return "packet_id" in packet


def require_executable_packet_identity(packet: dict[str, Any]) -> None:
    """Keep pre-0.4.2 packets on collect/integrate recovery surfaces only."""
    if not packet_has_identity(packet):
        die(
            f"legacy identity-free packet {packet.get('child_id') or '?'} is "
            "recovery-only; it cannot be rendered, handed off, or spawned"
        )


def validate_packet(packet: Any) -> list[str]:
    errs = validate_public_schema(packet, "packet.schema.json", "packet")
    if not isinstance(packet, dict):
        return errs
    child_id = str(packet.get("child_id") or "")
    if "child_id" in packet and not CHILD_ID_RE.fullmatch(child_id):
        errs.append("packet.child_id has an unsafe format")
    embedded = packet.get("order") if isinstance(packet.get("order"), dict) else {}
    if packet.get("order_rev") != embedded.get("rev"):
        errs.append("packet.order_rev must equal packet.order.rev")
    new_markers = ("packet_id", "packet_hash", "order_id")
    identity_present = [key for key in PACKET_IDENTITY_FIELDS if key in packet]
    if any(key in packet for key in new_markers) and len(identity_present) != len(
        PACKET_IDENTITY_FIELDS
    ):
        missing = sorted(set(PACKET_IDENTITY_FIELDS) - set(identity_present))
        errs.append(f"packet identity is incomplete; missing {missing}")
        return errs
    if not any(key in packet for key in new_markers):
        return errs  # deliberate recovery support for pre-0.4.2 packets
    if not PACKET_ID_RE.fullmatch(str(packet.get("packet_id") or "")):
        errs.append("packet.packet_id must be pkt_ followed by 32 lowercase hex digits")
    if packet.get("order_id") != embedded.get("id"):
        errs.append("packet.order_id must equal packet.order.id")
    hints = packet.get("adapter_hints")
    if hints is not None:
        if not isinstance(hints, dict):
            errs.append("packet.adapter_hints must be an object")
        elif not (hints.get("tier") or hints.get("model")):
            errs.append("packet.adapter_hints needs tier or model")
    expected_hash = packet_digest(packet)
    if packet.get("packet_hash") != expected_hash:
        errs.append("packet.packet_hash does not match the canonical packet content")
    return errs


class CodexNullOmit:
    """Treat Codex-required-null optional fields as omit.

    ``residual.codex.schema.json`` requires every property and uses
    ``[type, null]`` for fields the public schema leaves optional.
    Structured output (agy ``--json-schema``, Codex ``--output-schema``)
    fills those with null. That is omit, not a new residual key and not
    a loosened public contract. Required public fields stay typed.
    """

    @staticmethod
    def apply(value: Any, schema: Any) -> Any:
        if not isinstance(schema, dict):
            return value
        item_schema = schema.get("items")
        if isinstance(value, list) and isinstance(item_schema, dict):
            return [CodexNullOmit.apply(item, item_schema) for item in value]
        if not isinstance(value, dict):
            return value
        properties = schema.get("properties") or {}
        required = set(schema.get("required") or [])
        out: dict[str, Any] = {}
        for key, child in value.items():
            child_schema = properties.get(key) if isinstance(properties, dict) else None
            if (
                child is None
                and key not in required
                and isinstance(child_schema, dict)
                and "null" not in CodexNullOmit.types_of(child_schema)
            ):
                continue
            if isinstance(child_schema, dict):
                out[key] = CodexNullOmit.apply(child, child_schema)
            else:
                out[key] = child
        return out

    @staticmethod
    def types_of(schema: dict[str, Any]) -> set[str]:
        declared = schema.get("type")
        if isinstance(declared, str):
            return {declared}
        return set(declared or [])

    @staticmethod
    def for_residual(res: Any) -> Any:
        schema = _load_public_schema("residual.schema.json")
        if not isinstance(schema, dict):
            return res
        return CodexNullOmit.apply(res, schema)


def validate_residual(res: Any) -> list[str]:
    viewed = CodexNullOmit.for_residual(res)
    errs = validate_public_schema(viewed, "residual.schema.json", "$")
    if not isinstance(viewed, dict):
        return errs
    rem = viewed.get("residual") if isinstance(viewed.get("residual"), dict) else {}
    wants = rem.get("wants_to_change")
    if viewed.get("status") == "threshold":
        if not isinstance(wants, list) or not wants:
            errs.append("threshold requires non-empty wants_to_change")
        if not rem.get("evidence"):
            errs.append("threshold requires evidence")
    metrics = viewed.get("metrics")
    if not isinstance(metrics, dict):
        errs.append("metrics must be an object")
        return errs
    for k in ("uncertainty", "divergence", "tool_failures", "novelty"):
        if k not in metrics:
            errs.append(f"metrics.{k} required")
    for k in ("uncertainty", "divergence"):
        if k not in metrics:
            continue
        value = metrics[k]
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or not 0 <= value <= 1
        ):
            errs.append(f"metrics.{k} must be a number from 0 to 1")
    if "tool_failures" in metrics:
        value = metrics["tool_failures"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            errs.append("metrics.tool_failures must be a non-negative integer")
    if "novelty" in metrics and not isinstance(metrics["novelty"], bool):
        errs.append("metrics.novelty must be a boolean")
    errs.extend(ResidualQuality.errors(viewed))
    return errs


def legacy_packet_hash_for(root: Path, packet: dict[str, Any]) -> str | None:
    """Return the authentic pre-W7b packet_hash if on-disk packet had retired keys."""
    wave = packet.get("wave")
    child_id = packet.get("child_id")
    if isinstance(wave, bool) or not isinstance(wave, int) or wave < 1 or not isinstance(child_id, str) or not child_id:
        return None
    path = wave_dir(wave, root) / "packets" / f"{child_id}.json"
    raw = _read_json_object(path)
    if not isinstance(raw, dict) or not packet_has_retired_keys(raw):
        return None
    old_hash = raw.get("packet_hash")
    if not isinstance(old_hash, str) or old_hash != packet_digest(raw):
        return None
    from of.migrations import migrate_packet_artifact
    migrated, _notes = migrate_packet_artifact(raw)
    if migrated.get("packet_hash") != packet.get("packet_hash"):
        return None
    return old_hash


def resolve_result_ref(
    root: Path, packet: Any, result_ref: Any, *, must_exist: bool
) -> Path:
    """``result_ref`` in the child's checkout, else in the field checkout.

    ``.orderfield/`` paths always live in the field checkout: a recorded
    worktree has none. The prompt gives such a child absolute field paths, so
    an absolute path inside either tree is that path. Dies like
    ``safe_relative_path``."""
    base = ScopeWrite.checkout(root, packet) if isinstance(packet, dict) else root
    rel = str(result_ref or "")
    if Path(rel).is_absolute():
        for tree in (base, root):
            try:
                rel = result_ref = Path(rel).resolve().relative_to(tree.resolve()).as_posix()
                break
            except (OSError, ValueError):
                continue
    if posix_owns_path(rel).startswith(".orderfield/") and not (root / rel).exists():
        rel = result_ref = physical_field_rel(root, rel)
    if (
        base != root.resolve()
        and rel
        and not posix_owns_path(rel).startswith(".orderfield/")
        and not Path(rel).is_absolute()
        and (base / rel).exists()
    ):
        return safe_relative_path(base, result_ref, "done result_ref", must_exist=must_exist)
    return safe_relative_path(root, result_ref, "done result_ref", must_exist=must_exist)


def validate_residual_for_packet(
    res: Any,
    packet: dict[str, Any],
    root: Path,
) -> list[str]:
    errs = validate_residual(res)
    if not isinstance(res, dict):
        return errs
    if packet_has_identity(packet):
        legacy_hash: str | None = None
        for key in PACKET_IDENTITY_FIELDS:
            if res.get(key) != packet.get(key):
                if key == "packet_hash":
                    if legacy_hash is None:
                        legacy_hash = legacy_packet_hash_for(root, packet) or ""
                    if legacy_hash and res.get(key) == legacy_hash:
                        continue
                errs.append(
                    f"$.{key} must match canonical packet {packet.get(key)!r}"
                )
    if res.get("status") == "done":
        result_ref = res.get("result_ref")
        try:
            path = resolve_result_ref(root, packet, result_ref, must_exist=True)
            if not path.exists():
                errs.append(f"done result_ref does not exist: {result_ref}")
        except SystemExit:
            errs.append(
                f"done result_ref must be an existing path under the project: {result_ref!r}"
            )
    errs.extend(verifier_done_errors(res, packet, root))
    errs.extend(CloseEvidence.errors(res, root, packet))
    errs.extend(OwnedWrite.errors(res, packet, root))
    errs.extend(ScopeWrite.errors(root, packet))
    errs.extend(Unclaimed.errors(root, packet))
    from of.receipt import EvidenceReceipt

    errs.extend(EvidenceReceipt.errors(res, root))
    errs.extend(skill_artifact_prove_errors(res, root))
    return errs


_ARTIFACT_PROVE_WARNED = False


def skill_artifact_prove_module(module_path: Path | None = None):
    """Load the published-artifact oracle next to the kernel, or None.

    Install copies ``scripts/skill_artifact_prove.py``. A missing file is a
    packaging gap: callers warn once and skip. It must not crash collect/spawn.
    """
    path = module_path or (
        Path(__file__).resolve().parents[1] / "skill_artifact_prove.py"
    )
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("skill_artifact_prove", path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def skill_artifact_prove_errors(
    res: Any,
    root: Path,
    *,
    module_path: Path | None = None,
) -> list[str]:
    """Published-artifact checks. Missing oracle warns; it does not raise."""
    global _ARTIFACT_PROVE_WARNED
    module = skill_artifact_prove_module(module_path)
    if module is None:
        if not _ARTIFACT_PROVE_WARNED:
            sys.stderr.write(
                "of: warn: skill_artifact_prove missing; "
                "skipping published-artifact oracle\n"
            )
            _ARTIFACT_PROVE_WARNED = True
        return []
    prove = getattr(module, "SkillArtifactProve", None)
    if prove is None:
        return []
    return list(prove.errors(res, root))


def packet_has_retired_keys(packet: dict[str, Any]) -> bool:
    """Cheap check before the read-side migration. New packets skip it."""
    budget = packet.get("budget")
    if isinstance(budget, dict) and "tokens" in budget:
        return True
    order = packet.get("order")
    if not isinstance(order, dict):
        return False
    if "contest" in order:
        return True
    thresholds = order.get("thresholds")
    if isinstance(thresholds, dict) and "local_budget_pct" in thresholds:
        return True
    caps = order.get("caps")
    if isinstance(caps, dict) and (
        "max_across_per_wave" in caps or "cooldown_waves_after_across" in caps
    ):
        return True
    regimes = order.get("enabled_regimes")
    return isinstance(regimes, list) and any(
        regime in ("scale_up", "scale_across") for regime in regimes
    )


def packet_json_files(pdir: Path) -> list[Path]:
    """Sorted *.json files in a packets dir (scandir is faster than Path.glob)."""
    try:
        with os.scandir(pdir) as entries:
            out = [
                Path(entry.path)
                for entry in entries
                if entry.name.endswith(".json") and entry.is_file()
            ]
    except OSError:
        return []
    return sorted(out, key=lambda p: p.name)


def load_packet(path: Path) -> dict[str, Any]:
    packet = load_json(path)
    if not isinstance(packet, dict):
        die(f"invalid packet {path}: expected an object")
    # Read-side compatibility: strip retired W7b keys in memory. The raw file
    # stays untouched until `of migrate` writes the cleaned artifact.
    if packet_has_retired_keys(packet):
        from of.migrations import migrate_packet_artifact
        packet, _retired = migrate_packet_artifact(packet)
    errs = validate_packet(packet)
    if errs:
        die(f"invalid packet {path}:\n  " + "\n  ".join(errs))
    return packet


def _cached_physical_field_rel(root: Path, canonical: str) -> str:
    text = str(canonical or "")
    if not read_scope_active():
        return physical_field_rel(root, canonical)
    map_key = ("physical_field_map", str(root), str(field_home(root)))
    mapping = read_cache_get(map_key)
    if mapping is None:
        home = field_home(root).resolve()
        of = of_dir(root).resolve()
        rel = ""
        if home != of:
            try:
                rel = home.relative_to(Path(root).resolve()).as_posix()
            except ValueError:
                rel = ""
        mapping = (home == of, rel)
        read_cache_set(map_key, mapping)
    prefix = ".orderfield/"
    if not text.startswith(prefix) or text.startswith(".orderfield/fields/"):
        return text
    if mapping[0] or not mapping[1]:
        return text
    return f"{mapping[1]}/{text[len(prefix):]}"


def _cached_artifact_path(
    root: Path, canonical: str, label: str, *, reject_symlinks: bool = False
) -> Path:
    if read_scope_active():
        key = (
            "physical_artifact_path",
            str(root),
            str(field_home(root)),
            canonical,
            label,
            reject_symlinks,
        )
        cached = read_cache_get(key)
        if cached is not None:
            return cached
        value = physical_artifact_path(
            root, canonical, label, reject_symlinks=reject_symlinks
        )
        read_cache_set(key, value)
        return value
    return physical_artifact_path(
        root, canonical, label, reject_symlinks=reject_symlinks
    )


def require_packet_artifact_paths(
    root: Path,
    packet: dict[str, Any],
    source: Path | None = None,
) -> None:
    wave = packet.get("wave")
    if isinstance(wave, bool) or not isinstance(wave, int) or wave < 1:
        die("packet wave must be a positive integer")
    child_id = require_child_id(packet.get("child_id"), "packet child_id")
    core_key: Any = None
    if read_scope_active():
        core_key = (
            "artifact_paths_core",
            str(root),
            str(field_home(root)),
            wave,
            child_id,
            str(packet.get("residual_path") or ""),
            str(packet.get("scratch_dir") or ""),
        )
        if read_cache_get(core_key):
            if source is None:
                return
            source_key = ("artifact_paths_source", core_key, str(source))
            if read_cache_get(source_key):
                return
        else:
            source_key = None
    else:
        source_key = None
    expected_packet = canonical_packet_rel(wave, child_id)
    expected_residual = canonical_residual_rel(wave, child_id)
    expected_scratch = canonical_scratch_rel(child_id)
    if packet.get("residual_path") != expected_residual:
        die(
            f"noncanonical residual_path for {child_id}: expected {expected_residual}"
        )
    if packet.get("scratch_dir") != expected_scratch:
        die(f"noncanonical scratch_dir for {child_id}: expected {expected_scratch}")
    if core_key is None or not read_cache_get(core_key):
        safe_relative_path(
            root,
            _cached_physical_field_rel(root, expected_residual),
            "packet residual_path",
            reject_symlinks=True,
        )
        safe_relative_path(
            root,
            _cached_physical_field_rel(root, expected_scratch),
            "packet scratch_dir",
            reject_symlinks=True,
        )
        if core_key is not None:
            read_cache_set(core_key, True)
    if source is not None:
        if source_key is None and core_key is not None:
            source_key = ("artifact_paths_source", core_key, str(source))
        if source_key is not None and read_cache_get(source_key):
            return
        expected = safe_relative_path(
            root,
            _cached_physical_field_rel(root, expected_packet),
            "canonical packet",
            reject_symlinks=True,
        )
        try:
            actual = source.resolve(strict=not field_is_file(source))
        except FileNotFoundError:
            die(f"missing packet {source}")
        if actual != expected:
            die(
                f"unregistered packet location {source}; expected {expected_packet}"
            )
        if source_key is not None:
            read_cache_set(source_key, True)


def require_registered_packet(
    root: Path,
    packet_arg: Any,
    *,
    order: dict[str, Any] | None = None,
    state: dict[str, Any] | None = None,
    expected_wave: int | None = None,
) -> dict[str, Any]:
    packet_path = safe_relative_path(
        root,
        physical_field_rel(root, str(packet_arg or "")),
        "--packet",
        must_exist=True,
    )
    packet = load_packet(packet_path)
    require_packet_artifact_paths(root, packet, packet_path)
    require_executable_packet_identity(packet)
    if expected_wave is not None and packet.get("wave") != int(expected_wave):
        die(
            f"packet wave {packet.get('wave')} does not match requested wave {expected_wave}"
        )
    if state is not None and packet.get("wave") != int(state.get("wave") or 1):
        die(
            f"stale packet wave {packet.get('wave')}; live wave is {state.get('wave')}"
        )
    if order is not None:
        if packet_has_identity(packet):
            if packet.get("order_id") != order.get("id"):
                die("stale packet order_id does not match live ORDER")
            if packet_is_stale(packet, order):
                bind = str(packet.get("order_bind") or "")
                if bind:
                    die(
                        f"stale packet order_bind {bind[:12]}…; "
                        f"live bind is {order_bind_digest(order)[:12]}… "
                        "(constraining ORDER fields changed)"
                    )
                die(
                    f"stale packet order_rev {packet.get('order_rev')}; "
                    f"live ORDER.rev is {order.get('rev')}"
                )
        elif packet_is_stale(packet, order):
            die(f"stale legacy packet {packet.get('child_id')}; run of next-wave")
    return packet


def spawn_is_blocked(
    state: dict[str, Any], force: bool = False, reason: str | None = None
) -> tuple[bool, str]:
    """`reason=None` keeps the pack-time override; `of spawn` passes its
    `--reason` so a forced spawn past a field residual is never silent."""
    if not state.get("spawn_blocked"):
        return False, ""
    if force and (reason is None or reason.strip()):
        return False, ""
    if force:
        return (
            True,
            "spawn forbidden after escalate_up; --force-spawn past a field "
            "residual requires --reason TEXT",
        )
    return (
        True,
        "spawn forbidden after escalate_up; patch the field and run next-wave before spawning",
    )


def packed_children(root: Path, wave: int) -> list[dict[str, Any]]:
    w = int(wave)
    cache_key: Any = None
    if read_scope_active():
        cache_key = ("packed_children", str(root), str(field_home(root)), w)
        cached = read_cache_get(cache_key)
        if cached is not None:
            return list(cached)
    pdir = wave_dir(w, root) / "packets"
    prefix = f"waves/{w:03d}/packets/"
    paths: dict[str, Path] = {}
    if pdir.is_dir():
        for path in packet_json_files(pdir):
            paths[path.name] = path
    home = field_home(root)
    for rel in wal_staged_items():
        if rel.startswith(prefix) and rel.endswith(".json"):
            name = rel.rsplit("/", 1)[-1]
            paths.setdefault(name, home / rel)
    packets: list[dict[str, Any]] = []
    for name in sorted(paths):
        path = paths[name]
        packet = load_packet(path)
        if "wave" not in packet and not packet_has_identity(packet):
            packet["wave"] = w
        require_packet_artifact_paths(root, packet, path)
        if packet.get("wave") != w:
            die(
                f"packet {packet.get('child_id')} claims wave {packet.get('wave')} "
                f"inside wave {wave}"
            )
        packets.append(packet)
    if cache_key is not None:
        read_cache_set(cache_key, tuple(packets))
    return packets


class OwnsPathCoverage:
    """Pack ``--owns-path`` vs ``--slice`` named paths. Advisory; pack still writes.

    Complements collect-time zero-write refuse (``OwnedWrite`` / #251 / #252).
    This is pack-time: incomplete write set vs slice deliverables.

    With a ``root`` only a path-shaped token counts (#364): a file
    extension, or the path or its parent directory exists. Prose
    (``a/b/c``, ``and/or``) is not a write target. Read-only context is
    skipped too: ``docs/plans/``, ORDER ``plan_source`` pins,
    ``pinned_contracts`` (``--pin-contract``) and ``spec_ref``.
    """

    EMPTY_KIND = "owns_path_empty"
    KIND = "owns_path_incomplete"
    FIX = (
        "of unpack --child-id <id> then of pack --owns-path PATH "
        "(repeatable) covering every path --slice names"
    )
    _SKIP_PREFIXES = (".orderfield/",)
    # Slash-containing repo-relative tokens. URLs fail the lookbehind.
    _TOKEN_RE = re.compile(
        r"(?<![:/\w.])(?:\./)?((?:[A-Za-z_][\w.-]*/)+[A-Za-z_][\w.-]*)"
    )
    _EXT_RE = re.compile(r"[^/.]\.[A-Za-z][A-Za-z0-9]{0,9}$")

    @staticmethod
    def slice_paths(
        text: str, root: Path | None = None, order: dict[str, Any] | None = None
    ) -> list[str]:
        """Slash tokens in ``text``; with ``root``, path-shaped write targets only."""
        context = OwnsPathCoverage.context_paths(order) if root is not None else []
        seen: set[str] = set()
        out: list[str] = []
        for match in OwnsPathCoverage._TOKEN_RE.finditer(str(text or "")):
            path = posix_owns_path(match.group(1).rstrip(".,;:)]}\"'"))
            if not path or path in seen or "/" not in path:
                continue
            if path.startswith(OwnsPathCoverage._SKIP_PREFIXES):
                continue
            seen.add(path)
            if root is not None and (
                any(path == c or path.startswith(c.rstrip("/") + "/") for c in context)
                or not OwnsPathCoverage.path_shaped(root, path)
            ):
                continue
            out.append(path)
        return out

    @staticmethod
    def path_shaped(root: Path, path: str) -> bool:
        """A file extension, or the path or its parent directory exists."""
        if OwnsPathCoverage._EXT_RE.search(path):
            return True
        target = Path(root) / path
        return os.path.lexists(target) or target.parent.is_dir()

    @staticmethod
    def context_paths(order: dict[str, Any] | None) -> list[str]:
        """Read-only context a slice cites: plan docs, plan_source pins,
        pinned contracts, the SPEC."""
        from of.regime import PlanDocSync, PlanIngress

        out = list(PlanDocSync.PLAN_DIR_CUES)
        order = order if isinstance(order, dict) else {}
        for item in order.get("constraints") or []:
            pin = PlanIngress.SOURCE_PIN_RE.search(str(item or ""))
            if pin:
                out.append(posix_owns_path(pin.group(1)))
        for item in order.get("pinned_contracts") or []:
            out.append(posix_owns_path(str(item)))
        if order.get("spec_ref"):
            out.append(posix_owns_path(str(order["spec_ref"])))
        return [c for c in out if c]

    @staticmethod
    def uncovered(
        slice_text: str,
        owns: list[str],
        root: Path | None = None,
        order: dict[str, Any] | None = None,
    ) -> list[str]:
        owned = [posix_owns_path(item) for item in owns if str(item).strip()]
        return [
            named
            for named in OwnsPathCoverage.slice_paths(slice_text, root, order)
            if not any(owns_paths_overlap(named, mine) for mine in owned)
        ]

    @staticmethod
    def notes(
        *,
        role: str,
        slice_text: str,
        owns: list[str],
        root: Path | None = None,
        order: dict[str, Any] | None = None,
    ) -> list[tuple[str, str]]:
        owned = [posix_owns_path(item) for item in owns if str(item).strip()]
        named = OwnsPathCoverage.slice_paths(slice_text, root, order)
        if str(role or "") == "implementer" and not owned:
            extra = f" slice names {', '.join(named[:6])}." if named else ""
            return [
                (
                    OwnsPathCoverage.EMPTY_KIND,
                    "implementer pack has empty --owns-path "
                    f"({OwnsPathCoverage.EMPTY_KIND}); "
                    "child may escalate or touch zero product files."
                    f"{extra} {OwnsPathCoverage.FIX}.",
                )
            ]
        if not owned:
            return []
        missing = OwnsPathCoverage.uncovered(slice_text, owned, root, order)
        if not missing:
            return []
        who = ", ".join(missing[:8])
        return [
            (
                OwnsPathCoverage.KIND,
                f"--owns-path does not cover slice path {who} "
                f"({OwnsPathCoverage.KIND}); "
                "child may escalate or leave tests/components unowned. "
                f"{OwnsPathCoverage.FIX}.",
            )
        ]


class ReviewScope:
    """Wave-end verifier+adversary inherit this wave's owns-path / published set.

    Band 1-4: full residual. Bands 5-10 / 10-50: scoped. Unset band infers
    from this-wave implementer count (N<=4 full, N>4 scoped). Reads
    ``ORDER.agent_band.band`` when present. Reviewers do not stamp
    ``owns_paths`` (write-set). Reuses OwnsPathCoverage.slice_paths.
    No new verb. Not a supervisor. SoL-Pi groups-of-four is strata only.
    """

    KIND = "review_scope"
    REVIEW_ROLES = ("adversary", "verifier")
    MODE_FULL = "full"
    MODE_SCOPED = "scoped"
    BANDS_FULL = frozenset({"1-4"})
    BANDS_SCOPED = frozenset({"5-10", "10-50"})
    STRATUM = 4
    FULL_MARK = "full wave residual"
    SCOPE_PREFIX = "scope:"
    FOCUS_ARTIFACTS = "artifacts"
    FOCUS_COLLISIONS = "collisions"
    _PUBLICATION = re.compile(
        r"\.orderfield/waves/[0-9]{3,}/residuals/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.json"
    )
    FIX = (
        "pack inherits this wave's owns-path / published set; "
        "do not cite prior-wave paths"
    )

    @staticmethod
    def band_of(order: dict[str, Any] | None) -> str | None:
        raw = (order or {}).get("agent_band")
        if not isinstance(raw, dict):
            return None
        band = str(raw.get("band") or "").strip()
        if band in ReviewScope.BANDS_FULL or band in ReviewScope.BANDS_SCOPED:
            return band
        return None

    @staticmethod
    def mode_for(band: str | None, n: int) -> str:
        if band in ReviewScope.BANDS_FULL:
            return ReviewScope.MODE_FULL
        if band in ReviewScope.BANDS_SCOPED:
            return ReviewScope.MODE_SCOPED
        return ReviewScope.MODE_SCOPED if int(n) > 4 else ReviewScope.MODE_FULL

    @staticmethod
    def strata(child_ids: list[str], size: int = STRATUM) -> list[list[str]]:
        ids = [str(cid).strip() for cid in child_ids if str(cid).strip()]
        width = max(1, int(size))
        return [ids[i : i + width] for i in range(0, len(ids), width)]

    @staticmethod
    def wave_set(
        root: Path,
        wave: int,
        packets: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        rows = (
            packets
            if packets is not None
            else packed_children(root, int(wave))
        )
        paths: list[str] = []
        published: list[str] = []
        ids: list[str] = []
        seen_paths: set[str] = set()
        seen_pub: set[str] = set()
        for packet in rows:
            role = str(packet.get("role") or "")
            if role in ReviewScope.REVIEW_ROLES:
                continue
            cid = str(packet.get("child_id") or "").strip()
            if cid:
                ids.append(cid)
            for owned in packet_owns_paths(packet):
                if owned not in seen_paths:
                    seen_paths.add(owned)
                    paths.append(owned)
            rel = posix_owns_path(str(packet.get("residual_path") or ""))
            if rel and rel not in seen_pub and packet_residual_file(root, packet):
                seen_pub.add(rel)
                published.append(rel)
        return {
            "ids": ids,
            "paths": paths,
            "published": published,
            "n": len(ids),
        }

    @staticmethod
    def stale_witness_paths(
        root: Path, wave: int, role: str
    ) -> tuple[list[str], list[str]]:
        """Prior-wave same-role stale witness cites to re-cover this wave."""
        from of.cli.spec_cmd import ReviewWitness

        paths: list[str] = []
        published: list[str] = []
        seen: set[str] = set()
        try:
            doc = ReviewWitness.document(root)
        except SystemExit:
            return paths, published
        for row in doc.get("witness") or []:
            if not isinstance(row, dict):
                continue
            if row.get("reason") or not row.get("stale"):
                continue
            if int(row.get("wave") or 0) >= int(wave):
                continue
            if str(row.get("role") or "") != str(role):
                continue
            stale = row.get("stale_paths")
            if not isinstance(stale, list):
                stale = [
                    cite.get("path")
                    for cite in row.get("paths") or []
                    if isinstance(cite, dict)
                ]
            for raw in stale:
                rel = posix_owns_path(str(raw or ""))
                if not rel or rel in seen:
                    continue
                seen.add(rel)
                if ReviewScope._PUBLICATION.fullmatch(rel):
                    published.append(rel)
                else:
                    paths.append(rel)
        return paths, published

    @staticmethod
    def inherit(
        root: Path,
        order: dict[str, Any],
        wave: int,
        role: str,
        live: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        wave_set = ReviewScope.wave_set(root, int(wave), live)
        band = ReviewScope.band_of(order)
        mode = ReviewScope.mode_for(band, int(wave_set["n"]))
        focus = (
            ReviewScope.FOCUS_COLLISIONS
            if str(role) == "adversary"
            else ReviewScope.FOCUS_ARTIFACTS
        )
        paths = list(wave_set["paths"])
        published = list(wave_set["published"])
        stale_paths, stale_published = ReviewScope.stale_witness_paths(
            root, int(wave), str(role)
        )
        for path in stale_paths:
            if path not in paths:
                paths.append(path)
        for path in stale_published:
            if path not in published:
                published.append(path)
        scope: dict[str, Any] = {
            "mode": mode,
            "paths": paths,
            "published": published,
            "role_focus": focus,
        }
        if band:
            scope["band"] = band
        if mode == ReviewScope.MODE_SCOPED and str(role) == "adversary":
            groups = ReviewScope.strata(list(wave_set["ids"]))
            if groups:
                scope["strata"] = groups
        return scope

    @staticmethod
    def allowed_paths(scope: dict[str, Any]) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for raw in list(scope.get("paths") or []) + list(scope.get("published") or []):
            path = posix_owns_path(str(raw))
            if path and path not in seen:
                seen.add(path)
                out.append(path)
        return out

    @staticmethod
    def publication_paths(root: Path, scope: dict[str, Any]) -> dict[str, str]:
        """Resolve the reviewer's published inputs exactly as collect does."""
        sources = {}
        for rel in scope.get("published") or []:
            if not ReviewScope._PUBLICATION.fullmatch(rel):
                sources[rel] = rel
                continue
            path = published_residual_file(root, rel)
            sources[rel] = (
                path.relative_to(root.resolve()).as_posix() if path
                else physical_field_rel(root, rel)
            )
        return sources

    @staticmethod
    def apply_slice(slice_text: str, role: str, scope: dict[str, Any]) -> str:
        text = " ".join(str(slice_text or "").split())
        mode = str(scope.get("mode") or ReviewScope.MODE_FULL)
        if mode == ReviewScope.MODE_FULL:
            if ReviewScope.FULL_MARK not in text.casefold():
                text = f"{text} {ReviewScope.FULL_MARK}".strip()
            return text
        cited = OwnsPathCoverage.slice_paths(text)
        missing = [
            path
            for path in (scope.get("paths") or [])
            if not any(owns_paths_overlap(str(path), named) for named in cited)
        ]
        bits: list[str] = []
        if missing:
            bits.append(ReviewScope.SCOPE_PREFIX + " " + " ".join(missing))
        if str(role) == "adversary":
            if "collisions" not in text.casefold():
                bits.append("collisions and shared boundaries")
            groups = scope.get("strata") or []
            if groups and "strata:" not in text.casefold():
                bits.append(
                    "strata: "
                    + "; ".join(",".join(str(cid) for cid in group) for group in groups)
                )
        elif "this wave only" not in text.casefold():
            bits.append("published artifacts this wave only")
        if bits:
            text = f"{text} {' '.join(bits)}".strip()
        return text

    @staticmethod
    def notes(
        *, role: str, slice_text: str, scope: dict[str, Any]
    ) -> list[tuple[str, str]]:
        if str(role or "") not in ReviewScope.REVIEW_ROLES:
            return []
        if str(scope.get("mode") or "") != ReviewScope.MODE_SCOPED:
            return []
        allowed = ReviewScope.allowed_paths(scope)
        leak = [
            named
            for named in OwnsPathCoverage.slice_paths(slice_text)
            if not any(owns_paths_overlap(named, mine) for mine in allowed)
        ]
        if not leak:
            return []
        who = ", ".join(leak[:8])
        return [
            (
                ReviewScope.KIND,
                f"review slice cites {who} outside this wave owns-path / "
                f"published set ({ReviewScope.KIND}); {ReviewScope.FIX}.",
            )
        ]

    @staticmethod
    def note(scope: dict[str, Any]) -> str:
        mode = str(scope.get("mode") or ReviewScope.MODE_FULL)
        band = str(scope.get("band") or "").strip()
        band_bit = f" band={band}" if band else ""
        if mode == ReviewScope.MODE_FULL:
            return (
                f"review_scope=full{band_bit} "
                "(this wave residual; not a write-set)"
            )
        n_paths = len(scope.get("paths") or [])
        n_pub = len(scope.get("published") or [])
        return (
            f"review_scope=scoped{band_bit} paths={n_paths} "
            f"published={n_pub} (this wave only; not a write-set)"
        )

    @staticmethod
    def prompt_block(role: str, scope: dict[str, Any]) -> str:
        mode = str(scope.get("mode") or ReviewScope.MODE_FULL)
        paths = ", ".join(str(p) for p in (scope.get("paths") or [])) or "(none)"
        published = (
            ", ".join(str(p) for p in (scope.get("published") or [])) or "(none)"
        )
        if mode == ReviewScope.MODE_FULL:
            return (
                "\n## Review scope — full\n\n"
                "Band 1-4 (or N<=4 when band unset). Review this wave's "
                "residual in full. Do not drop adversary or verifier. "
                "It is not a supervisor. Do not review whole-field history. "
                f"Cite set: {paths}. Published: {published}.\n"
            )
        if str(role) == "adversary":
            focus = (
                "Adversary: stratified on cross-slice collisions and shared "
                "boundaries (not whole field history). Groups of ~4."
            )
        else:
            focus = (
                "Verifier: published artifacts / owns-path of this wave only. "
                "Read bytes (OwnedWrite), not implementer prose."
            )
        extra = ""
        groups = scope.get("strata") or []
        if groups:
            extra = " Strata: " + "; ".join(
                ",".join(str(cid) for cid in group) for group in groups
            ) + "."
        return (
            "\n## Review scope — scoped\n\n"
            f"{focus} Paths: {paths}. Published: {published}.{extra} "
            "Do not review prior waves. Do not drop this role.\n"
        )


class SharedWorktree:
    """Two implementers share one HEAD/index unless recorded worktrees isolate them.

    ``--owns-path`` is a file write-set. A git worktree has one HEAD and one
    index. A second unsheltered implementer is refused. ``of pack --force``
    is the operator override.
    """

    KIND = "shared_worktree"
    FIX = (
        "of worktree add --child-id <id> for each implementer, "
        "or run them in series"
    )

    @staticmethod
    def recorded_ids(root: Path) -> set[str]:
        trees = load_worktrees(root).get("trees") or {}
        return {str(cid).strip() for cid in trees if str(cid).strip()}

    @staticmethod
    def missing_ids(root: Path, child_ids: list[str]) -> list[str]:
        recorded = SharedWorktree.recorded_ids(root)
        seen: set[str] = set()
        out: list[str] = []
        for cid in child_ids:
            name = str(cid or "").strip() or "?"
            if name in seen:
                continue
            seen.add(name)
            if name not in recorded:
                out.append(name)
        return out

    @staticmethod
    def note(missing: list[str]) -> str:
        who = ", ".join(missing) if missing else "?"
        return (
            "two implementers share one git HEAD/index; "
            "disjoint --owns-path is not enough. "
            f"no worktree recorded for {who}. "
            f"{SharedWorktree.FIX}."
        )

    @staticmethod
    def unsheltered(
        root: Path, child_id: str, implementers: list[dict[str, Any]]
    ) -> list[str]:
        """Child ids that lack a recorded worktree when a second implementer packs.

        Empty means first implementer, or every named implementer already has
        ``of worktree add``. A nonempty result refuses the pack unless --force.
        """
        if not implementers:
            return []
        ids = [str(p.get("child_id") or "?") for p in implementers]
        ids.append(str(child_id or "?"))
        return SharedWorktree.missing_ids(root, ids)


def posix_owns_path(text: str) -> str:
    return str(text).replace("\\", "/").strip().rstrip("/")


def case_insensitive_host() -> bool:
    """Hosts whose default filesystem folds path case (Darwin / Windows).

    Fail closed for conflict detection (#459): a case-folded collision may
    over-refuse on a case-sensitive APFS volume, but never silently shares a
    path between two owned spellings on a case-insensitive host.
    """
    return sys.platform == "darwin" or os.name == "nt"


def owns_paths_overlap(left: str, right: str) -> bool:
    a = posix_owns_path(left)
    b = posix_owns_path(right)
    if not a or not b:
        return False
    if case_insensitive_host():
        a = a.casefold()
        b = b.casefold()
    if a == b:
        return True
    return a.startswith(b + "/") or b.startswith(a + "/")


def packet_owns_paths(packet: dict[str, Any]) -> list[str]:
    raw = packet.get("owns_paths") or []
    if not isinstance(raw, list):
        return []
    return [posix_owns_path(item) for item in raw if str(item).strip()]


def require_owns_paths(root: Path, raw: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    fold = case_insensitive_host()
    for item in raw:
        text = posix_owns_path(item)
        safe_relative_path(root, text, "--owns-path", reject_symlinks=True)
        key = text.casefold() if fold else text
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def copy_workspace_with_owns(
    workspace: dict[str, Any], owns: list[str]
) -> dict[str, Any]:
    writable = list(workspace.get(PROTOCOL_WRITABLE_KEY) or [])
    for path in owns:
        if path not in writable:
            writable.append(path)
    return {
        "readable": list(workspace.get("readable") or []),
        PROTOCOL_WRITABLE_KEY: writable,
        "forbidden": list(workspace.get("forbidden") or []),
    }


def cross_field_owns_path_conflict(
    root: Path, owns: list[str]
) -> tuple[str, str, str] | None:
    """Overlap against in-flight packets in *other* open sibling fields."""
    from of.field import (
        clear_field_home,
        field_home,
        field_is_open,
        list_field_homes,
        load_state,
        set_field_home,
    )

    if not owns:
        return None
    current = field_home(root)
    saved = current
    hit: tuple[str, str, str] | None = None
    try:
        for fid, home, order in list_field_homes(root):
            if home.resolve() == current.resolve():
                continue
            if not field_is_open(order):
                continue
            set_field_home(home)
            state = load_state(root)
            wave = int(state.get("wave") or 1)
            live = in_flight_children(root, wave)
            conflict = same_wave_owns_path_conflict(live, "", owns)
            if conflict:
                other, mine, theirs = conflict
                hit = (fid, mine, f"{other}:{theirs}")
                break
    finally:
        if saved is not None:
            set_field_home(saved)
        else:
            clear_field_home()
    return hit


def same_wave_owns_path_conflict(
    packets: list[dict[str, Any]], child_id: str, owns: list[str]
) -> tuple[str, str, str] | None:
    for packet in packets:
        other = str(packet.get("child_id") or "?")
        if other == child_id:
            continue
        for theirs in packet_owns_paths(packet):
            for mine in owns:
                if owns_paths_overlap(mine, theirs):
                    return other, mine, theirs
    return None


def prior_wave_path_owners(
    root: Path, wave: int, owns: list[str]
) -> list[tuple[str, int, str]]:
    """Prior-wave packets whose owns_paths overlap ``owns``.

    Derived from packet files, never from a stored index: an index can be
    missing after a clone, an upgrade, or a manual wave edit.
    """
    hits: list[tuple[str, int, str]] = []
    seen: set[tuple[str, int, str]] = set()
    for prior in wave_numbers(root):
        if prior >= int(wave):
            continue
        for packet in packed_children(root, prior):
            child_id = str(packet.get("child_id") or "?")
            for theirs in packet_owns_paths(packet):
                if not any(owns_paths_overlap(mine, theirs) for mine in owns):
                    continue
                key = (child_id, prior, theirs)
                if key not in seen:
                    seen.add(key)
                    hits.append(key)
    return hits


def collapse_evidence(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


class ResidualQuality:
    """Residuals are structured close-outs. Collect/integrate refuse chat dumps."""

    EVIDENCE_MAX_CHARS = 4000
    EVIDENCE_MAX_LINES = 40
    NOTES_MAX_CHARS = 2000
    NOTES_MAX_LINES = 24
    TURN_RE = re.compile(
        r"(?im)^(?:#{1,6}\s*)?(?:\*\*)?(human|user|assistant|chatgpt|system)"
        r"(?:\*\*)?\s*:"
    )
    STRUCTURE_RE = re.compile(
        r"(?:"
        r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+"
        r"|\b(?=[0-9a-f]*[0-9])[0-9a-f]{8,40}\b"
        r"|\b\d+\s+(?:files?|lines?|tests?|paths?|symbols?)\b"
        r")",
        re.I,
    )
    RECOVERY = (
        "Recovery: append a trim note to scratch/<child>/notes.md "
        "and re-spawn the same packet"
    )

    @staticmethod
    def looks_structured(text: str) -> bool:
        return bool(ResidualQuality.STRUCTURE_RE.search(text))

    @staticmethod
    def dump_errors(
        text: str,
        *,
        label: str,
        max_chars: int,
        max_lines: int,
    ) -> list[str]:
        raw = str(text or "")
        if not raw:
            return []
        errs: list[str] = []
        nchars = len(raw)
        nlines = len(raw.splitlines())
        turns = len(ResidualQuality.TURN_RE.findall(raw))
        # Byte cap only when shape is ambiguous: not a transcript, and not
        # honest structured evidence (counts / paths / shas). TURN_RE and
        # the line cap stay the dump detectors.
        if (
            nchars > max_chars
            and turns < 2
            and not ResidualQuality.looks_structured(raw)
        ):
            errs.append(
                f"{label} is {nchars} chars; refuse chat dumps "
                f"(max {max_chars}). {ResidualQuality.RECOVERY}"
            )
        if nlines > max_lines:
            errs.append(
                f"{label} is {nlines} lines; refuse chat dumps "
                f"(max {max_lines}). {ResidualQuality.RECOVERY}"
            )
        if turns >= 2:
            errs.append(
                f"{label} looks like a chat dump; write a structured residual"
            )
        return errs

    @staticmethod
    def errors(res: Any) -> list[str]:
        if not isinstance(res, dict):
            return []
        rem = res.get("residual") if isinstance(res.get("residual"), dict) else {}
        errs = ResidualQuality.dump_errors(
            str(rem.get("evidence") or ""),
            label="residual.evidence",
            max_chars=ResidualQuality.EVIDENCE_MAX_CHARS,
            max_lines=ResidualQuality.EVIDENCE_MAX_LINES,
        )
        patch = rem.get("proposed_patch")
        if isinstance(patch, dict) and patch.get("notes") is not None:
            errs.extend(
                ResidualQuality.dump_errors(
                    str(patch.get("notes") or ""),
                    label="residual.proposed_patch.notes",
                    max_chars=ResidualQuality.NOTES_MAX_CHARS,
                    max_lines=ResidualQuality.NOTES_MAX_LINES,
                )
            )
        return errs


class CloseEvidence:
    """Done residual close evidence: artifact SHA + rollback command.

    Reuses ``residual.evidence`` (string) and ``result_ref``. Explorer /
    adversary / verifier without ``owns_paths`` still hash ``result_ref``
    (scratch notes are fine). Implementer / nonempty ``owns_paths`` must
    hash owned product bytes or a named published artifact — never
    ``.orderfield/work/scratch/``. Rollback is a verb command, not a
    filename caption. Not a new schema key. Not ``of prove``. Not
    ``of close`` / ``CLOSE.json``. #284 ``EvidenceReceipt`` cites the
    same evidence string; it does not replace this gate.
    """

    SCRATCH_PREFIX = ".orderfield/work/scratch/"
    SHA_RE = re.compile(
        r"(?:artifact_sha|sha256)\s*[:=]\s*([0-9a-f]{64})\b",
        re.I,
    )
    ARTIFACT_SHA_RE = re.compile(
        r"\bartifact_sha\s*[:=]\s*([0-9a-f]{64})\b",
        re.I,
    )
    ROLLBACK_RE = re.compile(r"(?im)^rollback:\s*(\S.*)$")
    COMMAND_RE = re.compile(
        r"(?:"
        r"\b(?:git|rm|mv|cp|of|python|python3|make|cargo|npm|pnpm)\b"
        r"|[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+"
        r")",
        re.I,
    )
    CAPTIONS = frozenset(
        {
            "revert",
            "undo",
            "n/a",
            "none",
            "rollback",
            "we can revert",
            "revert the change",
            "undo the change",
            "as needed",
            "see above",
            "later",
            "ok",
        }
    )

    @staticmethod
    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    @staticmethod
    def parse_sha(evidence: str) -> str | None:
        text = str(evidence or "")
        explicit = CloseEvidence.ARTIFACT_SHA_RE.search(text)
        if explicit:
            return explicit.group(1).lower()
        match = CloseEvidence.SHA_RE.search(text)
        return match.group(1).lower() if match else None

    @staticmethod
    def all_shas(evidence: str) -> list[str]:
        text = str(evidence or "")
        explicit = [h.lower() for h in CloseEvidence.ARTIFACT_SHA_RE.findall(text)]
        if explicit:
            return explicit
        return [h.lower() for h in CloseEvidence.SHA_RE.findall(text)]

    @staticmethod
    def parse_rollback(evidence: str) -> str | None:
        match = CloseEvidence.ROLLBACK_RE.search(str(evidence or ""))
        if not match:
            return None
        return match.group(1).strip()

    @staticmethod
    def is_scratch_rel(rel: str) -> bool:
        return posix_owns_path(rel).startswith(CloseEvidence.SCRATCH_PREFIX)

    @staticmethod
    def is_scratch_path(root: Path, path: Path) -> bool:
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return False
        return CloseEvidence.is_scratch_rel(rel)

    @staticmethod
    def product_required(res: Any, packet: Any) -> bool:
        return OwnedWrite.applies(res, packet)

    @staticmethod
    def _resolve_result_file(
        res: Any, root: Path, packet: Any = None
    ) -> Path | None:
        result_ref = res.get("result_ref") if isinstance(res, dict) else None
        if not result_ref:
            return None
        try:
            path = resolve_result_ref(root, packet, result_ref, must_exist=False)
        except SystemExit:
            return None
        return path if path.is_file() else None

    @staticmethod
    def proof_candidates(
        res: Any, root: Path, packet: Any = None
    ) -> list[Path]:
        """Product / published files whose digest may satisfy artifact_sha."""
        seen: set[Path] = set()
        out: list[Path] = []

        def add(path: Path) -> None:
            try:
                key = path.resolve()
            except OSError:
                key = path
            if key in seen or not path.is_file():
                return
            if CloseEvidence.is_scratch_path(root, path):
                return
            seen.add(key)
            out.append(path)

        result_file = CloseEvidence._resolve_result_file(res, root, packet)
        if result_file is not None:
            add(result_file)
        if isinstance(packet, dict):
            for write in OwnedWrite.writes(root, packet):
                add(Path(write))
        return out

    @staticmethod
    def proof_file(res: Any, root: Path, packet: Any = None) -> Path | None:
        """File whose bytes artifact_sha must match.

        Explorer without owns-path: ``result_ref`` (scratch OK).
        Implementer / owns-path: published ``result_ref`` or a changed
        owned product file. Never scratch when product is required.
        """
        result_file = CloseEvidence._resolve_result_file(res, root, packet)
        if not CloseEvidence.product_required(res, packet):
            return result_file
        candidates = CloseEvidence.proof_candidates(res, root, packet)
        return candidates[0] if candidates else None

    @staticmethod
    def attach(
        evidence: str,
        artifact: Path,
        *,
        rollback: str | None = None,
    ) -> str:
        digest = CloseEvidence.digest(artifact)
        cmd = rollback or f"git checkout -- {artifact.as_posix()}"
        lines = [f"artifact_sha: {digest}", f"rollback: {cmd}"]
        body = str(evidence or "").rstrip()
        if body:
            return body + "\n" + "\n".join(lines)
        return "\n".join(lines)

    @staticmethod
    def strip_stamps(evidence: str) -> str:
        lines: list[str] = []
        for line in str(evidence or "").splitlines():
            if CloseEvidence.SHA_RE.search(line):
                continue
            if CloseEvidence.ROLLBACK_RE.match(line):
                continue
            lines.append(line)
        return "\n".join(lines).rstrip()

    @staticmethod
    def stamp(
        residual: dict[str, Any],
        artifact: Path,
        *,
        rollback: str | None = None,
    ) -> None:
        rem = residual.setdefault("residual", {})
        rem["evidence"] = CloseEvidence.attach(
            CloseEvidence.strip_stamps(str(rem.get("evidence") or "")),
            artifact,
            rollback=rollback,
        )

    @staticmethod
    def stamp_proof(
        residual: dict[str, Any],
        packet: dict[str, Any],
        root: Path,
        *,
        rollback: str | None = None,
    ) -> Path | None:
        """Fixture helper: stamp SHA of the packet's proof file."""
        proof = CloseEvidence.proof_file(residual, root, packet)
        if proof is None:
            return None
        try:
            rel = proof.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = proof.name
        CloseEvidence.stamp(
            residual,
            proof,
            rollback=rollback or f"git checkout -- {rel}",
        )
        return proof

    @staticmethod
    def field_label(res: Any, root: Path) -> str:
        order_id = ""
        if isinstance(res, dict):
            order_id = str(res.get("order_id") or "")
        if not order_id:
            try:
                from of.field import load_order

                order_id = str((load_order(root) or {}).get("id") or "")
            except Exception:
                order_id = ""
        return order_id or "(unknown-field)"

    @staticmethod
    def rollback_required(res: Any, packet: Any = None) -> bool:
        """Implementer / owns-path must name rollback. Read-only explorers may omit."""
        if CloseEvidence.product_required(res, packet):
            return True
        role = ""
        if isinstance(packet, dict):
            role = str(packet.get("role") or "")
        if role in {"explorer", "adversary", "verifier"}:
            return False
        return True

    @staticmethod
    def format_error(field: str, rule: str, detail: str) -> str:
        return f"field={field} rule=CloseEvidence.{rule}: {detail}"

    @staticmethod
    def errors(res: Any, root: Path, packet: Any = None) -> list[str]:
        if not isinstance(res, dict) or res.get("status") != "done":
            return []
        rem = res.get("residual") if isinstance(res.get("residual"), dict) else {}
        evidence = str(rem.get("evidence") or "")
        errs: list[str] = []
        field = CloseEvidence.field_label(res, root)
        result_ref = res.get("result_ref")
        result_path: Path | None = None
        if result_ref:
            try:
                path = resolve_result_ref(root, packet, result_ref, must_exist=False)
                if path.is_file():
                    result_path = path
                elif path.exists():
                    errs.append(
                        CloseEvidence.format_error(
                            field,
                            "result_ref",
                            "done result_ref must be a file for close evidence",
                        )
                    )
            except SystemExit:
                pass
        got = CloseEvidence.parse_sha(evidence)
        if CloseEvidence.product_required(res, packet):
            candidates = CloseEvidence.proof_candidates(res, root, packet)
            if not candidates:
                errs.append(
                    CloseEvidence.format_error(
                        field,
                        "artifact_sha",
                        "artifact_sha must hash owned product "
                        "or published artifact, not scratch",
                    )
                )
            elif not got:
                errs.append(
                    CloseEvidence.format_error(
                        field,
                        "artifact_sha",
                        "requires artifact_sha (sha256 of owned product)",
                    )
                )
            else:
                wants = {CloseEvidence.digest(path) for path in candidates}
                if got not in wants:
                    for alt in CloseEvidence.all_shas(evidence):
                        if alt in wants:
                            got = alt
                            break
                if got not in wants:
                    errs.append(
                        CloseEvidence.format_error(
                            field,
                            "artifact_sha",
                            "artifact sha does not match owned product",
                        )
                    )
        elif result_path is not None:
            want = CloseEvidence.digest(result_path)
            if not got:
                errs.append(
                    CloseEvidence.format_error(
                        field,
                        "artifact_sha",
                        "requires artifact_sha (sha256 of result_ref)",
                    )
                )
            else:
                if got != want:
                    for alt in CloseEvidence.all_shas(evidence):
                        if alt == want:
                            got = alt
                            break
                if got != want:
                    errs.append(
                        CloseEvidence.format_error(
                            field,
                            "artifact_sha",
                            "artifact sha does not match result_ref",
                        )
                    )
        elif not got:
            errs.append(
                CloseEvidence.format_error(
                    field,
                    "artifact_sha",
                    "requires artifact_sha (sha256 of result_ref)",
                )
            )
        rollback = CloseEvidence.parse_rollback(evidence)
        if not rollback:
            if CloseEvidence.rollback_required(res, packet):
                errs.append(
                    CloseEvidence.format_error(
                        field,
                        "rollback",
                        "requires rollback: <command>",
                    )
                )
        else:
            collapsed = collapse_evidence(rollback)
            if (
                collapsed in CloseEvidence.CAPTIONS
                or not CloseEvidence.COMMAND_RE.search(rollback)
            ):
                errs.append(
                    CloseEvidence.format_error(
                        field,
                        "rollback",
                        "rollback is a caption; name a command",
                    )
                )
        return errs


class OwnedWrite:
    """Implementer / owns-path done residual must write owned files.

    Content change vs the spawn ``owned_sha`` (else pack/handoff scope)
    baseline. Never mtime. Digests ignore blank lines and trailing
    whitespace (not indentation), so a touch or one ``\\n`` is not a
    write; a new whitespace-only file is not either.
    Empty targets + implementer is ``owned_write_missing`` (not skip).
    Explorer / adversary / verifier without ``owns_paths`` skip. Not
    ``of prove``. Not a supervisor.
    """

    KIND = "owned_write_missing"
    DIGEST_KEY = "owned_sha"
    EMPTY = hashlib.sha256(b"").hexdigest()
    SUCCESS = frozenset({"done"})
    SKIP_DIR_NAMES = frozenset(
        {
            ".git",
            ".orderfield",
            "__pycache__",
            ".mypy_cache",
            "node_modules",
            ".venv",
            "venv",
        }
    )

    @staticmethod
    def applies(res: Any, packet: dict[str, Any]) -> bool:
        if not isinstance(res, dict) or not isinstance(packet, dict):
            return False
        if str(res.get("status") or "") not in OwnedWrite.SUCCESS:
            return False
        role = str(packet.get("role") or "")
        return role == "implementer" or bool(packet_owns_paths(packet))

    @staticmethod
    def digest(path: Path) -> str:
        """sha256 of the nonblank lines, trailing whitespace stripped.

        Indentation stays: it is semantic in Python and YAML.
        """
        lines = (line.rstrip() for line in path.read_bytes().splitlines())
        return hashlib.sha256(b"\n".join(x for x in lines if x)).hexdigest()

    @staticmethod
    def bases(root: Path, packet: dict[str, Any]) -> list[Path]:
        """The one checkout this child writes: ``ScopeWrite.checkout``.

        A product write in the field checkout is not the work of a child
        that has a recorded worktree."""
        tree = ScopeWrite.checkout(root, packet)
        return [root if tree == root.resolve() else tree]

    @staticmethod
    def targets(root: Path, packet: dict[str, Any]) -> list[Path]:
        owns = packet_owns_paths(packet)
        bases = OwnedWrite.bases(root, packet)
        if owns:
            return [base / rel for base in bases for rel in owns]
        return [base for base in bases if base.resolve() != root.resolve()]

    @staticmethod
    def _skip(path: Path) -> bool:
        return any(part in OwnedWrite.SKIP_DIR_NAMES for part in path.parts)

    @staticmethod
    def rel_key(root: Path, path: Path) -> str:
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return str(path.resolve())

    @staticmethod
    def _iter_files(path: Path) -> list[Path]:
        if not path.exists() or path.is_symlink() or OwnedWrite._skip(path):
            return []
        if path.is_file():
            return [path]
        if not path.is_dir():
            return []
        hits: list[Path] = []
        try:
            children = path.rglob("*")
        except OSError:
            return []
        for child in children:
            if child.is_symlink() or not child.is_file() or OwnedWrite._skip(child):
                continue
            hits.append(child)
        return hits

    @staticmethod
    def snapshot(root: Path, packet: dict[str, Any]) -> dict[str, str]:
        """sha256 of existing owned files before the child runs."""
        out: dict[str, str] = {}
        for target in OwnedWrite.targets(root, packet):
            for path in OwnedWrite._iter_files(target):
                try:
                    out[OwnedWrite.rel_key(root, path)] = OwnedWrite.digest(path)
                except OSError:
                    continue
        return out

    @staticmethod
    def baseline(root: Path, packet: dict[str, Any]) -> dict[str, str]:
        """Spawn ``owned_sha``, else the pack/handoff scope record, else {}.

        {} (a packet packed before baselines existed) means every owned
        file with non-whitespace content counts; mtime never does.
        """
        child = str(packet.get("child_id") or "")
        wave = packet.get("wave")
        if not (
            child
            and isinstance(wave, int)
            and not isinstance(wave, bool)
            and wave >= 1
        ):
            return {}
        raw: Any = None
        meta = _read_json_object(wave_dir(wave, root) / "spawns" / f"{child}.json")
        if isinstance(meta, dict) and OwnedWrite.DIGEST_KEY in meta:
            raw = meta.get(OwnedWrite.DIGEST_KEY)
        else:
            raw = (ScopeWrite.load(root, packet) or {}).get(OwnedWrite.DIGEST_KEY)
        out: dict[str, str] = {}
        for key, value in (raw if isinstance(raw, dict) else {}).items():
            if isinstance(value, str) and len(value) == 64:
                out[str(key)] = value.lower()
        return out

    @staticmethod
    def files_changed(
        path: Path,
        baseline: dict[str, str],
        root: Path,
    ) -> list[str]:
        hits: list[str] = []
        for child in OwnedWrite._iter_files(path):
            try:
                current = OwnedWrite.digest(child)
            except OSError:
                continue
            old = baseline.get(OwnedWrite.rel_key(root, child), OwnedWrite.EMPTY)
            if old != current:
                hits.append(str(child))
        return hits

    @staticmethod
    def writes(root: Path, packet: dict[str, Any]) -> list[str]:
        baseline = OwnedWrite.baseline(root, packet)
        found: list[str] = []
        for target in OwnedWrite.targets(root, packet):
            found.extend(OwnedWrite.files_changed(target, baseline, root))
        return found

    @staticmethod
    def errors(res: Any, packet: dict[str, Any], root: Path) -> list[str]:
        if not OwnedWrite.applies(res, packet):
            return []
        targets = OwnedWrite.targets(root, packet)
        if not targets:
            if str(packet.get("role") or "") == "implementer":
                return [
                    f"{OwnedWrite.KIND}: status=done wrote 0 files under "
                    f"--owns-path or recorded worktree since spawn"
                ]
            return []
        if OwnedWrite.writes(root, packet):
            return []
        owned = packet_owns_paths(packet) or ["<worktree>"]
        return [
            f"{OwnedWrite.KIND}: status=done wrote 0 files under "
            f"{', '.join(owned)} since spawn"
        ]

    @staticmethod
    def ensure(root: Path, packet: dict[str, Any]) -> list[Path]:
        """Fixture helper: write owned product bytes so a done residual can collect."""
        written: list[Path] = []
        owns = packet_owns_paths(packet)
        if owns:
            for base in OwnedWrite.bases(root, packet):
                for rel in owns:
                    dest = base / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if dest.is_dir():
                        dest = dest / ".owned_write"
                    dest.write_text("# owned write\n", encoding="utf-8")
                    written.append(dest)
            return written
        for base in OwnedWrite.bases(root, packet):
            try:
                if base.resolve() == root.resolve():
                    continue
            except OSError:
                if base == root:
                    continue
            dest = base / ".owned_write"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("# owned write\n", encoding="utf-8")
            written.append(dest)
        return written


def _unsafe_revert_rel(rel: str) -> bool:
    """True when a scope-doc path must not be reverted: absolute, contains '..', a
    backslash, or under .orderfield/. Keeps root / rel inside the work tree. A
    trailing-slash directory is left to the existing not-a-file handling."""
    p = PurePosixPath(rel)
    return (
        rel.startswith(".orderfield/")
        or "\\" in rel
        or p.is_absolute()
        or ".." in p.parts
    )


class ScopeWrite:
    """A child's world is its packet: product writes outside it are INVALID.

    Baseline at pack (refreshed by the first spawn / handoff): HEAD plus a
    git blob id per dirty, untracked or ignored path (heavy dirs skipped;
    OS metadata in ``OS_JUNK`` is skipped in every git status),
    a fingerprint of the repository's own git config (stored as
    ``.git/config``) and ``.git/hooks/**``; ``.orderfield/`` (scratch,
    residual, control plane) is excluded. Every config key counts but
    BENIGN_CONFIG_KEYS (a ``[branch]`` section, remote URLs). Operator
    config (global, system, includes outside the repository) is a collect
    note, never a violation. Changed = content that differs from the
    baseline at spawn exit (``changed``), or at collect for a child the
    kernel did not watch (``seen``). The verdict is recomputed from that
    set by every reader (collect, resume, validate --packet): nothing
    stale is stored. Each later spawn / handoff is a new attempt: a fresh
    baseline, except the prior attempt's changed paths keep their old
    baseline, so a re-run clears only what was reverted. OS junk is not a
    prior: rebase does not carry its blob. A git tree that
    stops answering fails closed. A changed path must sit under the child's
    ``owns_paths``. A path a sibling packet owns stays the sibling's when
    that sibling ran in this window, evidence text included; an unowned
    path is the child's own violation, except while a sibling writer
    without ``owns_paths`` shares the tree.
    A sibling excuses a path only if it ran during this child's window
    (``t0`` baseline .. ``t1`` exit): a series sibling cannot. Read-only roles own nothing but leader-granted ``owns_paths``. A
    non-git tree is skipped with a note. The checkout is the child's
    recorded worktree when that path is a worktree of this repository:
    a write in the field checkout during the window is the leader's.
    No recorded worktree keeps the field checkout. Detection, not a sandbox.
    """

    RULE = "ScopeWrite"
    READ_ONLY = frozenset({"explorer", "adversary", "verifier"})
    EXCLUDE = ":(exclude).orderfield"
    EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
    GONE = "-"
    NOT_GIT = "not a git work tree"
    NO_BASELINE = "no scope baseline (packed before ScopeWrite)"
    UNREADABLE = "(git tree unreadable after this run)"
    BASELINE_UNREADABLE = "(git tree unreadable at baseline)"
    UNJUDGED = frozenset({UNREADABLE, BASELINE_UNREADABLE})
    CHUNK = 256
    # Ignored files are watched outside these (rebuilt / tool caches).
    # OS metadata is OS_JUNK, not this set. Reviewed: only .DS_Store.
    HEAVY = frozenset(
        {
            ".orderfield", "node_modules", ".venv", "venv", "dist", "build",
            "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
            ".tox", ".nox", ".cache", ".coverage", "target", ".gradle", ".next",
            "htmlcov", "coverage", ".turbo", ".parcel-cache", ".svelte-kit",
        }
    )
    OS_JUNK = frozenset({".DS_Store"})
    MAX_BYTES = 5 * 1024 * 1024
    MAX_IGNORED = 5000
    # Config keys that run nothing and that tools and sibling worktrees
    # write routinely; every other key is watched (an allow-list: a new
    # code-running key is seen by default). Git lowercases section and key
    # names. A remote URL can be ext::, which runs only with protocol.*
    # (watched). filter.lfs.* is not lfs.*.
    BENIGN_CONFIG_KEYS = re.compile(
        r"(branch|user|gc|maintenance|pull|push|fetch|color|advice|rerere|init"
        r"|lfs)\..+"
        r"|remote\..+\.(url|pushurl|fetch|push|tagopt|mirror|prune|skipdefaultupdate)"
        r"|core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase"
        r"|precomposeunicode|symlinks|autocrlf|eol|safecrlf)"
        r"|submodule\..+\.(url|active|branch)"
    )
    # Snapshot "config" tag: repository-owned files over every key but
    # BENIGN_CONFIG_KEYS. A baseline without it stored the file's blob
    # (0.9.1) or an all-scope fingerprint over LEGACY_CONFIG_KEYS (0.9.2).
    CONFIG_SCHEME = "repo-v3"
    LEGACY_CONFIG_KEYS = r"^(core\.(hookspath|fsmonitor|sshcommand)|include(if)?\..+)$"
    CONFIG = ".git/config"
    OPERATOR_KEY = "operator_config"
    NOT_A_FILE = "not a file; revert by hand"
    LITERAL = ":(literal)"

    @staticmethod
    def path(root: Path, packet: dict[str, Any]) -> Path | None:
        child = str(packet.get("child_id") or "")
        wave = packet.get("wave")
        if not CHILD_ID_RE.fullmatch(child) or not isinstance(wave, int) or wave < 1:
            return None
        return wave_dir(wave, root) / "scope" / f"{child}.json"

    @staticmethod
    def load(root: Path, packet: dict[str, Any]) -> dict[str, Any] | None:
        path = ScopeWrite.path(root, packet)
        return _read_json_object(path) if path is not None else None

    @staticmethod
    def _save(root: Path, packet: dict[str, Any], doc: dict[str, Any]) -> None:
        from of.wal import dump_json

        path = ScopeWrite.path(root, packet)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        dump_json(path, doc, skip_dir_fsync=True)

    @staticmethod
    def _git_proc(root: Path, *args: str) -> subprocess.CompletedProcess[bytes] | None:
        import subprocess
        try:
            return subprocess.run(
                # Read-only: parallel spawns must not race on index.lock.
                ["git", "--no-optional-locks", *GIT_HARDEN, *args],
                cwd=str(root),
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=120,
            )
        except (OSError, subprocess.SubprocessError):
            return None

    @staticmethod
    def _git_proc_start(root: Path, *args: str):
        """Start a read-only git command without waiting (parallel preflight)."""
        import subprocess

        try:
            return subprocess.Popen(
                ["git", "--no-optional-locks", *GIT_HARDEN, *args],
                cwd=str(root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            return None

    @staticmethod
    def _git_proc_finish(proc, timeout: float = 120):
        if proc is None:
            return None
        import subprocess

        try:
            out, err = proc.communicate(timeout=timeout)
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
                proc.communicate(timeout=1)
            except Exception:
                pass
            return None
        return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)

    @staticmethod
    def _git(root: Path, *args: str) -> bytes | None:
        proc = ScopeWrite._git_proc(root, *args)
        if proc is None or proc.returncode != 0:
            return None
        return proc.stdout

    @staticmethod
    def _config_lines(root: Path, keys: str, *scope: str) -> list[bytes] | None:
        """``git config --get-regexp`` lines; exit 1 with no stdout is an
        empty listing. Any other failure is None."""
        proc = ScopeWrite._git_proc(root, "config", *scope, "--get-regexp", keys)
        if proc is None:
            return None
        if proc.returncode == 0:
            return proc.stdout.splitlines()
        if proc.returncode == 1 and not proc.stdout:
            return []
        return None

    @staticmethod
    def _fingerprint(lines: list[bytes]) -> str:
        listing = b"\n".join(sorted(lines)) + (b"\n" if lines else b"")
        return hashlib.sha1(b"blob %d\0" % len(listing) + listing).hexdigest()

    @staticmethod
    def _git_layout(root: Path) -> tuple[Path, Path, Path, str] | None:
        """(top, git_dir, common_dir, prefix) from the filesystem, no git process."""
        cur = Path(root).resolve()
        top = gitdir = None
        for parent in (cur, *cur.parents):
            dot = parent / ".git"
            if dot.is_dir() and not dot.is_symlink():
                top, gitdir = parent, dot
                break
            if dot.is_file() and not dot.is_symlink():
                try:
                    first = dot.read_text(encoding="utf-8", errors="replace").splitlines()[0]
                except (OSError, IndexError):
                    continue
                marker = "gitdir:"
                if first.startswith(marker):
                    raw = first[len(marker) :].strip()
                    if raw:
                        top = parent
                        gitdir = Path(raw) if os.path.isabs(raw) else (parent / raw).resolve()
                        break
        if top is None or gitdir is None:
            return None
        try:
            gitdir = gitdir.resolve()
            common = gitdir
            commondir = gitdir / "commondir"
            if commondir.is_file():
                text = commondir.read_text(encoding="utf-8").strip()
                if text:
                    common = (gitdir / text).resolve()
            prefix = cur.relative_to(top).as_posix()
            prefix = "" if prefix == "." else prefix + "/"
        except (OSError, ValueError):
            return None
        return top, gitdir, common, prefix

    @staticmethod
    def _config_listing_from_raw(
        root: Path, raw: bytes | None
    ) -> list[tuple[str, bool, bytes]] | None:
        if raw is None:
            return None
        layout = ScopeWrite._git_layout(root)
        if layout is None:
            return None
        top, gitdir, common, _prefix = layout
        homes = [os.path.realpath(p) for p in (top, gitdir, common)]
        parts = raw.split(b"\0")
        out: list[tuple[str, bool, bytes]] = []
        for origin, entry in zip(parts[0::2], parts[1::2]):
            if not origin.startswith(b"file:"):
                continue
            path = os.path.realpath(top / os.fsdecode(origin[5:]))
            owned = any(
                path == h or path.startswith(h.rstrip(os.sep) + os.sep)
                for h in homes
            )
            out.append((path, owned, entry))
        return out

    @staticmethod
    def _config_listing(root: Path) -> list[tuple[str, bool, bytes]] | None:
        """``(origin file, repository-owned, key\\nvalue)`` per entry git
        reads here, includes followed. Repository-owned = the file sits in
        the work tree or the git dir (local config, ``config.worktree``,
        an include inside the repository); global, XDG, system and an
        include outside are the operator's. ``-c`` entries are dropped.
        Git resolves system/global/GIT_CONFIG_GLOBAL/GIT_CONFIG_SYSTEM,
        includeIf and symlinks. None when git cannot answer."""
        raw = ScopeWrite._git(root, "config", "--show-origin", "--null", "--list")
        return ScopeWrite._config_listing_from_raw(root, raw)

    @staticmethod
    def _config_ids_from_listing(
        listing: list[tuple[str, bool, bytes]] | None,
    ) -> tuple[str, dict[str, str]] | None:
        if listing is None:
            return None
        blame: list[bytes] = []
        operator: dict[str, list[bytes]] = {}
        home = os.path.realpath(os.path.expanduser("~")).rstrip(os.sep) + os.sep
        for path, owned, entry in listing:
            key = os.fsdecode(entry.partition(b"\n")[0])
            if ScopeWrite.BENIGN_CONFIG_KEYS.fullmatch(key):
                continue
            if owned:
                blame.append(entry)
                continue
            label = "~/" + path[len(home):] if path.startswith(home) else path
            operator.setdefault(label, []).append(entry)
        fp = ScopeWrite._fingerprint
        return fp(blame), {label: fp(lines) for label, lines in operator.items()}

    @staticmethod
    def _touched(path: Path | str, t0: Any) -> bool:
        """``path`` was modified at or after ``t0`` (False when unknown)."""
        if not isinstance(t0, (int, float)) or isinstance(t0, bool):
            return False
        try:
            return os.stat(path).st_mtime >= float(t0)
        except OSError:
            return False

    @staticmethod
    def _config_touched(root: Path, t0: Any) -> tuple[bool, bool]:
        """(repository-owned, operator) config files modified since ``t0``."""
        listing = ScopeWrite._config_listing(root) or []
        own = {path for path, owned, _e in listing if owned}
        ops = {path for path, owned, _e in listing if not owned}
        return (
            any(ScopeWrite._touched(p, t0) for p in own),
            any(ScopeWrite._touched(p, t0) for p in ops),
        )

    @staticmethod
    def _operator_changed(before: Any, now: Any) -> list[str]:
        """Operator config files whose fingerprint moved between snapshots."""
        if not isinstance(before, dict) or not isinstance(now, dict):
            return []
        b_ops, a_ops = before.get("operator"), now.get("operator")
        if not isinstance(b_ops, dict) or not isinstance(a_ops, dict):
            return []
        return sorted(k for k in set(b_ops) | set(a_ops) if b_ops.get(k) != a_ops.get(k))

    @staticmethod
    def operator_note(root: Path, packet: dict[str, Any]) -> str | None:
        """Collect note: operator git config moved during the child's run.
        Not judged: global / system config is the operator's to edit."""
        doc = ScopeWrite.load(root, packet) or {}
        files = doc.get(ScopeWrite.OPERATOR_KEY)
        if not isinstance(files, list) or not files:
            return None
        return (
            f"{ScopeWrite.RULE} note: operator git config changed during "
            f"{packet.get('child_id')}'s run ({', '.join(str(f) for f in files)}); "
            "not judged"
        )

    @staticmethod
    def _legacy_config_ids(root: Path) -> set[str]:
        """Values a baseline without a ``config`` tag would hold now when the
        config is unchanged: the file's blob (0.9.1) or the all-scope
        fingerprint (0.9.2)."""
        out: set[str] = set()
        common = ScopeWrite._git(root, "rev-parse", "--git-common-dir")
        if common is not None:
            out.add(ScopeWrite._blob_id(root / os.fsdecode(common).strip() / "config"))
        lines = ScopeWrite._config_lines(root, ScopeWrite.LEGACY_CONFIG_KEYS)
        if lines is not None:
            out.add(ScopeWrite._fingerprint(lines))
        out.discard(ScopeWrite.GONE)
        return out

    @staticmethod
    def _legacy_config_same(
        root: Path, before: dict[str, Any], value: Any, t0: Any = None
    ) -> bool:
        """True when ``before`` predates CONFIG_SCHEME and ``value`` (its
        ``.git/config`` entry) still matches the config on disk.

        The 0.9.2 value folds global and system scope in: it is compared
        only while the operator's config files are untouched since ``t0``.
        Once the operator edited them, the local part alone is judged:
        unchanged when no repository-owned config file moved since ``t0``.
        """
        if before.get("config") == ScopeWrite.CONFIG_SCHEME:
            return False
        if value in ScopeWrite._legacy_config_ids(root):
            return True
        own, ops = ScopeWrite._config_touched(root, t0)
        return ops and not own

    @staticmethod
    def _blob_id(path: Path) -> str:
        """git blob id of the bytes on disk (no filters); GONE when absent."""
        try:
            if path.is_symlink():
                data = os.fsencode(os.readlink(path))
            elif path.is_file():
                data = path.read_bytes()
            else:
                return ScopeWrite.GONE
        except OSError:
            return ScopeWrite.GONE
        return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()

    @staticmethod
    def checkout(root: Path, packet: dict[str, Any]) -> Path:
        """Git checkout whose writes belong to this child.

        The recorded linked worktree (``proof_checkout``), else the field.
        A field-checkout write in the same window is the leader's. No
        record, or a path git does not list, stays the field checkout.
        """
        return proof_checkout(root, str(packet.get("child_id") or ""))

    HARNESS_SYNC = (
        ".agents/skills/",
        ".claude/skills/",
        ".codex/skills/",
        ".cursor/skills/",
        ".gemini/skills/",
        ".gemini/config/skills/",
        ".grok/skills/",
        ".qwen/skills/",
        ".opencode/skills/",
        ".orca/skills/",
    )

    @staticmethod
    def _harness_sync(rel: str) -> bool:
        """A host/agent tool synced its own skill home inside the repo.

        The skills CLI rewrites these during a child's window (dogfood #455
        F4: the documentation-manager auto-sync INVALIDed a healthy child).
        Not product output; excluded from the scope snapshot so it can never
        look like the child's write.
        """
        return str(rel).startswith(ScopeWrite.HARNESS_SYNC)

    @staticmethod
    def snapshot(root: Path) -> dict[str, Any] | None:
        """{head, dirty: {path: blob id}} for the product tree, or None (no git)."""
        layout = ScopeWrite._git_layout(root)
        if layout is None:
            return None
        _top, gitdir, common, prefix = layout
        cfg_proc = ScopeWrite._git_proc_start(
            root, "config", "--show-origin", "--null", "--list"
        )
        try:
            proc = ScopeWrite._git_proc(
                root,
                "status",
                "--porcelain=v2",
                "--branch",
                "-z",
                "--untracked-files=all",
                "--ignored=matching",
                "--no-renames",
                "--",
                ".",
                ScopeWrite.EXCLUDE,
            )
            if proc is None or proc.returncode != 0:
                return None
            head: str | None = None
            dirty: dict[str, str] = {}
            ignored: list[str] = []
            for entry in proc.stdout.split(b"\0"):
                if not entry:
                    continue
                if entry.startswith(b"# "):
                    if entry.startswith(b"# branch.oid "):
                        oid = os.fsdecode(entry[len(b"# branch.oid ") :]).strip()
                        head = None if oid in ("(initial)", "") else oid
                    continue
                kind = entry[:1]
                if kind in (b"?", b"!", b"1"):
                    if kind == b"1":
                        parts = entry.split(b" ", 8)
                        if len(parts) < 9:
                            continue
                        full = os.fsdecode(parts[8])
                    else:
                        full = os.fsdecode(entry[2:])
                    if not full.startswith(prefix):
                        continue
                    rel = full[len(prefix) :]
                    if not rel:
                        continue
                    if kind == b"!":
                        ignored.append(rel)
                        continue
                    if ScopeWrite._os_junk(rel) or ScopeWrite._harness_sync(rel):
                        continue
                    dirty[rel] = ScopeWrite._blob_id(root / rel)
            capped = ScopeWrite._record_ignored(root, ignored, dirty)
            capped += ScopeWrite._record_hooks(root, common, dirty)
        finally:
            finished_cfg = ScopeWrite._git_proc_finish(cfg_proc)
            cfg_proc = None
        cfg_raw = (
            finished_cfg.stdout
            if finished_cfg is not None and finished_cfg.returncode == 0
            else None
        )
        listing = ScopeWrite._config_listing_from_raw(root, cfg_raw)
        ids = ScopeWrite._config_ids_from_listing(listing)
        if ids is None:
            return None
        dirty[ScopeWrite.CONFIG] = ids[0]
        snap: dict[str, Any] = {
            "head": head or None,
            "dirty": dirty,
            "config": ScopeWrite.CONFIG_SCHEME,
            "operator": ids[1],
        }
        if capped:
            snap["capped"] = capped
        return snap

    @staticmethod
    def _record_ignored(
        root: Path, ignored: list[str], dirty: dict[str, str]
    ) -> int:
        """Hash ignored files/dirs outside HEAVY with the existing cap."""
        files: list[tuple[str, Path]] = []
        for rel in sorted(ignored):
            if ScopeWrite._heavy(rel.rstrip("/").split("/")) or ScopeWrite._os_junk(rel):
                continue
            target = root / rel
            if not rel.endswith("/"):
                if target.is_file() or target.is_symlink():
                    files.append((rel, target))
                continue
            if not target.is_dir() or target.is_symlink():
                continue
            for dirpath, dirnames, names in os.walk(target):
                dirnames[:] = sorted(
                    n
                    for n in dirnames
                    if not ScopeWrite._heavy([n]) and not ScopeWrite._os_junk(n)
                )
                base = Path(dirpath)
                files.extend(
                    ((base / n).relative_to(root).as_posix(), base / n)
                    for n in sorted(names)
                    if not ScopeWrite._heavy([n]) and not ScopeWrite._os_junk(n)
                )
        capped = max(0, len(files) - ScopeWrite.MAX_IGNORED)
        for key, path in files[: ScopeWrite.MAX_IGNORED]:
            try:
                if path.stat().st_size > ScopeWrite.MAX_BYTES:
                    capped += 1
                    continue
            except OSError:
                continue
            dirty.setdefault(key, ScopeWrite._blob_id(path))
        return capped

    @staticmethod
    def _record_hooks(
        root: Path, common: Path, dirty: dict[str, str]
    ) -> int:
        hooks = common / "hooks"
        if not hooks.is_dir() or hooks.is_symlink():
            return 0
        for dirpath, _dirs, names in os.walk(hooks):
            base = Path(dirpath)
            for n in sorted(names):
                key = ".git/" + (base / n).relative_to(common).as_posix()
                dirty[key] = ScopeWrite._blob_id(base / n)
        return 0

    @staticmethod
    def _heavy(parts: list[str]) -> bool:
        return any(x in ScopeWrite.HEAVY or x.endswith(".egg-info") for x in parts)

    @staticmethod
    def _os_junk(rel: str) -> bool:
        """True when any path component is OS metadata (``OS_JUNK``).

        One classifier for the status snapshot, the ignored walk,
        ``changed``, and a REPAIR prior. Git's ``??`` / ``!!`` is not
        the decision.
        """
        return any(
            part in ScopeWrite.OS_JUNK for part in PurePosixPath(rel.rstrip("/")).parts
        )

    @staticmethod
    def _literal(paths: list[str]) -> list[str]:
        """Product paths as pathspecs that match only themselves: git globs
        a pathspec (``a[1].png`` would hit ``a1.png``) and ``:`` is magic."""
        return [ScopeWrite.LITERAL + p for p in paths]

    @staticmethod
    def _tree_ids(root: Path, head: str | None, paths: list[str]) -> dict[str, str]:
        out = {p: ScopeWrite.GONE for p in paths}
        if not head:
            return out
        for start in range(0, len(paths), ScopeWrite.CHUNK):
            chunk = paths[start : start + ScopeWrite.CHUNK]
            raw = ScopeWrite._git(
                root, "ls-tree", "-z", head, "--", *ScopeWrite._literal(chunk)
            )
            for entry in (raw or b"").split(b"\0"):
                meta, _, name = entry.partition(b"\t")
                bits = meta.split()
                if len(bits) == 3 and os.fsdecode(name) in out:
                    out[os.fsdecode(name)] = bits[2].decode("ascii", "replace")
        return out

    @staticmethod
    def _unrecorded(
        root: Path, before: dict[str, Any], a_dirty: dict[str, str], t0: Any
    ) -> dict[str, str]:
        """``.git/`` keys a pre-scheme baseline (no ``config`` tag: 0.9.1,
        0.9.2) could not record, mapped to GONE so they read unchanged.

        Those versions put hooks (and 0.9.1 the config file) under the
        ignored-file cap: in a capped baseline a missing key is no proof
        the file was absent. Such a key counts only when the file was
        modified at or after ``t0``; with no ``t0`` it is not blamed. An
        uncapped or tagged baseline stays strict."""
        if "config" in before or not before.get("capped"):
            return {}
        b_dirty = before.get("dirty") if isinstance(before.get("dirty"), dict) else {}
        missing = [k for k in a_dirty if k.startswith(".git/") and k not in b_dirty]
        if not missing:
            return {}
        common = ScopeWrite._git(root, "rev-parse", "--git-common-dir")
        gdir = root / os.fsdecode(common or b".git").strip()
        out: dict[str, str] = {}
        for key in missing:
            if key == ScopeWrite.CONFIG:
                touched = ScopeWrite._config_touched(root, t0)[0]
            else:
                touched = ScopeWrite._touched(gdir / key[len(".git/"):], t0)
            if not touched:
                out[key] = ScopeWrite.GONE
        return out

    @staticmethod
    def changed(
        root: Path, before: dict[str, Any], after: dict[str, Any], t0: Any = None
    ) -> list[str]:
        """Product paths whose content differs between two snapshots.
        ``t0`` (the baseline time) judges what a pre-scheme baseline could
        not record (``_unrecorded``)."""
        b_dirty = before.get("dirty") if isinstance(before.get("dirty"), dict) else {}
        a_dirty = after.get("dirty") if isinstance(after.get("dirty"), dict) else {}
        b_head, a_head = before.get("head"), after.get("head")
        cfg = ScopeWrite.CONFIG
        if cfg in b_dirty and ScopeWrite._legacy_config_same(root, before, b_dirty[cfg], t0):
            a_dirty = {**a_dirty, cfg: b_dirty[cfg]}
        a_dirty = {**a_dirty, **ScopeWrite._unrecorded(root, before, a_dirty, t0)}
        cand = set(b_dirty) | set(a_dirty)
        if b_head != a_head:
            raw = ScopeWrite._git(
                root,
                "diff",
                "--name-only",
                "--relative",
                "--no-renames",
                "-z",
                str(b_head or ScopeWrite.EMPTY_TREE),
                str(a_head or ScopeWrite.EMPTY_TREE),
                "--",
                ".",
                ScopeWrite.EXCLUDE,
            )
            cand |= {os.fsdecode(x) for x in (raw or b"").split(b"\0") if x}
        cand = {p for p in cand if not ScopeWrite._os_junk(p)}
        tracked = {p for p in cand if not p.startswith(".git/")}
        b_tree = ScopeWrite._tree_ids(root, b_head, sorted(tracked - set(b_dirty)))
        a_tree = ScopeWrite._tree_ids(root, a_head, sorted(tracked - set(a_dirty)))
        gone = ScopeWrite.GONE
        return sorted(
            p
            for p in cand
            if b_dirty.get(p, b_tree.get(p, gone)) != a_dirty.get(p, a_tree.get(p, gone))
        )

    @staticmethod
    def rebase(root: Path, packet: dict[str, Any], *, fresh: bool = False) -> None:
        """Write this attempt's baseline (pack, then every spawn / handoff).

        The prior attempt's paths (``changed`` / ``seen``, else diffed now
        when it ran unjudged: a handoff, a killed host) keep the old
        baseline values: a re-run clears a violation only once the leader
        reverted it. An OS-junk path is dropped here: its prior blob is not
        reproducible once Finder rewrites the file. The window start and
        OwnedWrite digest carry. An unreadable re-spawn keeps the prior
        baseline and attempt record and
        only marks the doc ``unreadable``: the next readable rebase still
        carries the earlier violations, plus whatever the kept baseline
        diffs to now (the unreadable attempt's own writes).
        """
        doc = ScopeWrite.load(root, packet)
        git_root = ScopeWrite.checkout(root, packet)
        snap = ScopeWrite.snapshot(git_root)
        # No snapshot in a git work tree (timeout, broken config) fails
        # closed; only a tree git does not know is a skip.
        in_git = snap is None and ScopeWrite._in_git(git_root)
        if in_git and not fresh and ScopeWrite._keep_unreadable(root, packet, doc):
            return
        new: dict[str, Any] = {
            "v": 1,
            "t0": time.time(),
            "before": snap,
            "skip": None if snap is not None or in_git else ScopeWrite.NOT_GIT,
            "ran": not fresh,
            OwnedWrite.DIGEST_KEY: OwnedWrite.snapshot(root, packet),
        }
        if in_git:
            new["unreadable"] = True
        old = doc.get("before") if isinstance(doc, dict) else None
        prior = ScopeWrite._prior(git_root, doc, snap)
        if not fresh and isinstance(old, dict) and prior is not None:
            assert isinstance(doc, dict)
            for key in ("t0", OwnedWrite.DIGEST_KEY):
                new[key] = doc.get(key)
            prior = [
                p
                for p in prior
                if p not in ScopeWrite.UNJUDGED and not ScopeWrite._os_junk(p)
            ]
            if snap is not None and prior:
                was = old.get("dirty") if isinstance(old.get("dirty"), dict) else {}
                cfg = ScopeWrite.CONFIG
                if cfg in prior and old.get("config") != ScopeWrite.CONFIG_SCHEME:
                    if ScopeWrite._legacy_config_same(git_root, old, was.get(cfg), doc.get("t0")):
                        prior = [p for p in prior if p != cfg]  # reverted
                    else:
                        # The carried value is pre-scheme: keep its tag so
                        # changed() still compares it the legacy way.
                        snap["config"] = old.get("config")
                tree = ScopeWrite._tree_ids(
                    git_root, old.get("head"),
                    sorted(p for p in prior if p not in was and not p.startswith(".git/")),
                )
                snap["dirty"].update(
                    {p: was.get(p, tree.get(p, ScopeWrite.GONE)) for p in prior}
                )
        ScopeWrite._save(root, packet, new)

    @staticmethod
    def _prior(root: Path, doc: Any, snap: dict[str, Any] | None) -> list[str] | None:
        """Paths the prior attempt changed, to carry at their old values.

        The recorded set, else (an attempt that ran unjudged) the kept
        baseline diffed now. An unreadable attempt's own writes were never
        seen, because its exit could not snapshot: once git answers again
        they are diffed and added, or the fresh baseline would absorb them.
        """
        if not isinstance(doc, dict):
            return None
        old, prior = doc.get("before"), ScopeWrite._attempt(doc)
        if not isinstance(old, dict) or not doc.get("ran"):
            return prior
        if prior is None:
            return ScopeWrite.since(root, old, snap, doc.get("t0"))
        if doc.get("unreadable") and snap is not None:
            late = ScopeWrite.since(root, old, snap, doc.get("t0"))
            return sorted(set(prior) | set(late))
        return prior

    @staticmethod
    def _attempt(doc: dict[str, Any]) -> list[str] | None:
        """Paths the last attempt changed (spawn exit, else collect), or None."""
        for key in ("changed", "seen"):
            if isinstance(doc.get(key), list):
                return [str(p) for p in doc[key]]
        return None

    @staticmethod
    def record_exit(root: Path, packet: dict[str, Any]) -> None:
        """Spawn exit: freeze this child's changed set before siblings move on."""
        doc = ScopeWrite.load(root, packet)
        if not isinstance(doc, dict) or not isinstance(doc.get("before"), dict):
            return
        git_root = ScopeWrite.checkout(root, packet)
        now = ScopeWrite.snapshot(git_root)
        changed = ScopeWrite.since(git_root, doc["before"], now, doc.get("t0"))
        if doc.get("unreadable"):
            # An unjudged attempt on a kept baseline adds to the prior
            # attempt's record, never replaces it.
            changed = sorted(set(ScopeWrite._attempt(doc) or []) | set(changed))
        changed = [p for p in changed if not ScopeWrite._os_junk(p)]
        doc["changed"] = changed
        doc[ScopeWrite.OPERATOR_KEY] = ScopeWrite._operator_changed(doc["before"], now)
        doc["t1"] = time.time()
        ScopeWrite._save(root, packet, doc)

    @staticmethod
    def drift(before: dict[str, Any] | None, after: dict[str, Any] | None) -> list[str]:
        """Dirty paths that changed between two snapshots of one checkout."""
        if not before or not after:
            return []
        old, new = before.get("dirty") or {}, after.get("dirty") or {}
        return sorted(p for p in {*old, *new} if old.get(p) != new.get(p))

    @staticmethod
    def _keep_unreadable(root: Path, packet: dict[str, Any], doc: Any) -> bool:
        """Unreadable re-spawn over a prior baseline: mark it, keep the rest."""
        if not isinstance(doc, dict) or not isinstance(doc.get("before"), dict):
            return False
        doc["unreadable"] = True
        doc["ran"] = True
        doc.pop("t1", None)  # this attempt's window is open again
        ScopeWrite._save(root, packet, doc)
        return True

    @staticmethod
    def _in_git(root: Path) -> bool:
        """A git work tree even when git cannot answer: ``.git`` here or in
        a parent directory (the field root may be a repo subdirectory)."""
        return ScopeWrite._git_layout(root) is not None

    @staticmethod
    def since(
        root: Path, before: dict[str, Any], now: dict[str, Any] | None, t0: Any = None
    ) -> list[str]:
        """Changed paths; a git tree that stopped answering (a child broke
        .git/config, say) is itself a change outside the packet: fail closed."""
        if now is None:
            return [ScopeWrite.UNREADABLE]
        return ScopeWrite.changed(root, before, now, t0)

    @staticmethod
    def _stamp(value: Any, default: float) -> float:
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        return float(value) if ok else default

    @staticmethod
    def _window(root: Path, packet: dict[str, Any]) -> tuple[float, float] | None:
        """[start, end] a sibling could write in; None = it never ran."""
        from of.field import parse_utc

        meta = SpawnRecord.load(root, packet)
        if isinstance(meta, dict) and meta.get("dry_run"):
            meta = None
        wave = int(packet.get("wave") or 1)
        claim = wave_dir(wave, root) / "claims" / f"{packet.get('child_id')}.json"
        if meta is None and not claim.is_file():
            return None
        doc = ScopeWrite.load(root, packet) or {}
        started = parse_utc((meta or {}).get("started_at"))
        start = ScopeWrite._stamp(doc.get("t0"), started or float("-inf"))
        if meta is not None and not SpawnRecord.settled(meta):
            return start, float("inf")
        end = parse_utc((meta or {}).get("ended_at"))
        if end is None:
            residual = packet_residual_file(root, packet)
            try:
                end = residual.stat().st_mtime if residual is not None else None
            except OSError:
                end = None
        return start, ScopeWrite._stamp(doc.get("t1"), end or float("inf"))

    @staticmethod
    def concurrent(
        root: Path,
        packet: dict[str, Any],
        packets: list[dict[str, Any]],
        doc: dict[str, Any],
    ) -> set[str]:
        """Siblings whose run overlaps this child's baseline..exit window."""
        start = ScopeWrite._stamp(doc.get("t0"), float("-inf"))
        end = ScopeWrite._stamp(doc.get("t1"), float("inf"))
        child = str(packet.get("child_id") or "")
        out: set[str] = set()
        for sib in packets:
            sid = str(sib.get("child_id") or "")
            if sid == child:
                continue
            win = ScopeWrite._window(root, sib)
            if win is not None and win[0] <= end and win[1] >= start:
                out.add(sid)
        return out

    @staticmethod
    def _within(path: str, owned: list[str]) -> bool:
        if case_insensitive_host():
            folded = posix_owns_path(path).casefold()
            return any(
                folded == other or folded.startswith(other + "/")
                for other in (
                    posix_owns_path(item).casefold() for item in owned if item
                )
            )
        return any(path == o or path.startswith(o + "/") for o in owned if o)

    @staticmethod
    def _pinned_paths(packet: dict[str, Any]) -> list[str]:
        raw: list[str] = []
        top = packet.get("pinned_contracts")
        if isinstance(top, dict):
            raw.extend(str(k) for k in top)
        elif isinstance(top, list):
            raw.extend(str(k) for k in top)
        embedded = packet.get("order")
        if isinstance(embedded, dict) and isinstance(embedded.get("pinned_contracts"), list):
            raw.extend(str(k) for k in embedded["pinned_contracts"])
        out: list[str] = []
        seen: set[str] = set()
        for item in raw:
            p = posix_owns_path(item)
            if p and p not in seen:
                seen.add(p)
                out.append(p)
        return out

    @staticmethod
    def violations(
        packet: dict[str, Any],
        packets: list[dict[str, Any]],
        changed: list[str],
        concurrent: set[str] | None = None,
    ) -> list[tuple[str, str]]:
        """``(path, why)`` pairs; ``why`` is "" for a plain out-of-scope write.
        ``concurrent`` = siblings that ran in this child's window (None: all).

        A concurrent sibling that owns the path keeps it. Evidence text is
        not a write. Paths stay structured: a path may contain " (". A
        baseline-dirty path is accepted only while unchanged (absent from
        ``changed``); churn is a violation even for read-only roles (#464).
        """
        child = str(packet.get("child_id") or "")
        role = str(packet.get("role") or "")
        own = packet_owns_paths(packet)
        pinned = ScopeWrite._pinned_paths(packet)
        unbounded_self = role not in ScopeWrite.READ_ONLY and not own
        siblings = [p for p in packets if str(p.get("child_id") or "") != child]
        ran = {
            str(p.get("child_id") or "")
            for p in siblings
            if concurrent is None or str(p.get("child_id") or "") in concurrent
        }
        unbounded_sibling = any(
            str(p.get("role") or "") not in ScopeWrite.READ_ONLY
            and not packet_owns_paths(p)
            and str(p.get("child_id") or "") in ran
            for p in siblings
        )
        bad: list[tuple[str, str]] = []
        for path in changed:
            if pinned and ScopeWrite._within(path, pinned):
                bad.append((path, "pinned contract"))
                continue
            if ScopeWrite._within(path, own):
                continue
            owner = next(
                (
                    str(p.get("child_id") or "?")
                    for p in siblings
                    if ScopeWrite._within(path, packet_owns_paths(p))
                ),
                None,
            )
            if owner is not None:
                if owner not in ran and not unbounded_sibling:
                    bad.append((path, f"owned by {owner}"))
                continue
            if unbounded_self or unbounded_sibling:
                continue
            bad.append((path, ""))
        return bad

    @staticmethod
    def _label(item: tuple[str, str]) -> str:
        path, why = item
        return f"{path} ({why})" if why else path

    @staticmethod
    def revert_plan(
        root: Path, before: dict[str, Any], paths: list[str]
    ) -> list[tuple[str, str, str]]:
        """``(path, action, why)``. action is ``unlink``, ``checkout``, or ``skip``.

        One plan for the leader sentence and ``--revert-out-of-scope``.
        ``.git/`` and a baseline that was already dirty are skips: the
        snapshot stores a blob id, not bytes, and checkout of HEAD would
        cover a sibling's WIP.
        """
        b_head = before.get("head")
        b_dirty = before.get("dirty") if isinstance(before.get("dirty"), dict) else {}
        need = [
            p
            for p in paths
            if p
            and not p.startswith(".git/")
            and p not in ScopeWrite.UNJUDGED
            and p not in b_dirty
        ]
        tree = (
            ScopeWrite._tree_ids(root, str(b_head) if b_head else None, sorted(set(need)))
            if need
            else {}
        )
        plan: list[tuple[str, str, str]] = []
        for rel in paths:
            if not rel or rel.startswith(".git/") or rel in ScopeWrite.UNJUDGED:
                why = "git tree unreadable" if rel in ScopeWrite.UNJUDGED else ".git/ excluded"
                plan.append((rel, "skip", why))
                continue
            # The scope doc is child-writable; an absolute or ".." entry would make
            # root / rel unlink/checkout a file outside the work tree. Revert only
            # canonical project-relative paths, never under .orderfield/.
            if _unsafe_revert_rel(rel):
                plan.append((rel, "skip", "not a project-relative path"))
                continue
            target = root / rel
            if os.path.lexists(target) and not (target.is_symlink() or target.is_file()):
                plan.append((rel, "skip", ScopeWrite.NOT_A_FILE))
                continue
            blob = b_dirty.get(rel, tree.get(rel, ScopeWrite.GONE))
            if blob == ScopeWrite.GONE:
                plan.append((rel, "unlink", "untracked at baseline"))
                continue
            if b_head and rel not in b_dirty:
                plan.append((rel, "checkout", "tracked and clean at baseline"))
                continue
            plan.append((rel, "skip", "baseline already dirty"))
        return plan

    @staticmethod
    def _revert_clause(plan: list[tuple[str, str, str]]) -> str:
        skips = [f"{path} ({why})" for path, action, why in plan if action == "skip"]
        can = [path for path, action, _why in plan if action != "skip"]
        if can and skips:
            return (
                "Leader: revert "
                + ", ".join(can)
                + ", then re-run the child (of collect --revert-out-of-scope; "
                "same baseline). Skipped: "
                + "; ".join(skips)
            )
        if can:
            return (
                "Leader: revert those paths, then re-run the child "
                "(of collect --revert-out-of-scope; judged against the same baseline)"
            )
        return "Leader: nothing to revert (" + "; ".join(skips) + "; same baseline)"

    @staticmethod
    def _revert_one(
        root: Path, b_head: str, rel: str, action: str
    ) -> tuple[bytes, str | None]:
        """Revert one planned path: ``(patch chunk, None)`` once it is
        reverted, else ``(b"", why)``. The chunk is read before the revert."""
        import subprocess
        target = root / rel
        if action == "unlink":
            if not (target.is_file() or target.is_symlink()):
                return b"", ScopeWrite.NOT_A_FILE if os.path.lexists(target) else "already gone"
            try:
                body = target.read_bytes() if not target.is_symlink() else b""
                target.unlink()
            except OSError as exc:
                return b"", f"unlink failed: {exc.strerror or exc}"
            return f"# untracked quarantine: {rel}\n".encode("utf-8") + body + b"\n", None
        if action != "checkout" or not b_head:
            return b"", "no baseline commit"
        spec = ScopeWrite._literal([rel])
        diff = ScopeWrite._git(root, "diff", b_head, "--", *spec) or b""
        try:
            proc = subprocess.run(
                ["git", *GIT_HARDEN, "checkout", b_head, "--", *spec],
                cwd=str(root),
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return b"", f"git checkout failed: {exc}"
        if proc.returncode != 0:
            err = os.fsdecode(proc.stderr).strip().splitlines()
            return b"", f"git checkout failed: {err[-1] if err else proc.returncode}"
        return diff, None

    @staticmethod
    def quarantine_and_revert(
        root: Path,
        packet: dict[str, Any],
        cache: dict[str, Any] | None = None,
    ) -> tuple[list[str], Path | None, list[str]]:
        """Save revertible out-of-scope edits and restore baseline.

        Returns ``(reverted paths, patch, skip lines)``. Skips come from
        ``revert_plan`` and are not a silent success.
        """
        doc = ScopeWrite.load(root, packet)
        if isinstance(doc, dict) and doc.get("unreadable"):
            return [], None, [f"{ScopeWrite.BASELINE_UNREADABLE} (no baseline to revert to)"]
        if not isinstance(doc, dict) or doc.get("skip") or not isinstance(
            doc.get("before"), dict
        ):
            return [], None, []
        changed = doc.get("changed")
        git_root = ScopeWrite.checkout(root, packet)
        if not isinstance(changed, list):
            changed = ScopeWrite._attempt(doc) or ScopeWrite.since(
                git_root, doc["before"], ScopeWrite.snapshot(git_root), doc.get("t0")
            )
        if not changed:
            return [], None, []
        try:
            packets = packed_children(root, int(packet.get("wave") or 1))
        except SystemExit:
            packets = [packet]
        bad = ScopeWrite.violations(
            packet,
            packets,
            changed,
            ScopeWrite.concurrent(root, packet, packets, doc),
        )
        if not bad:
            return [], None, []
        raw_paths = [path for path, _why in bad]
        before = doc["before"]
        plan = ScopeWrite.revert_plan(git_root, before, raw_paths)
        skips = [f"{path} ({why})" for path, action, why in plan if action == "skip"]
        actions = [(path, action) for path, action, _why in plan if action != "skip"]
        if not actions:
            return [], None, skips
        wave = int(packet.get("wave") or 1)
        child = str(packet.get("child_id") or "child")
        patch_path = wave_dir(wave, root) / "scope" / f"{child}.quarantine.patch"
        b_head = str(before.get("head") or "")
        patch_chunks: list[bytes] = []
        reverted: list[str] = []
        for rel, action in actions:
            chunk, why = ScopeWrite._revert_one(git_root, b_head, rel, action)
            if why is not None:
                skips.append(f"{rel} ({why})")
                continue
            patch_chunks.append(chunk)  # only what was reverted
            reverted.append(rel)
        if not reverted:
            return [], None, skips
        patch_bytes = b"".join(patch_chunks) or b"# quarantine empty diff\n"
        home = field_home(root)
        write_field_bytes(home, patch_path, patch_bytes)
        scratch_rel = str(packet.get("scratch_dir") or f".orderfield/work/scratch/{child}")
        try:
            scratch_dir = safe_relative_path(
                root, physical_field_rel(root, scratch_rel), "packet scratch_dir",
                reject_symlinks=True,
            )
            write_field_bytes(scratch_dir, scratch_dir / "quarantine.patch", patch_bytes)
        except (OSError, SystemExit):
            pass
        now_snap = ScopeWrite.snapshot(git_root)
        if isinstance(cache, dict) and git_root == root:
            cache["now"] = now_snap
        new_changed = ScopeWrite.since(git_root, before, now_snap, doc.get("t0"))
        if "changed" in doc:
            doc["changed"] = new_changed
        if "seen" in doc:
            doc["seen"] = new_changed
        doc["quarantined"] = reverted
        ScopeWrite._save(root, packet, doc)
        return reverted, patch_path, skips

    @staticmethod
    def evaluate(
        root: Path, packet: dict[str, Any], cache: dict[str, Any]
    ) -> str | None:
        """Collect: diff an unwatched child live into ``seen``. Returns a skip note."""
        doc = ScopeWrite.load(root, packet)
        if not isinstance(doc, dict):
            return ScopeWrite.NO_BASELINE
        if doc.get("unreadable"):
            return None  # not a skip: errors() fails it
        if doc.get("skip") or not isinstance(doc.get("before"), dict):
            return str(doc.get("skip") or ScopeWrite.NO_BASELINE)
        if not isinstance(doc.get("changed"), list):
            git_root = ScopeWrite.checkout(root, packet)
            if git_root == root:
                if "now" not in cache:
                    cache["now"] = ScopeWrite.snapshot(root)
                now = cache["now"]
            else:
                now = ScopeWrite.snapshot(git_root)
            doc["seen"] = ScopeWrite.since(git_root, doc["before"], now, doc.get("t0"))
            doc[ScopeWrite.OPERATOR_KEY] = ScopeWrite._operator_changed(
                doc["before"], now
            )
            ScopeWrite._save(root, packet, doc)
        return None

    @staticmethod
    def _pinned_digest_violations(
        root: Path, packet: dict[str, Any]
    ) -> list[tuple[str, str]]:
        pinned = packet.get("pinned_contracts")
        if not isinstance(pinned, dict) or not pinned:
            return []
        bad: list[tuple[str, str]] = []
        for rel, expected in sorted(pinned.items()):
            p = posix_owns_path(str(rel))
            if not p or not expected:
                continue
            target = root / p
            if not target.is_file() or target.is_symlink():
                bad.append((p, "pinned_contract_mutated"))
                continue
            try:
                actual = hashlib.sha256(target.read_bytes()).hexdigest()
            except OSError:
                bad.append((p, "pinned_contract_mutated"))
                continue
            if actual != str(expected):
                bad.append((p, "pinned_contract_mutated"))
        return bad

    @staticmethod
    def errors(
        root: Path, packet: dict[str, Any], *, live: bool = False
    ) -> list[str]:
        """This attempt's verdict from its changed set (spawn exit, else the
        last collect's ``seen``; ``live`` diffs git now instead). Collect,
        resume, validate --packet, integrate and spawn all compute it here."""
        pinned_bad = ScopeWrite._pinned_digest_violations(root, packet)
        doc = ScopeWrite.load(root, packet)
        if isinstance(doc, dict) and doc.get("unreadable"):
            return [
                f"rule={ScopeWrite.RULE}: {packet.get('role') or '?'} "
                f"{packet.get('child_id')} ran with {ScopeWrite.BASELINE_UNREADABLE}: "
                "its writes cannot be judged. Leader: fix what git reports "
                "(git status, git config --local --list), then re-run the child "
                "(of spawn / of handoff retakes the baseline)"
            ]
        bad: list[tuple[str, str]] = []
        git_root = root
        if (
            isinstance(doc, dict)
            and not doc.get("skip")
            and isinstance(doc.get("before"), dict)
        ):
            changed = doc.get("changed")
            git_root = ScopeWrite.checkout(root, packet)
            if not isinstance(changed, list):
                changed = (
                    ScopeWrite.since(
                        git_root, doc["before"], ScopeWrite.snapshot(git_root), doc.get("t0")
                    )
                    if live
                    else ScopeWrite._attempt(doc) or []
                )
            if changed:
                try:
                    packets = packed_children(root, int(packet.get("wave") or 1))
                except SystemExit:
                    packets = [packet]
                bad = ScopeWrite.violations(
                    packet, packets, changed,
                    ScopeWrite.concurrent(root, packet, packets, doc),
                )
        flagged = {path for path, _why in bad}
        bad.extend(item for item in pinned_bad if item[0] not in flagged)
        if not bad:
            return []
        role = str(packet.get("role") or "?")
        shown = ", ".join(ScopeWrite._label(b) for b in bad[:8]) + (
            " …" if len(bad) > 8 else ""
        )
        allowed = ", ".join(packet_owns_paths(packet)) or "none"
        raw = [path for path, _why in bad]
        before = doc.get("before") if isinstance(doc, dict) else None
        clause = (
            ScopeWrite._revert_clause(ScopeWrite.revert_plan(git_root, before, raw))
            if isinstance(before, dict)
            else "Leader: revert those paths, then re-run the child "
            "(judged against the same baseline)"
        )
        return [
            f"rule={ScopeWrite.RULE}: {role} {packet.get('child_id')} changed product "
            f"paths outside its packet: {shown} (owns_paths: {allowed}; a child "
            f"writes only owns_paths, its scratch and its residual). {clause}"
        ]


class Unclaimed:
    """A residual needs a writer the field knows: a kernel spawn record or a
    claim (``of handoff``, or the leader's ``of collect --accept-unclaimed``).

    In a wave where any packet has either, a residual for a packet with
    neither is UNCLAIMED (INVALID): a running sibling may have written it.
    A wave with no spawn record and no claim at all (native subagents that
    write their own residuals) is exempt. Detection, not authentication.
    """

    RULE = "Unclaimed"
    ACCEPTED = "accepted"

    @staticmethod
    def claim_path(root: Path, packet: dict[str, Any]) -> Path:
        wave = int(packet.get("wave") or 1)
        return wave_dir(wave, root) / "claims" / f"{packet.get('child_id')}.json"

    @staticmethod
    def _writers(wdir: Path) -> bool:
        # A leader's accept is not a writer: it must not flip a native wave.
        for path in (wdir / "claims").glob("*.json"):
            doc = _read_json_object(path)
            if not isinstance(doc, dict) or doc.get("mode") != Unclaimed.ACCEPTED:
                return True
        for path in (wdir / "spawns").glob("*.json"):
            doc = _read_json_object(path)
            if not isinstance(doc, dict) or not doc.get("dry_run"):
                return True
        return False

    @staticmethod
    def errors(root: Path, packet: dict[str, Any]) -> list[str]:
        meta = SpawnRecord.load(root, packet)
        if isinstance(meta, dict) and not meta.get("dry_run"):
            return []
        if Unclaimed.claim_path(root, packet).is_file():
            return []
        if not Unclaimed._writers(wave_dir(int(packet.get("wave") or 1), root)):
            return []
        child = packet.get("child_id")
        return [
            f"rule={Unclaimed.RULE}: {child} has a residual but no spawn record "
            "or handoff claim while this wave runs children through of spawn / "
            "of handoff. A sibling may have written it. Leader: re-run it with "
            f"of spawn / of handoff, or own it with of collect --accept-unclaimed {child}"
        ]


def verifier_done_errors(
    res: dict[str, Any], packet: dict[str, Any], root: Path
) -> list[str]:
    from of.spec import REQ_ID_SEARCH_RE
    if str(packet.get("role") or "") != "verifier" or res.get("status") != "done":
        return []
    errs: list[str] = []
    rem = res.get("residual") if isinstance(res.get("residual"), dict) else {}
    evidence = str(rem.get("evidence") or "")
    collapsed = collapse_evidence(evidence)
    if not collapsed:
        errs.append("verifier done requires nonempty evidence")
    elif collapsed in VERIFIER_PLATITUDE:
        errs.append(
            "verifier done evidence is a platitude; name what was checked"
        )
    else:
        if len(collapsed) < VERIFIER_EVIDENCE_MIN:
            errs.append(
                "verifier done evidence is too short to identify what was checked"
            )
        has_id = bool(REQ_ID_SEARCH_RE.search(evidence))
        low = collapsed
        has_cmd = "python -m" in low or "of spec" in low
        has_path = "/" in evidence or bool(
            re.search(r"[\w.-]+\.[A-Za-z][A-Za-z0-9]{0,7}", evidence)
        )
        if not (has_id or has_cmd or has_path):
            errs.append(
                "verifier done evidence must name a requirement id, command, or path"
            )
    result_ref = res.get("result_ref")
    if result_ref:
        try:
            path = resolve_result_ref(root, packet, result_ref, must_exist=True)
            if path.is_file() and path.stat().st_size == 0:
                errs.append("verifier done result_ref is empty")
        except SystemExit:
            pass
    return errs


def packet_is_stale(packet: dict[str, Any], order: dict[str, Any]) -> bool:
    if packet_has_identity(packet):
        if packet.get("order_id") != order.get("id"):
            return True
        bind = str(packet.get("order_bind") or "")
        if bind:
            return bind != order_bind_digest(order)
        # Legacy packets without order_bind still key off rev.
        return packet.get("order_rev") != order.get("rev")
    # Recovery compatibility: legacy packets had no immutable identity and
    # historically treated id/phase/mission (not rev) as field identity.
    embedded = packet.get("order") or {}
    return any(embedded.get(k) != order.get(k) for k in ("id", "phase", "mission"))


def stale_packet_ids(packets: list[dict[str, Any]], order: dict[str, Any]) -> list[str]:
    return [str(p.get("child_id") or "?") for p in packets if packet_is_stale(p, order)]


def die_on_stale_packets(
    packets: list[dict[str, Any]], order: dict[str, Any], wave: int
) -> None:
    ids = stale_packet_ids(packets, order)
    if ids:
        die(f"stale packets in wave {wave}: {', '.join(ids)}; run of next-wave")


def packets_all_stale(packets: list[dict[str, Any]], order: dict[str, Any]) -> bool:
    return bool(packets) and len(stale_packet_ids(packets, order)) == len(packets)


class PacketRevStale:
    """ORDER.rev vs packet.order_rev. Pulse STALE is a different lens."""

    ACTION = PACKET_REV_STALE_ACTION
    LABEL = "UNPACK --FORCE"
    WARN_KIND = "order_rev_stale"
    PATCH_REFUSE_KIND = "patch_rev_stale_flying"
    PATCH_NEXT = "hold"
    DETAIL = (
        "ORDER.rev staled every packet; of unpack --force --child-id <id> "
        "(scratch kept); or of next-wave; do not spawn"
    )
    PATCH_DETAIL = (
        "of patch refused: flying spawn(s) would PacketRevStale every packet; "
        "next: HOLD — continue existing packets. constraints before first pack. "
        "rewrite: UNPACK --FORCE — of unpack --force --child-id <id> then of patch"
    )

    @staticmethod
    def note(count: int, wave: int) -> str:
        n = int(count)
        w = int(wave)
        return (
            f"this bumps ORDER.rev and stales {n} packet(s) in wave {w}; "
            "a child without a residual can no longer be re-spawned"
        )

    @staticmethod
    def would_stale(
        root: Path, wave: int, order: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Packed children this patch actually staled (bind/identity, not rev).

        The note used to count every packed child, so a notes/backlog patch
        claimed victims it never had (dogfood #455 F2). Notes/hints/backlog
        are outside ``order_bind_digest``; only a bind change stales.
        """
        return [
            pkt
            for pkt in packed_children(root, wave)
            if packet_is_stale(pkt, order)
        ]

    @staticmethod
    def emit_note(count: int, wave: int) -> None:
        if int(count) <= 0:
            return
        msg = PacketRevStale.note(count, wave)
        if json_events_enabled():
            emit_event(
                "warning", ok=True, kind=PacketRevStale.WARN_KIND, message=msg
            )
            return
        print(f"of: note — {msg}", file=sys.stderr)

    @staticmethod
    def launched_flying(root: Path, wave: int) -> list[dict[str, Any]]:
        """Spawned + still flying. Packed-only leftover is not this tax."""
        return [
            pkt
            for pkt in packed_children(root, wave)
            if SpawnRecord.present(root, pkt) and SpawnRecord.flying(root, pkt)
        ]

    @staticmethod
    def patch_refuse_msg(count: int, wave: int) -> str:
        n = int(count)
        w = int(wave)
        return (
            f"flying spawn(s) in wave {w}: {n}; "
            "ORDER.rev bump PacketRevStales every packet. "
            "next: HOLD — continue existing packets. "
            "constraints before first pack. "
            "rewrite: UNPACK --FORCE — of unpack --force --child-id <id> "
            "then of patch"
        )

    @staticmethod
    def refuse_patch(
        root: Path, wave: int, order: dict[str, Any] | None = None
    ) -> None:
        flying = PacketRevStale.launched_flying(root, wave)
        if not flying:
            return
        if order is not None:
            new_bind = order_bind_digest(order)
            stale = [
                pkt
                for pkt in flying
                if not str(pkt.get("order_bind") or "")
                or str(pkt.get("order_bind") or "") != new_bind
            ]
            if not stale:
                return
        die(
            PacketRevStale.patch_refuse_msg(len(flying), wave),
            kind=PacketRevStale.PATCH_REFUSE_KIND,
        )


def complete_stale_wave_recoverable(
    root: Path,
    packets: list[dict[str, Any]],
    order: dict[str, Any],
) -> bool:
    """True when every packet is stale vs live ORDER but residuals still bind.

    Leader patch bumps ORDER.rev and would otherwise deadlock: resume prints
    next-wave, integrate refuses stale identity, next-wave wants a report.
    A complete stale wave may still be reduced using packet-bound residuals.
    """
    if not packets_all_stale(packets, order):
        return False
    for packet in packets:
        path = packet_residual_file(root, packet)
        if path is None:
            return False
        data = _read_json_object(path)
        if data is None:
            return False
        if validate_residual_for_packet(data, packet, root):
            return False
    return True


def landable_wave(root: Path, order: dict[str, Any], start: int) -> int:
    """Skip dirs that still hold packets from a different field."""
    wave = int(start)
    while True:
        packets = packed_children(root, wave)
        if not stale_packet_ids(packets, order):
            return wave
        wave += 1


def child_is_packed(root: Path, wave: int, child_id: str | None) -> bool:
    if not child_id:
        return False
    require_child_id(child_id)
    pdir = wave_dir(int(wave), root) / "packets"
    if (pdir / f"{child_id}.json").is_file():
        return True
    for pkt in packed_children(root, wave):
        if pkt.get("child_id") == child_id:
            return True
    return False


def packet_residual_file(root: Path, packet: dict[str, Any]) -> Path | None:
    rel = packet.get("residual_path")
    return published_residual_file(root, str(rel)) if rel else None


def published_residual_file(root: Path, rel: str) -> Path | None:
    """Physical field-home residual, else a leftover canonical write (#48)."""
    cache_key = None
    if read_scope_active():
        cache_key = (
            "published_residual",
            str(root),
            str(field_home(root)),
            str(rel),
        )
        cached = read_cache_get(cache_key, _CACHE_MISSING)
        if cached is not _CACHE_MISSING:
            return cached
    physical = physical_artifact_path(root, rel, "packet residual_path")
    result: Path | None = None
    if dir_exists(physical.parent) and physical.is_file():
        result = physical
    elif not dir_exists(physical.parent):
        result = None
    else:
        leftover = safe_relative_path(root, rel, "packet residual_path")
        if leftover != physical and dir_exists(leftover.parent) and leftover.is_file():
            result = leftover
    if cache_key is not None:
        read_cache_set(cache_key, result)
    return result


def require_packet_residual(root: Path, packet: dict[str, Any]) -> Path:
    child = packet.get("child_id") or "?"
    rel = packet.get("residual_path")
    if not rel:
        die(f"packet {child} missing residual_path")
    require_packet_artifact_paths(root, packet)
    if SpawnRecord.review_pending(SpawnRecord.load(root, packet)):
        die(f"review pending for {child}: spawn has not settled")
    path = packet_residual_file(root, packet)
    if path is None:
        die(f"missing residual at {rel} (packet residual_path)")
    return path


def packet_residual_missing(root: Path, packet: dict[str, Any]) -> bool:
    rel = packet.get("residual_path")
    if not rel:
        return True
    key: Any = None
    if read_scope_active():
        key = (
            "packet_residual_missing",
            str(root),
            str(field_home(root)),
            str(packet.get("child_id") or ""),
            str(packet.get("packet_hash") or ""),
            str(rel),
        )
        cached = read_cache_get(key, _CACHE_MISSING)
        if cached is not _CACHE_MISSING:
            return bool(cached)
    require_packet_artifact_paths(root, packet)
    result = packet_residual_file(root, packet) is None
    if key is not None:
        read_cache_set(key, result)
    return result


def in_flight_children(root: Path, wave: int) -> list[dict[str, Any]]:
    """Packed children still flying. A leftover residual does not hide a live spawn."""
    return [p for p in packed_children(root, wave) if SpawnRecord.flying(root, p)]


_CACHE_MISSING = object()


def scratch_nonempty(root: Path, packet: dict[str, Any]) -> bool:
    rel = packet.get("scratch_dir")
    if not rel:
        return False
    key: Any = None
    if read_scope_active():
        key = (
            "scratch_nonempty",
            str(root),
            str(field_home(root)),
            str(packet.get("child_id") or ""),
            str(rel),
        )
        cached = read_cache_get(key, _CACHE_MISSING)
        if cached is not _CACHE_MISSING:
            return bool(cached)
    require_packet_artifact_paths(root, packet)
    path = _cached_artifact_path(root, rel, "packet scratch_dir")
    result = False
    if dir_exists(path.parent) and path.is_dir():
        try:
            next(path.iterdir())
            result = True
        except StopIteration:
            result = False
    if key is not None:
        read_cache_set(key, result)
    return result


class ScratchBind:
    """sha256 of scratch paths and file bytes at pack. Not mtimes.

    Scratch is keyed by child_id across waves. A match is the prior writer.
    A nonempty mismatch is unwatched work on this packet. ``NextPlan`` stays
    bytes, never mtime.
    """

    KEY = "scratch_bind"

    @staticmethod
    def _of_entries(entries: list[list[str]]) -> str:
        blob = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    @staticmethod
    def _file_sha(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _walk(root: Path, path: Path, entries: list[list[str]]) -> None:
        for child in sorted(path.iterdir(), key=lambda item: item.name):
            rel = child.relative_to(root).as_posix()
            if child.is_symlink():
                entries.append(["l", rel, os.readlink(child)])
                continue
            if child.is_dir():
                entries.append(["d", rel, ""])
                ScratchBind._walk(root, child, entries)
                continue
            if child.is_file():
                entries.append(["f", rel, ScratchBind._file_sha(child)])
                continue
            entries.append(["o", rel, ""])

    @staticmethod
    def digest_tree(path: Path) -> str:
        """Bind of one scratch directory. Missing or empty is one digest."""
        entries: list[list[str]] = []
        if path.is_dir() and not path.is_symlink():
            ScratchBind._walk(path, path, entries)
        return ScratchBind._of_entries(entries)

    @staticmethod
    def digest(root: Path, packet: dict[str, Any]) -> str:
        rel = packet.get("scratch_dir")
        if not rel:
            return ScratchBind._of_entries([])
        key: Any = None
        if read_scope_active():
            key = (
                "scratch_digest",
                str(root),
                str(field_home(root)),
                str(packet.get("child_id") or ""),
                str(packet.get("packet_hash") or ""),
                str(rel),
            )
            cached = read_cache_get(key, _CACHE_MISSING)
            if cached is not _CACHE_MISSING:
                return str(cached)
        require_packet_artifact_paths(root, packet)
        path = _cached_artifact_path(root, str(rel), "packet scratch_dir")
        if not dir_exists(path.parent):
            result = ScratchBind._of_entries([])
        else:
            result = ScratchBind.digest_tree(path)
        if key is not None:
            read_cache_set(key, result)
        return result

    @staticmethod
    def blocks(root: Path, packet: dict[str, Any]) -> bool:
        """True when scratch is an unwatched writer on this packet.

        No bind (pre-field packets): any nonempty scratch, as before.
        A matching bind is leftover bytes from before this packet.
        An empty tree is not a writer, even if files were removed.
        Unreadable bytes fail closed.
        """
        recorded = packet.get(ScratchBind.KEY)
        legacy = not (isinstance(recorded, str) and re.fullmatch(r"[0-9a-f]{64}", recorded))
        if legacy:
            return scratch_nonempty(root, packet)
        if not scratch_nonempty(root, packet):
            return False
        try:
            current = ScratchBind.digest(root, packet)
        except OSError:
            return True
        return current != recorded


def truncate_slice(text: str, limit: int = SLICE_BRIEF_CHARS) -> str:
    one = " ".join(str(text or "").split())
    if len(one) <= limit:
        return one
    if limit <= 3:
        return one[:limit]
    return one[: limit - 3] + "..."


def enforce_wave_child_caps(order: dict[str, Any], packet_count: int) -> None:
    max_c = int(order.get("caps", {}).get("max_children", 4))
    if packet_count > max_c:
        die(f"max_children cap {max_c} reached ({packet_count} packed)")


def slave_md_path() -> Path:
    return skill_root() / "CHILD.md"


def _bound_slave_md_path() -> Path:
    """Prefer of.slave_md_path so tests can patch the public kernel name."""
    import sys

    kernel = sys.modules.get("of")
    fn = getattr(kernel, "slave_md_path", None) if kernel is not None else None
    if fn is not None and fn is not slave_md_path:
        return fn()
    return slave_md_path()


def field_slave_md_path(root: Path) -> Path:
    return of_dir(root) / "SLAVE.md"


def ensure_field_slave_md(root: Path) -> Path | None:
    """Keep a copy of CHILD.md inside the field as `.orderfield/SLAVE.md`.

    The copy travels with the repo, so children reference the frozen
    repo-relative `.orderfield/SLAVE.md` instead of an absolute path on
    the leader's machine (which a container, sandbox, or remote runtime
    cannot read). Refreshed whenever the skill's CHILD.md differs.
    No-op without an ORDER.
    """
    if not order_path(root).exists():
        return None
    src = _bound_slave_md_path()
    dst = field_slave_md_path(root)
    if not src.exists():
        return dst if dst.is_file() else None
    body = src.read_text(encoding="utf-8")
    try:
        current = dst.read_text(encoding="utf-8")
    except OSError:
        current = None
    if current != body:
        # of init's field home is .orderfield/, so this file is a snapshot.
        # dump_text stages it; dump_bytes still refuses a planted symlink.
        dump_text(dst, body)
    return dst


def slave_md() -> str:
    p = _bound_slave_md_path()
    if p.exists():
        return p.read_text(encoding="utf-8")
    return "# Orderfield child\nWrite a residual JSON.\n"


def slave_contract(
    inline: bool = False,
    root: Path | None = None,
    absolute: bool = False,
) -> str:
    """Reference-load the child contract instead of pasting it.

    Prefers the field copy (`.orderfield/SLAVE.md`, repo-relative — portable
    across hosts; frozen protocol path synced from skill CHILD.md) over the
    skill's absolute path. ``absolute=True`` names the resolved field copy so a
    child that runs in a recorded worktree can read it through the field-home
    grant. Falls back to the inline body when no file is on disk, and when the
    caller asks for inline (adapters that do not read local files reliably).
    """
    if inline:
        return slave_md()
    field_copy = field_slave_md_path(root) if root is not None else None
    if field_copy is not None and field_is_file(field_copy):
        if absolute:
            ref = str(field_copy.resolve())
            where = (
                " The path is absolute for this recorded worktree child; "
                "do not look for `.orderfield/` in this checkout."
            )
        else:
            ref = FIELD_SLAVE_MD
            where = (
                " The path is relative to the repo root — "
                "the directory that holds `.orderfield/`."
            )
    elif _bound_slave_md_path().exists():
        ref = str(_bound_slave_md_path())
        where = ""
    else:
        return slave_md()
    return (
        "# Orderfield child — read the contract first\n\n"
        "Before anything else, read this file in full.\n\n"
        f"    {ref}\n\n"
        "It is the doctrine for this turn: slaved mode, allowed and forbidden "
        "actions, the residual schema, proposed_patch keys, and the metrics. "
        "If you cannot read it, say so in the residual instead of guessing."
        + where
        + "\n"
    )


def compact_packet_for_prompt(
    packet: dict[str, Any], root: Path | None = None, *, absolute: bool = False
) -> dict[str, Any]:
    """Prompt ORDER view is compact; canonical disk packet stays full.

    Sibling fields: residual/spec/scratch in the *displayed* JSON are the
    physical field-home paths the child must open. Disk packet stays canonical.
    """
    view = dict(packet)
    embedded = packet.get("order")
    if isinstance(embedded, dict):
        view["order"] = {
            key: embedded[key] for key in PROMPT_ORDER_KEYS if key in embedded
        }
    if root is None:
        return view

    def shown(rel: Any) -> str:
        text = physical_field_rel(root, str(rel))
        return str(root.resolve() / text) if absolute else text

    scope = packet.get("review_scope")
    if isinstance(scope, dict) and scope.get("published"):
        view["review_scope"] = {
            **scope,
            "published": [
                str(root.resolve() / path) if absolute else path
                for path in ReviewScope.publication_paths(root, scope).values()
            ],
        }
    for key in ("residual_path", "scratch_dir", "spec_ref"):
        if view.get(key):
            view[key] = shown(view[key])
    nested = view.get("order")
    if isinstance(nested, dict) and nested.get("spec_ref"):
        nested = dict(nested)
        nested["spec_ref"] = shown(nested["spec_ref"])
        view["order"] = nested
    return view


def _owned_requirement_block(root: Path | None, owned: list[Any]) -> str:
    """Requirement texts this packet may see. Other ids stay out of the prompt."""
    if root is None:
        return ""
    from of.spec import find_requirement, load_requirements

    data = load_requirements(root)
    lines: list[str] = []
    for rid in owned:
        item = find_requirement(data, str(rid))
        text = ""
        if isinstance(item, dict):
            text = str(item.get("text") or "").strip()
        lines.append(f"{rid}: {text}".rstrip())
    if not lines:
        return ""
    return "\n".join(lines) + "\n\n"


def render_prompt(
    packet: dict[str, Any],
    inline: bool = False,
    root: Path | None = None,
) -> str:
    # A recorded worktree has no .orderfield/: every field path is absolute.
    checkout = ScopeWrite.checkout(root, packet) if root is not None else None
    away = checkout is not None and checkout != root.resolve()
    body = slave_contract(inline=inline, root=root, absolute=away)
    if away:
        body += (
            "\n## Your checkout\n\n"
            f"Work only in this git worktree: `{checkout}`\n"
            "Product paths in this packet are relative to it. Read, edit and "
            f"run product files there, never in `{root.resolve()}`: the gates "
            "judge the worktree only. Field paths (`.orderfield/`) below are "
            "absolute. `result_ref` may be such a path, or a product path "
            "relative to the worktree.\n"
        )

    def shown(rel: Any) -> str:
        text = physical_field_rel(root, str(rel)) if root is not None else str(rel)
        return str(root.resolve() / text) if away and text else text

    role = str(packet.get("role") or "")
    contract = ROLE_CONTRACTS.get(role)
    if contract:
        body += f"\n## Role contract — {role}\n\n{contract}\n"
    body += "\n" + PROMPT_NO_PERSONA + "\n"
    view = compact_packet_for_prompt(packet, root=root, absolute=away)
    scope = view.get("review_scope")
    if isinstance(scope, dict) and role in ReviewScope.REVIEW_ROLES:
        body += ReviewScope.prompt_block(role, scope)
    pinned_map = packet.get("pinned_contracts")
    if isinstance(pinned_map, dict) and pinned_map:
        pinned_lines = [
            f"- `{p}` (sha256={sha[:12]}…)" for p, sha in sorted(pinned_map.items())
        ]
        body += (
            "\n## Pinned contracts (read-only for children)\n\n"
            "Do not edit these shared interface files; any modification is "
            "rejected by ScopeWrite at collect:\n"
            + "\n".join(pinned_lines)
            + "\n"
        )
    spec_ref = packet.get("spec_ref") or (packet.get("order") or {}).get("spec_ref")
    # Paths a child must open resolve to the physical field home (sibling
    # fields live under .orderfield/fields/<id>/); the packet JSON stays canonical.
    spec_ref_physical = shown(spec_ref) if spec_ref else spec_ref
    residual_physical = shown(packet["residual_path"])
    scratch_physical = shown(packet.get("scratch_dir") or "")
    if spec_ref:
        owned = packet.get("owns_requirements") or []
        paths = packet.get("owns_paths") or []
        path_line = (
            "This packet may write product paths: " + ", ".join(paths) + ".\n"
            if paths
            else ""
        )
        owns_line = (
            "This packet owns: " + ", ".join(owned) + ".\n"
            if owned
            else "This packet declared no owns_requirements.\n"
        ) + path_line
        if owned:
            spec_read = (
                "Act only on the owned requirement text below. "
                "Do not open, implement, or cite any other requirement id. "
                "Do not write `.orderfield/checks`.\n\n"
                + _owned_requirement_block(root, owned)
            )
        else:
            spec_read = (
                "Read this file in full before acting — it is the verbatim user brief:\n\n"
                f"    {spec_ref_physical}\n\n"
            )
        body += (
            "\n## Binding specification\n\n"
            "ORDER may compress reasoning. It must not compress the contract.\n"
            "The packet fits on one screen. The specification does not have to.\n"
            + spec_read
            + "The slice is a cut of work determined from SPEC + ORDER together. "
            "It does not replace the specification. "
            "CLI, schemas, types, exit codes, invariants, and deliverables in SPEC "
            "outrank a compressed mission or done_when.\n"
            + owns_line
            + "Before writing the residual, contrast Intent (SPEC.md) vs Delivered "
            "(your files) vs missing. Gaps against SPEC are threshold, not done. "
            "Internal unit tests are not the public contract.\n"
        )
        if role == "verifier":
            body += (
                "This is the close-the-loop review: SPEC ↔ ORDER ↔ public surface. "
                "Prefer evidence receipts and published artifacts over "
                "implementer narrative. A receipt that fails the deterministic "
                "gate is not green. "
                "Exercise the CLI/HTTP/file format named in SPEC, not only the "
                "library behind it. Pair-shaped requirements need both sides. "
                "Stamp of spec --verified-contract ID [--both-sides]. "
                "VERIFIED_INTERNAL does not close a contract-surface requirement. "
                "The loop is not resolved until of contrast exits 0.\n"
            )
    order_rel = shown(".orderfield/ORDER.json")
    text = (
        body
        + "\n\n---\n\n# Slaving packet\n\n```json\n"
        + json.dumps(
            view,
            indent=2,
            ensure_ascii=False,
        )
        + "\n```\n\n"
        + PROMPT_ORDER_READ
        + f" (`{order_rel}`).\n"
        + "Write the residual to `"
        + str(residual_physical)
        + "`. Do not mutate `.orderfield/ORDER.json`.\n"
        + "Your scratch directory (heartbeat `PULSE` lives here): `"
        + str(scratch_physical)
        + "`.\n"
    )
    if packet_has_identity(packet):
        text += (
            "The residual must echo these packet identity fields exactly: "
            + ", ".join(PACKET_IDENTITY_FIELDS)
            + ".\n"
        )
        wave = packet.get("wave")
        child = str(packet.get("child_id") or "")
        if isinstance(wave, int) and CHILD_ID_RE.fullmatch(child):
            template = shown(canonical_template_rel(wave, child))
            text += (
                f"Start from `{template}` (identity prefilled): copy it to the "
                "residual path and fill status, result_ref, residual, metrics.\n"
            )
    if root is not None and scratch_nonempty(root, packet):
        text += "\nContinue from nonempty scratch. Do not restart the slice.\n"
    return text


def extract_json_object(text: str) -> Any | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return None


def completed_children(root: Path, wave: int) -> list[dict[str, Any]]:
    return [p for p in packed_children(root, wave) if not SpawnRecord.flying(root, p)]


def try_load_packet_residual(root: Path, packet: dict[str, Any]) -> dict[str, Any] | None:
    path = packet_residual_file(root, packet)
    if path is None:
        return None
    return _read_json_object(path)


def owned_path_presence(root: Path, path: str) -> str:
    text = posix_owns_path(path)
    if not text:
        return "missing"
    rel = Path(text)
    if rel.is_absolute() or ".." in rel.parts:
        return "missing"
    return "present" if (root / rel).is_file() else "missing"
