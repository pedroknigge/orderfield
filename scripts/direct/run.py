"""`of run`: one child agent, one slice, one check. Start several for a swarm.

The final message of the child is its report, so a child needs no `of` command.
The launcher reads the stream of the harness, shows each step, ends when the
final message arrives, and runs the check itself. The word of a child is no proof.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shlex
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
LINGER_S = 120  # after the final message, for a harness that ends by itself
BUSY_S = 30  # a silent child is at work if it used 5% of one processor in this time
GRACE_S = 1
HOST_ENV = ("ORCA_PANE", "ORCA_AGENT", "ORCA_TAB")  # a child must not change the state of the leader's pane


def prompt(f: of.Field, o, ids: list[int]) -> str:
    rules = "\n".join(f"{'>>' if i in ids else '  '} {'- ' if i >= of.PART else ''}{s}" for i, s, _ in f.rows())
    head = ("The user's request follows. Lines with >> are yours. The other lines are context: "
            "obey the general rules in them, and do not do their work.")
    return (
        f"{o.task}\n\n{head} The request wins over any other document. A later line wins over an earlier one.\n\n{rules}\n\n"
        + facts(f) + f"Write only: {', '.join(o.files)}. Other agents can work in this directory at the same time.\n"
        "Read and write files with your file tools; a new directory needs no command. "
        f"The shell runs only this command, unchanged: {o.command}\n"
        "The request above is complete; do not read .orderfield/. Nobody can answer questions. Compare each of your lines with the code before you finish. "
        "Your final message is your report, in at most 10 lines: what is done, what is not done, decisions."
    )


def facts(f: of.Field) -> str:
    rows = "\n".join(f"- {e['text']}" for e in f.facts())
    return f"Decisions and findings of this work:\n{rows}\n\n" if rows else ""


def review(f: of.Field, o, ids: list[int]) -> str:
    rules = "\n".join(f"{'>>' if i in ids else '  '} {of.label(i)} {s}" for i, s, _ in f.rows())
    known = "\n".join(f"- {of.label(i)}: {e['rule']}" for i, e in f.cases()) or "- none"
    lost = "\n".join(f"- {e['rule']}: {e['why']}" for e in f.events() if e["k"] == "reject")
    d = o.files[0]
    return (
        "You did not write this project. Find where it does NOT do what the user asked. Try to break it.\n\n"
        f"The user's request follows. Your lines have >>. A later line wins over an earlier one.\n\n{rules}\n\n"
        "Other reviewers have the other lines. Read only the code that your lines need. For each of your lines, take each rule and think of the inputs, states and limits that a "
        "first implementation gets wrong. Take the words of the request literally. General rules also apply to the code of your lines.\n\n"
        f"Write each test as one file {d}/case-1.sh, {d}/case-2.sh, … with this start:\n"
        "# LINE: L5\n# RULE: words copied exactly from that line\n# WHY: input, wanted result, actual result\n"
        "Then shell commands. They run from the project root with sh, and can use a here-document for the language of the project. "
        "Exit 0: the project obeys the rule. Exit 1: it does not. A case is complete in its file, needs no network, ends in 30 s, "
        "and writes only in a temporary directory outside the project.\n"
        "Write one case for a line, with many inputs. Add a second case only for a defect with a different cause. "
        "Write all the files in one step, and then run them.\n"
        f"The shell runs only this command, unchanged: {o.command}\nIt runs all your cases and prints each result.\n\n"
        "A case must fail because of the project, not because of the case: a syntax error or a wrong import is your error. "
        "Test only what the request says. Style, taste, and rules that are not in the request do not count. "
        "Each of your lines needs one case or more, also if the project obeys it. If no test is possible for a line, "
        "put this in your report: L5: not testable: why.\n"
        f"These defects are known and have a case. Look for others:\n{known}\n"
        + (f"These readings of the request were rejected:\n{lost}\n" if lost else "")
        + f"Write only in {d}. Do not change the project and do not read .orderfield/. Nobody can answer questions. "
        "Your final message is your report, in at most 10 lines."
    )


def simple(f: of.Field, o) -> str:
    """The command that the child can run. Permission rules read *, && and quotes in their own way."""
    if os.name != "posix" or re.fullmatch(r"[\w ./:=@%+,-]+", o.check):
        return o.check
    path = f.live / f"{o.name}.sh"
    path.write_text(o.check + "\n", encoding="utf-8")
    return f"sh {path.relative_to(f.root)}"


def seconds(t: str) -> float:
    """The CPU time that ps prints: 1-02:03:04, 02:03:04 or 3:04.05"""
    day, _, rest = t.rpartition("-")
    out = 0.0
    for part in rest.split(":"):
        out = out * 60 + float(part)
    return out + int(day or 0) * 86400


def tree(pid: int, known: dict[int, str]) -> float:
    """Add the process, its group and all its descendants to `known`, each with its start time. Returns their CPU time.

    Harnesses start tools in other process groups, and a tool can live longer than its parent.
    """
    known.setdefault(pid, of.born(pid))
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid=,time=,lstart="], capture_output=True, text=True,
                             env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout
    except OSError:  # no ps: only the group is known
        return 0
    table = [x for x in map(str.split, out.splitlines()) if len(x) > 4]
    rows = [(int(a), int(b), int(g), " ".join(when)) for a, b, g, _, *when in table]
    family = [a for a, _, g, when in rows if g == pid or known.get(a) in ("", when)]
    for parent in family:  # grows while it runs
        family += [a for a, b, _, _ in rows if b == parent and a not in family]
    known.update({a: known.get(a) or when for a, _, _, when in rows if a in family})
    return sum(seconds(x[3]) for x in table if int(x[0]) in family)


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
    with of.Field(f.root / of.DIR).lock():  # one lock for all requests, because they share the files
        f.live.mkdir(exist_ok=True)
        for x, c in [(x, c) for x in of.Field.all(f.root / of.DIR) for c in x.children()]:  # also those of other sessions
            if c["state"] not in ("running", "lost") or (c["state"] == "lost" and not orphan(c)):
                continue
            if c["name"] == o.name and x.n == f.n:
                raise of.Stop(f"{o.name} is still running")
            for a in o.files:
                for b in c["files"]:
                    if of.overlap(a, b):
                        raise of.Stop(f"{c['name']} writes {b} now; {a} collides. Wait for it or change --files")
        if sum(c["state"] == "running" for c in f.children()) >= places:
            return None
        now = time.time()
        c = dict(name=o.name, state="running", harness=name, lines=ids, files=o.files, launcher=os.getpid(), launcher_born=of.born(os.getpid()),
                 review=o.review, pid=0, born="", t0=now, seen=now, last="starting", denied=0)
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
    of.lasting(o.check, f.root)
    name = o.harness or detect()
    if not name:
        raise of.Stop(f"this harness is not known. Ask the user which one the children can use, because it is a different account: --with {'|'.join(HARNESS)}")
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
        text = review(f, o, ids) if o.review else prompt(f, o, ids)
        env = {k: v for k, v in os.environ.items() if k not in h.drop_env and not k.startswith(HOST_ENV)}
        env.update(h.env(o, f.root), OF_CHILD=o.name, PWD=str(f.root))  # not a link to it: a permission rule has the real path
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
        shown = saved = told = tick = busy = time.time()
        used, outside = 0.0, set()
        while True:
            try:
                line = q.get(timeout=1)
            except queue.Empty:
                line = None if p.poll() is not None else ""  # a tool can hold the pipe after the harness ended
            now = time.time()
            if now - tick > 10:  # the machine slept; the child did not work in that time
                c["seen"] += now - tick
                busy += now - tick
            tick = now
            if line is None:
                break
            if line:
                if '"keep_alive"' not in line[:200]:
                    c["seen"] = now
                raw.write(line)
                raw.flush()
                ev = h.read(line)
                if ev.get("step") and ev["step"] != c["last"]:
                    c["last"], shown = ev["step"], now
                    say(ev["step"])
                    saved = 0
                for x in ev.get("wrote") or ():
                    rel = os.path.relpath(f.root / x, f.root)
                    if not rel.startswith("..") and rel not in outside and not any(of.overlap(rel, y) for y in o.files):
                        outside.add(rel)
                        say(f"WROTE OUTSIDE ITS FILES: {rel}")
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
                say(f"working; last: {c['last']}; last sign {now - c['seen']:.0f}s ago"
                    + (f". The model writes a long answer or waits; `of` stops it at {o.quiet_limit}s" if now - c["seen"] >= 60 else ""))
            if now - told >= 10:
                told = now
                of.tell_host(f)
            if now - saved >= 2:
                saved = now
                cpu = tree(p.pid, known)
                if now - busy >= min(BUSY_S, o.quiet_limit / 2):
                    if cpu - used >= (now - busy) * 0.05:
                        c["seen"] = now
                    used, busy = cpu, now
                save(path, c)
            if state == "reported" and now - c["seen"] >= min(LINGER_S, o.quiet_limit):
                break
            if now - c["seen"] >= o.quiet_limit:
                state = "hung"
                break
        if state == "failed" and not report:
            report = h.tail(f.live / f"{o.name}.out")
    except KeyboardInterrupt:
        state = "stopped"
    except BaseException:
        o.review = True  # an error of `of`: no check after it
        raise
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
        final = dict(state=state, t1=time.time(), last=(report.strip().splitlines() or ["no report"])[0][:200], report=report[:6000], **cost)
        check = state != "stopped" and not o.review
        # During the check the child still has its lines and its files, and `of stop` can end it.
        c.update({"last": f"check: {o.check}"[:200], "seen": time.time()} if check else final)
        save(path, c)
        for s, handler in old.items():
            signal.signal(s, interrupt if check else handler)
    if state == "stopped":
        say("stopped")
        raise SystemExit(130)
    if o.review:  # `of loop` reads the cases; the word of a reviewer is no proof
        say(f"{state.upper()}" + (f": {c['last']}" if state != "reported" else ""))
        raise SystemExit(0 if state == "reported" else 1)
    try:
        ok, out = of.shell(o.check, f.root)
    except KeyboardInterrupt:
        c.update(final, state="stopped")
        save(path, c)
        say("stopped during its check")
        raise SystemExit(130)
    late = []
    if state == "reported" or not ok:  # a check that passes before the work proves nothing
        late = f.record(before, ids, cmd=o.check, ok=ok, by=o.name, files=o.files, harness=name, child=state, s=round(final["t1"] - t0, 1), **cost)
    c.update(final)
    save(path, c)
    for s, handler in old.items():
        signal.signal(s, handler)
    of.tell_host(f)
    if not ok:
        print(out[-2000:])
    if report.strip():
        print(report.strip()[:3000])
    say(f"{state.upper()}; check {'PASSED' if ok else 'FAILED'} for {of.spans(ids)}"
        + (f"; {c['denied']} denied" if c["denied"] else "") + (f"; wrote outside its files: {', '.join(sorted(outside))}" if outside else "")
        + f"   {of.status_line(f)}")
    if state == "reported" and not touched(f.root, o.files, t0):
        print(f"{o.name} changed nothing in {', '.join(o.files)}. If the check was good before the work, it proves nothing")
    if ok and state != "reported":
        print(f"The check passes, but {o.name} did not finish, so {of.spans(ids)} has no proof. Read its files, then: of prove {of.spans(ids)} {shlex.quote(o.check)}")
    if late:
        raise of.Stop(f"{of.spans(late)} changed while {o.name} worked, so it has no proof. Read it again", 1)
    raise SystemExit(0 if ok and state == "reported" else 1)


def touched(root: Path, files: list[str], since: float) -> bool:
    for x in (root / y for y in files):
        for p in (x, *(Path(d) / n for d, _, names in os.walk(x) for n in names)):
            if p.exists() and p.stat().st_mtime >= since - 1:
                return True
    return False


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
        for _ in range(30):
            if not orphan(c):
                break
            time.sleep(0.1)
        end(c["pid"], known, getattr(signal, "SIGKILL", signal.SIGTERM))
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
    a.add_argument("--review", action="store_true", help=argparse.SUPPRESS)  # only for `of loop`
    a.add_argument("--quiet-limit", type=int, default=QUIET_LIMIT_S, metavar="S", help="stop a child with no output for S seconds")
    a = verb("stop", stop, "stop one child")
    a.add_argument("name")
