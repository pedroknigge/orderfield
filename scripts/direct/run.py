"""`of run`: one child agent, one slice, one check. Start several for a swarm.

The final message of the child is its report, so a child needs no `of` command.
The launcher reads the stream of the harness, shows each step, ends when the
final message arrives, and runs the check itself. The word of a child is no proof.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from direct import board, proc, team
from direct import core as of
from direct.harness import HARNESS, detect
from direct.proc import end, family, group, orphan, tree

QUIET_LIMIT_S = 900
LINGER_S = 120  # after the final message, for a harness that ends by itself
BUSY_S = 30  # a silent child is at work if it used 5% of one processor in this time
GRACE_S = 1
DRAIN_S = 0.5  # after process exit, let the reader thread drain buffered output
STOP_S = 30  # for the launcher to end its child
DENY_LIMIT = 5
REPEAT_LIMIT = 6
HOST_ENV = ("ORCA_PANE", "ORCA_AGENT", "ORCA_TAB")  # a child must not change the state of the leader's pane
LIMIT_TEXT = re.compile(r"usage limit|rate limit|quota exceeded", re.I)


def prompt(f: of.Field, o, ids: list[int], prior: str = "") -> str:
    all_rows = "\n".join(f"   {'- ' if i >= of.PART else ''}{s}" for i, s, _ in f.rows())
    mine = "\n".join(f">> {'- ' if i >= of.PART else ''}{s}" for i, s, _ in f.rows() if i in ids)
    head = ("The user's request follows. Lines with >> are yours. The other lines are context: "
            "obey the general rules in them, and do not do their work.")
    shared = board.render(f, for_files=o.files)
    board_txt = f"\n\nShared board:\n{shared}" if shared else ""
    tail = f"\n\nPrior failed run of {o.name}:\n{prior}" if prior else ""
    return (
        f"{head} The request wins over any other document. A later line wins over an earlier one.\n\n{all_rows}\n\n"
        + facts(f)
        + "Read and write files with your file tools; a new directory needs no command. "
        "The request above is complete; do not read .orderfield/. Nobody can answer questions. Compare each of your lines with the code before you finish. "
        "Your final message is your report, in at most 10 lines: what is done, what is not done, decisions. "
        "Prefix reusable findings with FAIL:, FACT:, OBSERVED:, or SUGGESTION: change=... | evidence=....\n\n"
        f"Your lines:\n{mine}\n\nTask: {o.task}\nWrite only: {', '.join(o.files)}. Other agents can work in this directory at the same time.\n"
        f"The shell runs only this command, unchanged: {o.command}{board_txt}{tail}"
    )


def facts(f: of.Field) -> str:
    rows = "\n".join(f"- {e['text']}" for e in f.facts() if not e.get("kind"))
    return f"Decisions and findings of this work:\n{rows}\n\n" if rows else ""


def review(f: of.Field, o, ids: list[int]) -> str:
    all_rows = "\n".join(f"   {of.label(i)} {s}" for i, s, _ in f.rows())
    mine = "\n".join(f">> {of.label(i)} {s}" for i, s, _ in f.rows() if i in ids)
    known = "\n".join(f"- {of.label(i)}: {e['rule']}" for i, e in f.cases()) or "- none"
    lost = "\n".join(f"- {e['rule']}: {e['why']}" for e in f.events() if e["k"] == "reject")
    angle = f"\nAngle: {o.angle}\n" if getattr(o, "angle", "") else ""
    from direct import loop
    changed = sorted(loop.changed_since_base(f))
    chg_txt = f"\nFiles changed since base commit: {', '.join(changed[:40])}\n" if changed else ""
    d = o.files[0]
    shell_txt = ("Then shell commands. They run from the project root with cmd.exe. " if os.name == "nt"
                 else "Then shell commands. They run from the project root with sh, and can use a here-document for the language of the project. ")
    return (
        "You did not write this project. Find where it does NOT do what the user asked. Try to break it.\n\n"
        f"The user's request follows. Your lines have >>. A later line wins over an earlier one.\n\n{all_rows}\n\n"
        "Other reviewers have the other lines. Read only the code that your lines need. For each of your lines, take each rule and think of the inputs, states and limits that a "
        "first implementation gets wrong. Take the words of the request literally. General rules also apply to the code of your lines.\n\n"
        f"{angle}{chg_txt}"
        "Start each case file with:\n# LINE: L5\n# RULE: words copied exactly from that line\n# WHY: input, wanted result, actual result\n"
        + shell_txt
        + "Exit 0: the project obeys the rule. Exit 1: it does not. A case is complete in its file, needs no network, ends in 30 s, "
        "and writes only in a temporary directory outside the project.\n"
        "Write one case for a line, with many inputs. Add a second case only for a defect with a different cause. Write all the files in one step, and then run them.\n"
        "A case must fail because of the project, not because of the case: a syntax error or a wrong import is your error. "
        "Test only what the request says. Style, taste, and rules that are not in the request do not count. "
        "Each of your lines needs one case or more, also if the project obeys it. If no test is possible for a line, put this in your report: L5: not testable: why.\n"
        f"These defects are known and have a case. Look for others:\n{known}\n"
        + (f"These readings of the request were rejected:\n{lost}\n" if lost else "")
        + "Do not change the project and do not read .orderfield/. Nobody can answer questions. Your final message is your report, in at most 10 lines.\n\n"
        f"Your lines:\n{mine}\n\nWrite each test as one file {d}/case-1.sh, {d}/case-2.sh, …\nWrite only in {d}.\n"
        f"The shell runs only this command, unchanged: {o.command}\nIt runs all your cases and prints each result."
    )


def prior_note(f: of.Field, name: str) -> str:
    """Bounded summary of the previous failed run with the same child name."""
    with contextlib.suppress(OSError, ValueError, TypeError):
        old = json.loads((f.live / f"{name}.json").read_text(encoding="utf-8"))
        if old.get("state") in ("running", "lost") or old.get("state") == "reported" and not old.get("check_out"):
            return ""
        parts = [f"state: {old.get('state', 'failed')}"]
        if old.get("last"):
            parts.append(f"last: {old['last']}")
        if old.get("check_out"):
            parts.append(f"check output:\n{old['check_out']}")
        elif old.get("report"):
            parts.append(f"report:\n{old['report']}")
        return "\n".join(parts)[:600]
    return ""


def stagger(f: of.Field, o, name: str, c: dict, hits: list) -> None:
    """Wait briefly for an older cold sibling with the same harness, model, and effort to warm the prompt cache."""
    wait_s = proc.wake_delay(max(0.0, time.time() - c["t0"]))
    if not wait_s:
        return
    me = (c["t0"], c["name"])
    while not hits:
        now = time.time()
        older = [
            x for fld in of.Field.all(f.root / of.DIR) for x in fld.children()
            if x["state"] == "running" and not (fld.n == f.n and x["name"] == o.name)
            and x.get("harness") == name and (x.get("model") or "") == (o.model or "")
            and (x.get("effort") or "") == (o.effort or "") and not x.get("warm")
            and (x["t0"], x["name"]) < me and now - x["t0"] < wait_s
        ]
        if not older:
            return
        time.sleep(0.1)


def snapshot(root: Path) -> dict[str, tuple[str, str]] | None:
    """Map dirty and untracked git paths to (status, sha256), or None outside a git repo."""
    try:
        g = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True, timeout=10)
        if g.returncode != 0 or not g.stdout.strip():
            return None
        r = subprocess.run(["git", "status", "--porcelain", "-z", "-uall"], cwd=root, capture_output=True, timeout=10)
        if r.returncode != 0:
            return None
    except (OSError, subprocess.TimeoutExpired):
        return None
    git_root = Path(os.path.realpath(g.stdout.strip()))
    base = Path(os.path.realpath(root))
    out: dict[str, tuple[str, str]] = {}
    entries = iter(r.stdout.decode("utf-8", "replace").split("\0"))
    for entry in entries:
        if len(entry) < 4:
            continue
        code, raw_rel = entry[:2], entry[3:]
        if "R" in code or "C" in code:
            next(entries, None)
        if raw_rel.startswith(of.OWN):
            continue
        full = Path(os.path.realpath(git_root / raw_rel))
        rel = Path(os.path.relpath(full, base)).as_posix()
        if not rel.startswith(of.OWN):
            out[rel] = (code, of.sha(git_root / raw_rel))
    return out


def simple(f: of.Field, o) -> str:
    """The command that the child can run. Permission rules read *, && and quotes in their own way."""
    if os.name != "posix" or re.fullmatch(r"[\w ./:=@%+,-]+", o.check):
        return o.check
    path = f.live / f"{o.name}.sh"
    path.write_text(o.check + "\n", encoding="utf-8")
    return f"sh {path.relative_to(f.root)}"


def save(path: Path, c: dict) -> None:
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def claim(f: of.Field, o, ids: list[int], name: str, places: int, before: tuple) -> dict | None:
    """Refuse a second writer before a process starts. None: no free place now."""
    with of.Field(f.root / of.DIR).lock(), f.lock() if f.n > 1 else contextlib.nullcontext():
        if late := f.moved(before, ids):
            raise of.Stop(f"{o.name} did not start: " + ("the request ended" if f.ended(before) else f"{of.spans(late)} changed. Read it again"))
        f.live.mkdir(exist_ok=True)
        for x, c in [(x, c) for x in of.Field.all(f.root / of.DIR) for c in x.children()]:
            if c["state"] not in ("running", "lost") or (c["state"] == "lost" and not orphan(c)):
                continue
            if c["name"].casefold() == o.name.casefold() and x.n == f.n:
                raise of.Stop(f"{o.name} is still running")
            for a in o.files:
                for b in c["files"]:
                    if of.overlap(a, b):
                        raise of.Stop(f"{c['name']} writes {b} now; {a} collides. Wait for it or change --files")
        if sum(c["state"] == "running" for x in of.Field.all(f.root / of.DIR) for c in x.children()) >= places:
            return None
        now = time.time()
        tag = f"{o.name}:{os.getpid()}"
        c = dict(name=o.name, state="running", harness=name, model=o.model or "", effort=o.effort or "", warm=False,
                 lines=ids, files=o.files, launcher=os.getpid(), launcher_born=of.born(os.getpid()), tag=tag,
                 review=o.review, pid=0, born="", t0=now, seen=now, last="starting", denied=0)
        save(f.live / f"{o.name}.json", c)
    return c


def wait_claim(f: of.Field, o, ids: list[int], name: str, before: tuple) -> dict:
    """A place is free when another launcher ends."""
    places, told = team.limit(), False
    while not (c := claim(f, o, ids, name, places, before)):
        if not told:
            print(f"{o.name}: waits for a free place; {places} children run now", flush=True)
            told = True
        time.sleep(1)
    return c


def _protected_or_claimed(f: of.Field, me: str, rel: str, pol_protect: list[str]) -> str:
    if hit := proc.match_glob(rel, pol_protect):
        return f"protected pattern {hit}"
    for x in of.Field.all(f.root / of.DIR):
        for sib in x.children():
            if sib["name"] != me and sib["state"] == "running" and any(of.overlap(rel, b) for b in sib.get("files") or ()):
                return f"sibling {sib['name']} file"
        for cl in board.active_claims(x):
            if cl.get("by") != me and any(of.overlap(rel, b) for b in cl.get("files") or ()):
                return f"claim {cl.get('gid', '')}"
    return ""


def _run_check(f: of.Field, o, started) -> tuple[bool, str]:
    others = any(c["state"] == "running" and c["name"] != o.name for c in f.children())
    chk_before = snapshot(f.root) if others else None
    loans = of.borrowed(o.check, f)
    ok, out = of.shell(o.check, f.root, started)
    if not ok and chk_before is not None and (chk_after := snapshot(f.root)) is not None:
        moved_other = [p for p in chk_before.keys() | chk_after.keys()
                       if chk_before.get(p) != chk_after.get(p) and not any(of.overlap(p, y) for y in o.files)]
        if moved_other:
            print(f"{o.name}: sibling edited files during check; retrying once", flush=True)
            time.sleep(0.5)
            ok, out = of.shell(o.check, f.root, started)
    if ok and (why := of.lent(loans)):
        ok, out = False, f"{out}\n{why}"
    return ok, out


def _retry_msg(f: of.Field, o, check_out: str, attempt: int, total: int) -> str:
    notices = board.drain_notices(f, o.name, o.files, [])
    extra = f"\n\nNew board notices:\n{notices}" if notices else ""
    return (f"Check failed (attempt {attempt}/{total}): {o.command}\n"
            f"Output:\n{check_out[-2000:]}{extra}\n"
            f"Fix only {', '.join(o.files)} and finish with your report.")


def run(o) -> None:
    f = of.Field.find().sound()
    if not o.name.replace("-", "").replace("_", "").isalnum():
        raise of.Stop("NAME uses letters, digits, - and _")
    o.files = [os.path.normpath(x.strip()) for x in o.files if x.strip()]
    if not o.files:
        raise of.Stop("--files names no file")
    o.files = list(dict.fromkeys(o.files + [os.path.relpath(os.path.realpath(f.root / x), os.path.realpath(f.root)) for x in o.files]))
    for x in o.files:
        if os.path.isabs(x) or x.startswith("..") or x.split(os.sep)[0] == of.DIR:
            raise of.Stop(f"--files {x} is outside the project")
    if os.environ.get("CODEX_SANDBOX"):
        raise of.Stop("this shell is in the Codex sandbox, where a child has no network. Spawn a native sub-agent for "
                      "the slice and prove its lines yourself, or run this command with escalation")
    before = f.mark()
    ids = f.pick(o.lines)
    of.testing(o.check)
    name = o.harness or detect()
    if not name:
        raise of.Stop(f"this harness is not known. Ask the user which one the children can use, because it is a different account: --with {'|'.join(HARNESS)}")
    if name not in HARNESS:
        raise of.Stop(f"no headless harness {name!r}; use --with {'|'.join(HARNESS)}")
    if name == "fx" and sys.platform == "win32":
        raise of.Stop("fx has no native Windows build")
    pol_protect = list(f.policy().get("protect") or ())
    if not o.review:
        b_state, b_msg = proc.budget_state(f)
        if b_state == "exceeded":
            raise of.Stop(f"{b_msg}. Raise limits with of amend")
        if b_state == "warn":
            print(f"of: {b_msg}", flush=True)
        if not getattr(o, "allow_protected", False):
            for x in o.files:
                if hit := proc.match_glob(x, pol_protect):
                    raise of.Stop(f"--files {x} matches protected pattern {hit}. Use --allow-protected to override")
    h = HARNESS[name]
    model, effort = team.current(name) if name == detect() else ("", "")
    if not o.model:
        o.model, o.effort = model or h.model, o.effort or (effort if model else h.effort)
    if why := team.refuse(name, o.model, bool(o.harness), f.live):
        raise of.Stop(why)
    if o.effort and h.effort_needs_model and not o.model:
        raise of.Stop(f"{name} uses --effort only with --model")
    exe = shutil.which(h.binary)
    if not exe:
        raise of.Stop(f"{h.binary} is not on PATH; do the slice yourself or use --with")
    if why := h.too_old(exe):
        raise of.Stop(why)
    retries = max(0, int(getattr(o, "retries", 0) or 0))
    nudge_after = max(0, int(getattr(o, "nudge_after", 0) or 0))
    live_mode = bool(retries > 0 and h.live_capable and not o.review)
    cold_retries = retries if (retries > 0 and not live_mode and not o.review) else 0
    prior = "" if o.review else prior_note(f, o.name)
    for outer in range(cold_retries + 1):
        rc = _run_once(f, o, ids, name, type(HARNESS[name])(), exe, before, pol_protect, prior, live_mode, retries, nudge_after)
        if rc == 0 or outer >= cold_retries:
            raise SystemExit(rc)
        kid = next((x for x in f.children() if x["name"] == o.name), {})
        if kid.get("state") != "reported":
            raise SystemExit(rc)
        prior = prior_note(f, o.name)


def _run_once(f, o, ids, name, h, exe, before, pol_protect, prior, live_mode, retries, nudge_after) -> int:
    c = wait_claim(f, o, ids, name, before)
    path, t0, tag = f.live / f"{o.name}.json", c["t0"], c["tag"]

    def say(text: str) -> None:
        print(f"[{time.time() - t0:4.0f}s] {o.name}: {text}", flush=True)

    state, report, cost, acc_cost, p, silent = "failed", "", {}, {}, None, False
    outside: set[str] = set()
    had = [x for x in o.files if (f.root / x).exists()]
    top = os.path.realpath(f.root)
    raw = open(f.live / f"{o.name}.out", "w", encoding="utf-8")
    known: dict[int, str] = {}
    before_snap = None
    ok, out = False, ""
    checked = False
    signals = [getattr(signal, s) for s in ("SIGTERM", "SIGHUP", "SIGINT") if hasattr(signal, s)]
    signals = [s for s in signals if signal.getsignal(s) != signal.SIG_IGN]
    hold, hits = [True], []

    def interrupt(*_) -> None:
        hits.append(1)
        if not hold[0]:
            of.interrupt()

    def release() -> None:
        hold[0] = False
        if hits:
            raise KeyboardInterrupt

    def send_live(text: str) -> bool:
        try:
            p.stdin.write(h.live_turn(text))
            p.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    old = {s: signal.signal(s, interrupt) for s in signals}
    try:
        proc.enable_subreaper()
        o.command = simple(f, o)
        if o.review and o.task == "plan":
            from direct import loop
            text = loop.plan_prompt(f)
        else:
            text = review(f, o, ids) if o.review else prompt(f, o, ids, prior)
        stagger(f, o, name, c, hits)
        if hits:
            raise KeyboardInterrupt
        before_snap = snapshot(f.root)
        env = {k: v for k, v in os.environ.items() if k not in h.drop_env and not k.startswith(HOST_ENV)}
        env.update(h.env(o, f.root), OF_CHILD=o.name, PWD=str(f.root), **{proc.TAG_ENV: tag})
        argv = h.live_argv(exe, o, f.root) if live_mode else h.argv(exe, o, f.root, text)
        p = subprocess.Popen(argv, cwd=f.root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                             start_new_session=os.name == "posix")
        known[p.pid] = of.born(p.pid)
        c.update(pid=p.pid, born=known[p.pid], known=known)
        save(path, c)
        say(f"{' '.join(filter(None, (name, o.model, o.effort)))} started for {of.spans(ids)}")
        q: queue.Queue = queue.Queue()

        def read() -> None:
            for line in p.stdout:
                q.put(line)
            q.put(None)

        def feed() -> None:
            try:
                p.stdin.write(h.live_first(text, f.root) if live_mode else h.feed(text))
                p.stdin.flush()
                if not live_mode:
                    p.stdin.close()
            except OSError:
                pass

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        threading.Thread(target=feed, daemon=True).start()
        shown = saved = told = tick = busy = time.time()
        exited = 0.0
        used, cpu = 0.0, {}
        same_step, same_count, snap_touched = "", 0, False
        limit = o.quiet_limit or math.inf
        turn_idx, nudged = 0, False
        while True:
            try:
                line = q.get(timeout=.5)
            except queue.Empty:
                if p.poll() is not None:
                    if not reader.is_alive() and q.empty():
                        line = None
                    else:
                        exited = exited or time.time()
                        line = None if time.time() - exited >= DRAIN_S else ""
                else:
                    line = ""
            if hits:
                raise KeyboardInterrupt
            now = time.time()
            if now - tick > 10:
                c["seen"] += now - tick
                busy += now - tick
            tick = now
            if line is None:
                break
            if not o.review and (moved := f.moved(before, ids)):
                if live_mode and not f.ended(before):
                    say(f"{of.spans(moved)} amended; sending updated lines")
                    if cancel_msg := h.live_cancel():
                        with contextlib.suppress(OSError, ValueError):
                            p.stdin.write(cancel_msg)
                            p.stdin.flush()
                    before = f.mark()
                    if send_live(prompt(f, o, ids, "User amended the request; obey the new words.")):
                        state = "running"
                        c["seen"] = now
                        nudged = False
                        continue
                state, report = "amended", f"Stopped early: {of.spans(moved)} changed by of amend."
                say(report)
                break
            if line:
                raw.write(line)
                raw.flush()
                ev = h.read(line)
                if live_mode and ev.get("reply"):
                    with contextlib.suppress(OSError, ValueError):
                        p.stdin.write(ev["reply"]); p.stdin.flush()
                if not ev.get("idle") and not ev.get("denied") and '"keep_alive"' not in line[:200]:
                    c["seen"] = now
                    nudged = False
                    if not c.get("warm"):
                        c["warm"] = True
                        saved = 0
                if ev.get("limit") and ev["limit"].get("status") == "rejected":
                    team.note_limit(f.live, name, ev["limit"].get("resets_at") or 0.0, "rate limit rejected")
                if ev.get("step") and now - saved >= 0.5:
                    tree(known, tag=tag)
                if ev.get("step"):
                    if ev["step"] != c["last"]:
                        c["last"], shown = ev["step"], now
                        say(ev["step"])
                        saved = 0
                    if ev["step"] == same_step and " " in same_step:
                        same_count += 1
                    else:
                        same_step, same_count = ev["step"], 1
                    if same_count >= REPEAT_LIMIT:
                        state, report = "failed", f"Stopped: repeated {same_step} {same_count} times with no progress."
                        say(report)
                        break
                for x in ev.get("wrote") or ():
                    full = os.path.realpath(f.root / x)
                    rel = os.path.relpath(full, top)
                    if not scratch(full, top, h.own) and rel not in outside and not any(of.overlap(rel, os.path.relpath(os.path.realpath(f.root / y), top)) for y in o.files):
                        outside.add(rel)
                        say(f"WROTE OUTSIDE ITS FILES: {rel}")
                        if not o.review and (why_bad := _protected_or_claimed(f, o.name, rel, pol_protect)):
                            state, report = "failed", f"Stopped: wrote {rel} ({why_bad})."
                            say(report)
                            break
                if state == "failed" and report.startswith("Stopped: wrote "):
                    break
                if ev.get("denied"):
                    c["denied"] += 1
                    say(f"PERMISSION DENIED: {ev['denied']}")
                    shown = now
                    if c["denied"] >= DENY_LIMIT:
                        state, report = "failed", f"Stopped: permission denied {c['denied']} times (last: {ev['denied']})."
                        say(report)
                        break
                cost.update(ev.get("cost") or {})
                if "report" in ev:
                    report, state = ev["report"], "failed" if ev.get("error") else "reported"
                    if state == "reported" and live_mode and turn_idx < retries and not o.review:
                        ok, out = _run_check(f, o, lambda pid: None)
                        checked = True
                        if ok:
                            break
                        turn_idx += 1
                        say(f"check FAILED; sending warm retry {turn_idx}/{retries}")
                        if send_live(_retry_msg(f, o, out, turn_idx, retries)):
                            for k, v in cost.items():
                                if isinstance(v, (int, float)) and not isinstance(v, bool):
                                    acc_cost[k] = round(acc_cost.get(k, 0) + v, 6) if k == "usd" else int(acc_cost.get(k, 0) + v)
                            cost, state, checked, c["seen"] = {}, "running", False, time.time()
                            continue
                    if ev.get("last"):
                        break
            if now - shown >= 15:
                shown = now
                say(f"working; last: {c['last']}; last sign {now - c['seen']:.0f}s ago"
                    + (f". The model writes a long answer or waits; `of` stops it at {limit}s" if now - c["seen"] >= 60 and o.quiet_limit else ""))
            if now - told >= 10:
                told = now
                of.tell_host(f)
            if now - saved >= 2:
                saved = now
                was, cpu = cpu, tree(known, tag=tag)
                used += sum(max(0, t - was.get(a, 0)) for a, t in cpu.items())
                if now - busy >= min(BUSY_S, limit / 2):
                    if used >= (now - busy) * 0.05 and state != "reported":
                        c["seen"] = now
                    used, busy = 0.0, now
                if not o.review and proc.budget_state(f)[0] == "exceeded":
                    state, report = "budget", proc.budget_state(f)[1]
                    say(report)
                    break
                save(path, c)
            if live_mode and nudge_after and not nudged and state != "reported" and now - c["seen"] >= nudge_after and now - c["seen"] < limit:
                nudged = True
                say("sent silence nudge")
                send_live("Nudge: workspace files are intact. Finish your task or report blockers.")
            if state == "reported" and now - c["seen"] >= min(LINGER_S, limit):
                break
            if now - c["seen"] >= limit:
                state = "hung"
                break
        if state == "failed" and not report:
            report, silent = h.tail(f.live / f"{o.name}.out"), True
        if state == "failed" and LIMIT_TEXT.search(report):
            team.note_limit(f.live, name, 0.0, report[:120])
    except KeyboardInterrupt:
        state = "stopped"
    except BaseException:
        o.review = True
        raise
    finally:
        hold[0] = True
        if p is not None:
            if p.stdin and not p.stdin.closed:
                with contextlib.suppress(OSError):
                    p.stdin.close()
            if p.poll() is None:
                known[p.pid] = of.born(p.pid)
            elif p.pid not in known and not of.alive(p.pid):
                known[p.pid] = c["born"]
            tree(known, tag=tag)
            if state in ("reported", "failed"):
                try:
                    p.wait(timeout=GRACE_S)
                except subprocess.TimeoutExpired:
                    pass
            ended = p.poll()
            if silent:
                how = f"signal {signal.Signals(-ended).name}" if ended and ended < 0 else f"exit {ended}"
                report = f"The harness ended with no final message ({how}). Last output:\n{report}"
            end(known, signal.SIGTERM, tag=tag)
            try:
                p.wait(timeout=h.close_s)
            except subprocess.TimeoutExpired:
                pass
            end(known, getattr(signal, "SIGKILL", signal.SIGTERM), tag=tag)
            if p.poll() is None:
                p.kill()
            p.wait()
            if os.name == "posix" and not of.alive(p.pid):
                group(p.pid, signal.SIGKILL)
        raw.close()
        if hits:
            state = "stopped"
        if state != "stopped" and before_snap is not None and (after_snap := snapshot(f.root)) is not None:
            end_t = time.time()
            changed = {x for x in before_snap.keys() | after_snap.keys() if before_snap.get(x) != after_snap.get(x)}
            peers = [b for fld in of.Field.all(f.root / of.DIR) for x in fld.children()
                     if not (fld.n == f.n and x["name"] == o.name) and x["t0"] <= end_t and x.get("t1", float("inf")) >= t0
                     for b in x.get("files") or ()]
            for rel in sorted(changed):
                if rel.startswith(of.OWN):
                    continue
                real_rel = os.path.relpath(os.path.realpath(f.root / rel), top)
                if any(of.overlap(rel, y) or of.overlap(real_rel, os.path.relpath(os.path.realpath(f.root / y), top)) for y in o.files):
                    snap_touched = True
                elif not any(of.overlap(rel, y) or of.overlap(real_rel, os.path.relpath(os.path.realpath(f.root / y), top)) for y in peers):
                    if real_rel not in outside:
                        outside.add(real_rel)
                        say(f"WROTE OUTSIDE ITS FILES: {real_rel}")
        total_cost = {k: (round((acc_cost.get(k) or 0) + (cost.get(k) or 0), 6) if k == "usd" else int((acc_cost.get(k) or 0) + (cost.get(k) or 0)))
                      for k in acc_cost.keys() | cost.keys() if isinstance(acc_cost.get(k) if k in acc_cost else cost.get(k), (int, float)) and not isinstance(acc_cost.get(k) if k in acc_cost else cost.get(k), bool)}
        final = dict(state=state, t1=time.time(), last=(report.strip().splitlines() or ["no report"])[0][:200], report=report[:6000], **total_cost)
        if outside:
            final["outside"] = sorted(outside)
        do_check = state not in ("stopped", "amended", "budget") and not o.review and not checked
        c.update({"last": f"check: {o.check}"[:200], "seen": time.time()} if do_check else final)
        save(path, c)
    if state in ("stopped", "amended", "budget"):
        say(state)
        return 130 if state == "stopped" else 1
    if o.review:
        say(f"{state.upper()}" + (f": {c['last']}" if state != "reported" else ""))
        return 0 if state == "reported" else 1

    def started(pid: int) -> None:
        c.update(pid=pid, born=of.born(pid))
        c["known"] = {pid: c["born"]}
        save(path, c)

    if not checked:
        try:
            release()
            ok, out = _run_check(f, o, started)
            hold[0] = True
        except KeyboardInterrupt:
            c.update(final, state="stopped")
            save(path, c)
            say("stopped during its check")
            return 130
    final["check_ok"] = ok
    if not ok and out.strip():
        final["check_out"] = out[-600:]
    late = []
    if state == "reported" or not ok:
        late = f.record(before, ids, cmd=o.check, ok=ok, by=o.name, files=o.files, harness=name, child=state, s=round(final["t1"] - t0, 1), **total_cost)
    c.update(final)
    save(path, c)
    board.record_child_notes(f, o.name, o.files, report, ok, out)
    for s, handler in old.items():
        signal.signal(s, handler)
    of.tell_host(f)
    of.table(f)
    if not ok:
        print(out[-2000:])
    if report.strip():
        print(report.strip()[:3000])
    say(f"{state.upper()}; check {'PASSED' if ok else 'FAILED'} for {of.spans(ids)}"
        + (f"; {c['denied']} denied" if c["denied"] else "") + (f"; wrote outside its files: {', '.join(sorted(outside))}" if outside else "")
        + f"   {of.status_line(f)}")
    if state == "reported" and all((f.root / x).exists() for x in had) and not snap_touched and not touched(f.root, o.files, t0):
        print(f"{o.name} changed nothing in {', '.join(o.files)}. If the check was good before the work, it proves nothing")
    if ok and state != "reported":
        print(f"The check passes, but {o.name} did not finish, so {of.spans(ids)} has no proof. Read its files, then: of prove {of.spans(ids)} {shlex.quote(o.check)}")
    if late:
        raise of.Stop(f"{of.spans(late)} changed while {o.name} worked, so it has no proof. Read it again", 1)
    return 0 if ok and state == "reported" else 1


def touched(root: Path, files: list[str], since: float) -> bool:
    for x in (root / y for y in files):
        for p in (x, *(Path(d) / n for d, _, names in os.walk(x) for n in ("", *names))):
            if p.exists() and p.stat().st_mtime >= since - 1:
                return True
    return False


def scratch(path: str, top: str, own: tuple) -> bool:
    here = lambda d: Path(path).is_relative_to(os.path.realpath(d)) and not Path(top).is_relative_to(os.path.realpath(d))  # noqa: E731
    return any(here(d) for d in (tempfile.gettempdir(), "/tmp", *(Path.home() / x for x in own)))


def stop(o) -> None:
    f = of.Field.find()
    c = next((c for c in f.children() if c["name"] == o.name), None)
    if not c or c["state"] not in ("running", "lost"):
        raise of.Stop(f"{o.name} does not run")
    path, t0 = f.live / f"{c['name']}.json", c["t0"]
    now = lambda: json.loads(path.read_text(encoding="utf-8"))  # noqa: E731
    if c["state"] == "running":
        os.kill(c["launcher"], signal.SIGTERM)
        for _ in range(STOP_S * 10):
            if (new := now())["t0"] != t0:
                break
            c = new
            if c["state"] != "running" or not of.same(c["launcher"], c.get("launcher_born", "")):
                break
            time.sleep(0.1)
        else:
            raise of.Stop(f"{o.name} did not end in {STOP_S} s", 1)
        if c["state"] not in ("running", "stopped"):
            return print(f"{o.name} ended before the stop: {c['state']}. `of resume` prints its result")
    known, tag, sid = family(c), c.get("tag", ""), int(c.get("sid") or 0)
    end(known, signal.SIGTERM, tag=tag, sid=sid)
    for _ in range(30):
        if not tree(known, tag=tag, sid=sid):
            break
        time.sleep(0.1)
    end(known, getattr(signal, "SIGKILL", signal.SIGTERM), tag=tag, sid=sid)
    with f.lock():
        if now()["t0"] == t0:
            save(path, {**c, "state": "stopped", "t1": time.time()})
    board.release_claims(f, o.name)
    of.table(f)
    print(f"stopped {o.name}")


RULES = """rules of a swarm:
- Write only the shared base yourself (package files, common types, configuration). Skip this if there is none.
- Start all children in one shell command, in the background if your harness can wake you when it ends:
    of() { python3 /ABSOLUTE/PATH/scripts/of.py "$@"; }
    of run a L5 'Build a and its tests.' --files src/a.py,tests/test_a.py --check 'TEST COMMAND FOR a' &
    of run b L6 'Build b and its tests.' --files src/b.py,tests/test_b.py --check 'TEST COMMAND FOR b' &
    wait
