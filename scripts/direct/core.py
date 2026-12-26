"""The direct engine: the user's request, verbatim, and proof for each line of it.

ORDER.md changes only through `start` and `amend`. log.jsonl is append-only.
Everything else is derived from those two files.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from direct import has_direct, homes, open_1x

HERE = Path(__file__).resolve()
VERSION = (HERE.parents[2] / "VERSION").read_text(encoding="utf-8").strip()
ENTRY = str(HERE.parents[1] / "of.py")
DIR = ".orderfield"
OWN = (DIR, ".git", ".agents", ".claude", ".codex", ".grok", ".gemini", ".opencode")
MARK = {"open": "[ ]", "ok": "[x]", "fail": "[!]", "note": "[n]", "gap": "[-]", "run": "[>]"}
CHECK_TIMEOUT_S = 900
SESSION = ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")  # the leader session, for the stop hook


class Stop(SystemExit):
    def __init__(self, message: str, code: int = 2):
        print(f"of: {message}", file=sys.stderr)
        super().__init__(code)


# --- field ---------------------------------------------------------------

class Field:
    def __init__(self, home: Path):
        self.home, self.root = home, home.parent
        self.order, self.log = home / "ORDER.md", home / "log.jsonl"
        self.live = home / "live"

    @staticmethod
    def find() -> "Field":
        home = next(homes(Path.cwd()), None)
        if home and has_direct(home):
            return Field(home)
        if home:
            raise Stop(f"{home} is a 1.x field; `of resume` continues it")
        raise Stop("no field here. next: of start <<'EOF' (the user's message, verbatim)", 3)

    @contextlib.contextmanager
    def lock(self):
        with open(self.home / "lock", "a+") as f:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX)
                yield

    def events(self) -> list[dict]:
        out = []
        for raw in self.log.read_text(encoding="utf-8").split("\n") if self.log.exists() else []:  # not splitlines: U+2028
            with contextlib.suppress(ValueError):  # a cut can leave half a line
                out.append(json.loads(raw))
        return out

    def add(self, kind: str, **data) -> None:
        sid = next((os.environ[k] for k in SESSION if os.environ.get(k)), "")
        line = json.dumps({"t": round(time.time(), 3), "k": kind, **({"sid": sid} if sid else {}), **data}, ensure_ascii=False)
        with open(self.log, "ab") as f:
            if f.tell() and not self.log.read_bytes().endswith(b"\n"):
                f.write(b"\n")
            f.write(line.encode() + b"\n")
            f.flush()
            os.fsync(f.fileno())

    def record(self, before: int, ids: list[int], **data) -> list[int]:
        """Add a proof, but not for a line that the user changed after event number `before`. Returns those lines."""
        with self.lock():
            late = {i for e in self.events()[before:] for i in e.get("changes", [])} & set(ids)
            if keep := [i for i in ids if i not in late]:
                self.add("proof", lines=keep, **data)
        return sorted(late)

    def write_order(self, text: str, kind: str, **data) -> None:
        tmp = self.home / f"ORDER.{os.getpid()}.tmp"
        tmp.write_text(text, encoding="utf-8")
        # The hash goes first: a cut between the two steps is finished by check().
        self.add(kind, sha=digest(tmp.read_bytes()), text=text, **data)
        os.chmod(tmp, 0o444)
        os.replace(tmp, self.order)

    def check(self) -> None:
        """The log holds each version of the order, so a changed file is restored."""
        last = next((e for e in reversed(self.events()) if "sha" in e), None)
        if last and (not self.order.exists() or digest(self.order.read_bytes()) != last["sha"]):
            tmp = self.home / f"ORDER.{os.getpid()}.tmp"
            tmp.write_text(last["text"], encoding="utf-8")
            os.chmod(tmp, 0o444)
            os.replace(tmp, self.order)
            print("of: ORDER.md was changed outside `of amend`; restored", file=sys.stderr)

    def lines(self) -> dict[int, str]:
        text = self.order.read_text(encoding="utf-8")
        return {i: s.strip() for i, s in enumerate(text.split("\n"), 1) if s.strip()}

    def pick(self, spec: str) -> list[int]:
        have, out = self.lines(), []
        for part in filter(None, re.split(r"[,\s]+", spec)):
            m = re.fullmatch(r"L?(\d+)(?:-L?(\d+))?", part, re.I)
            if not m:
                raise Stop(f"bad line list {spec!r}; use L3,L5-L9")
            a, b = int(m[1]), int(m[2] or m[1])
            hit = [i for i in range(a, b + 1) if i in have]
            if not hit:
                raise Stop(f"{part} names no line of the order")
            out += hit
        return sorted(set(out))

    def state(self) -> tuple[dict[int, dict], dict[int, int]]:
        """Last event of each line, and the later line that changed it."""
        now: dict[int, dict] = {}
        changed: dict[int, int] = {}
        for e in self.events():
            for i in e.get("changes", []):
                now.pop(i, None)
                changed[i] = e["at"]
            for i in e.get("lines", []):
                now[i] = e
        return now, changed

    def children(self) -> list[dict]:
        out = []
        for p in sorted(self.live.glob("*.json")) if self.live.is_dir() else []:
            with contextlib.suppress(ValueError, OSError):
                c = json.loads(p.read_text(encoding="utf-8"))
                if c["state"] == "running" and not same(c["launcher"], c.get("launcher_born", "")):
                    c["state"] = "lost"
                out.append(c)
        return out


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def born(pid: int) -> str:
    """The start time of a process. Empty if the system does not tell."""
    if os.name != "posix":
        return ""
    try:
        return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                              env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout.strip()
    except OSError:
        return ""


def same(pid: int, when: str) -> bool:
    """The process is alive, and its number was not given to a new process."""
    now = born(pid) if pid else ""
    return bool(pid) and alive(pid) and now in ("", when)


def spans(ids) -> str:
    """[3,5,6,7] -> L3,L5-L7"""
    out: list[list[int]] = []
    for i in sorted(ids):
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ",".join(f"L{a}" if a == b else f"L{a}-L{b}" for a, b in out)


def shell(cmd: str, root: Path) -> tuple[bool, str]:
    try:
        r = subprocess.run(cmd, shell=True, cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, errors="replace", timeout=CHECK_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return False, f"no result after {CHECK_TIMEOUT_S} s"
    return r.returncode == 0, (r.stdout + r.stderr).strip()


# --- views ---------------------------------------------------------------

def view(f: Field) -> tuple[dict[int, str], dict[int, dict], dict[int, int]]:
    now, changed = f.state()
    busy = {i: c["name"] for c in f.children() if c["state"] == "running" for i in c["lines"]}
    code = {}
    for i in f.lines():
        e = now.get(i)
        code[i] = "run" if i in busy else "open" if not e else {"note": "note", "gap": "gap"}.get(
            e["k"], "ok" if e.get("ok") else "fail")
    return code, now, changed


def child_line(c: dict) -> str:
    age = int(time.time() - c["t0"]) if c["state"] == "running" else int(c.get("t1", time.time()) - c["t0"])
    quiet = int(time.time() - c["seen"]) if c["state"] == "running" else 0
    tail = f"  quiet {quiet}s" if quiet >= 20 else ""
    return f"{c['name']:<14} {c['state']:<9} {age:>4}s  {spans(c['lines']):<14} {c['last'][:70]}{tail}"


def status_line(f: Field) -> str:
    code, _, _ = view(f)
    done = sum(v in ("ok", "note") for v in code.values())
    text = f"of {done}/{len(code)}"
    if bad := [i for i, v in code.items() if v in ("fail", "gap")]:
        text += f" !{spans(bad)}"
    run = [c for c in f.children() if c["state"] == "running"]
    return text + "".join(f" | {c['name']} {int(time.time() - c['t0'])}s {c['last'][:32]}" for c in run)


def tell_host(f: Field) -> None:
    """Orca shows the status line on the workspace card. This costs no tokens and never delays."""
    if os.environ.get("ORCA_WORKTREE_ID") and "OF_CHILD" not in os.environ and shutil.which("orca"):
        subprocess.Popen([sys.executable, ENTRY, "hook", "orca"], cwd=f.root, start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def show(f: Field) -> None:
    code, now, changed = view(f)
    for i, text in f.lines().items():
        extra = f"   <- changed by L{changed[i]}; the later line wins" if i in changed else ""
        if code[i] in ("note", "gap"):
            extra += f"   ({'NOT DONE: ' if code[i] == 'gap' else 'by hand: '}{now[i]['why']})"
        print(f"{MARK[code[i]]} L{i} {text}{extra}")
    todo = [i for i, v in code.items() if v not in ("ok", "note")]
    print(f"\n{len(code) - len(todo)}/{len(code)} lines have proof or a note")
    for c in f.children():
        print("child  " + child_line(c))
    closed = next((e for e in reversed(f.events()) if e["k"] in ("closed", "start", "amend")), {})
    if todo:
        print(f"next   work on {spans(todo)}, then: of prove LINES 'TEST COMMAND'")
    else:
        print("next   " + ("nothing; the field is closed" if closed.get("k") == "closed" else "of close"))


# --- verbs ---------------------------------------------------------------

def message() -> str:
    if sys.stdin.isatty():
        raise Stop("give the user's message on stdin: <<'EOF'")
    text = sys.stdin.buffer.read().decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not text.strip():
        raise Stop("the message is empty")
    return text + "\n"


def start(o) -> None:
    home = Path.cwd() / DIR
    if old := [p for h in homes(Path.cwd()) for p in open_1x(h)]:
        raise Stop(f"an open 1.x field is here: {old[0]}. `of resume` continues it; close it or move it away first")
    text = message()
    home.mkdir(exist_ok=True)
    f = Field(home)
    with f.lock():
        if f.events():  # a second session, or a restart after a cut
            f.check()
            print("a field exists here; nothing was replaced. New words from the user: of amend\n")
        else:
            if not (home / ".gitignore").exists():
                (home / ".gitignore").write_text("*\n", encoding="utf-8")
            f.write_order(text, "start", v=VERSION)
    show(f)


def amend(o) -> None:
    f, text = Field.find(), message()
    with f.lock():
        f.check()
        old = f.order.read_text(encoding="utf-8").rstrip("\n")
        last = next((e for e in reversed(f.events()) if "sha" in e), {})
        if not o.changes and text == last.get("msg", last.get("text")):  # the same command, sent again
            print("the order already holds this message; nothing was added\n")
        else:
            at = old.count("\n") + 3
            f.write_order(f"{old}\n\n{text}", "amend", at=at, msg=text, changes=f.pick(o.changes) if o.changes else [])
    show(f)


def resume(o) -> None:
    f = Field.find()
    with f.lock():
        f.check()
    if o.json:
        code, now, changed = view(f)
        return print(json.dumps({"root": str(f.root), "lines": [
            {"id": i, "text": s, "state": code[i], "changed_by": changed.get(i)} for i, s in f.lines().items()],
            "open": [i for i, v in code.items() if v not in ("ok", "note")], "children": f.children()}, ensure_ascii=False))
    show(f)
    ok, out = shell("git status --short -uall", f.root)
    files = [x for x in out.splitlines() if x and not x[3:].strip('"').startswith(OWN)] if ok else []
    if files:
        print("\nuncommitted files:\n" + "\n".join(files[:60]) + (f"\n… {len(files) - 60} more" if len(files) > 60 else ""))


def prove(o) -> None:
    f = Field.find()
    f.check()
    before = len(f.events())
    ids = f.pick(o.lines)
    ok, out = shell(o.command, f.root)
    late = f.record(before, ids, cmd=o.command, ok=ok)
    if not ok or o.verbose:
        print(out[-3000:])
    tell_host(f)
    print(f"{'proved' if ok else 'FAILED'} {spans(set(ids) - set(late))}   {status_line(f)}")
    if late:
        raise Stop(f"{spans(late)} changed while the command ran, so it has no proof. Read it again", 1)
    raise SystemExit(0 if ok else 1)


def note(o) -> None:
    f = Field.find()
    f.check()
    ids = f.pick(o.lines)
    with f.lock():
        f.add("gap" if o.gap else "note", lines=ids, why=" ".join(o.why.split()))
    print(f"{'not done' if o.gap else 'noted'} {spans(ids)}   {status_line(f)}")


def close(o) -> None:
    f = Field.find()
    f.check()
    code, now, _ = view(f)
    bad = [i for i, v in code.items() if v not in ("ok", "note")]
    if not bad:
        for cmd in dict.fromkeys(e["cmd"] for i, e in now.items() if i in code and e["k"] == "proof"):
            ok, out = shell(cmd, f.root)
            if not ok:
                hit = [i for i, e in now.items() if e.get("cmd") == cmd]
                with f.lock():
                    f.add("proof", lines=hit, cmd=cmd, ok=False)
                print(f"fails now: {cmd}\n{out[-1500:]}")
                bad += hit
    with f.lock():  # the user can add a line while the proofs run
        code, now, _ = view(f)
        bad += [i for i, v in code.items() if v not in ("ok", "note")]
        if not bad:
            f.add("closed")
    if bad:
        show(f)
        raise Stop(f"NOT CLOSED: {spans(set(bad))}. Only the user can drop a line (of amend).", 1)
    tell_host(f)
    print("CLOSED. Tell the user which lines have no executable proof:")
    seen: dict[str, list[int]] = {}
    for i, e in now.items():
        if e["k"] == "note" and i in code:
            seen.setdefault(e["why"], []).append(i)
    print("\n".join(f"  {spans(v)}: {k}" for k, v in seen.items()) or "  none")


def watch(o) -> None:
    f = Field.find()
    if o.line:
        return print(status_line(f))
    last = None
    while True:
        rows = [status_line(f)] + [child_line(c) for c in f.children()]
        if sys.stdout.isatty():
            print("\033[H\033[J" + "\n".join(rows), flush=True)
        elif rows != last:
            print("\n".join(rows), flush=True)
        last = rows
        time.sleep(1)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="of", description=__doc__.split("\n")[0])
    p.add_argument("--version", action="version", version=VERSION)
    s = p.add_subparsers(dest="verb", required=True, metavar="VERB")

    def verb(name, fn, text):
        q = s.add_parser(name, help=text, description=text)
        q.set_defaults(fn=fn)
        return q

    verb("start", start, "store the user's message from stdin")
    a = verb("amend", amend, "add a later message from stdin; it wins over earlier lines")
    a.add_argument("--changes", metavar="LINES", help="earlier lines that it changes; they open again")
    a = verb("resume", resume, "print the order, the state of each line, and the next step")
    a.add_argument("--json", action="store_true")
    a = verb("prove", prove, "run a command from the project root and record the result for LINES")
    a.add_argument("lines"), a.add_argument("command"), a.add_argument("-v", "--verbose", action="store_true")
    a = verb("note", note, "record lines that no command can prove")
    a.add_argument("lines"), a.add_argument("why")
    a.add_argument("--gap", action="store_true", help="the line is NOT done; close refuses")
    verb("close", close, "run each proof again; refuse while one line is open")
    a = verb("watch", watch, "live view for the user")
    a.add_argument("--line", action="store_true", help="one line, for a status line")
    from direct import hook, run
    run.register(verb)
    hook.register(verb)
    return p


def main(argv=None) -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    o = parser().parse_args(argv)
    try:
        o.fn(o)
    except KeyboardInterrupt:
        raise SystemExit(130)
    except BrokenPipeError:
        os._exit(0)
