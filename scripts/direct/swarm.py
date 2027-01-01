"""`of swarm`: Haken self-organizing swarm in one shared workspace. Stdlib only."""
from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import sys
import threading
import time

from direct import board, loop, proc, team
from direct import core as of
from direct.harness import HARNESS

MAX_REVIVALS = 3
REFRESH_CUTOFF_S = 900
FILE_TOKEN_RE = re.compile(r"(?<![\w/\\-])([\w./\\-]+\.(?:py|js|ts|tsx|jsx|go|rs|sh|md|json|ya?ml|css|html|toml))\b")


def parse_files_map(spec: str) -> tuple[dict[int, list[str]], list[str]]:
    """Parse `L1=a.py,b.py;L2=c.py` or a default comma-separated list."""
    by_line: dict[int, list[str]] = {}
    defaults: list[str] = []
    if not spec:
        return by_line, defaults
    if "=" not in spec:
        return by_line, [x.strip() for x in spec.split(",") if x.strip()]
    for part in spec.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            defaults.extend(x.strip() for x in part.split(",") if x.strip())
            continue
        left, right = part.split("=", 1)
        files = [x.strip() for x in right.split(",") if x.strip()]
        m = re.fullmatch(r"L?(\d+)(?:\.([1-9]\d*))?", left.strip(), re.I)
        if m and files:
            key = int(m[1]) * of.PART + int(m[2]) if m[2] else int(m[1])
            by_line[key] = files
    return by_line, defaults


def files_for(f: of.Field, line_id: int, now_state: dict, by_line: dict[int, list[str]], defaults: list[str]) -> list[str]:
    if line_id in by_line:
        return by_line[line_id]
    if of.base(line_id) in by_line:
        return by_line[of.base(line_id)]
    evs = [e for e in now_state.get(line_id, {}).get("all", []) if "case" not in e]
    proved = sorted({p for e in evs for p in e.get("files") or ()})
    if proved:
        return proved
    found = FILE_TOKEN_RE.findall(f.lines().get(line_id, ""))
    if found:
        return list(dict.fromkeys(p.replace("\\", "/") for p in found))
    return defaults or ["."]


def check_for(o, line_id: int, files: list[str], now_state: dict) -> str:
    if o.check:
        return o.check.replace("{lines}", of.label(line_id)).replace("{files}", ",".join(files))
    evs = [e for e in now_state.get(line_id, {}).get("all", []) if "case" not in e and e.get("cmd")]
    return evs[-1]["cmd"] if evs else ""


def _pick_work(
    f: of.Field,
    o,
    claimed_lines: set[int],
    active_files: list[str],
    by_line: dict[int, list[str]],
    defaults: list[str],
    slot_name: str,
) -> tuple[int, list[str], str] | str | None:
    """Return `(line_id, files, check_cmd)`, `'dup'` if remaining work overlaps, or `None`."""
    code, now_state, _ = of.view(f)
    todo = [i for i, v in code.items() if v in ("open", "fail") and i not in claimed_lines]
    if not todo:
        return None
    all_claims = board.entries(f)
    claims_active = [r for r in all_claims if r.get("kind") == "CLAIM" and r.get("_active")]
    claims_done = [r for r in all_claims if r.get("kind") == "CLAIM" and not r.get("_active")]
    saw_dup = False
    for i in todo:
        files = files_for(f, i, now_state, by_line, defaults)
        if active_files and of.clash(files, active_files):
            saw_dup = True
            continue
        cmd = check_for(o, i, files, now_state)
        if not cmd:
            continue
        text = f.lines().get(i, "")
        verdict, _ = board.claim_overlap(text, files, claims_active, by=slot_name)
        if verdict in ("large", "complete"):
            saw_dup = True
            continue
        if code[i] == "open" and claims_done:
            verdict_done, _ = board.claim_overlap(text, files, claims_done, by=slot_name)
            if verdict_done == "complete" and not any(e.get("k") == "proof" and e.get("ok") is False for e in now_state.get(i, {}).get("all", [])):
                saw_dup = True
                continue
        return (i, files, cmd)
    return "dup" if saw_dup else None


def _run_bg_loop(f: of.Field, o, ids: list[int], pass_n: int, result: dict) -> None:
    ns = type("O", (), {"harness": o.harness, "model": o.model, "effort": o.effort, "racers": o.racers, "budget": 0.0})()
    try:
        with loop._loop_lock(f):
            loop.one_pass(f, ns, ids, pass_n)
        last = next((e for e in reversed(f.events()) if e["k"] == "pass"), {})
        result["defects"] = int(last.get("defects") or 0)
        result["ran"] = True
    except (SystemExit, OSError, ValueError) as exc:
        result["error"] = str(exc)


