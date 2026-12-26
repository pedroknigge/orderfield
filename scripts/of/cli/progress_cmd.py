"""``of progress`` (live requirement and child states) and ``of stop``."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from of.field import (
    ROSTER_EXIT,
    SpawnRecord,
    bound_field_home,
    die,
    dump_json,
    emit_event,
    field_lock,
    find_root,
    list_field_homes,
    load_state,
    order_path,
    refuse_child_forge,
    utc_now,
)
from of.supervise import StopRequest

POLL_S = 0.5
# Without a file change the states are still re-read this often: a process
# can die, or fall silent, without a write.
RECHECK_S = 5.0
# `of spawn` started in the background needs a moment to write its record.
SPAWN_GRACE_S = 5.0


def _fingerprint(root: Path, wave: int) -> tuple:
    """Cheap change signal: mtimes of the records a state is judged from."""
    from of.field import field_home, wave_dir

    home = field_home(root)
    base = wave_dir(wave, root)
    seen = []
    for folder in (base / "spawns", base / "residuals", base / "packets", base / "claims"):
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for path in entries:
            try:
                info = path.stat()
            except OSError:
                continue
            seen.append((str(path), info.st_mtime_ns, info.st_size))
    for path in (home / "REQUIREMENTS.json", home / "state.json", home / "ORDER.json",
                 *sorted((home / "work" / "scratch").glob("*/PULSE"))):
        try:
            seen.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            continue
    return tuple(seen)


def cmd_progress(args: Any) -> None:
    from of.cli.ops import StatusReport, print_field_roster
    from of.progress import Progress

    root = find_root()
    homes = list_field_homes(root)
    machine = bool(args.progress_json)
    if bound_field_home() is None and len(homes) > 1:
        if machine:
            print(json.dumps(StatusReport.roster(), sort_keys=True))
        else:
            print_field_roster(homes)
            print("next          PICK --field <id> | of new")
        raise SystemExit(ROSTER_EXIT)
    if not order_path(root).exists():
        print(json.dumps(StatusReport.no_order(), sort_keys=True) if machine
              else "no ORDER. of init --mission '...'")
        return
    follow = bool(args.follow or args.until_change)
    if machine and follow:
        die("of progress --json is one snapshot; omit --follow / --until-change")
    doc = Progress.document(root)
    if machine:
        print(json.dumps({"v": 1, "ok": True, **doc}, sort_keys=True))
    else:
        print("\n".join(Progress.lines(doc)), flush=True)
    emit_event(
        "progress", ok=True, wave=doc["wave"], summary=doc["summary"],
        children={r["child_id"]: r["state"] for r in doc["children"]},
    )
    if follow:
        raise SystemExit(_follow(root, doc, until_change=bool(args.until_change)))


def _follow(root: Path, doc: dict[str, Any], *, until_change: bool) -> int:
    """Print each change. No time limit: it ends when the leader has work.

    Exit 0: the children ended with a report (or none runs). Exit 2: one of
    them needs the leader (hung, no report, invalid report, quota).
    """
    from of.field import ChildState
    from of.progress import Progress
    from of.wal import clear_read_cache

    def busy(view: dict[str, Any]) -> set[str]:
        return {r["child_id"] for r in view["children"] if r["code"] in Progress.BUSY}

    # A child that hangs already needs the leader now.
    watched = busy(doc) | {
        r["child_id"] for r in doc["children"] if r["code"] == ChildState.HUNG
    }
    grace = time.monotonic() + SPAWN_GRACE_S
    print("following    until every child ends" if not until_change
          else "following    until one child ends or needs the leader", flush=True)
    seen: tuple | None = None
    checked = 0.0
    while True:
        now_busy = busy(doc)
        watched |= now_busy
        attention = {
            r["child_id"] for r in doc["children"]
            if r["code"] in Progress.ATTENTION and r["child_id"] in watched
        }
        ended = watched - now_busy
        startable = any(r["code"] not in ChildState.SETTLED_OK for r in doc["children"])
        waiting_start = not watched and startable and time.monotonic() < grace
        if not waiting_start and (not now_busy or attention or (until_change and ended)):
            break
        time.sleep(POLL_S)
        mark = _fingerprint(root, doc["wave"])
        if mark == seen and time.monotonic() - checked < RECHECK_S:
            continue
        seen, checked = mark, time.monotonic()
        clear_read_cache()
        fresh = Progress.document(root)
        for line in Progress.changes(doc, fresh):
            print(f"{time.strftime('%H:%M:%S')}  {line}", flush=True)
        doc = fresh
    if not watched:
        print("done         no child is running")
    elif attention:
        print(f"attention    {', '.join(sorted(attention))}")
    else:
        print(f"done         {', '.join(sorted(ended))} reported")
    detail = f" — {doc['next']['detail']}" if doc["next"]["detail"] else ""
    print(f"next         {doc['next']['label']}{detail}")
    return 2 if attention else 0


def cmd_stop(args: Any) -> None:
    """End one child by its spawn record. Never a name pattern."""
    from of.pack import packed_children, require_child_id

    refuse_child_forge("of stop")
    root = find_root()
    if not order_path(root).exists():
        die("no ORDER. of init --mission '...'")
    child_id = require_child_id(args.child_id)
    reason = " ".join(str(args.reason or "").split()) or "of stop"
    wave = int(args.wave or load_state(root).get("wave") or 1)
    packet = next(
        (p for p in packed_children(root, wave) if p.get("child_id") == child_id), None
    )
    if packet is None:
        die(f"no packet {child_id} in wave {wave}")
    path = SpawnRecord.path(root, packet)
    meta = SpawnRecord.load(root, packet)
    if meta is None or meta.get("dry_run"):
        die(f"{child_id} has no of spawn record; its own harness must stop it")
    if SpawnRecord.settled(meta):
        print(f"stop         {child_id} already ended (outcome={meta.get('outcome')})")
        return
    if SpawnRecord.liveness(meta) == SpawnRecord.UNKNOWN:
        die(f"{child_id} runs on another host, or its pid cannot be proved; stop it there")
    pid = SpawnRecord.live_pid(meta)
    if pid is None and SpawnRecord.attended(meta):
        die(f"{child_id} is starting or finishing; its of spawn settles it. Ask again")
    if pid is None:
        die(
            f"{child_id} has no live process; of spawn --force-spawn re-runs the packet"
        )
    import os

    if os.name == "posix" and StopRequest.group(pid) is None:
        die(f"pid {pid} is not the leader of its own process group; refusing to signal it")
    marker = StopRequest.marker(path)
    marker.write_text(reason + "\n", encoding="utf-8")
    gone = StopRequest.end(
        pid, lambda: SpawnRecord.liveness(meta) == SpawnRecord.ALIVE
    )
    if not gone:
        marker.unlink(missing_ok=True)
        die(f"{child_id} pid={pid} did not end after SIGKILL")
    # The of spawn that waits on this child settles the record and reports.
    # When it is gone, or stays silent, this command settles.
    deadline = time.monotonic() + StopRequest.SETTLE_S
    while (
        time.monotonic() < deadline
        and SpawnRecord.unsettled_at(path)
        and SpawnRecord.attended(meta)
    ):
        time.sleep(0.05)
    if SpawnRecord.unsettled_at(path):
        with field_lock(root, "stop"):
            meta.update(
                outcome=StopRequest.OUTCOME, ok=False, ended_at=utc_now(),
                exit=None, stop_reason=reason,
            )
            dump_json(path, meta)
    if not SpawnRecord.attended(meta):
        marker.unlink(missing_ok=True)
    print(f"stopped      {child_id} pid={pid}  ({reason})")
    print("next         of spawn the same packet to continue, or of unpack --force")
    emit_event("stop", ok=True, child_id=child_id, wave=wave, pid=pid, reason=reason)