- One child for each part. `of run` holds the children for which the machine has no memory.
- A child sees the complete request, its lines, and its files. It has none of your context, so put a decision that it needs in the task.
- --files must not overlap; `of` refuses a second writer. Give each child its requirements: of run living L1.4-L1.19 ...
  Many children can also have the same line: then write in the task which part is for each one.
- Only Claude and OpenCode stop a write outside --files. For codex, grok, agy and fx, `of` prints WROTE OUTSIDE ITS FILES after an edit tool did it.
  It does not see a write from a shell command.
- Look one time, 10 seconds after the start, that no child was refused. Then do not poll.
- Each child ends with its report, and `of` runs the check and records the proof. The word of a child is no proof.
- If a check fails, correct a small defect yourself. Run the child again for a large one.
- At the end, prove the general lines with one short command that tests all parts, and run the complete test suite.
  Do not review again what a check proves.
- Children use your harness and your model. Do not ask the user about this. If the quota is low or empty, `of run` says it:
  run `of team`, ask the user the question that it prints, and use the answer (--with, --model) for all children.
- Only the user can select another harness, because it uses a different account. If there is no answer, start no child: do the work yourself.
- If the user asks for other harnesses or models before that: of team --all"""


def register(verb) -> None:
    a = verb("run", run, "start one child agent for LINES; for a swarm, start one for each part at the same time", RULES)
    a.add_argument("name")
    a.add_argument("lines")
    a.add_argument("task", help="what to build, in one or two sentences")
    a.add_argument("--check", required=True, metavar="CMD", help="the command that proves the slice")
    a.add_argument("--files", required=True, type=lambda s: [x for x in s.split(",") if x], metavar="A,B",
                   help="files or directories that only this child writes, from the root of the project")
    a.add_argument("--with", dest="harness", metavar="HARNESS", help=f"{', '.join(HARNESS)}; default: this one, with its model")
    a.add_argument("--model")
    a.add_argument("--effort")
    a.add_argument("--retries", type=int, default=0, metavar="N", help="retry failed checks inside the same session")
    a.add_argument("--nudge-after", type=int, default=0, metavar="S", help="send one nudge after S silent seconds")
    a.add_argument("--allow-protected", action="store_true", help="allow writing files matching --protect globs")
    a.add_argument("--angle", default="", help=argparse.SUPPRESS)
    a.add_argument("--review", action="store_true", help=argparse.SUPPRESS)
    a.add_argument("--quiet-limit", type=int, default=QUIET_LIMIT_S, metavar="S", help="stop a child with no output for S seconds; 0: never")
    a = verb("stop", stop, "stop one child")
    a.add_argument("name")
