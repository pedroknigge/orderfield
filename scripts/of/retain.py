"""Episodic retention / gc: plan, unlink, tree budget, HITL keep/drop."""
from __future__ import annotations

import hashlib
import os
import re
import time
from contextlib import nullcontext
from pathlib import Path

from of.field import (
    ActiveField,
    FieldLockBusy,
    PHASES,
    _read_json_object,
    _symlink_component,
    die,
    field_home,
    field_is_open,
    field_lock,
    field_rel,
    fields_dir,
    list_field_homes,
    load_order,
    load_state,
    of_dir,
    parse_utc,
    require_field_id,
    require_physical_under,
    state_path,
    utc_now,
    using_field_home,
)
from of.wal import FieldWal, dump_json, field_generation, read_cache_get, read_cache_set, read_scope_active

_CACHE_MISSING = object()
RETENTION_DAYS = 30
RETENTION_SECONDS = RETENTION_DAYS * 24 * 3600
# Non-risky ephemeral (logs/spawns/prompts/ingest/spec-log/archives/
# completed-child scratch). Contract residuals still use RETENTION_DAYS.
SAFE_RETENTION_DAYS = 7
SAFE_RETENTION_SECONDS = SAFE_RETENTION_DAYS * 24 * 3600
TREE_BUDGET_BYTES = 64 * 1024 * 1024
SCRATCH_CHILD_BUDGET_BYTES = 8 * 1024 * 1024
OF_GC_BUDGET_ENV = "OF_GC_BUDGET"
OF_NO_GC_AUTO_ENV = "OF_NO_GC_AUTO"
GC_STAMP_NAME = "gc-stamp.json"
GC_KEEP_NAME = "gc-keep.json"


def artifact_age_seconds(path: Path) -> float | None:
    try:
        return max(0.0, time.time() - path.stat().st_mtime)
    except OSError:
        return None


def artifact_older_than_retention(path: Path) -> bool:
    age = artifact_age_seconds(path)
    return age is not None and age > RETENTION_SECONDS


def artifact_older_than_safe(path: Path) -> bool:
    age = artifact_age_seconds(path)
    return age is not None and age > SAFE_RETENTION_SECONDS


def tree_budget_bytes() -> int:
    raw = (os.environ.get(OF_GC_BUDGET_ENV) or "").strip()
    if raw:
        try:
            n = int(raw)
            if n > 0:
                return n
        except ValueError:
            pass
    return TREE_BUDGET_BYTES


def format_bytes(n: int) -> str:
    x = float(max(0, n))
    for unit in ("B", "KB", "MB", "GB"):
        if x < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(x)}B"
            return f"{x:.1f}{unit}"
        x /= 1024.0
    return f"{x:.1f}GB"


def directory_bytes(path: Path) -> int:
    if path.is_symlink() or not path.exists():
        return 0
    key = None
    if read_scope_active():
        key = ("directory_bytes", str(path))
        cached = read_cache_get(key, _CACHE_MISSING)
        if cached is not _CACHE_MISSING:
            return int(cached)
    if path.is_file():
        try:
            total = int(path.stat().st_size)
        except OSError:
            total = 0
        if key is not None:
            read_cache_set(key, total)
        return total
    def sum_dir(cur: str) -> int:
        subtotal = 0
        try:
            with os.scandir(cur) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            subtotal += sum_dir(entry.path)
                        elif not entry.is_symlink():
                            subtotal += int(entry.stat(follow_symlinks=False).st_size)
                    except OSError:
                        continue
        except OSError:
            return subtotal
        return subtotal

    total = sum_dir(str(path))
    if key is not None:
        read_cache_set(key, total)
    return total


def residual_still_useful(
    residual: dict[str, Any] | None,
    path: Path,
    order: dict[str, Any],
    current_wave: int,
) -> tuple[bool, str]:
    """Keep a residual only if it still serves the live field."""
    if residual is None:
        if artifact_older_than_retention(path):
            return False, f"garbage-unreadable age>{RETENTION_DAYS}d"
        return False, "unreadable-residual"
    oid = residual.get("order_id")
    if oid and oid != order.get("id"):
        return False, "inapplicable-order"
    wave = residual.get("wave")
    try:
        wave_n = int(wave) if wave is not None else None
    except (TypeError, ValueError):
        wave_n = None
    if wave_n == int(current_wave):
        return True, "current-wave"
    if artifact_older_than_retention(path):
        return False, f"history age>{RETENTION_DAYS}d"
    if oid == order.get("id"):
        return True, "live-order"
    return True, "recent"


def learning_applicable(item: dict[str, Any], order: dict[str, Any]) -> tuple[bool, str]:
    from of.learn import learning_kind
    from of.regime import closed_phases
    if learning_kind(item) == "protocol":
        return True, "protocol"
    oid = item.get("order_id")
    if oid and oid != order.get("id"):
        return False, "inapplicable-order"
    phase = item.get("phase")
    if isinstance(phase, str) and phase in PHASES:
        current = str(order.get("phase"))
        closed = set(closed_phases(order))
        if phase != current and phase in closed:
            return False, "inapplicable-phase"
    return True, "applicable"


def _retention_action(
    action: str, rel: str, reason: str
) -> dict[str, str]:
    return {"action": action, "path": rel, "reason": reason}


def _home_wave_child_ids(home: Path, wave: int) -> set[str]:
    ids: set[str] = set()
    pdir = home / "waves" / f"{wave:03d}" / "packets"
    if not pdir.is_dir() or pdir.is_symlink():
        return ids
    for path in pdir.glob("*.json"):
        if path.is_symlink() or not path.is_file():
            continue
        data = _read_json_object(path) or {}
        cid = data.get("child_id") or path.stem
        ids.add(str(cid))
    return ids


def _home_residual_child_ids(home: Path, wave: int) -> set[str]:
    ids: set[str] = set()
    rdir = home / "waves" / f"{wave:03d}" / "residuals"
    if not rdir.is_dir() or rdir.is_symlink():
        return ids
    for path in rdir.glob("*.json"):
        if path.is_symlink() or not path.is_file():
            continue
        data = _read_json_object(path) or {}
        ids.add(str(data.get("child_id") or path.stem))
    return ids


def _ephemeral_dump_reason(
    path: Path, *, closed: bool, over_budget: bool = False
) -> str | None:
    if closed:
        return "closed-ephemeral"
    if artifact_older_than_safe(path):
        return f"safe age>{SAFE_RETENTION_DAYS}d"
    if over_budget:
        return "over-budget-ephemeral"
    return None


def gc_stamp_path(root: Path) -> Path:
    return of_dir(root) / GC_STAMP_NAME


def gc_keep_path(root: Path) -> Path:
    return of_dir(root) / GC_KEEP_NAME


def load_gc_keep(root: Path) -> dict[str, Any]:
    data = _read_json_object(gc_keep_path(root)) or {}
    fields = data.get("fields") if isinstance(data, dict) else {}
    return fields if isinstance(fields, dict) else {}


def save_gc_keep(root: Path, fields: dict[str, Any]) -> None:
    dump_json(
        gc_keep_path(root),
        {"fields": fields, "updated_at": utc_now()},
    )


def write_gc_stamp(
    root: Path,
    dumped: int,
    orphans: list[dict[str, Any]] | None = None,
) -> None:
    prev = _read_json_object(gc_stamp_path(root)) or {}
    kept: list[Any] = []
    if isinstance(prev, dict) and isinstance(prev.get("orphans"), list):
        kept = list(prev["orphans"])
    if orphans:
        kept.extend(orphans)
    payload: dict[str, Any] = {"at": utc_now(), "dumped": int(dumped)}
    if kept:
        payload["orphans"] = kept
    dump_json(gc_stamp_path(root), payload)


def keep_field_is_fresh(
    record: Any, current_size: int
) -> bool:
    if not isinstance(record, dict):
        return False
    at = parse_utc(record.get("kept_at"))
    if at is None:
        return False
    if time.time() - at > SAFE_RETENTION_SECONDS:
        return False
    try:
        kept_size = int(record.get("size") or 0)
    except (TypeError, ValueError):
        kept_size = 0
    if kept_size > 0 and current_size >= kept_size * 2:
        return False
    return True