def _stop_proc(p: subprocess.Popen | None) -> None:
    if p is None or p.poll() is not None:
        return
    with contextlib.suppress(OSError):
        p.terminate()
    with contextlib.suppress(subprocess.TimeoutExpired, OSError):
        p.wait(timeout=5)
    if p.poll() is None:
        with contextlib.suppress(OSError):
            p.kill()
            p.wait(timeout=2)


def swarm(o) -> None:
    f = of.Field.find().sound()
    pol_kw: dict = {}
    if o.budget_usd is not None:
        pol_kw["budget_usd"] = float(o.budget_usd)
    if o.budget_tokens is not None:
        pol_kw["budget_tokens"] = int(o.budget_tokens)
    if pol_kw:
        with f.lock():
            f.add("policy", **pol_kw)
    by_line, defaults = parse_files_map(o.files)
    code0, now0, _ = of.view(f)
    if not o.check:
        missing = [i for i, v in code0.items() if v in ("open", "fail") and not check_for(o, i, files_for(f, i, now0, by_line, defaults), now0)]
        if missing:
            raise of.Stop(f"pass --check CMD for {of.spans(missing)}")
    n_workers = max(1, min(team.limit(), int(o.workers or min(4, team.limit()))))
    max_gens = max(1, int(o.max_generations or 3))
    tok_limit = int(os.environ.get("OF_GEN_TOKEN_LIMIT") or 120000)
    max_tasks = int(os.environ.get("OF_GEN_MAX_TASKS") or 4)
    cutoff_s = float(os.environ.get("OF_SWARM_CUTOFF_S") or REFRESH_CUTOFF_S)
    start_t = time.monotonic()
    deadline = (start_t + o.hours * 3600.0) if o.hours and o.hours > 0 else 0.0
    extra = [x for k in ("harness", "model", "effort") if (v := getattr(o, k)) for x in ({"harness": "--with"}.get(k, f"--{k}"), v)]

    slots = [
        {"id": f"w{i + 1}", "gen": 1, "tasks": 0, "tokens": 0, "closed": False, "replaced": False,
         "onboarded": False, "proc": None, "line": None, "files": [], "name": ""}
        for i in range(n_workers)
    ]
    rotated = contracted = defects_total = revivals = 0
    warned_budget = warned_landing = warned_final = False
    stopping = [False]
    loop_thread: threading.Thread | None = None
    loop_result: dict = {}
    loop_lines: set[int] = set()

    def on_sig(*_) -> None:
        stopping[0] = True

    sigs = [getattr(signal, s) for s in ("SIGTERM", "SIGINT", "SIGHUP") if hasattr(signal, s)]
    old_sigs = {s: signal.signal(s, on_sig) for s in sigs if signal.getsignal(s) != signal.SIG_IGN}
    loop_on = loop.status(f)[0] and not o.no_loop

    def refresh_allowed() -> bool:
        return not deadline or (deadline - time.monotonic()) > cutoff_s

    def stop_reason() -> str:
        if stopping[0]:
            return "interrupted"
        b_st, b_msg = proc.budget_state(f)
        if b_st == "exceeded":
            return b_msg
        if deadline and time.monotonic() >= deadline:
            return "time limit reached"
        return ""

    def active_files_list() -> list[str]:
        files = [p for s in slots if s["proc"] is not None for p in s["files"]]
        for c in f.children():
            if c["state"] == "running" and all(c["name"] != s["name"] for s in slots):
                files.extend(c.get("files") or ())
        return files

    try:
        while not stopping[0]:
            now_m = time.monotonic()
            b_st, b_msg = proc.budget_state(f)
            if b_st == "warn" and not warned_budget:
                warned_budget = True
                print(f"swarm: {b_msg}", flush=True)
                with contextlib.suppress(SystemExit, OSError):
                    board.post(f, "OBSERVED", b_msg[:board.SHORT_CAP], by="swarm")
            if deadline:
                left = deadline - now_m
                if left <= cutoff_s and not warned_landing:
                    warned_landing = True
                    msg = f"landing: {max(0, int(left // 60))}m left; no new generations"
                    print(f"swarm: {msg}", flush=True)
                    with contextlib.suppress(SystemExit, OSError):
                        board.post(f, "OBSERVED", msg, by="swarm")
                if left <= 300 and not warned_final:
                    warned_final = True
                    msg = f"final: {max(0, int(left // 60))}m left"
                    print(f"swarm: {msg}", flush=True)
                    with contextlib.suppress(SystemExit, OSError):
                        board.post(f, "OBSERVED", msg, by="swarm")

            if loop_thread is not None and not loop_thread.is_alive():
                loop_thread.join()
                loop_thread = None
                loop_lines.clear()
                defects_total += int(loop_result.get("defects") or 0)
                if err := loop_result.get("error"):
                    print(f"swarm: background loop error: {err}", flush=True)
                loop_result.clear()

            for s in slots:
                p = s["proc"]
                if p is None or p.poll() is None:
                    continue
                child_name, child_line = s["name"], s["line"]
                kid = next((c for c in f.children() if c["name"] == child_name), {})
                board.release_claims(f, child_name)
                s["proc"], s["line"], s["files"], s["name"] = None, None, [], ""
                if child_line is not None and child_line not in loop_lines and kid.get("state") == "reported" and kid.get("check_ok") and any(i == child_line for i, _ in f.cases()):
                    with contextlib.suppress(SystemExit, OSError):
                        loop.again(f, [child_line])
                s["tasks"] += 1
                s["tokens"] += int(kid.get("tok_in") or 0) + int(kid.get("tok_out") or 0)
                ans = board.parse_retire_answer(kid.get("report") or "")
                if ans == "no":
                    with contextlib.suppress(SystemExit, OSError):
                        board.post(f, "RETIRE", f"{s['id']} gen {s['gen']} no_more_work", by=child_name)
                    s["closed"] = True
                    contracted += 1
                elif s["tasks"] >= max_tasks or s["tokens"] >= tok_limit or ans == "yes":
                    with contextlib.suppress(SystemExit, OSError):
                        board.post(f, "RETIRE", f"{s['id']} gen {s['gen']} rotating", by=child_name)
                    if s["gen"] < max_gens and refresh_allowed() and b_st != "exceeded":
                        s["gen"] += 1
                        s["tasks"] = 0
                        s["tokens"] = 0
                        s["replaced"] = True
                        s["onboarded"] = False
                        rotated += 1
                    else:
                        s["closed"] = True

            why_stop = stop_reason()
            if why_stop:
                print(f"swarm: stopping ({why_stop})", flush=True)
                break

            claimed_lines = {s["line"] for s in slots if s["proc"] is not None and s["line"] is not None} | loop_lines
            for s in slots:
                if s["closed"] or s["proc"] is not None:
                    continue
                pick = _pick_work(f, o, claimed_lines, active_files_list(), by_line, defaults, s["id"])
                if pick == "dup":
                    if s["tasks"] == 0 and sum(not x["closed"] for x in slots) > 1:
                        s["closed"] = True
                        contracted += 1
                        with contextlib.suppress(SystemExit, OSError):
                            board.post(f, "RETIRE", f"{s['id']} gen {s['gen']} overlap", by=s["id"])
                    continue
                if pick is None:
                    if not claimed_lines and s["replaced"] and s["tasks"] == 0:
                        s["closed"] = True
                        contracted += 1
                    continue
                line_id, files, cmd = pick
                child_name = f"{s['id']}-g{s['gen']}-t{s['tasks'] + 1}"
                if not s["onboarded"]:
                    s["onboarded"] = True
                    with contextlib.suppress(SystemExit, OSError):
                        board.post(f, "ONBOARD", f"{s['id']} gen {s['gen']} ready", by=child_name)
                claim_text = f"{of.label(line_id)}: {f.lines().get(line_id, '')}"[:board.SHORT_CAP]
                with contextlib.suppress(SystemExit, OSError):
                    board.post(f, "CLAIM", claim_text, by=child_name, files=files)
                task = f"Complete {of.label(line_id)} and pass its check. Put RETIRE: more_work=yes|no at the end if done."
                argv = [
                    sys.executable, of.ENTRY, "run", child_name, of.label(line_id), task,
                    "--files", ",".join(files), "--check", cmd,
                    "--retries", str(o.retries), "--quiet-limit", str(o.quiet_limit),
                    *(["--nudge-after", str(o.nudge_after)] if o.nudge_after else []), *extra,
                ]
                s.update(proc=subprocess.Popen(argv, cwd=f.root, stdin=subprocess.DEVNULL), line=line_id, files=files, name=child_name)
                claimed_lines.add(line_id)

            running_slots = [s for s in slots if s["proc"] is not None]
            if loop_on and loop_thread is None:
                code_now, now_s, _ = of.view(f)
                _, dirty, passes = loop.status(f)
                busy_f = active_files_list()
                ready_loop = [
                    i for i in dirty if code_now.get(i) in ("ok", "note")
                    and not (busy_f and of.clash(files_for(f, i, now_s, by_line, defaults), busy_f))
                ]
                if ready_loop and (not running_slots or any(code_now.get(i) == "ok" for i in ready_loop)):
                    loop_lines = set(ready_loop)
                    loop_result = {}
                    loop_thread = threading.Thread(target=_run_bg_loop, args=(f, o, ready_loop, passes + 1, loop_result), daemon=True)
                    loop_thread.start()

            if not running_slots and loop_thread is None:
                code_end, _, _ = of.view(f)
                open_left = [i for i, v in code_end.items() if v in ("open", "fail")]
                if open_left and revivals < MAX_REVIVALS and refresh_allowed() and proc.budget_state(f)[0] != "exceeded":
                    revivals += 1
                    for s in slots:
                        s["closed"] = False
                    time.sleep(0.05)
                    continue
                if open_left:
                    break
                _, dirty_end, passes_end = loop.status(f)
                if loop_on and dirty_end and proc.budget_state(f)[0] != "exceeded":
                    loop_lines = set(dirty_end)
                    _run_bg_loop(f, o, dirty_end, passes_end + 1, loop_result)
                    defects_total += int(loop_result.get("defects") or 0)
                    loop_result.clear()
                    loop_lines.clear()
                    code_post, _, _ = of.view(f)
                    if any(v == "fail" for v in code_post.values()) and revivals < MAX_REVIVALS and refresh_allowed():
                        revivals += 1
                        for s in slots:
                            s["closed"] = False
                        continue
                break
            time.sleep(0.1)
    finally:
        for s in slots:
            if s["proc"] is not None:
                _stop_proc(s["proc"])
                board.release_claims(f, s["name"])
                s["proc"] = None
        if loop_thread is not None and loop_thread.is_alive():
            loop_thread.join(timeout=10)
        for sig, h in old_sigs.items():
            signal.signal(sig, h)

    if stopping[0]:
        raise SystemExit(130)
    code_fin, _, _ = of.view(f)
    done_n = sum(v in ("ok", "note") for v in code_fin.values())
    open_fin = [i for i, v in code_fin.items() if v not in ("ok", "note")]
    print(f"swarm: {done_n}/{len(code_fin)} proved, {rotated} rotated, {contracted} contracted, {defects_total} loop defects")
    if ul := of.usage_line(of.usage(f)):
        print(ul)
    if open_fin:
        print(f"next   open lines: {of.spans(open_fin)}")
        raise SystemExit(1)
    print("next   of close")


