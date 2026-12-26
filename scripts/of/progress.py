"""What is happening now: every requirement, every child, one table.

Read-only. All facts come from disk: REQUIREMENTS.json, the packets, the
spawn records that ``ChildWatch`` keeps fresh, and the residuals. No daemon
and no second ledger.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

from of.events import emit_event
from of.field import (
    ChildState,
    SpawnRecord,
    fmt_age,
    load_order,
    load_state,
    parse_utc,
)
from of.supervise import StopRequest

TEXT_MAX = 60


def _short(text: Any, limit: int = TEXT_MAX) -> str:
    line = " ".join(str(text or "").split())
    return line if len(line) <= limit else line[: limit - 1] + "…"


class Progress:
    """Requirement and child states of one field."""

    VERIFIED = "verified"
    # ChildState -> the word a user reads.
    CHILD = {
        ChildState.RUNNING: "running",
        ChildState.HUNG: "hung",
        ChildState.UNKNOWN: "running elsewhere",
        ChildState.CLAIMED: "handed off",
        ChildState.EXPIRED: "handoff silent",
        ChildState.PACKED: "waiting for spawn",
        ChildState.UNCLAIMED: "unwatched scratch",
        ChildState.LANDED: "reported",
        ChildState.ORPHAN: "reported",
        ChildState.INVALID: "invalid report",
        ChildState.ENDED: "ended without report",
        ChildState.DEAD: "process gone, no report",
        ChildState.QUOTA: "stopped by quota",
    }
    BUSY = frozenset({ChildState.RUNNING, ChildState.UNKNOWN, ChildState.CLAIMED})
    ATTENTION = frozenset({
        ChildState.HUNG, ChildState.INVALID, ChildState.ENDED, ChildState.DEAD,
        ChildState.QUOTA, ChildState.EXPIRED, ChildState.UNCLAIMED,
    })

    @staticmethod
    def child(root: Path, packet: dict[str, Any], now: float) -> dict[str, Any]:
        from of.cli.ops import PulseProgress
        from of.pack import try_load_packet_residual

        facts = ChildState.of(root, packet, now=now)
        code = facts["state"]
        meta = SpawnRecord.load(root, packet)
        meta = meta if isinstance(meta, dict) and not meta.get("dry_run") else {}
        started = parse_utc(meta.get("started_at"))
        ended = parse_utc(meta.get("ended_at"))
        activity = meta.get("activity") if isinstance(meta.get("activity"), dict) else {}
        silent = SpawnRecord.silence(meta, now, ChildState.heartbeat(root, packet))
        word = Progress.CHILD[code]
        if code == ChildState.RUNNING and SpawnRecord.live_pid(meta) is None:
            word = "finishing" if SpawnRecord.pid_of(meta) else "starting"
        elif code == ChildState.RUNNING and activity.get("state") == "quiet":
            word = "quiet"
        reported = ""
        if code in ChildState.SETTLED_OK:
            residual = try_load_packet_residual(root, packet) or {}
            reported = str(residual.get("status") or "")
        lines = PulseProgress.lines(root, packet)
        return {
            "child_id": str(packet.get("child_id") or "?"),
            "role": str(packet.get("role") or "?"),
            "wave": int(packet.get("wave") or 1),
            "code": code,
            "state": word,
            "reported": reported,
            "why": str(facts["reason"] or "") if code == ChildState.INVALID else "",
            "outcome": str(meta.get("outcome") or ""),
            "elapsed_s": (
                int((ended or now) - started) if started is not None else None
            ),
            "silent_s": int(silent) if silent is not None and not ended else None,
            "sign": str(activity.get("sign") or "") if not ended else "",
            "milestone": lines[-1] if lines else "",
            "requirements": [str(r) for r in packet.get("owns_requirements") or []],
        }

    @staticmethod
    def _owners(
        root: Path, wave: int, wanted: set[str]
    ) -> dict[str, dict[str, Any]]:
        """Newest packet that owns each wanted requirement."""
        from of.pack import packed_children

        found: dict[str, dict[str, Any]] = {}
        for number in range(wave, 0, -1):
            if len(found) == len(wanted):
                break
            for packet in packed_children(root, number):
                for rid in packet.get("owns_requirements") or []:
                    if str(rid) in wanted:
                        found.setdefault(str(rid), packet)
        return found

    @staticmethod
    def requirement(
        item: dict[str, Any], child: dict[str, Any] | None, stale: str
    ) -> dict[str, Any]:
        from of.spec import requirement_close_ok, requirement_is_pair

        status = str(item.get("status") or "unowned")
        who = child["child_id"] if child else ""
        group = "pending"
        if status == "failed" and child and child["code"] in Progress.BUSY:
            group, state = "in progress", f"failed before; {child['state']} again"
        elif status == "failed":
            group = state = "failed"
        elif stale:
            group, state = "needs proof", f"proof is stale: {stale}"
        elif requirement_close_ok(item):
            group = Progress.VERIFIED
            state = {
                "verified_contract": "verified at the contract",
                "verified_internal": "verified internally",
            }.get(status, "verified by source")
        elif status == "verified_internal":
            group, state = "needs proof", "internal check only; needs a contract proof"
        elif status == "verified_contract" and requirement_is_pair(item):
            group, state = "needs proof", "one side checked; needs --both-sides"
        elif child is None:
            group = state = "unassigned" if not item.get("owned_by") else "assigned"
        elif child["code"] in ChildState.SETTLED_OK:
            if child["reported"] == "done":
                group, state = "needs proof", "reported done; not verified yet"
            else:
                group, state = "attention", f"child reported {child['reported'] or '?'}"
        elif child["code"] in Progress.BUSY:
            group = "in progress"
            state = f"in progress ({child['state']})"
        elif child["code"] == ChildState.PACKED:
            group, state = "waiting", "packed; not started"
        else:
            group, state = "attention", child["state"]
        return {
            "id": str(item.get("id") or "?"),
            "group": group,
            "state": state,
            "child_id": who,
            "text": str(item.get("text") or ""),
        }

    @staticmethod
    def document(root: Path, now: float | None = None) -> dict[str, Any]:
        from of.cli.ops import NextPlan
        from of.cli.spec_cmd import CloseProof
        from of.pack import packed_children
        from of.spec import is_active_requirement, load_requirements

        clock = time.time() if now is None else now
        order = load_order(root)
        state = load_state(root)
        wave = int(state.get("wave") or 1)
        items = [
            item for item in load_requirements(root).get("requirements") or []
            if is_active_requirement(item)
        ]
        closed = bool(order.get("spec_closed"))
        children = [
            Progress.child(root, packet, clock) for packet in packed_children(root, wave)
        ]
        by_id = {(row["wave"], row["child_id"]): row for row in children}
        owners = Progress._owners(root, wave, {str(i.get("id")) for i in items})
        stale = {} if closed else dict(CloseProof.proof_problems(root))
        rows = []
        for item in items:
            packet = owners.get(str(item.get("id")))
            child = None
            if packet is not None:
                key = (int(packet.get("wave") or 1), str(packet.get("child_id") or "?"))
                child = by_id.get(key)
                if child is None:
                    child = by_id[key] = Progress.child(root, packet, clock)
            rows.append(
                Progress.requirement(item, child, stale.get(str(item.get("id")), ""))
            )
        plan = NextPlan.compute(root, order, state, now=clock)
        return {
            "id": str(order.get("id") or ""),
            "wave": wave,
            "phase": str(order.get("phase") or ""),
            "closed": closed,
            "summary": Progress.summary(rows),
            "requirements": rows,
            "children": children,
            "next": NextPlan.machine(plan),
        }

    @staticmethod
    def summary(rows: list[dict[str, Any]]) -> dict[str, int]:
        counts = {"total": len(rows), Progress.VERIFIED: 0}
        for row in rows:
            counts[row["group"]] = counts.get(row["group"], 0) + 1
        return counts

    @staticmethod
    def summary_line(counts: dict[str, int]) -> str:
        if not counts["total"]:
            return "0/0 verified — no binding requirements"
        parts = [f"{counts[Progress.VERIFIED]}/{counts['total']} verified"]
        parts += [
            f"{n} {name}" for name, n in counts.items()
            if name not in ("total", Progress.VERIFIED) and n
        ]
        return " · ".join(parts)

    @staticmethod
    def child_text(row: dict[str, Any]) -> str:
        bits = [row["state"] + (f" {row['reported']}" if row["reported"] else "")]
        if row["outcome"] and row["outcome"] != "ok":
            bits.append(f"outcome={row['outcome']}")
        if row["elapsed_s"] is not None:
            bits.append(fmt_age(row["elapsed_s"]))
        if row["silent_s"] is not None:
            sign = f" ({row['sign']})" if row["sign"] else ""
            bits.append(f"last sign {fmt_age(row['silent_s'])} ago{sign}")
        return ", ".join(bits)

    @staticmethod
    def lines(doc: dict[str, Any]) -> list[str]:
        out = [f"progress     {Progress.summary_line(doc['summary'])}"]
        if doc["requirements"]:
            out.append("requirements")
            wid = max(len(r["id"]) for r in doc["requirements"])
            wst = min(44, max(len(r["state"]) for r in doc["requirements"]))
            wch = max(len(r["child_id"] or "-") for r in doc["requirements"])
            for row in doc["requirements"]:
                out.append(
                    f"  {row['id']:<{wid}}  {row['state']:<{wst}}  "
                    f"{row['child_id'] or '-':<{wch}}  {_short(row['text'])}".rstrip()
                )
        out.append(f"children     wave {doc['wave']}: {len(doc['children'])}")
        for row in doc["children"]:
            owns = f"  [{', '.join(row['requirements'])}]" if row["requirements"] else ""
            out.append(
                f"  {row['child_id']}  {row['role']}  {Progress.child_text(row)}{owns}"
            )
            if row["milestone"]:
                out.append(f"      {row['milestone']}")
        nxt = doc["next"]
        detail = f" — {nxt['detail']}" if nxt["detail"] else ""
        out.append(f"next         {nxt['label']}{detail}")
        return out

    @staticmethod
    def changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
        """One line per child or requirement that moved, and per new milestone."""
        out: list[str] = []
        before = {(r["wave"], r["child_id"]): r for r in old["children"]}
        for row in new["children"]:
            was = before.get((row["wave"], row["child_id"]))
            if was is None or was["state"] != row["state"]:
                out.append(f"{row['child_id']}  {Progress.child_text(row)}")
            elif row["milestone"] and row["milestone"] != was["milestone"]:
                out.append(f"{row['child_id']}  {row['milestone']}")
        states = {r["id"]: r["state"] for r in old["requirements"]}
        for row in new["requirements"]:
            if states.get(row["id"]) != row["state"]:
                out.append(f"{row['id']}  {row['state']}")
        if new["summary"] != old["summary"]:
            out.append(f"progress  {Progress.summary_line(new['summary'])}")
        return out


class ChildReport:
    """The report ``of spawn`` prints the moment its child ends."""

    LOG_TAIL = 16_384
    # The other failures say why themselves (hung, timeout, interrupted).
    OWN_FAILURE = frozenset({
        "nonzero_exit", "done_without_residual", "error", SpawnRecord.QUOTA_EXHAUSTED,
    })
    ERROR = re.compile(r"\b(error|fatal|denied|refused|not trusted)\b", re.I)

    @staticmethod
    def cause(meta: dict[str, Any]) -> str:
        """The harness's own words for a failed run, from the redacted log."""
        outcome = str(meta.get("outcome") or "")
        if outcome == StopRequest.OUTCOME:
            return str(meta.get("stop_reason") or "")
        log = meta.get("log")
        if outcome not in ChildReport.OWN_FAILURE or not log:
            return ""
        try:
            with open(str(log), "rb") as handle:
                handle.seek(0, os.SEEK_END)
                start = max(0, handle.tell() - ChildReport.LOG_TAIL)
                handle.seek(start)
                text = handle.read().decode("utf-8", errors="replace")
        except OSError:
            return ""
        if start:
            text = text.partition("\n")[2]  # the first line is cut
        out, _sep, err = text.rpartition("# stderr\n")
        said = [ln.strip() for ln in err.splitlines() if ln.strip()]
        # A stream event is the work of the child, except an error event.
        for line in out.splitlines():
            if not line.startswith("{"):
                if line.strip() and line.strip() != "# stdout":
                    said.append(line.strip())
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "error":
                said.append(f"error: {event.get('message') or event.get('error')}")
        named = [ln for ln in said if ChildReport.ERROR.search(ln)]
        return _short((named or said[:1] or [""])[0], 240)

    @staticmethod
    def document(
        root: Path, packet: dict[str, Any], meta: dict[str, Any]
    ) -> dict[str, Any]:
        from of.pack import ScopeWrite
        from of.wal import clear_read_cache

        clear_read_cache()  # the child wrote since this command began
        doc = Progress.document(root)
        cid = str(packet.get("child_id") or "?")
        child = next(
            (row for row in doc["children"] if row["child_id"] == cid),
            None,
        ) or Progress.child(root, packet, time.time())
        owned = {str(r) for r in packet.get("owns_requirements") or []}
        scope = ScopeWrite.load(root, packet) or {}
        return {
            "child_id": cid,
            "outcome": str(meta.get("outcome") or ""),
            "state": child["state"],
            "reported": child["reported"],
            "elapsed_s": child["elapsed_s"],
            "cause": _short(child["why"], 240) or ChildReport.cause(meta),
            "changed": sorted(str(p) for p in scope.get("changed") or []),
            "requirements": [r for r in doc["requirements"] if r["id"] in owned],
            "summary": doc["summary"],
        }

    @staticmethod
    def emit(root: Path, packet: dict[str, Any], meta: dict[str, Any]) -> None:
        """Never masks the outcome: a report that cannot be built says so."""
        try:
            doc = ChildReport.document(root, packet, meta)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            print(f"report       unavailable ({exc.__class__.__name__}); of progress")
            return
        said = f"{doc['state']} {doc['reported']}".strip()
        took = f" after {fmt_age(doc['elapsed_s'])}" if doc["elapsed_s"] is not None else ""
        print(f"report       {doc['child_id']}: {said}{took}, outcome={doc['outcome']}")
        if doc["cause"]:
            print(f"cause        {doc['cause']}")
        if doc["changed"]:
            shown = ", ".join(doc["changed"][:8])
            more = len(doc["changed"]) - 8
            print(f"changed      {shown}" + (f" (+{more})" if more > 0 else ""))
        for row in doc["requirements"]:
            print(f"requirement  {row['id']}: {row['state']}")
        print(f"progress     {Progress.summary_line(doc['summary'])}")
        emit_event(
            "child_report",
            ok=bool(meta.get("ok")),
            child_id=doc["child_id"],
            wave=int(packet.get("wave") or 1),
            outcome=doc["outcome"],
            state=doc["state"],
            reported=doc["reported"],
            elapsed_s=doc["elapsed_s"],
            cause=doc["cause"],
            changed=len(doc["changed"]),
            requirements={r["id"]: r["state"] for r in doc["requirements"]},
            summary=doc["summary"],
        )