def tree_usage(root: Path) -> dict[str, Any]:
    """Kernel-verifiable size of `.orderfield/` plus per-field rows."""
    field = of_dir(root)
    total = directory_bytes(field)
    budget = tree_budget_bytes()
    rows: list[dict[str, Any]] = []
    for fid, home, order in list_field_homes(root):
        size = directory_bytes(home)
        scratch_root = home / "work" / "scratch"
        scratch = directory_bytes(scratch_root)
        fat_child = ""
        fat_bytes = 0
        if scratch_root.is_dir() and not scratch_root.is_symlink():
            for child in scratch_root.iterdir():
                if not child.is_dir() or child.is_symlink():
                    continue
                n = directory_bytes(child)
                if n > fat_bytes:
                    fat_bytes = n
                    fat_child = child.name
        rows.append(
            {
                "id": fid,
                "open": field_is_open(order),
                "size": size,
                "scratch": scratch,
                "fat_child": fat_child,
                "fat_bytes": fat_bytes,
                "mission": str(order.get("mission") or ""),
                "home": field_rel(root, home),
            }
        )
    over = total > budget or any(
        r["open"] and r["fat_bytes"] > SCRATCH_CHILD_BUDGET_BYTES for r in rows
    )
    return {
        "total": total,
        "budget": budget,
        "over": over,
        "fields": rows,
    }


def field_keep_silences(root: Path, usage: dict[str, Any]) -> bool:
    """True when every over-budget open field has a fresh keep record."""
    keeps = load_gc_keep(root)
    open_hot = [
        r
        for r in usage.get("fields") or []
        if r.get("open")
        and (
            r.get("size", 0) > usage.get("budget", 0)
            or r.get("fat_bytes", 0) > SCRATCH_CHILD_BUDGET_BYTES
        )
    ]
    if not open_hot:
        return not bool(usage.get("over"))
    return all(keep_field_is_fresh(keeps.get(str(r["id"])), int(r["size"])) for r in open_hot)


def print_audit_block(root: Path, usage: dict[str, Any] | None = None) -> None:
    usage = usage or tree_usage(root)
    keeps = load_gc_keep(root)
    held = field_keep_silences(root, usage)
    flag = "HELD" if held and usage.get("over") else ("OVER" if usage.get("over") else "OK")
    print(
        f"audit        {flag}  {format_bytes(int(usage['total']))} / "
        f"{format_bytes(int(usage['budget']))}  fields={len(usage.get('fields') or [])}"
    )
    for row in sorted(usage.get("fields") or [], key=lambda r: -int(r.get("size") or 0)):
        state = "open" if row.get("open") else "closed"
        extra = ""
        if row.get("fat_child") and int(row.get("fat_bytes") or 0) > SCRATCH_CHILD_BUDGET_BYTES:
            extra = (
                f"  child={row['fat_child']}:{format_bytes(int(row['fat_bytes']))}"
            )
        kept = keep_field_is_fresh(keeps.get(str(row["id"])), int(row["size"]))
        keep_mark = " keep" if kept else ""
        print(
            f"  size {row['id']:16} {state:6} {format_bytes(int(row['size'])):>8}  "
            f"scratch={format_bytes(int(row.get('scratch') or 0))}"
            f"{extra}{keep_mark}"
        )
    if usage.get("over") and not held:
        suffix = ""
        if any(row.get("open") for row in usage.get("fields") or []):
            suffix = "  (before close)"
        print(
            "next         of gc | of gc --audit (plan only) | "
            "of gc --keep-field <id> | "
            f"of gc --drop-field <id>{suffix}"
        )


