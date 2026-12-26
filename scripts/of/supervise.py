"""Watch one spawned child by signs of life, not by a time budget.

``of spawn`` owns the child process. While it waits, ``ChildWatch`` looks for
a sign: a line of output, a scratch write, or work (CPU use, a new process)
in the child's process tree. The states are ``active``, ``quiet`` (no sign for
``PULSE_QUIET_SECONDS``) and ``hung`` (no sign for the hang window). A child
that shows signs may run for as long as it needs. A hung child is stopped and
reported, so ``of spawn`` always ends with a report. Time in which the
computer or ``of spawn`` itself was suspended is not silence.

``StopRequest`` is ``of stop``: it signals only the process tree that the
spawn record proves is this child's, never a name pattern.
"""
from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from of.constants import PULSE_QUIET_SECONDS, PULSE_STALE_MINUTES
from of.errors import die
from of.process_origin import proc_start_epoch

HANG_ENV = "OF_HANG_SECONDS"
PROGRESS_ENV = "OF_PROGRESS_SECONDS"
HANG_SECONDS = int(PULSE_STALE_MINUTES * 60)
PROGRESS_SECONDS = 30


def _seconds(raw: Any, where: str, default: int) -> int:
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = -1
    if value < 0:
        die(f"{where} must be a whole number of seconds, 0 or more (got {raw!r})")
    return value


def progress_seconds() -> int:
    """OF_PROGRESS_SECONDS between two heartbeat lines. 0 = none."""
    return _seconds(os.environ.get(PROGRESS_ENV), PROGRESS_ENV, PROGRESS_SECONDS)


def hang_seconds(flag: Any = None) -> int:
    """--hang-seconds, else OF_HANG_SECONDS, else the default. 0 = never stop."""
    if flag is not None:
        return _seconds(flag, "of spawn --hang-seconds", HANG_SECONDS)
    return _seconds(os.environ.get(HANG_ENV), HANG_ENV, HANG_SECONDS)


class ChildStopped(subprocess.TimeoutExpired):
    """The wait ended before the child did. ``outcome`` is timeout or hung."""

    outcome = "timeout"
    returncode: int | None = None


class ChildTree:
    """The child and every process it started, by parentage.

    A harness may run each tool in a session of its own, so the process group
    alone misses the tool that works, and the tool that survives a stop. A
    member seen once stays a member while its pid and start time match, also
    when its parent exits first.
    """

    # Below this share of one core a process is only idling on timers.
    BUSY = 0.05

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self._start: dict[int, int | None] = {}
        self._cpu: dict[int, float] | None = None

    @staticmethod
    def table() -> dict[int, tuple[int, int, float]]:
        """pid -> (ppid, pgid, CPU seconds). Empty when ps gives no answer."""
        if os.name != "posix":
            return {}
        try:
            proc = subprocess.run(
                ["ps", "-A", "-o", "pid=,ppid=,pgid=,time="],
                capture_output=True, text=True, timeout=5,
                stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"},
            )
        except (OSError, subprocess.SubprocessError):
            return {}
        rows: dict[int, tuple[int, int, float]] = {}
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) == 4 and all(p.isdigit() for p in parts[:3]):
                rows[int(parts[0])] = (
                    int(parts[1]), int(parts[2]), _cpu_field(parts[3]) or 0.0
                )
        return rows

    def _same(self, pid: int) -> bool:
        return self._start[pid] == proc_start_epoch(pid)

    def scan(self) -> dict[int, float]:
        """CPU seconds of each live member."""
        rows = ChildTree.table()
        found = {
            pid for pid, (_ppid, pgid, _cpu) in rows.items()
            if pid == self.pid or pgid == self.pid
            or (pid in self._start and self._same(pid))
        }
        grown = True
        while grown:
            more = {pid for pid, row in rows.items() if row[0] in found} - found
            found |= more
            grown = bool(more)
        for pid in found:
            self._start.setdefault(pid, proc_start_epoch(pid))
        return {pid: rows[pid][2] for pid in found}

    def sign(self, elapsed: float) -> str | None:
        """Work since the last call: CPU use, or a new process.

        Per process, because the CPU time of a tool leaves ps when it exits.
        """
        now = self.scan()
        if not now:
            return None
        was, self._cpu = self._cpu, now
        if was is None:
            return None
        spent = sum(max(0.0, cpu - was.get(pid, 0.0)) for pid, cpu in now.items())
        if spent >= ChildTree.BUSY * elapsed:
            return "cpu"
        return "new process" if set(now) - set(was) else None

    def reap(self) -> None:
        """SIGKILL the members that left the child's process group."""
        for pid in self.scan():
            if pid in (self.pid, os.getpid()) or not self._same(pid):
                continue
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                continue


