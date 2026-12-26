"""Sibling-field roster, pack overview, and field binding (L2 presentation)."""
from __future__ import annotations

import os
import time
from pathlib import Path

from of.errors import die
from of.home import of_dir
from of.jsonutil import _read_json_object
from of.field import (
    FIELD_WRITE_COMMANDS,
    ActiveField,
    FieldSignal,
    NestedField,
    OF_FIELD_ENV,
    OF_FIELD_STRICT_ENV,
    PackedAge,
    ROSTER_EXIT,
    RootStub,
    SpawnRecord,
    _activate_field_home,
    field_is_open,
    field_rel,
    list_field_homes,
    origin_session_id,
)
from of.timeutil import fmt_age, parse_utc


class FieldRoster:
    """Sibling-field list. ACTIVE marker, open/closed, packed-age, epic vs patch.

    Disk contract is unchanged: `.orderfield/fields/<id>/` + `.orderfield/ACTIVE`.
    `of new` is an unrelated epic. `of new --parent` is a phase of that epic.
    Same product is `of patch` / `of spec --amend`.
    Open packs across homes are `PackRoster` on the same `of fields` verb.
    """

    CHOOSE = (
        "of new = unrelated epic; of new --parent = phase of ACTIVE; "
        "same product = of patch | of spec --amend; attach = --field"
    )

    @staticmethod
    def choose_line() -> str:
        return "choose        " + FieldRoster.CHOOSE

    @staticmethod
    def new_note() -> str:
        return (
            "note          sibling field (unrelated epic). "
            "same product = of patch | of spec --amend"
        )

    @staticmethod
    def _truncate_mission(order: dict[str, Any]) -> str:
        mission = str(order.get("mission") or "").replace("\n", " ").strip()
        if len(mission) > 60:
            return mission[:57] + "..."
        return mission

    @staticmethod
    def _origin_extra(order: dict[str, Any]) -> str:
        extra = ""
        raw = order.get("origin")
        if isinstance(raw, dict) and raw.get("harness"):
            extra = f"  {raw.get('harness')}"
        origin = origin_session_id(order)
        if origin:
            extra += f" [{origin}]"
        parent = NestedField.id_of(order)
        if parent:
            extra += f"  parent={parent}"
        return extra

    FIRST_HOME = "first"

    @staticmethod
    def _home_rel(home: Path) -> str:
        # Top-level `.orderfield/ORDER.json` is the first-home layout, not a
        # leftover stub. `legacy` stays an internal kind; the roster label
        # must not read as stale.
        return home.name if home.name != ".orderfield" else FieldRoster.FIRST_HOME

    @staticmethod
    def _home_facts(
        home: Path, order: dict[str, Any], *, now: float | None = None
    ) -> dict[str, Any]:
        state = _read_json_object(home / "state.json") or {}
        try:
            wave = int(state.get("wave") or 1)
        except (TypeError, ValueError):
            wave = 1
        pdir = home / f"waves/{wave:03d}/packets"
        packed_at: float | None = None
        packet_count = 0
        if pdir.is_dir():
            try:
                packet_paths = list(pdir.glob("*.json"))
            except OSError:
                packet_paths = []
            for path in packet_paths:
                packet_count += 1
                data = _read_json_object(path) or {}
                ts = parse_utc(data.get("packed_at"))
                if ts is not None and (packed_at is None or ts > packed_at):
                    packed_at = ts
        activity = FieldSignal.activity_ts(state)
        age_ts = packed_at if packed_at is not None else activity
        clock = now if now is not None else time.time()
        age_seconds = (clock - age_ts) if age_ts is not None else None
        signal_age = (clock - activity) if activity is not None else None
        signal = FieldSignal.verdict(
            spec_closed=bool(order.get("spec_closed")),
            packet_count=packet_count,
            age_seconds=signal_age,
        )
        return {
            "wave": wave,
            "age": fmt_age(age_seconds) if age_seconds is not None else "-",
            "signal": signal,
            "phase": str(order.get("phase") or "-"),
        }

    @staticmethod
    def sort_homes(
        homes: list[tuple[str, Path, dict[str, Any]]],
        active_id: str | None,
    ) -> list[tuple[str, Path, dict[str, Any]]]:
        def key(row: tuple[str, Path, dict[str, Any]]) -> tuple[int, int, str]:
            fid, _home, order = row
            return (
                0 if active_id and fid == active_id else 1,
                0 if field_is_open(order) else 1,
                fid,
            )

        return sorted(homes, key=key)

    @staticmethod
    def format_lines(
        homes: list[tuple[str, Path, dict[str, Any]]],
        *,
        root: Path | None = None,
        active_id: str | None = None,
        open_only: bool = False,
        show_all: bool = False,
        cursor: str = "",
        limit: int | None = None,
        now: float | None = None,
        choose: bool = True,
    ) -> list[str]:
        from of.learn import FieldLearnings
        from of.retain import FieldRetain
        if active_id is None:
            active_id = ActiveField.read(root)
        open_n = sum(1 for _fid, _home, order in homes if field_is_open(order))
        closed_n = len(homes) - open_n
        rows = FieldRoster.sort_homes(homes, active_id)
        if open_only:
            rows = [row for row in rows if field_is_open(row[2])]
        page, next_cursor, remaining = FieldLearnings.page(
            rows,
            show_all=show_all,
            cursor=cursor,
            limit=limit,
            id_of=lambda row: str(row[0]),
        )
        lines = [f"fields        {len(homes)}  open {open_n}  closed {closed_n}"]
        if root is not None:
            archived_n = FieldRetain.archive.count(root)
            if archived_n:
                lines.append(FieldRetain.archive.roster_line(root, archived_n))
        for fid, home, order in page:
            facts = FieldRoster._home_facts(home, order, now=now)
            if facts["signal"]:
                state = str(facts["signal"])
            elif field_is_open(order):
                state = "open"
            else:
                state = "closed"
            mark = "*" if active_id and fid == active_id else " "
            extra = FieldRoster._origin_extra(order)
            mission = FieldRoster._truncate_mission(order)
            rel = FieldRoster._home_rel(home)
            lines.append(
                f"  {fid}  {mark}{state:<9} {facts['phase']:<8} "
                f"w{facts['wave']}  {facts['age']:<7} {rel}{extra}  {mission}"
            )
        lines.extend(
            PackRoster.format_lines(
                homes, root=root, active_id=active_id, now=now
            )
        )
        if active_id:
            lines.append(f"active        {active_id}")
        if choose and homes:
            lines.append(FieldRoster.choose_line())
        cont = FieldLearnings.format_continuation(next_cursor, remaining)
        if cont:
            lines.append(cont)
        return lines

    @staticmethod
    def print(
        homes: list[tuple[str, Path, dict[str, Any]]],
        **kwargs: Any,
    ) -> None:
        for line in FieldRoster.format_lines(homes, **kwargs):
            print(line)

    @staticmethod
    def die(
        homes: list[tuple[str, Path, dict[str, Any]]],
        detail: str,
    ) -> None:
        FieldRoster.print(homes)
        print("next          PICK --field <id> | of new")
        die(detail, code=ROSTER_EXIT)