class AuditPressure:
    """Doctor / pre-close warn when tree audit is OVER or scratch is fat.

    Reuses tree_usage / print_audit_block / field_keep_silences.
    Advisory WARN, not FAIL, not a close gate. Media is fat scratch
    (no MIME scanner).
    """

    NOTE = (
        "audit OVER or fat scratch — of gc before close "
        "(--audit is plan-only; not field FAIL)"
    )
    NEXT = (
        "of gc | of gc --audit (plan only) | of gc --keep-field <id> | "
        "shrink scratch then of close"
    )

    @staticmethod
    def document(
        root: Path, usage: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        usage = usage or tree_usage(root)
        held = field_keep_silences(root, usage)
        over = bool(usage.get("over"))
        return {
            "over": over,
            "held": held,
            "hot": over and not held,
            "total": int(usage.get("total") or 0),
            "budget": int(usage.get("budget") or 0),
            "usage": usage,
        }

    @staticmethod
    def doctor_lines(root: Path) -> tuple[list[str], bool]:
        doc = AuditPressure.document(root)
        usage = doc["usage"]
        if doc["held"] and doc["over"]:
            flag = "HELD"
        elif doc["over"]:
            flag = "OVER"
        else:
            flag = "OK"
        lines = [
            f"  audit         {flag}  {format_bytes(doc['total'])} / "
            f"{format_bytes(doc['budget'])}"
        ]
        if not doc["hot"]:
            return lines, False
        for row in usage.get("fields") or []:
            fat = int(row.get("fat_bytes") or 0)
            child = str(row.get("fat_child") or "")
            if child and fat > SCRATCH_CHILD_BUDGET_BYTES:
                lines.append(
                    f"  scratch       {row['id']}  child={child}:"
                    f"{format_bytes(fat)}"
                )
        lines.append(f"  note          {AuditPressure.NOTE}")
        lines.append(f"  next          {AuditPressure.NEXT}")
        return lines, True

    @staticmethod
    def emit(root: Path) -> bool:
        """Print the existing audit block plus before-close note when hot."""
        doc = AuditPressure.document(root)
        if not doc["hot"]:
            return False
        print_audit_block(root, doc["usage"])
        print(f"note         {AuditPressure.NOTE}")
        return True


class Deliverable:
    """Promote the field deliverable out of work/scratch before close wipes it.

    Dogfood: ``of close`` wiped ``work/scratch/leader/FINAL.md`` (the analysis
    the user asked for). Before ClosedScratch.wipe the kernel copies
    ``work/scratch/leader/FINAL.md`` to ``<field>/FINAL.md``, other leader
    ``*.md`` to ``<field>/deliverables/leader/``, and every residual
    ``result_ref`` that lives in scratch to ``<field>/deliverables/<child>/``.
    A copy that fails or does not verify dies before the close stamp.
    """

    FINAL = "FINAL.md"
    DIR = "deliverables"

    @staticmethod
    def _copy(src: Path, dest: Path, home: Path) -> Path:
        import hashlib

        from of.field import verify_no_symlink_under, write_field_bytes

        # dest is under the field home, whose subdirs a child can plant as symlinks.
        # Refuse any symlinked component instead of following it out of the field,
        # and do not carry the source's mode bits (no child-chosen executable copy).
        verify_no_symlink_under(home, dest)
        try:
            payload = src.read_bytes()
            leaf = write_field_bytes(home, dest, payload)
            ok = (
                hashlib.sha256(payload).hexdigest()
                == hashlib.sha256(leaf.read_bytes()).hexdigest()
            )
        except OSError as exc:
            die(
                f"of close refused: deliverable {src} would be lost "
                f"(copy failed: {exc}); leader: fix the path and re-run of close"
            )
        if not ok:
            die(f"of close refused: deliverable copy of {src} did not verify")
        return leaf

    @staticmethod
    def _result_refs(root: Path, home: Path, scratch: Path) -> list[tuple[str, Path]]:
        from of.field import physical_artifact_path

        out: list[tuple[str, Path]] = []
        waves = home / "waves"
        if not waves.is_dir():
            return out
        for res_path in sorted(waves.glob("*/residuals/*.json")):
            doc = _read_json_object(res_path)
            if not doc:
                continue
            ref = str(doc.get("result_ref") or "").strip()
            if not ref:
                continue
            try:
                src = physical_artifact_path(root, ref, "result_ref")
            except SystemExit:
                continue
            try:
                src.resolve().relative_to(scratch.resolve())
            except (OSError, ValueError):
                continue
            if src.is_file() and not src.is_symlink():
                out.append((res_path.stem, src))
        return out

    @staticmethod
    def promote(root: Path, home: Path | None = None) -> list[Path]:
        home = home or field_home(root)
        scratch = home / "work" / "scratch"
        if not scratch.is_dir() or scratch.is_symlink():
            return []
        done: list[Path] = []
        leader = scratch / "leader"
        final = leader / Deliverable.FINAL
        if final.is_file() and not final.is_symlink():
            done.append(Deliverable._copy(final, home / Deliverable.FINAL, home))
        if leader.is_dir() and not leader.is_symlink():
            for md in sorted(leader.glob("*.md")):
                if md.name == Deliverable.FINAL or md.is_symlink():
                    continue
                done.append(
                    Deliverable._copy(md, home / Deliverable.DIR / "leader" / md.name, home)
                )
        for child, src in Deliverable._result_refs(root, home, scratch):
            try:
                rel = src.resolve().relative_to((scratch / child).resolve())
            except (OSError, ValueError):
                rel = Path(src.name)
            done.append(Deliverable._copy(src, home / Deliverable.DIR / child / rel, home))
        return done

    @staticmethod
    def cited_after_close(
        root: Path, result_ref: str, child: str | None = None
    ) -> str | None:
        """Resume note when a scratch ``result_ref`` is gone (#351).

        ``child`` is the residual's child id: promote files a cite under it.
        ``None`` when the cited file is still on disk, or the cite is not
        under ``work/scratch``. ``promoted    <path>`` when the close copy
        survived. ``not promoted (scratch wiped)`` when the field closed and
        no copy exists; ``missing     (not on disk)`` while it is open.
        Does not rewrite the residual.
        """
        from of.field import physical_field_rel

        text = str(result_ref or "").strip()
        if not text:
            return None
        raw = Path(text)
        if raw.is_absolute():
            try:
                rel = raw.resolve().relative_to(root.resolve()).as_posix()
            except (OSError, ValueError):
                return None
        else:
            rel = raw.as_posix()
            if rel.startswith("./"):
                rel = rel[2:]
        rel = physical_field_rel(root, rel)  # a sibling field's real home
        cited = root / rel
        try:
            if cited.is_file() and not cited.is_symlink():
                return None
        except OSError:
            return None
        parts = tuple(Path(rel).parts)
        scratch_at = None
        for index in range(len(parts) - 1):
            if parts[index] == "work" and parts[index + 1] == "scratch":
                scratch_at = index
                break
        if scratch_at is None or scratch_at + 2 >= len(parts):
            return None
        owner = parts[scratch_at + 2]
        rest = (
            Path(*parts[scratch_at + 3:])
            if scratch_at + 3 < len(parts)
            else None
        )
        home = root.joinpath(*parts[:scratch_at])
        candidates: list[Path] = []
        if rest is not None and rest.parts:
            # Mirror promote(): filed under the residual's child, at the
            # path inside its own scratch, else by file name.
            filer = child or owner
            inner = rest if filer == owner else Path(rest.name)
            candidates.append(home / Deliverable.DIR / filer / inner)
            if owner == "leader" and rest.as_posix() == Deliverable.FINAL:
                candidates.append(home / Deliverable.FINAL)
        for cand in candidates:
            try:
                if cand.is_file() and not cand.is_symlink():
                    return f"promoted    {field_rel(root, cand)}"
            except OSError:
                continue
        if (home / "CLOSE.json").is_file():
            return "not promoted (scratch wiped)"
        return "missing     (not on disk)"

    @staticmethod
    def emit(root: Path, paths: list[Path]) -> None:
        for path in paths:
            print(f"deliverable {field_rel(root, path)}")


class EvidenceStore:
    """Content-addressed home for the evidence CLOSE.json binds.

    ``<field>/deliverables/evidence/<sha256><suffix>``. Close copies every
    bound residual, receipt, receipt source and requirement proof there
    before the stamp; ClosedScratch.wipe re-copies any bound original whose
    copy is missing before it deletes scratch. So close moves cited
    evidence instead of wiping it. ``evidence`` paths are field-home
    relative, so ``of gc --archive-field`` keeps them valid.
    """

    DIR = "deliverables/evidence"
    LISTS = ("residuals", "receipts", "requirements")

    @staticmethod
    def digest(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def rel_for(sha: str, src: Path) -> str:
        suffix = src.suffix if re.fullmatch(r"\.[A-Za-z0-9]{1,12}", src.suffix) else ""
        return f"{EvidenceStore.DIR}/{sha}{suffix}"

    @staticmethod
    def _copy_ok(src: Path, dest: Path, sha: str, home: Path) -> bool:
        """Copy and re-hash inside ``home``, following no symlinked component. False
        when the copy cannot be made, escapes the home, or does not verify."""
        from of.field import write_field_bytes

        try:
            if dest.is_file() and not dest.is_symlink():
                if EvidenceStore.digest(dest.read_bytes()) == sha:
                    return True
            payload = src.read_bytes()
            if EvidenceStore.digest(payload) != sha:
                return False
            leaf = write_field_bytes(home, dest, payload)
            return EvidenceStore.digest(leaf.read_bytes()) == sha
        except (OSError, SystemExit):
            return False

    @staticmethod
    def archive(home: Path, src: Path, sha: str) -> str:
        """Copy one bound file into the store before the stamp. Dies if it cannot."""
        rel = EvidenceStore.rel_for(sha, src)
        if not EvidenceStore._copy_ok(src, home / rel, sha, home):
            die(
                f"of close refused: evidence {src} would be lost "
                "(copy failed or bytes changed); re-run of close"
            )
        return rel

    @staticmethod
    def residuals(home: Path) -> list[tuple[Path, dict[str, Any] | None, bool, list[str]]]:
        """Every wave residual: ``(path, doc, valid_done, cited_receipt_rels)``.

        ``valid_done`` = parsed, no ``.invalid.txt`` sibling, ``status=done``:
        collect already gated its receipts, so they are accepted evidence.
        """
        from of.receipt import EvidenceReceipt
        waves = home / "waves"
        if not waves.is_dir() or waves.is_symlink():
            return []
        out: list[tuple[Path, dict[str, Any] | None, bool, list[str]]] = []
        for path in sorted(waves.glob("*/residuals/*.json")):
            if path.is_symlink():
                continue
            res = _read_json_object(path)
            invalid = path.with_suffix(path.suffix + ".invalid.txt").exists()
            done = res is not None and not invalid and res.get("status") == "done"
            rem = (res or {}).get("residual")
            evidence = str(rem.get("evidence") or "") if isinstance(rem, dict) else ""
            rels = [str(r) for r in EvidenceReceipt.verifier_inputs(evidence)["receipts"]]
            out.append((path, res, done, rels))
        return out

    @staticmethod
    def cited(root: Path, home: Path) -> set[Path]:
        """Receipts (and their sources) a valid done residual cites, resolved.

        Retention keeps these on an open field: the residual is immutable,
        so dumping its accepted receipt would refuse ``of close`` forever.
        """
        out: set[Path] = set()
        for _path, _res, done, rels in EvidenceStore.residuals(home):
            if not done:
                continue
            for rel in rels:
                out |= EvidenceStore._receipt_files(root, home, rel)
        return out

    @staticmethod
    def _receipt_files(root: Path, home: Path, rel: str) -> set[Path]:
        """A receipt, its source, and the scratch inputs its command ran (#363)."""
        from of.receipt import EvidenceReceipt
        project = root.resolve()
        receipt = (project / rel).resolve()
        loaded = EvidenceReceipt.load_receipt(receipt) or {}
        out = {receipt}
        source = str(loaded.get("source_path") or "")
        if source:
            out.add((project / source).resolve())
        out.update(
            (project / path).resolve()
            for path, _sha in ReceiptInputs.scratch(root, home, loaded)
        )
        return out

    @staticmethod
    def holds(path: Path, sha: str) -> bool:
        """A regular, non-symlink file whose bytes hash to ``sha``."""
        try:
            return (
                path.is_file()
                and not path.is_symlink()
                and EvidenceStore.digest(path.read_bytes()) == sha
            )
        except OSError:
            return False

    @staticmethod
    def entries(doc: dict[str, Any]) -> list[dict[str, Any]]:
        """Every bound ``{path, sha256, evidence}`` row in a CLOSE.json bundle.

        A receipt row carries its ``source`` and the scratch ``inputs`` its
        command ran (#363); each is an archived row of its own.
        """
        out: list[dict[str, Any]] = []
        for key in EvidenceStore.LISTS:
            for row in doc.get(key) or []:
                if not isinstance(row, dict):
                    continue
                if row.get("evidence"):
                    out.append(row)
                extra = [row.get("source"), *(row.get("inputs") or [])]
                out.extend(
                    x for x in extra if isinstance(x, dict) and x.get("evidence")
                )
        return out

    @staticmethod
    def preserve(root: Path, home: Path) -> set[Path]:
        """Archive bound originals whose copy is missing. Returns the ones it could not."""
        doc = _read_json_object(home / "CLOSE.json")
        kept: set[Path] = set()
        if not doc:
            return kept
        from of.field import safe_relative_path

        for row in EvidenceStore.entries(doc):
            sha = str(row.get("sha256") or "")
            rel = str(row.get("path") or "")
            ev = str(row.get("evidence") or "")
            # CLOSE.json is child-writable: accept only the canonical shape the
            # leader itself stamps (deliverables/evidence/<sha>), and contain both
            # ends under the field so an absolute/.. value cannot escape.
            if not re.fullmatch(r"[0-9a-f]{64}", sha) or not rel:
                continue
            try:
                src = safe_relative_path(root, rel, "evidence path", reject_symlinks=True)
            except SystemExit:
                continue
            if ev != EvidenceStore.rel_for(sha, src):
                continue
            try:
                dest = safe_relative_path(home, ev, "evidence copy", reject_symlinks=True)
            except SystemExit:
                continue
            if not src.is_file() or src.is_symlink():
                continue
            if not EvidenceStore._copy_ok(src, dest, sha, home):
                kept.add(src.resolve())
        return kept


class ReceiptInputs:
    """Scratch files a kernel receipt's command ran (#363).

    ``of spec --run`` / packet ``verify_cmd`` hash every argv file inside
    the project before running (``inputs``). Close copies the ones under
    this field's work/scratch into EvidenceStore and the CLOSE.json receipt
    row names where they went, before scratch is wiped. ``of close
    --checklist`` names a receipt whose scratch input is gone and was not
    preserved. Tracked repo files are hashed, never copied.
    """

    @staticmethod
    def scratch(
        root: Path, home: Path, receipt: dict[str, Any]
    ) -> list[tuple[str, str]]:
        """``(path, sha256)`` of each receipt input under ``home``/work/scratch.

        A receipt made before #363, or whose ``inputs`` the leader HMAC does
        not cover, has its scratch files from ``command`` with sha ``""``
        (never bound, so never preserved, never a close gate).
        """
        from of.receipt import KernelVerify

        signed = KernelVerify.signed_input_rows(root, receipt)
        if signed is not None:
            rows = list(signed.items())
        else:
            command = str(receipt.get("command") or "")
            rows = [
                (path, "")
                for path in KernelVerify.argv_paths(root, command, must_exist=False)
            ]
        scratch = (home / "work" / "scratch").resolve()
        project = root.resolve()
        return [
            (path, sha)
            for path, sha in rows
            if scratch in (project / path).resolve().parents
        ]

    @staticmethod
    def kept(root: Path, home: Path, path: str, sha: str) -> bool:
        """The bytes a receipt ran still exist: in place, or in the store."""
        if not sha:
            return (root / path).is_file()
        return any(
            EvidenceStore.holds(cand, sha)
            for cand in (root / path, home / EvidenceStore.rel_for(sha, Path(path)))
        )

    @staticmethod
    def lost(root: Path, home: Path) -> list[dict[str, Any]]:
        """``{receipt, path, gate}`` for every scratch input gone and not preserved.

        ``gate``: a requirement proof, or a receipt a valid ``status=done``
        residual cites, whose input was hashed. ``of close`` refuses it. A
        pre-#363 command path is named, not blocking: nothing could keep it.
        """
        from of.receipt import EvidenceReceipt
        from of.spec import load_requirements

        gates: dict[str, bool] = {}
        for _path, _res, done, rels in EvidenceStore.residuals(home):
            for rel in rels:
                gates[rel] = gates.get(rel, False) or done
        proofs = [
            str(item.get("proof_cite") or "")
            for item in load_requirements(root).get("requirements") or []
            if isinstance(item, dict) and item.get("status") == "verified_contract"
        ]
        gates.update({cite: True for cite in proofs if cite})
        out: list[dict[str, Any]] = []
        for rel in sorted(gates):
            loaded = EvidenceReceipt.load_receipt(root / rel) or {}
            out.extend(
                {"receipt": rel, "path": path, "gate": gates[rel] and bool(sha)}
                for path, sha in ReceiptInputs.scratch(root, home, loaded)
                if not ReceiptInputs.kept(root, home, path, sha)
            )
        return out

    @staticmethod
    def bind(
        root: Path, receipt: dict[str, Any], bind_file: Any
    ) -> list[dict[str, Any]]:
        """CLOSE.json ``inputs`` rows for one receipt's hashed scratch inputs.

        In scratch: ``bind_file(src)`` binds it and queues the archive copy.
        Already in the store (a repaired close after the wipe): named there.
        Gone: ``lost: true`` and no evidence; close refuses it on a gate.
        """
        home = field_home(root)
        rows: list[dict[str, Any]] = []
        for path, sha in ReceiptInputs.scratch(root, home, receipt):
            if not sha:
                continue
            if EvidenceStore.holds(root / path, sha):
                rows.append(bind_file(root / path))
                continue
            row: dict[str, Any] = {
                "path": path,
                "sha256": sha,
                "evidence": EvidenceStore.rel_for(sha, Path(path)),
            }
            if not EvidenceStore.holds(home / row["evidence"], sha):
                row.update(evidence="", lost=True)
            rows.append(row)
        return rows


class ClosedScratch:
    """Wipe this field's work/scratch after a successful close.

    SAT-002 already dumps closed-field scratch on `of gc` (`closed-ephemeral`).
    Close applies that dump immediately so media/node_modules do not linger.
    Wave logs/spawns/prompts use the same ephemeral dirs `_plan_home_waves`
    already classifies as dump when closed. No new verb. Contract files stay.
    Evidence CLOSE.json binds is moved to EvidenceStore first; an original
    that cannot be archived keeps its directory.
    """

    NOTE = "wiped work/scratch (closed-ephemeral)"
    EPHEMERAL_WAVE_SUBS = ("logs", "spawns", "prompts")

    @staticmethod
    def wipe(root: Path, home: Path | None = None) -> int:
        home = home or field_home(root)
        kept = EvidenceStore.preserve(root, home)
        # A child can plant a symlink at home/work (not WAL-walked) so the wipe
        # deletes an outside dir's children. Refuse a symlinked ancestor.
        require_physical_under(home, home / "work" / "scratch")
        n = ClosedScratch._wipe_children(home / "work" / "scratch", kept)
        waves = home / "waves"
        if waves.is_dir() and not waves.is_symlink():
            for wdir in waves.iterdir():
                if not wdir.is_dir() or wdir.is_symlink():
                    continue
                for sub in ClosedScratch.EPHEMERAL_WAVE_SUBS:
                    require_physical_under(home, wdir / sub)
                    n += ClosedScratch._wipe_children(wdir / sub, kept)
        return n

    @staticmethod
    def _wipe_children(path: Path, kept: set[Path] | None = None) -> int:
        if not path.is_dir() or path.is_symlink():
            return 0
        n = 0
        for child in list(path.iterdir()):
            if child.is_symlink():
                continue
            if kept and any(
                k == child.resolve() or child.resolve() in k.parents for k in kept
            ):
                continue
            try:
                _safe_unlink(child)
            except OSError:
                continue
            n += 1
        return n

    @staticmethod
    def emit(wiped: int) -> None:
        if wiped <= 0:
            return
        print(f"scratch     {ClosedScratch.NOTE}  n={wiped}")


def _plan_home_learnings(
    root: Path, home: Path, order: dict[str, Any]
) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    learn_dir = home / "learnings"
    if not learn_dir.is_dir() or learn_dir.is_symlink():
        return actions
    for path in sorted(learn_dir.glob("*.json")):
        if path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix()
        item = _read_json_object(path)
        if item is None:
            actions.append(_retention_action("dump", rel, "garbage-invalid-learning"))
            continue
        ok, why = learning_applicable(item, order)
        if not ok:
            actions.append(_retention_action("drop", rel, why))
            continue
        if why != "protocol" and artifact_older_than_retention(path):
            actions.append(
                _retention_action("dump", rel, f"history age>{RETENTION_DAYS}d")
            )
            continue
        actions.append(_retention_action("keep", rel, why))
    return actions


def _orphan_residual_missing(
    root: Path,
    home: Path,
    packet: dict[str, Any],
    path: Path,
    wave: int,
) -> bool:
    """Residual presence without loading pack.py (retain↔pack cycle)."""
    cid = str(packet.get("child_id") or path.stem)
    named = home / "waves" / f"{int(wave):03d}" / "residuals" / f"{cid}.json"
    if named.is_file() and not named.is_symlink():
        return False
    rel = str(packet.get("residual_path") or "").strip()
    if not rel:
        return True
    candidate = root / rel.replace("\\", "/")
    try:
        if candidate.is_file() and not candidate.is_symlink():
            return False
    except OSError:
        return True
    return True


class OrphanPacked:
    """Packed child that is no longer live in-flight. Cleanup via of gc.

    Current-wave in-flight on an open matching ORDER is PackedAge, not this.
    Mid-flight stale on the live wave waits for next-wave. Proof is
    gc-stamp.json orphans[] plus the stdout needle — never a silent unlink.
    Resume auto-gc skips packet dumps (blocks_auto).
    """

    LABEL = "orphan-packed"
    PRINT_LABEL = "orphan packed"
    REASON_CLOSED = "closed-field"
    REASON_LEFTOVER = "leftover-home"
    REASON_ORDER = "inapplicable-order"
    REASON_STALE_WAVE = "stale-prior-wave"
    REASON_UNREADABLE = "unreadable"

    @staticmethod
    def reason(
        packet: dict[str, Any] | None,
        order: dict[str, Any],
        *,
        wave: int,
        current_wave: int,
        closed: bool,
        leftover: bool,
        residual_missing: bool,
    ) -> str | None:
        if not residual_missing:
            return None
        if leftover:
            return OrphanPacked.REASON_LEFTOVER
        if closed:
            return OrphanPacked.REASON_CLOSED
        if packet is None:
            if int(wave) != int(current_wave):
                return OrphanPacked.REASON_UNREADABLE
            return None
        oid = packet.get("order_id")
        if oid and oid != order.get("id"):
            return OrphanPacked.REASON_ORDER
        if int(wave) != int(current_wave):
            from of.pack import packet_is_stale

            if packet_is_stale(packet, order):
                return OrphanPacked.REASON_STALE_WAVE
        return None

    @staticmethod
    def blocks_auto(action: dict[str, str]) -> bool:
        """Resume opportunistic gc never unlinks packets or orphan rows."""
        if action.get("action") == "keep":
            return False
        reason = str(action.get("reason") or "")
        if reason.startswith(OrphanPacked.LABEL):
            return True
        path = str(action.get("path") or "").replace("\\", "/")
        return "/packets/" in path and path.endswith(".json")

    @staticmethod
    def rows_from_actions(actions: list[dict[str, str]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for item in actions:
            if item.get("action") == "keep":
                continue
            reason = str(item.get("reason") or "")
            if not reason.startswith(OrphanPacked.LABEL):
                continue
            path = str(item.get("path") or "").replace("\\", "/")
            if "/packets/" not in path or not path.endswith(".json"):
                continue
            detail = reason[len(OrphanPacked.LABEL) :].strip() or OrphanPacked.LABEL
            stem = path.rsplit("/", 1)[-1].removesuffix(".json")
            wave = 0
            parts = path.split("/")
            if "waves" in parts:
                try:
                    wave = int(parts[parts.index("waves") + 1])
                except (ValueError, IndexError):
                    wave = 0
            rows.append(
                {
                    "child_id": stem,
                    "wave": wave,
                    "reason": detail,
                    "path": path,
                    "at": utc_now(),
                }
            )
        return rows

    @staticmethod
    def format_line(row: dict[str, Any]) -> str:
        return (
            f"{OrphanPacked.PRINT_LABEL}  "
            f"{row.get('child_id') or '?'}  "
            f"wave={row.get('wave') or '?'}  "
            f"{row.get('reason') or OrphanPacked.LABEL}"
        )

    @staticmethod
    def emit(rows: list[dict[str, Any]]) -> None:
        for row in rows:
            print(OrphanPacked.format_line(row))

    @staticmethod
    def mark_closed(root: Path) -> None:
        """Persist spec_closed through WAL. Eval/unittest helper."""
        from of.field import order_path, require_public_schema

        order = load_order(root)
        order["spec_closed"] = True
        require_public_schema(order, "order.schema.json", "ORDER")
        with field_generation(root):
            dump_json(order_path(root), order)


def _plan_home_waves(
    root: Path,
    home: Path,
    order: dict[str, Any],
    current_wave: int,
    *,
    closed: bool,
    leftover: bool = False,
    cited: set[Path] | None = None,
) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    waves = home / "waves"
    if not waves.is_dir() or waves.is_symlink():
        return actions
    for wdir in sorted(p for p in waves.iterdir() if p.is_dir() and not p.is_symlink()):
        try:
            wave_n = int(wdir.name)
        except ValueError:
            reason = _ephemeral_dump_reason(wdir, closed=closed)
            if reason:
                actions.append(_retention_action("dump", wdir.relative_to(root).as_posix(), reason))
            continue
        is_current = wave_n == current_wave and not closed
        for sub in ("logs", "spawns", "prompts"):
            sdir = wdir / sub
            if not sdir.is_dir() or sdir.is_symlink():
                continue
            for path in sorted(sdir.rglob("*")):
                if not path.is_file() or path.is_symlink():
                    continue
                rel = path.relative_to(root).as_posix()
                reason = _ephemeral_dump_reason(path, closed=closed)
                if cited and path.resolve() in cited:
                    actions.append(_retention_action("keep", rel, "cited-evidence"))
                elif reason:
                    actions.append(_retention_action("dump", rel, reason))
                elif is_current:
                    actions.append(_retention_action("keep", rel, "current-wave"))
                else:
                    actions.append(_retention_action("keep", rel, "recent-history"))
        residuals_dir = wdir / "residuals"
        if residuals_dir.is_dir() and not residuals_dir.is_symlink():
            for path in sorted(residuals_dir.glob("*.json")):
                if path.is_symlink():
                    continue
                rel = path.relative_to(root).as_posix()
                data = _read_json_object(path)
                keep, why = residual_still_useful(data, path, order, current_wave)
                if keep:
                    actions.append(_retention_action("keep", rel, why))
                elif why.startswith("inapplicable"):
                    actions.append(_retention_action("drop", rel, why))
                else:
                    actions.append(_retention_action("dump", rel, why))
        packets_dir = wdir / "packets"
        if packets_dir.is_dir() and not packets_dir.is_symlink():
            for path in sorted(packets_dir.glob("*.json")):
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(root).as_posix()
                data = _read_json_object(path)
                missing = _orphan_residual_missing(
                    root, home, data or {}, path, wave_n
                )
                why = OrphanPacked.reason(
                    data,
                    order,
                    wave=wave_n,
                    current_wave=current_wave,
                    closed=closed,
                    leftover=leftover,
                    residual_missing=missing,
                )
                if why:
                    actions.append(
                        _retention_action(
                            "dump", rel, f"{OrphanPacked.LABEL} {why}"
                        )
                    )
        already = {a["path"] for a in actions if a["action"] != "keep"}
        if not is_current and artifact_older_than_retention(wdir):
            useful_left = any(
                a["action"] == "keep"
                and a["path"].startswith(wdir.relative_to(root).as_posix() + "/")
                for a in actions
            )
            if not useful_left:
                for extra in ("packets", "integrations"):
                    edir = wdir / extra
                    if not edir.is_dir() or edir.is_symlink():
                        continue
                    for path in sorted(edir.rglob("*")):
                        if path.is_file() and not path.is_symlink():
                            rel = path.relative_to(root).as_posix()
                            if rel in already:
                                continue
                            actions.append(
                                _retention_action(
                                    "dump",
                                    rel,
                                    f"history age>{RETENTION_DAYS}d",
                                )
                            )
                report = wdir / "report.json"
                if report.is_file() and not report.is_symlink():
                    actions.append(
                        _retention_action(
                            "dump",
                            report.relative_to(root).as_posix(),
                            f"history age>{RETENTION_DAYS}d",
                        )
                    )
    return actions


def _plan_home_contract_and_scratch(
    root: Path,
    home: Path,
    live_children: set[str],
    state: dict[str, Any],
    current_wave: int,
    *,
    closed: bool,
    over_budget: bool,
    cited: set[Path] | None = None,
) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    for name, why in (
        ("SPEC.md", "current-contract"),
        ("REQUIREMENTS.json", "current-contract"),
        ("ORDER.json", "current-contract"),
        ("CLOSE.json", "contrast-trail"),
        ("PHASE.md", "current-contract"),
        ("SLAVE.md", "current-contract"),
    ):
        path = home / name
        if path.is_file() and not path.is_symlink():
            actions.append(_retention_action("keep", path.relative_to(root).as_posix(), why))
    slog = home / "spec-log"
    if slog.is_dir() and not slog.is_symlink():
        for path in sorted(slog.glob("*.md")):
            if not path.is_file() or path.is_symlink():
                continue
            rel = path.relative_to(root).as_posix()
            reason = _ephemeral_dump_reason(path, closed=closed)
            if reason:
                actions.append(_retention_action("dump", rel, reason))
            else:
                actions.append(_retention_action("keep", rel, "recent-spec-log"))
    ingest = home / "ingest.md"
    if ingest.is_file() and not ingest.is_symlink():
        actions.append(
            _retention_action("dump", ingest.relative_to(root).as_posix(), "disposable-ingest")
        )
    for arch in sorted(home.glob("waves-archived-*")):
        if not arch.is_dir() or arch.is_symlink():
            continue
        rel = arch.relative_to(root).as_posix()
        reason = _ephemeral_dump_reason(arch, closed=closed)
        if reason:
            actions.append(_retention_action("dump", rel, reason))
        else:
            actions.append(_retention_action("keep", rel, "recent-archive"))
    scratch_root = home / "work" / "scratch"
    if _symlink_component(home, scratch_root) is None and scratch_root.is_dir():
        for child_dir in sorted(p for p in scratch_root.iterdir() if p.is_dir()):
            if child_dir.is_symlink():
                continue
            rel = child_dir.relative_to(root).as_posix()
            name = child_dir.name
            if not closed and name in live_children:
                actions.append(_retention_action("keep", rel, "current-wave-scratch"))
                continue
            reason = _ephemeral_dump_reason(
                child_dir, closed=closed, over_budget=over_budget and not closed
            )
            if reason and cited:
                actions.extend(_plan_dump_except_cited(root, child_dir, cited, reason))
            elif reason:
                actions.append(_retention_action("dump", rel, reason))
            else:
                actions.append(_retention_action("keep", rel, "recent-scratch"))
    state_rel = (home / "state.json").relative_to(root).as_posix()
    history = state.get("integration_history") or []
    if isinstance(history, list):
        for index, item in enumerate(history):
            if not isinstance(item, dict):
                continue
            ts = parse_utc(item.get("integrated_at"))
            wave = item.get("wave")
            if wave == current_wave and not closed:
                continue
            if ts is not None and (time.time() - ts) > RETENTION_SECONDS:
                actions.append(
                    _retention_action(
                        "dump",
                        f"{state_rel}#integration_history[{index}]",
                        f"history age>{RETENTION_DAYS}d",
                    )
                )
    overrides = state.get("phase_overrides") or []
    if isinstance(overrides, list):
        for index, item in enumerate(overrides):
            if not isinstance(item, dict):
                continue
            ts = parse_utc(item.get("at"))
            if ts is not None and (time.time() - ts) > RETENTION_SECONDS:
                actions.append(
                    _retention_action(
                        "dump",
                        f"{state_rel}#phase_overrides[{index}]",
                        f"history age>{RETENTION_DAYS}d",
                    )
                )
    return actions


def _plan_dump_except_cited(
    root: Path, path: Path, cited: set[Path], reason: str
) -> list[dict[str, str]]:
    """Dump ``path`` except the accepted evidence inside it (EvidenceStore.cited)."""
    rel = path.relative_to(root).as_posix()
    if path.is_symlink():
        return [_retention_action("keep", rel, "symlink")]
    resolved = path.resolve()
    if resolved in cited:
        return [_retention_action("keep", rel, "cited-evidence")]
    if not path.is_dir() or not any(
        resolved in c.parents for c in cited
    ):
        return [_retention_action("dump", rel, reason)]
    actions: list[dict[str, str]] = []
    for child in sorted(path.iterdir()):
        actions.extend(_plan_dump_except_cited(root, child, cited, reason))
    return actions


def plan_one_field_home(
    root: Path,
    home: Path,
    order: dict[str, Any],
    state: dict[str, Any],
    *,
    over_budget: bool,
) -> list[dict[str, str]]:
    current_wave = int(state.get("wave") or 1)
    closed = not field_is_open(order)
    packed = _home_wave_child_ids(home, current_wave) if not closed else set()
    done = _home_residual_child_ids(home, current_wave) if not closed else set()
    live_children = packed - done
    # Closed: CLOSE.json already archived its evidence (EvidenceStore).
    cited = EvidenceStore.cited(root, home) if not closed else set()
    actions: list[dict[str, str]] = []
    actions.extend(_plan_home_learnings(root, home, order))
    actions.extend(
        _plan_home_waves(
            root, home, order, current_wave, closed=closed, cited=cited
        )
    )
    actions.extend(
        _plan_home_contract_and_scratch(
            root,
            home,
            live_children,
            state,
            current_wave,
            closed=closed,
            over_budget=over_budget,
            cited=cited,
        )
    )
    return actions


def _plan_top_level_leftovers(
    root: Path,
    covered: set[Path],
    *,
    over_budget: bool,
) -> list[dict[str, str]]:
    """Scratch/waves left at `.orderfield/` after promote-to-fields."""
    actions: list[dict[str, str]] = []
    field = of_dir(root)
    if field.resolve() in covered:
        return actions
    dummy_order: dict[str, Any] = {"id": "legacy-leftover", "phase": "build"}
    dummy_state: dict[str, Any] = {"wave": 0}
    # Treat leftover top-level as closed so ephemeral dumps immediately.
    actions.extend(
        _plan_home_waves(
            root, field, dummy_order, 0, closed=True, leftover=True
        )
    )
    actions.extend(
        _plan_home_contract_and_scratch(
            root,
            field,
            set(),
            dummy_state,
            0,
            closed=True,
            over_budget=over_budget,
        )
    )
    return actions


def plan_field_retention(
    root: Path,
    order: dict[str, Any],
    state: dict[str, Any],
    *,
    prepare_siblings: bool = False,
) -> list[dict[str, str]]:
    """Classify field artifacts across every field home.

    Never copies transcripts or logs into the field. Deletes only.
    """
    usage = tree_usage(root)
    over_budget = bool(usage.get("over"))
    actions: list[dict[str, str]] = []
    covered: set[Path] = set()
    homes = list_field_homes(root)
    saved = field_home(root)
    for _fid, home, home_order in homes:
        with using_field_home(home):
            covered.add(home.resolve())
            if prepare_siblings and home != saved:
                FieldWal.recover(root)
                FieldWal.refuse_live_order_tamper(root)
                FieldWal.refuse_live_spec_tamper(root)
                FieldWal.materialize_current(root, overwrite=True)
                home_order = load_order(root)
            home_state = load_state(root)
            if home.resolve() == saved.resolve():
                home_state = state
                home_order = order
            actions.extend(
                plan_one_field_home(
                    root,
                    home,
                    home_order,
                    home_state,
                    over_budget=over_budget,
                )
            )
    actions.extend(
        _plan_top_level_leftovers(root, covered, over_budget=over_budget)
    )
    actions.extend(ClosedFieldArchive.plan_keep(root))
    targets = _retention_link_targets(root)
    for item in actions:
        rel = item["path"]
        fragment = _parse_state_fragment(rel)
        path = root / (fragment[0] if fragment else rel)
        if item["action"] != "keep" and _retention_has_link(root, path, targets):
            item.update(action="keep", reason="symlink")
    return actions


def _safe_unlink(path: Path) -> None:
    import shutil
    if path.is_symlink() or not path.exists():
        return
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def _retention_link_targets(root: Path) -> set[Path]:
    base = of_dir(root).resolve()
    targets = set()

    def scan_error(exc: OSError) -> None:
        if not isinstance(exc, FileNotFoundError):
            raise exc

    for directory, dirs, files in os.walk(base, followlinks=False, onerror=scan_error):
        for name in dirs + files:
            link = Path(directory) / name
            if link.is_symlink():
                try:
                    target = link.resolve()
                except (RuntimeError, OSError):  # A cyclic or unreadable link has no target.
                    continue
                if target.is_relative_to(base) and target != base:
                    targets.add(target)
    return targets


def _retention_has_link(root: Path, path: Path, targets: set[Path]) -> bool:
    if _symlink_component(of_dir(root), path):
        return True
    if targets:
        physical = path.resolve()
        if any(physical.is_relative_to(t) or t.is_relative_to(physical) for t in targets):
            return True
    return path.is_dir() and any(child.is_symlink() for child in path.rglob("*"))


def _parse_state_fragment(rel: str) -> tuple[str, str, int] | None:
    for key in ("integration_history", "phase_overrides"):
        token = f"#{key}["
        if token not in rel or not rel.endswith("]"):
            continue
        file_rel, _, rest = rel.partition(token)
        try:
            index = int(rest[:-1])
        except ValueError:
            return None
        return file_rel, key, index
    return None


def apply_field_retention(
    root: Path,
    order: dict[str, Any],
    state: dict[str, Any],
    actions: list[dict[str, str]],
) -> dict[str, Any]:
    """Publish each home's deletions while holding the shared tree lock."""
    base = of_dir(root)
    saved = field_home(root)
    with field_lock(root, "gc", generation=False):
        homes = {home for _, home, _ in list_field_homes(root)}
        targets = _retention_link_targets(root)
        batches: dict[Path, list[dict[str, str]]] = {}
        for item in actions:
            path = root / item["path"]
            if item["action"] == "keep" or not path.is_relative_to(base) or path == base:
                continue
            if ".." in path.parts or ClosedFieldArchive.protects(root, path):
                continue
            owner = next((home for home in homes if path.is_relative_to(home)), base)
            batches.setdefault(owner, []).append(item)
        saved_resolved = saved.resolve()
        for owner, batch in batches.items():
            same_home = owner.resolve() == saved_resolved
            with using_field_home(owner):
                generation = field_generation(root, independent=not same_home)
                with generation if owner in homes else nullcontext():
                    updated = _apply_home_retention(root, batch, targets)
                if same_home and updated is not None:
                    state = updated
    return state


def _apply_home_retention(
    root: Path, actions: list[dict[str, str]], targets: set[Path]
) -> dict[str, Any] | None:
    fragments: dict[str, set[int]] = {}
    state_file = state_path(root)
    for item in actions:
        rel = item["path"]
        parsed = _parse_state_fragment(rel)
        path = root / (parsed[0] if parsed else rel)
        if not path.is_relative_to(of_dir(root)):
            continue
        if _retention_has_link(root, path, targets):
            item.update(action="keep", reason="symlink")
            continue
        if parsed is not None:
            _, key, index = parsed
            if path == state_file:
                fragments.setdefault(key, set()).add(index)
            continue
        _safe_unlink(path)
    if not fragments or _symlink_component(of_dir(root), state_file):
        return None
    state = load_state(root)
    for key, removed in fragments.items():
        state[key] = [item for index, item in enumerate(state[key]) if index not in removed]
    dump_json(state_file, state)
    return state


def print_retention_plan(
    actions: list[dict[str, str]], *, applied: bool = True
) -> None:
    kept = dropped = dumped = 0
    for item in actions:
        action = item["action"]
        print(f"{action:6} {item['path']}  {item['reason']}")
        if action == "keep":
            kept += 1
        elif action == "drop":
            dropped += 1
        elif action == "dump":
            dumped += 1
    # ``dumped=`` means those unlinks already happened. A plan
    # (``of retain``, ``of gc --audit``, ``of gc --dry-run``) must not
    # use that word (#350).
    dump_key = "dumped" if applied else "planned_dump"
    print(
        f"retention kept={kept} dropped={dropped} {dump_key}={dumped} "
        f"ttl_safe={SAFE_RETENTION_DAYS}d ttl_contract={RETENTION_DAYS}d "
        f"(never copies transcripts)"
    )
    if not applied:
        print("dry-run (no deletes)")
    OrphanPacked.emit(OrphanPacked.rows_from_actions(actions))


class ClosedFieldArchive:
    """Move a closed sibling home out of the live roster; keep contrast proof.

    Destination is `.orderfield/archive/<id>/` (sibling of `fields/`, not a
    home-local `waves-archived-*`). CLOSE.json + SPEC + REQUIREMENTS + ORDER
    stay. `--drop-field` without `--force --reason` dies while CLOSE.json
    exists. `of gc` never unlinks the archive tree. Not a new ORDER field.
    Not `of merge`.
    """

    DIRNAME = "archive"
    LABEL = "closed-field-archive"
    TRAIL = ("CLOSE.json", "SPEC.md", "REQUIREMENTS.json", "ORDER.json")
    HINT = "of gc --archive-field"
    EVAL_ID = "ord_c105ed01"

    @staticmethod
    def dir(root: Path) -> Path:
        return of_dir(root) / ClosedFieldArchive.DIRNAME

    @staticmethod
    def dest(root: Path, field_id: str) -> Path:
        # field_id may come from child-writable ORDER.json: a traversal id
        # would escape the archive dir, so require the canonical form.
        base = ClosedFieldArchive.dir(root)
        dest = base / require_field_id(field_id)
        if base.resolve() not in dest.resolve().parents:
            die(f"of: archive destination {dest} escapes {base}")
        if not dest.exists():
            return dest
        stamp = utc_now().replace(":", "").replace("-", "")
        return dest.with_name(dest.name + "." + stamp)

    @staticmethod
    def homes(root: Path) -> list[tuple[str, Path, dict[str, Any]]]:
        archive = ClosedFieldArchive.dir(root)
        out: list[tuple[str, Path, dict[str, Any]]] = []
        if not archive.is_dir() or archive.is_symlink():
            return out
        try:
            children = sorted(archive.iterdir(), key=lambda p: p.name)
        except OSError:
            return out
        for child in children:
            if child.is_symlink() or not child.is_dir():
                continue
            order_file = child / "ORDER.json"
            if not order_file.is_file() or order_file.is_symlink():
                continue
            data = _read_json_object(order_file) or {}
            fid = str(data.get("id") or child.name)
            out.append((fid, child, data))
        return out

    @staticmethod
    def count(root: Path) -> int:
        return len(ClosedFieldArchive.homes(root))

    @staticmethod
    def roster_line(root: Path, n: int | None = None) -> str:
        if n is None:
            n = ClosedFieldArchive.count(root)
        return f"archived      {n}  (.orderfield/{ClosedFieldArchive.DIRNAME}/)"

    @staticmethod
    def has_trail(home: Path) -> bool:
        proof = home / "CLOSE.json"
        return proof.is_file() and not proof.is_symlink()

    @staticmethod
    def protects(root: Path, path: Path) -> bool:
        try:
            archive = ClosedFieldArchive.dir(root).resolve()
            if not archive.exists():
                return False
            path.resolve().relative_to(archive)
            return True
        except (OSError, ValueError):
            return False

    @staticmethod
    def plan_keep(root: Path) -> list[dict[str, str]]:
        actions: list[dict[str, str]] = []
        for _fid, home, _order in ClosedFieldArchive.homes(root):
            for name in ClosedFieldArchive.TRAIL:
                path = home / name
                if path.is_file() and not path.is_symlink():
                    actions.append(
                        _retention_action(
                            "keep",
                            field_rel(root, path),
                            ClosedFieldArchive.LABEL,
                        )
                    )
        return actions

    @staticmethod
    def refuse_live(root: Path, field_id: str) -> None:
        for fid, home, _order in ClosedFieldArchive.homes(root):
            if fid == field_id:
                die(
                    f"field {field_id} is archived; contrast trail at "
                    f"{field_rel(root, home)} (not a live field)",
                    kind="archived-field",
                )

    @staticmethod
    def _release_active(root: Path, field_id: str) -> None:
        if ActiveField.read(root) != field_id:
            return
        try:
            ActiveField.path(root).unlink()
        except OSError:
            pass
        remain = list_field_homes(root)
        if len(remain) == 1:
            ActiveField.write(root, remain[0][0])

    @staticmethod
    def archive(
        root: Path,
        field_id: str,
        *,
        dry_run: bool = False,
    ) -> str:
        import shutil
        fid = require_field_id(field_id)
        match: tuple[str, Path, dict[str, Any]] | None = None
        for hid, home, order in list_field_homes(root):
            if hid == fid:
                match = (hid, home, order)
                break
        if match is None:
            ClosedFieldArchive.refuse_live(root, fid)
            die(f"unknown field {fid}")
        _hid, home, order = match
        of = of_dir(root).resolve()
        if home.resolve() == of:
            die(
                "archive-field refuses the legacy top-level ORDER "
                "(would move the tree)"
            )
        try:
            home.resolve().relative_to(fields_dir(root).resolve())
        except ValueError:
            die("archive-field only moves .orderfield/fields/<id>/")
        if field_is_open(order):
            die(f"archive-field refuses open field {fid}; of close first")
        dest = ClosedFieldArchive.dest(root, fid)
        rel = field_rel(root, home)
        dest_rel = field_rel(root, dest)
        if dry_run:
            print(f"dry-run archive {rel} -> {dest_rel}")
            return dest_rel
        # .orderfield/archive is child-writable: a planted symlink there would
        # relocate the moved home (and its wal/.leader_key) outside the field.
        require_physical_under(of_dir(root), dest.parent)
        require_physical_under(of_dir(root), home)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(home), str(dest))
        ClosedFieldArchive._release_active(root, fid)
        keeps = load_gc_keep(root)
        if fid in keeps:
            keeps.pop(fid, None)
            save_gc_keep(root, keeps)
        proof = "CLOSE.json" if ClosedFieldArchive.has_trail(dest) else "missing"
        print(f"archived     {rel} -> {dest_rel}  proof={proof}")
        return dest_rel


def record_keep_field(root: Path, field_id: str) -> None:
    fid = require_field_id(field_id)
    usage = tree_usage(root)
    size = 0
    found = False
    for row in usage.get("fields") or []:
        if str(row.get("id")) == fid:
            found = True
            size = int(row.get("size") or 0)
            break
    if not found:
        die(f"unknown field {fid}")
    keeps = load_gc_keep(root)
    keeps[fid] = {"kept_at": utc_now(), "size": size}
    save_gc_keep(root, keeps)
    print(f"keep-field   {fid}  size={format_bytes(size)}  ttl={SAFE_RETENTION_DAYS}d")


def drop_field_home(
    root: Path,
    field_id: str,
    *,
    force: bool = False,
    reason: str = "",
    dry_run: bool = False,
) -> str:
    fid = require_field_id(field_id)
    match: tuple[str, Path, dict[str, Any]] | None = None
    for hid, home, order in list_field_homes(root):
        if hid == fid:
            match = (hid, home, order)
            break
    if match is None:
        ClosedFieldArchive.refuse_live(root, fid)
        die(f"unknown field {fid}")
    _hid, home, order = match
    of = of_dir(root).resolve()
    if home.resolve() == of:
        die("drop-field refuses the legacy top-level ORDER (would delete the tree)")
    try:
        home.resolve().relative_to(fields_dir(root).resolve())
    except ValueError:
        die("drop-field only unlinks .orderfield/fields/<id>/")
    if field_is_open(order) and not force:
        die(
            f"drop-field refuses open field {fid}; "
            "of gc --force --reason … to discard"
        )
    if field_is_open(order) and force and not str(reason or "").strip():
        die("drop-field --force on an open field requires --reason")
    if ClosedFieldArchive.has_trail(home) and not force:
        die(
            f"drop-field refuses contrast trail on {fid}; "
            f"of gc --archive-field {fid} (or --force --reason to unlink)"
        )
    if ClosedFieldArchive.has_trail(home) and force and not str(reason or "").strip():
        die("drop-field --force on a contrast trail requires --reason")
    if home.resolve() == field_home(root).resolve() and not force:
        die(f"drop-field refuses the active field {fid}; --force to discard")
    rel = field_rel(root, home)
    if dry_run:
        print(f"dry-run drop {rel}")
        return rel
    # resolve()-based containment above is defeated by a symlinked fields/; refuse
    # a symlinked ancestor and unlink the physical path (not the symlink target).
    _safe_unlink(require_physical_under(of_dir(root), home))
    if ActiveField.read(root) == fid:
        try:
            ActiveField.path(root).unlink()
        except OSError:
            pass
        remain = list_field_homes(root)
        if len(remain) == 1:
            ActiveField.write(root, remain[0][0])
    keeps = load_gc_keep(root)
    if fid in keeps:
        keeps.pop(fid, None)
        save_gc_keep(root, keeps)
    print(f"dropped      {rel}")
    return rel


def maybe_safe_gc(root: Path) -> int | None:
    """Opportunistic safe dump on resume. None = skipped (no stamp / lock / env)."""
    if (os.environ.get(OF_NO_GC_AUTO_ENV) or "").strip() == "1":
        return None
    stamp = _read_json_object(gc_stamp_path(root)) or {}
    at = parse_utc(stamp.get("at")) if isinstance(stamp, dict) else None
    if at is None:
        return None
    if time.time() - at < SAFE_RETENTION_SECONDS:
        return None
    try:
        with field_lock(root, "gc", wait_seconds=0):
            order = load_order(root)
            state = load_state(root)
            actions = [
                a
                for a in plan_field_retention(root, order, state, prepare_siblings=True)
                if not OrphanPacked.blocks_auto(a)
            ]
            apply_field_retention(root, order, state, actions)
            dumped = sum(1 for a in actions if a["action"] != "keep")
            write_gc_stamp(root, dumped)
            return dumped
    except FieldLockBusy:
        return None


class FieldRetain:
    """Retention / gc. Methods are the moved field.py functions."""

    plan = staticmethod(plan_field_retention)
    apply = staticmethod(apply_field_retention)
    print_plan = staticmethod(print_retention_plan)
    audit = staticmethod(print_audit_block)
    pressure = AuditPressure
    closed_scratch = ClosedScratch
    drop_home = staticmethod(drop_field_home)
    maybe_safe = staticmethod(maybe_safe_gc)
    keep_field = staticmethod(record_keep_field)
    archive = ClosedFieldArchive
    orphan = OrphanPacked