def _cpu_field(text: str) -> float | None:
    """ps TIME: ``[[dd-]hh:]mm:ss[.ff]``."""
    days, _, clock = text.rpartition("-")
    try:
        total = 0.0
        for part in clock.split(":"):
            total = total * 60 + float(part)
        return total + (int(days) * 86400 if days else 0)
    except ValueError:
        return None


class ChildWatch:
    """Signs of life of one child. ``tick`` is cheap and runs once a second."""

    ACTIVE = "active"
    QUIET = "quiet"
    HUNG = "hung"
    # The residual is the last act of the contract. A process that stays
    # silent this long after a valid one has finished but did not exit.
    LINGER = "lingering"
    LINGER_S = 120
    WORK_EVERY_S = 15
    # Two ticks are one second apart. A longer gap means a suspended machine
    # or watcher; the child could not show a sign in it either.
    GAP_S = 10
    SAVE_EVERY_S = 10

    def __init__(
        self,
        *,
        hang_s: int,
        progress_s: int | None = None,
        scratch_mtime: Callable[[], float | None] = lambda: None,
        landed: Callable[[], bool] = lambda: False,
        on_change: Callable[["ChildWatch", str], None] = lambda watch, state: None,
        on_progress: Callable[["ChildWatch"], None] = lambda watch: None,
        save: Callable[[dict[str, Any]], None] = lambda doc: None,
        clock: Callable[[], float] = time.time,
        work: Callable[[float], str | None] | None = None,
    ) -> None:
        self.hang_s = hang_s
        self.quiet_s = (
            min(PULSE_QUIET_SECONDS, max(1, hang_s // 2))
            if hang_s else PULSE_QUIET_SECONDS
        )
        self.progress_s = (
            progress_seconds() if progress_s is None else progress_s
        )
        self._scratch_mtime = scratch_mtime
        self._landed = landed
        self._on_change = on_change
        self._on_progress = on_progress
        self._save = save
        self._clock = clock
        self._work = work
        self.tree: ChildTree | None = None
        self.started = self.last_sign = clock()
        self.sign = "started"
        self.state = ChildWatch.ACTIVE
        self._scratch_seen = scratch_mtime()
        self._work_at = self._ticked = self.started
        self._saved_at = 0.0
        self._shown_at = self.started
        self._landed_at: float | None = None

    def _mark(self, sign: str) -> None:
        self.last_sign = self._clock()
        self.sign = sign

    def output(self) -> None:
        """One line arrived on stdout or stderr."""
        self._mark("output")

    def shown(self) -> None:
        """The user saw a line about this child; delay the next heartbeat."""
        self._shown_at = self._clock()

    def silence(self) -> float:
        return max(0.0, self._clock() - self.last_sign)

    def _probe(self, now: float) -> None:
        newest = self._scratch_mtime()
        if newest is not None and newest != self._scratch_seen:
            self._scratch_seen = newest
            self._mark("scratch write")
        if now - self._work_at >= ChildWatch.WORK_EVERY_S:
            work = self._work or (self.tree.sign if self.tree else None)
            sign = work(now - self._work_at) if work else None
            if sign:
                self._mark(sign)
            self._work_at = now

    def _skip_suspension(self, now: float) -> None:
        gap = now - self._ticked
        self._ticked = now
        if 0 <= gap <= ChildWatch.GAP_S:
            return
        self.last_sign = min(now, self.last_sign + gap)
        self._work_at = min(now, self._work_at + gap)
        self._shown_at = min(now, self._shown_at + gap)
        self._saved_at = 0.0
        if self._landed_at is not None:
            self._landed_at = min(now, self._landed_at + gap)

    def begin(self, tree: ChildTree) -> None:
        """The process runs; its first sample is the baseline."""
        self.tree = tree
        tree.sign(0.0)

    def tick(self) -> str:
        now = self._clock()
        self._skip_suspension(now)
        self._probe(now)
        silence = self.silence()
        if self.hang_s and silence >= self.hang_s:
            state = ChildWatch.HUNG
        elif silence >= self.quiet_s:
            state = ChildWatch.QUIET
        else:
            state = ChildWatch.ACTIVE
        if self._landed_at is None and self._landed():
            self._landed_at = now
        if (
            self._landed_at is not None
            and now - self._landed_at >= ChildWatch.LINGER_S
            and silence >= ChildWatch.LINGER_S
        ):
            state = ChildWatch.LINGER
        changed = state != self.state
        self.state = state
        if changed or now - self._saved_at >= ChildWatch.SAVE_EVERY_S:
            self._saved_at = now
            try:
                self._save(self.document())
            except OSError:
                pass  # a full disk is not a reason to end the child
        if changed:
            self.shown()
            self._on_change(self, state)
        elif self.progress_s and now - self._shown_at >= self.progress_s:
            self.shown()
            self._on_progress(self)
        return state

    def document(self) -> dict[str, Any]:
        """``activity`` of the spawn record; every reader judges from it."""
        from of.timeutil import format_utc

        return {
            "state": self.state,
            "sign": self.sign,
            "last_sign_at": format_utc(self.last_sign),
            "hang_s": self.hang_s,
        }


class StopRequest:
    """``of stop --child-id ID``: end exactly one recorded child."""

    OUTCOME = "stopped"
    GRACE_S = 5.0
    # Longer than the time of spawn drains the pipes of an ended child.
    SETTLE_S = 25.0

    @staticmethod
    def marker(meta_path: Path) -> Path:
        """Left for the ``of spawn`` that waits on this child."""
        return meta_path.with_suffix(".stop")

    @staticmethod
    def take(meta_path: Path) -> str | None:
        """Reason of a pending stop, consumed. None when nobody asked."""
        path = StopRequest.marker(meta_path)
        try:
            reason = path.read_text(encoding="utf-8").strip()
            path.unlink()
        except OSError:
            return None
        return reason or "of stop"

    @staticmethod
    def group(pid: int) -> int | None:
        """The child's process group: the spawn made the child its leader."""
        if os.name != "posix":
            return None
        try:
            pgid = os.getpgid(pid)
        except OSError:
            return None
        return pgid if pgid == pid and pgid != os.getpgrp() else None

    @staticmethod
    def signal(pid: int, signum: int) -> bool:
        """Signal the child's own group. False when it is already gone."""
        try:
            if os.name == "posix":
                os.killpg(pid, signum)
            else:
                os.kill(pid, signum)
        except ProcessLookupError:
            return False
        except PermissionError:
            # macOS answers EPERM for a group whose members are all zombies.
            return False
        return True

    @staticmethod
    def end(pid: int, alive: Callable[[], bool]) -> bool:
        """SIGTERM, a grace period, then SIGKILL. True when it is gone."""
        tree = ChildTree(pid)
        tree.scan()  # parentage is readable only while the child lives
        StopRequest.signal(pid, signal.SIGTERM)
        deadline = time.monotonic() + StopRequest.GRACE_S
        while alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        # The leader may exit while a tool process of its group stays.
        StopRequest.signal(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        deadline = time.monotonic() + 1.0
        while alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        tree.reap()
        return not alive()
