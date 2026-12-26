"""`of run`: one child agent, one slice, one check. Start several for a swarm.

The final message of the child is its report, so a child needs no `of` command.
The launcher reads the stream of the harness, shows each step, ends when the
final message arrives, and runs the check itself. The word of a child is no proof.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from direct import core as of
from direct import team
from direct.harness import HARNESS, detect

QUIET_LIMIT_S = 900
GRACE_S = 1
HOST_ENV = ("ORCA_PANE", "ORCA_AGENT", "ORCA_TAB")  # a child must not change the state of the leader's pane


def overlap(a: str, b: str) -> bool:
    a, b = (os.path.normcase(x.strip("/")).casefold() for x in (a, b))
    return a == b or "." in (a, b) or a.startswith(b + "/") or b.startswith(a + "/")


def prompt(f: of.Field, o, ids: list[int]) -> str:
    rules = "\n".join(f"{'>>' if i in ids else '  '} {'- ' if i >= of.PART else ''}{s}" for i, s, _ in f.rows())
    head = ("The user's request follows. Lines with >> are yours. The other lines are context: "
            "obey the general rules in them, and do not do their work.")
    return (
        f"{o.task}\n\n{head} The request wins over any other document. A later line wins over an earlier one.\n\n{rules}\n\n"
        f"Write only: {', '.join(o.files)}. Other agents can work in this directory at the same time.\n"
        "Read and write files with your file tools; a new directory needs no command. "
        f"The shell runs only this command, unchanged: {o.command}\n"
        "The request above is complete; do not read .orderfield/. Nobody can answer questions. Compare each of your lines with the code before you finish. "
        "Your final message is your report, in at most 10 lines: what is done, what is not done, decisions."
    )


def simple(f: of.Field, o) -> str:
    """The command that the child can run. Permission rules read *, && and quotes in their own way."""
    if os.name != "posix" or re.fullmatch(r"[\w ./:=@%+,-]+", o.check):
        return o.check
    path = f.live / f"{o.name}.sh"
    path.write_text(o.check + "\n", encoding="utf-8")
    return f"sh {path.relative_to(f.root)}"


def tree(pid: int, known: dict[int, str]) -> None:
    """Add the process, its group and all its descendants to `known`, each with its start time.

    Harnesses start tools in other process groups, and a tool can live longer than its parent.
    """
    known.setdefault(pid, of.born(pid))
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid=,lstart="], capture_output=True, text=True,
                             env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout
    except OSError:  # no ps: only the group is known
        return
    rows = [(int(a), int(b), int(g), " ".join(when)) for a, b, g, *when in map(str.split, out.splitlines())]
    family = [a for a, _, g, when in rows if g == pid or known.get(a) in ("", when)]
    for parent in family:  # grows while it runs
        family += [a for a, b, _, _ in rows if b == parent and a not in family]
    known.update({a: known.get(a) or when for a, _, _, when in rows if a in family})


def end(pid: int, known: dict[int, str], sig) -> None:
    if os.name == "posix":
        try:
            os.killpg(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
    for a, when in known.items():
        if of.same(a, when):
            try:
                os.kill(a, sig)
            except (ProcessLookupError, PermissionError):
                pass


def save(path: Path, c: dict) -> None:
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def claim(f: of.Field, o, ids: list[int], name: str, places: int) -> dict | None:
    """Refuse a second writer before a process starts. None: no free place now."""
    with f.lock():
        f.live.mkdir(exist_ok=True)
        for c in f.children():
            if c["state"] not in ("running", "lost") or (c["state"] == "lost" and not orphan(c)):
                continue
            if c["name"] == o.name:
                raise of.Stop(f"{o.name} is still running")
            if both := set(ids) & set(c["lines"]):
                raise of.Stop(f"{c['name']} owns {of.spans(both)} now")
            for a in o.files:
                for b in c["files"]:
                    if overlap(a, b):
                        raise of.Stop(f"{c['name']} writes {b} now; {a} collides. Wait for it or change --files")
        if sum(c["state"] == "running" for c in f.children()) >= places:
            return None
        now = time.time()
        c = dict(name=o.name, state="running", harness=name, lines=ids, files=o.files, launcher=os.getpid(), launcher_born=of.born(os.getpid()),
                 pid=0, born="", t0=now, seen=now, last="starting", denied=0)
        save(f.live / f"{o.name}.json", c)
    return c


def wait_claim(f: of.Field, o, ids: list[int], name: str) -> dict:
    """A place is free when another launcher ends. That process is not a child of this one, so its state file is read."""
    places, told = team.limit(), False
    while not (c := claim(f, o, ids, name, places)):
        if not told:
            print(f"{o.name}: waits for a free place; {places} children run now", flush=True)
            told = True
        time.sleep(1)
    return c


def orphan(c: dict) -> bool:
    return of.same(c.get("pid", 0), c.get("born", ""))


def run(o) -> None:
    f = of.Field.find()
    f.check()
    if not o.name.replace("-", "").replace("_", "").isalnum():
        raise of.Stop("NAME uses letters, digits, - and _")
    o.files = [os.path.normpath(x.strip()) for x in o.files if x.strip()]
    if not o.files:
        raise of.Stop("--files names no file")
    for x in o.files:
        if os.path.isabs(x) or x.startswith("..") or x.split(os.sep)[0] == of.DIR:
            raise of.Stop(f"--files {x} is outside the project")
    if os.environ.get("CODEX_SANDBOX"):
        raise of.Stop("this shell is in the Codex sandbox, where a child has no network. Spawn a native sub-agent for "
                      "the slice and prove its lines yourself, or run this command with escalation")
    before = len(f.events())
    ids = f.pick(o.lines)
    name = o.harness or detect()
    if name not in HARNESS:
        raise of.Stop(f"no headless harness {name!r}; use --with {'|'.join(HARNESS)}")
    h = HARNESS[name]
    model, effort = team.current(name) if name == detect() else ("", "")
    if not o.model:  # an effort belongs to its model
        o.model, o.effort = model or h.model, o.effort or (effort if model else h.effort)
    if why := team.refuse(name, o.model, bool(o.harness)):
        raise of.Stop(why)
    if o.effort and h.effort_needs_model and not o.model:
        raise of.Stop(f"{name} uses --effort only with --model")
    exe = shutil.which(h.binary)
    if not exe:
        raise of.Stop(f"{h.binary} is not on PATH; do the slice yourself or use --with")
    c = wait_claim(f, o, ids, name)
    path, t0 = f.live / f"{o.name}.json", c["t0"]

    def say(text: str) -> None:
        print(f"[{time.time() - t0:4.0f}s] {o.name}: {text}", flush=True)

    state, report, cost, p = "failed", "", {}, None
    raw = open(f.live / f"{o.name}.out", "w", encoding="utf-8")
    known: dict[int, str] = {}
    signals = [getattr(signal, s) for s in ("SIGTERM", "SIGHUP", "SIGINT") if hasattr(signal, s)]
    signals = [s for s in signals if signal.getsignal(s) != signal.SIG_IGN]  # nohup and & keep their meaning

    def interrupt(*_) -> None:
        raise KeyboardInterrupt

    old = {s: signal.signal(s, interrupt) for s in signals}
    try:
        o.command = simple(f, o)
        text = prompt(f, o, ids)
        env = {k: v for k, v in os.environ.items() if k not in h.drop_env and not k.startswith(HOST_ENV)}
        env.update(h.env(o, f.root), OF_CHILD=o.name)
        argv = h.argv(exe, o, f.root, text)
        p = subprocess.Popen(argv, cwd=f.root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                             start_new_session=os.name == "posix")
        c.update(pid=p.pid, born=of.born(p.pid))
        save(path, c)
        say(f"{' '.join(filter(None, (name, o.model, o.effort)))} started for {of.spans(ids)}")
        q: queue.Queue = queue.Queue()

        def read() -> None:
            for line in p.stdout:
                q.put(line)
            q.put(None)

        def feed() -> None:
            try:
                p.stdin.write(h.feed(text))
                p.stdin.close()
            except OSError:
                pass

        for job in (read, feed):
            threading.Thread(target=job, daemon=True).start()
        shown = saved = told = time.time()
        while True:
            try:
                line = q.get(timeout=1)
            except queue.Empty:
                line = None if p.poll() is not None else ""  # a tool can hold the pipe after the harness ended
            now = time.time()
            if line is None:
                break
            if line:
                c["seen"] = now
                raw.write(line)
                raw.flush()
                ev = h.read(line)
                if ev.get("step") and ev["step"] != c["last"]:
                    c["last"], shown = ev["step"], now
                    say(ev["step"])
                    saved = 0
                if ev.get("denied"):
                    c["denied"] += 1
                    say(f"PERMISSION DENIED: {ev['denied']}")
                    shown = now
                cost.update(ev.get("cost") or {})
                if "report" in ev:
                    report, state = ev["report"], "failed" if ev.get("error") else "reported"
                    if ev.get("last"):
                        break
            if now - shown >= 15:
                shown = now
                say(f"working; last: {c['last']}; last sign {now - c['seen']:.0f}s ago")
            if now - told >= 10:
                told = now
                of.tell_host(f)
            if now - saved >= 2:
                saved = now
                tree(p.pid, known)
                save(path, c)
            if now - c["seen"] >= o.quiet_limit:
                state = "hung"
                break
        if state == "failed" and not report:
            report = h.tail(f.live / f"{o.name}.out")
    except KeyboardInterrupt:
        state = "stopped"
    finally:
        for s in old:  # a second signal must not stop the cleanup
            signal.signal(s, signal.SIG_IGN)
        if p is not None:
            tree(p.pid, known)
            if state in ("reported", "failed"):  # let the harness flush, then end what stays
                try:
                    p.wait(timeout=GRACE_S)
                except subprocess.TimeoutExpired:
                    pass
            ended = p.poll()  # None: the child did not end by itself
            if state == "failed" and not cost:
                how = f"signal {signal.Signals(-ended).name}" if ended and ended < 0 else f"exit {ended}"
                report = f"The harness ended with no final message ({how}). Last output:\n{report}"
            tree(p.pid, known)
            end(p.pid, known, signal.SIGTERM)
            try:
                p.wait(timeout=h.close_s)
            except subprocess.TimeoutExpired:
                pass
            end(p.pid, known, getattr(signal, "SIGKILL", signal.SIGTERM))
            p.wait()
        raw.close()
        c.update(state=state, t1=time.time(), last=(report.strip().splitlines() or ["no report"])[0][:200], **cost)
        save(path, c)
        for s, handler in old.items():
            signal.signal(s, handler)
    if state == "stopped":
        say("stopped")
        raise SystemExit(130)
    ok, out = of.shell(o.check, f.root)
    late = f.record(before, ids, cmd=o.check, ok=ok, by=o.name, harness=name, child=state, s=round(c["t1"] - t0, 1), **cost)
    of.tell_host(f)
    if not ok:
        print(out[-2000:])
    if report.strip():
        print(report.strip()[:3000])
    say(f"{state.upper()}; check {'PASSED' if ok else 'FAILED'} for {of.spans(ids)}"
        + (f"; {c['denied']} denied" if c["denied"] else "") + f"   {of.status_line(f)}")
    if late:
        raise of.Stop(f"{of.spans(late)} changed while {o.name} worked, so it has no proof. Read it again", 1)
    raise SystemExit(0 if ok and state == "reported" else 1)


def stop(o) -> None:
    f = of.Field.find()
    c = next((c for c in f.children() if c["name"] == o.name), None)
    if not c or c["state"] not in ("running", "lost"):
        raise of.Stop(f"{o.name} does not run")
    if c["state"] == "running":
        os.kill(c["launcher"], signal.SIGTERM)
    elif orphan(c):
        known = {c["pid"]: c["born"]}
        tree(c["pid"], known)
        end(c["pid"], known, signal.SIGTERM)
        c.update(state="stopped", t1=time.time())
        save(f.live / f"{o.name}.json", c)
    else:
        c.update(state="stopped", t1=time.time())
        save(f.live / f"{o.name}.json", c)
    print(f"stopped {o.name}")


def register(verb) -> None:
    a = verb("run", run, "start one child agent for LINES; for a swarm, start one for each part at the same time")
    a.add_argument("name")
    a.add_argument("lines")
    a.add_argument("task", help="what to build, in one or two sentences")
    a.add_argument("--check", required=True, metavar="CMD", help="the command that proves the slice")
    a.add_argument("--files", required=True, type=lambda s: [x for x in s.split(",") if x], metavar="A,B",
                   help="files or directories that only this child writes")
    a.add_argument("--with", dest="harness", metavar="HARNESS", help=f"{', '.join(HARNESS)}; default: this one, with its model")
    a.add_argument("--model")
    a.add_argument("--effort")
    a.add_argument("--quiet-limit", type=int, default=QUIET_LIMIT_S, metavar="S", help="stop a child with no output for S seconds")
    a = verb("stop", stop, "stop one child")
    a.add_argument("name")