SWARM_RULES = """runs inside one shared workspace with no worktrees:
- Open lines are claimed dynamically on the shared board.
- Overlapping claims contract redundant slots.
- Slots rotate generations on task or token limits outside the final 15 minutes.
- With the loop on, read-only reviewers check proved lines in parallel."""


def register(verb) -> None:
    a = verb("swarm", swarm, "run self-organizing workers in one shared workspace", SWARM_RULES)
    a.add_argument("--workers", type=int, default=0, metavar="N", help="starting worker slots (default: up to 4)")
    a.add_argument("--check", default="", metavar="CMD", help="check command template; supports {lines} and {files}")
    a.add_argument("--files", default="", metavar="MAP", help="L1=a.py,b.py;L2=c.py or default paths")
    a.add_argument("--retries", type=int, default=2, metavar="N", help="warm retry turns per child")
    a.add_argument("--racers", type=int, default=1, metavar="N", help="reviewer angles for continuous loop")
    a.add_argument("--hours", type=float, default=0.0, metavar="H", help="time limit in hours; 0 means none")
    a.add_argument("--budget-usd", type=float, default=None, metavar="USD", help="cost limit in USD")
    a.add_argument("--budget-tokens", type=int, default=None, metavar="N", help="token limit for swarm")
    a.add_argument("--max-generations", type=int, default=3, metavar="N", help="max rotations per slot")
    a.add_argument("--no-loop", action="store_true", help="skip continuous background review")
    a.add_argument("--with", dest="harness", metavar="HARNESS", help=f"{', '.join(HARNESS)}; default: current")
    a.add_argument("--model")
    a.add_argument("--effort")
    a.add_argument("--nudge-after", type=int, default=0, metavar="S", help="send one nudge after S silent seconds")
    a.add_argument("--quiet-limit", type=int, default=900, metavar="S", help="stop silent child after S seconds")
