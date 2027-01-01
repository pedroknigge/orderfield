"""Process trees, Linux subreaper, wake schedules, and `of wait`. Stdlib only."""
from __future__ import annotations

import contextlib
import ctypes
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from direct import core as of

STAGGER_S = 5.0
TAG_ENV = "OF_WORKER_TAG"
_PR_SET_CHILD_SUBREAPER = 36
_PART = re.compile(r"^(\d+(?:\.\d+)?):(\d*)-(\d*)$")


def enable_subreaper() -> bool:
    """Ask Linux to reparent orphaned descendants to this process."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        prctl = libc.prctl
        prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
        prctl.restype = ctypes.c_int
        return prctl(_PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def seconds(t: str) -> float:
    """The CPU time that ps prints: 1-02:03:04, 02:03:04 or 3:04.05"""
    day, _, rest = t.rpartition("-")
    out = 0.0
    for part in rest.split(":"):
        out = out * 60 + float(part)
    return out + int(day or 0) * 86400


def ticks(pid: int, t: float) -> float:
    """Linux CPU time in seconds; `ps` rounds short processes down to zero."""
    try:
        rest = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()
        return (int(rest[11]) + int(rest[12])) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return t


def _boot_time() -> float:
    with contextlib.suppress(OSError, ValueError):
        for line in Path("/proc/stat").read_bytes().splitlines():
            if line.startswith(b"btime "):
                return float(line.split()[1])
    return 0.0


def _proc_rows() -> list[tuple[int, int, int, int, float, str]]:
    """Read live Linux processes from /proc without spawning ps."""
    if not sys.platform.startswith("linux"):
        return []
    proc_dir = Path("/proc")
    if not proc_dir.is_dir():
        return []
    clk = float(os.sysconf("SC_CLK_TCK"))
    btime = _boot_time()
    rows: list[tuple[int, int, int, int, float, str]] = []
    with contextlib.suppress(OSError):
        entries = list(proc_dir.iterdir())
        for path in entries:
            if not path.name.isdigit():
                continue
            with contextlib.suppress(OSError, ValueError, IndexError):
                raw = (path / "stat").read_bytes()
                fields = raw.rsplit(b")", 1)[1].split()
                if fields[0] == b"Z":
                    continue
                pid, ppid, pgid, sid = int(path.name), int(fields[1]), int(fields[2]), int(fields[3])
                cpu = (int(fields[11]) + int(fields[12])) / clk
                when = ""
                if btime:
                    stamp = btime + int(fields[19]) / clk
                    when = " ".join(time.strftime("%a %b %d %H:%M:%S %Y", time.gmtime(stamp)).split())
                rows.append((pid, ppid, pgid, sid, cpu, when))
    return rows


def _tagged(tag: str, pids: list[int]) -> set[int]:
    if not tag:
        return set()
    needle = f"{TAG_ENV}={tag}".encode()
    found: set[int] = set()
    for pid in pids:
        with contextlib.suppress(OSError):
            if needle in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
                found.add(pid)
    return found


def tree(known: dict[int, str], tag: str = "", sid: int = 0) -> dict[int, float]:
    """Return live descendant processes and CPU time, updating `known` in place."""
    if sys.platform.startswith("linux") and (prows := _proc_rows()):
        me = os.getpid()
        born = {a: when for a, _, _, _, _, when in prows}
        ours = {a for a, when in known.items() if of.near(born.get(a, when), when)}
        by_tag = _tagged(tag, [a for a, *_ in prows if a != me])
        roots = {a for a, _, g, s, _, _ in prows if a != me and (a in ours or g in ours or (sid and s == sid) or a in by_tag)}
        family = list(roots)
        seen = set(family)
        for parent in family:
            for a, b, *_ in prows:
                if b == parent and a not in seen and a != me:
                    seen.add(a)
                    family.append(a)
        groups = {g for a, _, g, _, _, _ in prows if a in seen}
        for a in [a for a in known if a not in seen and a not in groups]:
            del known[a]
        known.update({a: born[a] for a in family})
        return {a: cpu for a, _, _, _, cpu, _ in prows if a in seen}
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid=,stat=,time=,lstart="], capture_output=True, text=True, check=True,
                             env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout
        rows = [(int(a), int(b), int(g), seconds(t), " ".join(when)) for a, b, g, stat, t, *when in map(str.split, out.splitlines())
                if when and not stat.startswith("Z")]
    except (OSError, ValueError, subprocess.CalledProcessError):
        rows = []
    if not rows:
        return {a: 0.0 for a, when in known.items() if of.same(a, when) or not of.alive(a) and group(a, 0)}
    born = {a: when for a, _, _, _, when in rows}
    ours = {a for a, when in known.items() if of.near(born.get(a, when), when)}
    family = [a for a, _, g, _, _ in rows if a in ours or g in ours]
    for parent in family:
        family += [a for a, b, _, _, _ in rows if b == parent and a not in family]
    live = set(family)
    groups = {g for a, _, g, _, _ in rows if a in live}
    for a in [a for a in known if a not in live and a not in groups]:
        del known[a]
    known.update({a: born[a] for a in family})
    return {a: ticks(a, t) for a, _, _, t, _ in rows if a in live}


def group(a: int, sig: int) -> bool:
    """Send a signal to process group `a`. False if none or empty."""
    try:
        os.killpg(a, sig)
    except (OSError, AttributeError):
        return False
    return True


def end(known: dict[int, str], sig, tag: str = "", sid: int = 0) -> None:
    """Stop, signal, and resume all known processes so forks cannot escape."""
    def send(a: int, s: int) -> None:
        group(a, s)
        with contextlib.suppress(OSError):
            os.kill(a, s)

    found: set[int] = set()
    while new := set(tree(known, tag=tag, sid=sid)) - found:
        found |= new
        for a in new if os.name == "posix" else ():
            send(a, signal.SIGSTOP)
    for a in found:
        send(a, sig)
        if os.name == "posix":
            send(a, signal.SIGCONT)


def family(c: dict) -> dict[int, str]:
    return {int(a): when for a, when in (c.get("known") or {c.get("pid", 0): c.get("born", "")}).items() if int(a)}


def orphan(c: dict) -> bool:
    return bool(tree(family(c), tag=c.get("tag", ""), sid=int(c.get("sid") or 0)))


def parse_schedule(spec: str) -> tuple[tuple[int, int, float], ...]:
    """Parse `<seconds>` or `<seconds>:<first>-<last>,...` minute-range ramp."""
    text = (spec or "").strip()
    if not text:
        raise ValueError("empty wake schedule")
    try:
        val = float(text)
    except ValueError:
        pass
    else:
        if val < 0:
            raise ValueError("delay must be non-negative")
        return ((1, 0, val),)
    spans: list[tuple[int, int, float]] = []
    for raw in text.split(","):
        m = _PART.fullmatch(raw.strip())
        if not m:
            raise ValueError(f"bad wake schedule part {raw.strip()!r}")
        delay = float(m[1])
        first = int(m[2]) if m[2] else 1
        last = int(m[3]) if m[3] else 0
        if first < 1 or (last and last < first):
            raise ValueError(f"bad minute range in {raw.strip()!r}")
        spans.append((first, last, delay))
    spans.sort(key=lambda r: (r[0], r[1] == 0, r[1]))
    return tuple(spans)


def wake_delay(elapsed_s: float = 0.0, spec: str = "") -> float:
    """Return stagger seconds at `elapsed_s`, honoring env overrides."""
    raw = spec
    if not raw:
        fixed = os.environ.get("OF_PREFIX_STAGGER_S", "")
        if fixed != "":
            try:
                return max(0.0, float(fixed))
            except ValueError:
                return STAGGER_S
        raw = os.environ.get("OF_WAKE_SCHEDULE", "")
    if not raw:
        return STAGGER_S
    try:
        spans = parse_schedule(raw)
    except ValueError:
        return STAGGER_S
    minute = int(max(0.0, elapsed_s) // 60) + 1
    for first, last, delay in spans:
        if minute >= first and (last == 0 or minute <= last):
            return delay
    return spans[-1][2]


def _failed_child(c: dict) -> bool:
    if c["state"] in ("failed", "hung", "lost", "stopped", "amended", "budget"):
        return True
    return c["state"] == "reported" and (c.get("check_ok") is False or bool(c.get("check_out")))


def _report_child(f: of.Field, c: dict) -> str:
    head = f"{c['name']}: {c['state']}"
    if c.get("last"):
        head += f" ({c['last'][:120]})"
    out_log = f.live / f"{c['name']}.out"
    parts = [head]
    if c.get("check_out"):
        parts.append(str(c["check_out"])[-400:])
    if out_log.is_file():
        parts.append(f"log: {out_log.relative_to(f.root)}")
    return "\n  ".join(parts)


def wait_cmd(o) -> None:
    """Wait on children and exit with 0 done, 3 timeout, 4 stalled, or 5 failed."""
    f = of.Field.find()
    wanted = set(o.names or ())
    deadline = time.monotonic() + max(0.0, o.timeout)
    seen_states: dict[str, str] = {}
    while True:
        kids = f.children()
        if wanted:
            found = {c["name"]: c for c in kids}
            missing = sorted(wanted - set(found))
            if missing:
                raise of.Stop(f"no child {', '.join(missing)}")
            kids = [found[n] for n in sorted(wanted)]
        if not kids:
            print("no children to wait for")
            return
        for c in kids:
            st = c["state"]
            if seen_states.get(c["name"]) != st:
                seen_states[c["name"]] = st
                print(of.child_line(c), flush=True)
        bad = [c for c in kids if _failed_child(c)]
        running = [c for c in kids if c["state"] == "running"]
        if bad and not o.no_fail_fast:
            for c in bad:
                print(_report_child(f, c), flush=True)
            raise SystemExit(5)
        if not running:
            if bad:
                for c in bad:
                    print(_report_child(f, c), flush=True)
                raise SystemExit(5)
            print(f"done: {len(kids)} child(ren) reported")
            return
        now = time.time()
        if o.idle > 0 and all(now - float(c.get("seen") or now) >= o.idle for c in running):
            print(f"stalled: {len(running)} child(ren) quiet for {o.idle}s", flush=True)
            for c in running:
                print(_report_child(f, c), flush=True)
            raise SystemExit(4)
        if time.monotonic() >= deadline:
            print(f"timeout: {len(running)} child(ren) still running", flush=True)
            raise SystemExit(3)
        time.sleep(0.25)


WAIT_RULES = """exit codes:
  0  all watched children finished with no failure
  3  timeout reached while children work
  4  all running children stayed quiet past --idle
  5  one or more children failed, hung, stopped, or missed their check"""


def _spelled(pattern: str) -> list[str]:
    braces = re.search(r"\{([^{}]*,[^{}]*)\}", pattern)
    if braces:
        return [g for one in braces[1].split(",") for g in _spelled(pattern[:braces.start()] + one + pattern[braces.end():])]
    p = pattern.replace("\\", "/").lstrip("/")
    if p.endswith("/"):
        return [p + "**"]
    return [p] if re.search(r"[*?]", p) else [p, p + "/**"]


def _glob_re(glob: str) -> str:
    out, i = "^", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return out + "$"


def match_glob(path: str, patterns) -> str:
    norm = path.replace("\\", "/").lstrip("./")
    for raw in patterns or ():
        for glob in _spelled(str(raw)):
            if re.fullmatch(_glob_re(glob), norm, re.DOTALL):
                return str(raw)
    return ""


def base_sha(root: Path) -> str:
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            return r.stdout.strip()
    return ""


def budget_state(f: of.Field) -> tuple[str, str]:
    pol, used = f.policy(), of.usage(f)
    checks = []
    if (cap_u := pol.get("budget_usd") or 0.0) > 0:
        cur_u = float(used.get("usd") or 0.0)
        checks.append((cur_u / cap_u, f"${cur_u:.2f}/${cap_u:.2f}"))
    if (cap_t := pol.get("budget_tokens") or 0) > 0:
        cur_t = int(used.get("tok_in") or 0) + int(used.get("tok_out") or 0)
        checks.append((cur_t / cap_t, f"{cur_t}/{cap_t} tokens"))
    if not checks:
        return "ok", ""
    ratio, text = max(checks, key=lambda x: x[0])
    if ratio >= 1.0:
        return "exceeded", f"budget exceeded ({text})"
    if ratio >= 0.85:
        return "warn", f"budget at {min(100, int(ratio * 100))}% ({text})"
    return "ok", ""


def register(verb) -> None:
    a = verb("wait", wait_cmd, "wait for running children and exit on failure, stall, or finish", WAIT_RULES)
    a.add_argument("names", nargs="*", metavar="NAME", help="child names; default: all children")
    a.add_argument("--timeout", type=int, default=540, metavar="S", help="seconds to wait before exit 3")
    a.add_argument("--idle", type=int, default=180, metavar="S", help="seconds quiet before exit 4")
    a.add_argument("--no-fail-fast", action="store_true", help="wait for all children before exiting 5")