class PackRoster:
    """Open packs (residual MISSING, or leftover residual under a live spawn)
    across sibling fields.

    Reuses `list_field_homes`, `field_is_open`, `DoctorSkew.wave_packet_files`,
    `DoctorSkew.residual_missing`, and `PackedAge.age_seconds`. No second
    ledger. Closed-field leftovers are orphans (`of retain` / `of gc`), not
    this roster. `of status --json` stays one bound field.
    """

    KIND = "fields"

    @staticmethod
    def rows(
        homes: list[tuple[str, Path, dict[str, Any]]],
        *,
        root: Path | None = None,
        active_id: str | None = None,
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        from of.doctor import DoctorSkew
        clock = now if now is not None else time.time()
        if active_id is None and root is not None:
            active_id = ActiveField.read(root)
        out: list[dict[str, Any]] = []
        for fid, home, order in FieldRoster.sort_homes(homes, active_id):
            if not field_is_open(order):
                continue
            wave, files = DoctorSkew.wave_packet_files(home)
            for path, pkt in files:
                cid = str(pkt.get("child_id") or path.stem)
                spawn_path = home / f"waves/{int(wave):03d}/spawns/{cid}.json"
                if (
                    not DoctorSkew.residual_missing(home, pkt, wave)
                    and not SpawnRecord.unsettled_at(spawn_path)
                ):
                    continue
                age = PackedAge.age_seconds(pkt, clock)
                packet_rel = (
                    field_rel(root, path) if root is not None else path.as_posix()
                )
                out.append(
                    {
                        "field": fid,
                        "active": bool(active_id and fid == active_id),
                        "child_id": cid,
                        "wave": int(wave),
                        "role": str(pkt.get("role") or "-"),
                        "residual": "MISSING",
                        "age_s": int(age) if age is not None else None,
                        "packet": packet_rel,
                    }
                )
        return out

    @staticmethod
    def format_lines(
        homes: list[tuple[str, Path, dict[str, Any]]],
        *,
        root: Path | None = None,
        active_id: str | None = None,
        now: float | None = None,
    ) -> list[str]:
        packs = PackRoster.rows(
            homes, root=root, active_id=active_id, now=now
        )
        lines = [f"packs         {len(packs)}  in-flight"]
        for row in packs:
            raw_age = row.get("age_s")
            age = fmt_age(float(raw_age)) if raw_age is not None else "-"
            lines.append(
                f"  {row['field']}  w{row['wave']}  {row['child_id']}  "
                f"{row['role']}  MISSING  {age}"
            )
        return lines

    @staticmethod
    def document(
        root: Path,
        homes: list[tuple[str, Path, dict[str, Any]]] | None = None,
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        from of.retain import FieldRetain
        if homes is None:
            homes = list_field_homes(root)
        active_id = ActiveField.read(root)
        open_n = sum(1 for _fid, _home, order in homes if field_is_open(order))
        packs = PackRoster.rows(
            homes, root=root, active_id=active_id, now=now
        )
        return {
            "v": 1,
            "ok": True,
            "kind": PackRoster.KIND,
            "count": len(homes),
            "open": open_n,
            "closed": len(homes) - open_n,
            "archived": FieldRetain.archive.count(root),
            "active": active_id,
            "in_flight": len(packs),
            "packs": packs,
        }

    @staticmethod
    def machine(doc: dict[str, Any]) -> dict[str, Any]:
        packs = [
            {
                "field": str(row.get("field") or ""),
                "active": bool(row.get("active")),
                "child_id": str(row.get("child_id") or "?"),
                "wave": int(row.get("wave") or 0),
                "role": str(row.get("role") or "-"),
                "residual": "MISSING",
                "age_s": (
                    int(row["age_s"])
                    if isinstance(row.get("age_s"), int)
                    else None
                ),
                "packet": str(row.get("packet") or ""),
            }
            for row in (doc.get("packs") or [])
            if isinstance(row, dict)
        ]
        return {
            "v": 1,
            "ok": bool(doc.get("ok")),
            "kind": str(doc.get("kind") or PackRoster.KIND),
            "count": int(doc.get("count") or 0),
            "open": int(doc.get("open") or 0),
            "closed": int(doc.get("closed") or 0),
            "archived": int(doc.get("archived") or 0),
            "active": doc.get("active"),
            "in_flight": int(doc.get("in_flight") or len(packs)),
            "packs": packs,
        }

    @staticmethod
    def event_fields(doc: dict[str, Any]) -> dict[str, Any]:
        payload = PackRoster.machine(doc)
        payload.pop("v", None)
        return payload


def print_field_roster(
    homes: list[tuple[str, Path, dict[str, Any]]],
    **kwargs: Any,
) -> None:
    FieldRoster.print(homes, **kwargs)


def die_field_roster(
    homes: list[tuple[str, Path, dict[str, Any]]],
    detail: str,
) -> None:
    FieldRoster.die(homes, detail)


def bind_active_field(
    root: Path,
    field_id: str | None = None,
    *,
    cmd: str = "",
    view: bool = False,
) -> Path | None:
    """Resolve the field this process operates on. None = caller prints a roster.

    Order: explicit `--field` / OF_FIELD, origin session, `.orderfield/ACTIVE`,
    then unique home. A leftover top-level ORDER stub is ignored for auto-bind
    when `fields/<id>/` homes exist. `learn` returns None when no open home
    remains so `--list` can read the protocol store (2+ closed is not ambiguous).

    Binding never writes ACTIVE (init, new and `of fields --use` do).
    With 2+ open fields and OF_FIELD_STRICT=1 a mutating verb needs --field /
    OF_FIELD / a session match: the shared ACTIVE pointer is not consent to
    write a mission.
    In a multi-field tree every mutating bind prints ``field=<id>`` on stderr.
    """
    explicit = (field_id or os.environ.get(OF_FIELD_ENV) or "").strip() or None
    homes = list_field_homes(root)
    if explicit:
        RootStub.refuse_field(root, explicit)
        for fid, home, _order in homes:
            if fid == explicit:
                if home.is_symlink():
                    die(f"unsafe field root {home}: kernel artifact root is a symlink")
                by = "--field" if field_id else OF_FIELD_ENV
                return _activate_field_home(root, home, cmd, fid, by, view=view)
        from of.retain import FieldRetain

        FieldRetain.archive.refuse_live(root, explicit)
        die(f"unknown field {explicit}")
    if not homes:
        return None
    session = (os.environ.get("OF_SESSION_ID") or "").strip()
    origin_hits: list[tuple[str, Path, dict[str, Any]]] = []
    for fid, home, order in homes:
        if session and field_is_open(order) and origin_session_id(order) == session:
            origin_hits.append((fid, home, order))
    if len(origin_hits) == 1:
        fid, home, _order = origin_hits[0]
        return _activate_field_home(root, home, cmd, fid, "session", view=view)
    open_n = sum(1 for _fid, _home, order in homes if field_is_open(order))
    pointed = ActiveField.read(root)
    if pointed:
        for fid, home, _order in homes:
            if fid == pointed:
                if home.is_symlink():
                    die(f"unsafe field root {home}: kernel artifact root is a symlink")
                if (
                    cmd in FIELD_WRITE_COMMANDS
                    and open_n > 1
                    and os.environ.get(OF_FIELD_STRICT_ENV) == "1"
                ):
                    die_field_roster(
                        homes,
                        f"{open_n} open fields; of {cmd} needs --field <id> or "
                        f"{OF_FIELD_ENV} (ACTIVE={fid} is a read default, not "
                        "consent to write)",
                    )
                return _activate_field_home(root, home, cmd, fid, "ACTIVE", view=view)
    of = of_dir(root)
    nested = [(fid, home, order) for fid, home, order in homes if home != of]
    candidates = nested if nested else homes
    if len(candidates) == 1:
        fid, home, _order = candidates[0]
        return _activate_field_home(root, home, cmd, fid, "unique", view=view)
    open_homes = [
        (fid, home, order) for fid, home, order in candidates if field_is_open(order)
    ]
    if len(open_homes) == 1:
        fid, home, _order = open_homes[0]
        return _activate_field_home(root, home, cmd, fid, "unique-open", view=view)
    if cmd in {"resume", "status", "pulse", "progress", "fields", "gc", "retain"}:
        return None
    if cmd == "learn" and not open_homes:
        return None
    die_field_roster(
        homes,
        "multiple fields; of <verb> --field <id> or of --field <id> <verb> (of fields to list)",
    )
    return None