"""The direct engine: the user's request, verbatim, and proof for each line of it.

ORDER.md changes only through `start` and `amend`. log.jsonl is append-only.
Everything else is derived from those two files.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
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
OWN = (DIR, ".orderfield-loop", ".git", ".agents", ".claude", ".codex", ".grok", ".gemini", ".opencode")
MARK = {"open": "[ ]", "ok": "[x]", "fail": "[!]", "note": "[n]", "gap": "[-]", "run": "[>]"}
CHECK_TIMEOUT_S = 900
LONG, FIRST = 60, 40  # above LONG requirements, a listing has only the FIRST open ones; the context of an agent is small
PART = 10**6  # the id of part P of line N is N * PART + P
SESSION = {"claude": ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"), "codex": ("CODEX_THREAD_ID", "CODEX_HOME"),
           "opencode": ("OPENCODE_SESSION_ID", "")}  # the id of the session, and the directory of its records


class Stop(SystemExit):
    def __init__(self, message: str, code: int = 2):
        print(f"of: {message}", file=sys.stderr)
        super().__init__(code)


# --- field ---------------------------------------------------------------

def session() -> tuple[str, str]:
    """(harness, session id) of the leader. Empty: this harness does not tell it."""
    from direct.harness import detect
    for name in (detect(), *SESSION):
        if name in SESSION and (sid := os.environ.get(SESSION[name][0])):
            return name, sid
    return "", ""


class Field:
    """One request. The first is in .orderfield/, others that are open at the same time in .orderfield/requests/N/."""

    def __init__(self, home: Path, root: Path | None = None):
        self.home, self.root = home, root or home.parent
        self.n = int(home.name) if root else 1
        self.order, self.log = home / "ORDER.md", home / "log.jsonl"
        self.live = home / "live"

    @staticmethod
    def find() -> "Field":
        home = next(homes(Path.cwd()), None)
        if home and has_direct(home):
            f = Field.select(home, session()[1])
            if not f:
                raise Stop("more than one request is open here:\n" + "\n".join(x.title() for x in Field.all(home) if not x.closed())
                           + "\nAsk the user which one, then: of resume N. With no session id: export OF_REQUEST=N", 3)
            os.environ["OF_REQUEST"] = str(f.n)  # for the children and the reviewers
            return f
        if home:
            raise Stop(f"{home} is a 1.x field; `of start --migrate` moves it to this engine")
        raise Stop("no field here. next: of start <<'EOF' (the user's message, verbatim)", 3)

    @staticmethod
    def all(home: Path) -> list["Field"]:
        more = [p for p in (home / "requests").glob("*") if p.name.isdigit() and (p / "log.jsonl").exists()]
        return [Field(home)] + [Field(p, home.parent) for p in sorted(more, key=lambda p: int(p.name))]

    @staticmethod
    def select(home: Path, sid: str) -> "Field | None":
        """The request of this session, else the only open one. None: the user must select."""
        rows = Field.all(home)
        if hit := [f for f in rows if str(f.n) == os.environ.get("OF_REQUEST")]:
            return hit[0]
        mine = [(e["t"], f.n, f) for f in rows for e in f.events() if sid and e.get("sid") == sid]
        if mine:
            return max(mine, key=lambda x: x[:2])[2]
        live = [f for f in rows if f.events() and not f.closed()]
        return live[0] if len(live) == 1 else None if live else rows[0]

    def title(self) -> str:
        text = next((x.strip() for x in self.order.read_text(encoding="utf-8").split("\n") if x.strip()), "")
        return f"request {self.n}: {text[:100]}"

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
        name, sid = session()
        who = {"sid": sid} if sid else {}
        if sid and not any(e.get("sid") == sid for e in self.events()):
            who.update(h=name, base=os.environ.get(SESSION[name][1], ""))
        line = json.dumps({"t": round(time.time(), 3), "k": kind, **who, **data}, ensure_ascii=False)
        with open(self.log, "ab") as f:
            if f.tell() and not self.log.read_bytes().endswith(b"\n"):
                f.write(b"\n")
            f.write(line.encode() + b"\n")
            f.flush()
            os.fsync(f.fileno())

    def record(self, before: int, ids: list[int], **data) -> list[int]:
        """Add a proof, but not for a line that the user changed after event number `before`. Returns those lines."""
        with self.lock():
            moved = {i for e in self.events()[before:] for i in e.get("changes", [])}
            late = {i for i in ids if base(i) in moved}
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

    def parts(self) -> dict[int, list[dict]]:
        """What is below each line of the user: the parts of a split, or the requirements that an agent found in it.

        New words of the user for the line remove them. A dropped requirement keeps its number.
        """
        out: dict[int, list[dict]] = {}
        for e in self.events():
            for i in e.get("changes", []):
                out.pop(i, None)
            if e["k"] == "split":
                out[e["changes"][0]] = [{"text": p} for p in e["parts"]]
            elif e["k"] == "need":
                out.setdefault(e["to"], []).extend({"text": p, "from": e["from"]} for p in e["needs"])
            elif e["k"] == "drop":
                i, n = order(e["id"])
                if n <= len(out.get(i, [])):
                    out[i][n - 1]["drop"] = e["why"]
        return out

    def rows(self) -> list[tuple[int, str, bool]]:
        """(id, text, open to proof). A line with parts stays as their title."""
        text, parts, out = self.order.read_text(encoding="utf-8"), self.parts(), []
        for i, s in enumerate(text.split("\n"), 1):
            if s.strip():
                left = [(i * PART + n, p) for n, p in enumerate(parts.get(i, []), 1) if "drop" not in p]
                out.append((i, s.strip(), not left))
                out += [(j, p["text"] + (f"  [from: {p['from']}]" if p.get("from") else ""), True) for j, p in left]
        return out

    def bare(self) -> list[int]:
        """Lines that point to a source, but have no requirement from it."""
        rows = [(i, s) for i, s, leaf in self.rows() if leaf and i < PART]
        if not self.parts() and any(e["k"] == "chat" for e in self.events()) and sum(len(s) for _, s in rows) < 300:
            return [i for i, _ in rows][:1]  # a short request after a long talk: the plan is in the talk
        return [i for i, s in rows if re.search(r"https?://|\.(?:pdf|png|jpe?g|docx?|fig)\b", s, re.I)]

    def plans(self) -> list[tuple[dict, list[int], bool]]:
        """(plan, its lines that no requirement and no decision names, changed on disk after it was stored)"""
        out, events = [], self.events()
        for e in {e["name"]: e for e in events if e["k"] == "plan"}.values():
            read = set(e["read"])
            for x in events:
                for src in (x.get("from") or "",) if x["k"] in ("need", "keep") else ():
                    for a, b in re.findall(re.escape(e["name"]) + r":(\d+)(?:-(\d+))?", src):
                        read |= set(range(int(a), int(b or a) + 1))
            path = self.root / e["path"]
            out.append((e, [n for n in e["lines"] if n not in read], path.is_file() and digest(path.read_bytes()) != e["file_sha"]))
        return out

    def facts(self) -> list[dict]:
        return [e for e in self.events() if e["k"] == "keep"]

    def lines(self) -> dict[int, str]:
        return {i: s for i, s, leaf in self.rows() if leaf}

    def excepts(self) -> dict[int, list[str]]:
        """What stays out of a line that has proof, and why."""
        out: dict[int, list[str]] = {}
        for e in self.events():
            for i in [i for i in out if base(i) in e.get("changes", [])]:
                del out[i]
            for i in e.get("except", []):
                out[i] = [*(w for w in out.get(i, []) if w != e["why"]), e["why"]] if e["why"] else []
        return {i: w for i, w in out.items() if w}

    def pick(self, spec: str) -> list[int]:
        have, out = self.lines(), []
        for part in filter(None, re.split(r"[,\s]+", spec)):
            m = re.fullmatch(r"L?(\d+)(?:\.(\d+))?(?:-L?(\d+)(?:\.(\d+))?)?", part, re.I)
            if not m:
                raise Stop(f"bad line list {spec!r}; use L3,L5-L9 or L3.1")
            a = (int(m[1]), int(m[2] or 0))
            b = (int(m[3]), int(m[4] or PART)) if m[3] else (a[0], a[1] or PART)
            hit = [i for i in have if a <= order(i) <= b]
            if not hit:
                raise Stop(f"{part} names no line of the order")
            out += hit
        return sorted(set(out))

    def state(self) -> tuple[dict[int, dict], dict[int, int]]:
        """What each line has now, and the later line that changed it.

        Children can share a line, so it holds one proof for each of them ("all"). A proof of the leader replaces
        those. A case of the loop stays until the user changes the line or the leader rejects the case.
        """
        have: dict[int, list[dict]] = {}
        cases: dict[int, dict[str, dict]] = {}
        changed: dict[int, int] = {}
        for e in self.events():
            for d in (have, cases):
                for i in [i for i in d if base(i) in e.get("changes", [])]:
                    del d[i]
            if "at" in e:
                changed.update(dict.fromkeys(e.get("changes", []), e["at"]))
            for c in cases.values() if e["k"] == "reject" else ():
                c.pop(e["case"], None)
            for i in e.get("lines", []):
                if "case" in e:
                    cases.setdefault(i, {})[e["case"]] = {**cases.get(i, {}).get(e["case"], {}), **e}
                elif "by" in e and e.get("files"):
                    have[i] = [x for x in have.get(i, []) if x.get("files") and not clash(x["files"], e["files"])] + [e]
                else:
                    have[i] = [e]
        now = {}
        for i, rows in have.items():
            rows = rows + list(cases.get(i, {}).values())
            bad = [e for e in rows if e["k"] == "proof" and not e.get("ok")]
            now[i] = {**(bad or rows)[0], "all": rows}
        return now, changed

    def cases(self) -> list[tuple[int, dict]]:
        return [(i, e) for i, x in self.state()[0].items() for e in x["all"] if "case" in e]

    def end(self) -> dict | None:
        """The event that closed the request, if nothing opened it again."""
        out = None
        for e in self.events():
            if e["k"] == "closed":
                out = e
            elif e["k"] in ("start", "amend", "split", "need", "plan", "gap", "loop") or e.get("ok") is False:
                out = None
        return out

    def closed(self) -> bool:
        return self.end() is not None

    def archive(self) -> None:
        """Keep a closed request in done/, so that its proofs do not run again for the next one."""
        done = self.home / "done"
        done.mkdir(exist_ok=True)
        to = done / str(max((int(p.name) for p in done.iterdir() if p.name.isdigit()), default=0) + 1)
        to.mkdir()
        for p in (self.live, self.home / "cases", self.home / "trail", self.home / "sources", self.home / "REQUIREMENTS.md", self.log, self.order):  # a cut before the log leaves the old field
            if p.exists():
                os.replace(p, to / p.name)

    def children(self) -> list[dict]:
        out = []
        for p in sorted(self.live.glob("*.json")) if self.live.is_dir() else []:
            with contextlib.suppress(ValueError, OSError):
                c = json.loads(p.read_text(encoding="utf-8"))
                if c["state"] == "running" and not same(c["launcher"], c.get("launcher_born", "")):
                    c["state"] = "lost"
                out.append(c)
        return out


def base(i: int) -> int:
    return i // PART if i >= PART else i


def order(i: int) -> tuple[int, int]:
    return (i // PART, i % PART) if i >= PART else (i, 0)


def label(i: int) -> str:
    return f"L{i // PART}.{i % PART}" if i >= PART else f"L{i}"


def overlap(a: str, b: str) -> bool:
    a, b = (os.path.normcase(x.strip("/")).casefold() for x in (a, b))
    return a == b or "." in (a, b) or a.startswith(b + "/") or b.startswith(a + "/")


def clash(a: list[str], b: list[str]) -> bool:
    return any(overlap(x, y) for x in a for y in b)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stale(root: Path, e: dict) -> str:
    """The first evidence file that changed after an agent looked at it."""
    return next((p for p, sha in e.get("seen", {}).items() if not (root / p).is_file() or digest((root / p).read_bytes()) != sha), "")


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


def ranges(ns: list[int]) -> str:
    return spans(ns).replace("L", "")


def spans(ids) -> str:
    """[3,5,6,7] -> L3,L5-L7. The parts of line 1 -> L1.1-L1.3"""
    out: list[list[int]] = []
    for i in sorted(ids, key=order):
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ",".join(label(a) if a == b else f"{label(a)}-{label(b)}" for a, b in out)


def lasting(cmd: str, root: Path) -> None:
    """A proof runs again at close, perhaps on another day and by another agent. A file in a temporary directory is gone then."""
    import tempfile
    tmp = {Path(p).resolve() for p in (tempfile.gettempdir(), "/tmp", "/var/tmp") if Path(p).is_dir()}
    for word in re.findall(r"(?:[A-Za-z]:)?[\\/][^\s'\"`;|&<>()]+", cmd):
        path = Path(word).resolve()
        if path.is_file() and not path.is_relative_to(root) and any(path.is_relative_to(t) for t in tmp):
            raise Stop(f"{word} is in a temporary directory, so the proof cannot run again later. "
                       f"Move it to the tests of the project or to {root / DIR / 'checks'}")


def shell(cmd: str, root: Path) -> tuple[bool, str]:
    code, out = execute(cmd, root)
    return code == 0, out


def execute(cmd: str, root: Path, limit: int = CHECK_TIMEOUT_S) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, shell=True, cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, errors="replace", timeout=limit)
    except subprocess.TimeoutExpired:
        return -1, f"no result after {limit} s"
    return r.returncode, (r.stdout + r.stderr).strip()


# --- views ---------------------------------------------------------------

def view(f: Field) -> tuple[dict[int, str], dict[int, dict], dict[int, int]]:
    now, changed = f.state()
    busy = {i: c["name"] for c in f.children() if c["state"] == "running" for i in c["lines"]}
    code = {}
    for i in f.lines():
        e = now.get(i)
        code[i] = "run" if i in busy else "open" if not e or stale(f.root, e) else {"note": "note", "gap": "gap"}.get(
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


def table(f: Field) -> None:
    """REQUIREMENTS.md: the same state for people. The log is the source; each command writes this file again."""
    code, now, _ = view(f)
    left = f.excepts()
    word = {"open": "open", "ok": "proved", "fail": "FAILS", "note": "seen", "gap": "NOT DONE", "run": "in work"}
    out = ["# Requirements", "", "`of` writes this file. The words of the user are in ORDER.md.", ""]
    for i, text, leaf in f.rows():
        if not leaf:
            out += ["", f"**{label(i)}** {text}", ""]
            continue
        e = now.get(i, {})
        how = f"`{e['cmd']}`" if e.get("cmd") else e.get("why", "")
        how += "".join(f" ({p})" for p in e.get("seen", {})) + (f" by {e['by']}" if e.get("by") else "")
        out.append(f"- {label(i)} **{word[code[i]]}** {text}" + (f"\n  - evidence: {how}" if how else "")
                   + "".join(f"\n  - stays out: {w}" for w in left.get(i, [])))
    if facts := f.facts():
        out += ["", "# Decisions and findings", ""] + [f"- {e['text']}" + (f"  [from: {e['from']}]" if e["from"] else "") for e in facts]
    tmp = f.home / f"REQUIREMENTS.{os.getpid()}.tmp"
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.replace(tmp, f.home / "REQUIREMENTS.md")


def show(f: Field) -> None:
    code, now, changed = view(f)
    table(f)
    left = f.excepts()
    todo = [i for i, v in code.items() if v not in ("ok", "note")]
    parts = [i for i in code if i >= PART]
    hide = set(parts) - set([i for i in parts if i in todo][:FIRST]) if len(parts) > LONG else set()
    for i, text, leaf in f.rows():
        if i in hide:
            continue
        if hide and i >= PART and len(text) > 240:
            text = text[:240] + "…"
        extra = f"   <- changed by L{changed[i]}; the later line wins" if i in changed else ""
        if not leaf:
            print(f"    {label(i)} {text}{extra}")
            continue
        extra += "".join(f"   (stays out: {w})" for w in left.get(i, []))
        if code[i] in ("note", "gap"):
            extra += f"   ({'NOT DONE: ' if code[i] == 'gap' else 'by hand: '}{now[i]['why']})"
        print(f"{'  ' if i >= PART else ''}{MARK[code[i]]} {label(i)} {text}{extra}")
    if hide:
        n = len(hide & set(todo))
        print(f"  … not shown: {n} open, {len(hide) - n} with proof or a note. All are in {(f.home / 'REQUIREMENTS.md').relative_to(f.root)}")
    if end := f.end():
        why = f"ABANDONED by the user: {end['why']}" if end.get("why") else "CLOSED"
        print(f"\n{why}   {time.strftime('%d %b %Y %H:%M', time.localtime(end['t']))}")
    print(f"\n{len(code) - len(todo)}/{len(code)} lines have proof or a note")
    for c in f.children():
        if c["state"] == "running" or not c.get("review"):
            print("child  " + child_line(c))
    from direct import loop
    on, dirty, passes = loop.status(f)
    if on:
        print(f"loop   {passes} passes; no clean pass yet: {spans(dirty) or 'none'}")
    if facts := f.facts():
        print("decisions and findings:")
        print("\n".join(f"- {e['text']}" + (f"  [from: {e['from']}]" if e["from"] else "") for e in facts))
    for x in Field.all(f.root / DIR):
        if x.n != f.n and x.events() and not x.closed():
            print(f"also open here, for another session: {x.title()}. Do not work on it. Its children write: "
                  + (", ".join(p for c in x.children() if c["state"] == "running" for p in c["files"]) or "nothing now"))
    unread = [(e, left) for e, left, _ in f.plans() if left]
    for e, left in unread:
        print(f"plan   {e['name']}: no requirement has lines {ranges(left)}")
    for e in [e for e, _, moved in f.plans() if moved]:
        print(f"plan   {e['path']} changed after it was stored. next: of plan {e['path']}")
    talk = f.home / "sources/chat.md"
    if end:
        print(f"next   {CLOSED_HINT}")
    elif unread:
        name, left = unread[0][0]["name"], unread[0][1]
        print(f"next   read lines {ranges(left)} of {name}. Then: of need {label(unread[0][0]['to'])} --from {name}:{left[0]} 'REQUIREMENT', "
              f"or, if they demand nothing: of keep 'context' --from {name}:{left[0]}-{left[-1]}")
    elif talk.is_file() and not f.parts() and (bare := f.bare()):
        print(f"next   the request is short, and the talk before it is in {talk.relative_to(f.root)}. Store what the user asked and accepted there: "
              f"of need {label(bare[0])} --from chat 'REQUIREMENT' 'REQUIREMENT' ...")
    elif bare := [i for i in f.bare() if code[i] == "open"]:
        print(f"next   {spans(bare)} points to a source. Read it, then store what it demands: of need {label(bare[0])} --from SOURCE 'REQUIREMENT' 'REQUIREMENT' ...")
    elif todo:
        print(f"next   work on {spans(todo)}, then: of prove LINES 'TEST COMMAND'")
    else:
        print("next   " + ("of loop" if on and dirty else "of close"))


# --- verbs ---------------------------------------------------------------

CLOSED_HINT = ("nothing; this request is closed. A new request: of start (this one goes to .orderfield/done). "
               "A correction of this request: of amend")
NEED_HINT = ("A line can name a result and not its details (build, copy, design, \"exact\"). Then store each requirement before you build: "
             "of need L1 --from SOURCE 'REQUIREMENT' 'REQUIREMENT' ...")
SPLIT_HINT = "Only if one line has steps that wait for each other (\"do X, and if it is good, do Y\"): of split L1 'X' 'Y'"


def message() -> str:
    if sys.stdin.isatty():
        raise Stop("give the user's message on stdin: <<'EOF'")
    text = sys.stdin.buffer.read().decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not text.strip():
        raise Stop("the message is empty")
    return text + "\n"


def start(o) -> None:
    if o.migrate:
        from direct.migrate import migrate
        return migrate()
    home = Path.cwd() / DIR
    if old := [p for h in homes(Path.cwd()) for p in open_1x(h)]:
        raise Stop(f"an open 1.x field is here: {old[0]}. `of start --migrate` moves it to this engine")
    text = message()
    home.mkdir(exist_ok=True)
    f, sid = Field(home), session()[1]
    if f.events():
        rows = Field.all(home)
        mine = Field.select(home, sid)
        same_text = next((x for x in rows if not x.closed() and next((e["text"] for e in x.events() if e["k"] == "start"), "") == text), None)
        used = bool(mine and sid and any(e.get("sid") == sid for e in mine.events()))
        if same_text:
            f = same_text
        elif o.new or (free := next((x for x in rows if x.closed()), None)) is None:
            others = [x for x in rows if not x.closed()]
            if o.new and others:
                n = max(x.n for x in rows) + 1
                (home / "requests" / str(n)).mkdir(parents=True)
                f = Field(home / "requests" / str(n), home.parent)
            elif used or not sid and len(others) == 1:
                f = mine
            else:
                raise Stop("another session has an open request here:\n" + "\n".join(x.title() for x in others)
                           + "\nTo continue it: of resume. For a different request at the same time: of start --new", 3)
        else:
            f = mine if used and mine.closed() else free
    with f.lock():
        if f.closed():
            if any(c["state"] == "running" for c in f.children()):
                raise Stop("a child of the closed request still runs; wait for it or stop it")
            f.archive()
        if f.events():  # a second session, or a restart after a cut
            f.check()
            print("a field exists here; nothing was replaced. New words from the user: of amend\n")
        else:
            if not (home / ".gitignore").exists():
                (home / ".gitignore").write_text("*\n", encoding="utf-8")
            f.write_order(text, "start", v=VERSION, **({"loop": True} if o.loop else {}))
    os.environ["OF_REQUEST"] = str(f.n)
    if not (f.home / "sources/chat.md").exists():
        from direct import trail
        if n := trail.chat(f):
            with f.lock():
                f.add("chat", messages=n)
            print(f"{n} messages of this session came before the request. They are in {(f.home / 'sources/chat.md').relative_to(f.root)}\n")
    show(f)
    print(NEED_HINT)
    print(SPLIT_HINT)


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
            f.write_order(f"{old}\n\n{text}", "amend", at=at, msg=text, changes=sorted({base(i) for i in f.pick(o.changes)}) if o.changes else [])
    show(f)
    print(NEED_HINT)
    print(SPLIT_HINT)


def need(o) -> None:
    f = Field.find()
    texts = [" ".join(t.split()) for t in o.texts]
    with f.lock():
        f.check()
        if o.drop:
            ids = f.pick(o.line)
            if len(ids) != 1 or "." not in o.line or not texts[0]:
                raise Stop("give one requirement and the reason: of need --drop L1.4 'why'")
            f.add("drop", id=ids[0], text=f.lines()[ids[0]], why=" ".join(texts))
        else:
            ids = {base(i) for i in f.pick(o.line)}
            if len(ids) != 1 or not all(texts):
                raise Stop("give one line of the user: of need L1 --from SOURCE 'REQUIREMENT' ...")
            have = {p["text"].casefold() for p in f.parts().get(min(ids), [])}
            if new := [t for t in dict.fromkeys(texts) if t.casefold() not in have]:
                f.add("need", to=min(ids), needs=new, **{"from": o.source or ""})
    show(f)


def plan(o) -> None:
    """Each list item of a plan becomes a requirement, word for word. The other lines wait for an agent that reads them."""
    from direct.items import items
    f, files = Field.find(), []
    for p in map(Path, o.files):
        files += sorted(p.rglob("*.md")) if p.is_dir() else [p]
    if bad := [str(p) for p in files if not p.is_file()]:
        raise Stop(f"no such file: {', '.join(bad)}")
    with f.lock():
        f.check()
        text = {i: s for i, s, _ in f.rows() if i < PART}
        for p in files:
            data, rel = p.read_bytes(), os.path.relpath(p, f.root)
            body = data.decode("utf-8", "replace")
            name = rel.replace("\\", "/") if not rel.startswith("..") else p.name
            to = base(f.pick(o.line)[0]) if o.line else next((i for i, s in text.items() if p.name in s or str(o.files[0]) in s), min(text))
            (f.home / "sources").mkdir(exist_ok=True)
            (f.home / "sources" / name.replace("/", "__")).write_bytes(data)
            found = items(body)
            lines = [n for n, s in enumerate(body.split("\n"), 1) if re.search(r"\w", s) and not re.match(r"\s*(#|```|~~~)", s)]
            f.add("plan", name=name, path=rel, file_sha=digest(data), to=to, lines=lines, read=[n for _, a, b in found for n in range(a, b + 1)])
            have = {x["text"].casefold() for x in f.parts().get(to, [])}
            for t, a, b in found:
                if t.casefold() not in have:
                    f.add("need", to=to, needs=[t], **{"from": f"{name}:{a}" + (f"-{b}" if b > a else "")})
    show(f)


def keep(o) -> None:
    f = Field.find()
    with f.lock():
        f.add("keep", text=" ".join(o.text.split()), **{"from": o.source or ""})
    table(f)
    print(f"kept   {status_line(f)}")


def split(o) -> None:
    f = Field.find()
    parts = [" ".join(p.split()) for p in o.parts]
    with f.lock():
        f.check()
        ids = {base(i) for i in f.pick(o.line)}
        if len(ids) != 1 or len(parts) < 2 or not all(parts):
            raise Stop("give one line and two or more parts: of split L1 'PART' 'PART'")
        if any("from" in p for p in f.parts().get(min(ids), [])):
            raise Stop(f"{o.line} has requirements; add one with: of need {o.line} 'REQUIREMENT'")
        if busy := [c["name"] for c in f.children() if c["state"] == "running" and ids & {base(i) for i in c["lines"]}]:
            raise Stop(f"{busy[0]} works on {o.line} now")
        f.add("split", changes=sorted(ids), parts=parts)
    show(f)


def resume(o) -> None:
    if o.verb == "status" and not next(homes(Path.cwd()), None):  # a question, not an error
        return print(json.dumps({"root": None}) if o.json else "no field here. next: of start <<'EOF' (the user's message, verbatim)")
    if o.request:
        if o.request not in {str(x.n) for h in homes(Path.cwd()) if has_direct(h) for x in Field.all(h)}:
            raise Stop(f"no request {o.request} here")
        os.environ["OF_REQUEST"] = o.request
    f = Field.find()
    with f.lock():
        f.check()
        sid = session()[1]
        if o.verb == "resume" and sid and not f.closed() and (o.request or not any(e.get("sid") == sid for e in f.events())):
            f.add("join")
    if o.json:
        (code, now, changed), left = view(f), f.excepts()
        return print(json.dumps({"root": str(f.root), "lines": [
            {"id": i, "name": label(i), "text": s, "state": code[i], "changed_by": changed.get(base(i)), "stays_out": left.get(i, [])} for i, s in f.lines().items()],
            "open": [i for i, v in code.items() if v not in ("ok", "note")], "children": f.children()}, ensure_ascii=False))
    show(f)
    ok, out = shell("git status --short -uall", f.root)
    files = [x for x in out.splitlines() if x and not x[3:].strip('"').startswith(OWN)] if ok else []
    if files:
        print("\nuncommitted files:\n" + "\n".join(files[:60]) + (f"\n… {len(files) - 60} more" if len(files) > 60 else ""))
    if o.verb == "resume" and not f.closed():
        from direct import trail
        trail.tell(f)


def prove(o) -> None:
    f = Field.find()
    f.check()
    before = len(f.events())
    ids = f.pick(o.lines)
    lasting(o.command, f.root)
    ok, out = shell(o.command, f.root)
    late = f.record(before, ids, cmd=o.command, ok=ok)
    from direct import loop
    if bad := loop.again(f, ids):
        ok, out = False, f"{out}\n{bad}"
    if not ok or o.verbose:
        print(out[-3000:])
    tell_host(f)
    table(f)
    print(f"{'proved' if ok else 'FAILED'} {spans(set(ids) - set(late))}   {status_line(f)}")
    if late:
        raise Stop(f"{spans(late)} changed while the command ran, so it has no proof. Read it again", 1)
    raise SystemExit(0 if ok else 1)


def note(o) -> None:
    f = Field.find()
    f.check()
    ids = f.pick(o.lines)
    with f.lock():
        why = " ".join(o.why.split())
        seen = {}
        for p in o.evidence or []:
            path = f.root / p
            if not path.is_file():
                raise Stop(f"--evidence {p}: no such file")
            seen[os.path.relpath(path, f.root)] = digest(path.read_bytes())
        if any(i >= PART and "from" in f.parts()[base(i)][order(i)[1] - 1] for i in ids) and not (seen or o.gap or o.out):
            raise Stop("a requirement needs a proof. A command: of prove LINES 'CMD'. Only the eye can judge it: "
                       "of note LINES 'what you see, and what the source shows' --evidence FILE")
        if o.out:  # this does not change the state of the line, which still needs its proof
            f.add("except", **{"except": ids}, why=why)
        else:
            f.add("gap" if o.gap else "note", lines=ids, why=why, **({"seen": seen} if seen else {}))
    table(f)
    print(f"{'stays out of' if o.out else 'not done' if o.gap else 'noted'} {spans(ids)}   {status_line(f)}")


def close(o) -> None:
    f = Field.find()
    f.check()
    if o.abandon is not None:
        why = " ".join(o.abandon.split())
        if not why or os.environ.get("OF_CHILD"):
            raise Stop("only the user can abandon a request: of close --abandon 'the words of the user'")
        if busy := [c["name"] for c in f.children() if c["state"] == "running"]:
            raise Stop(f"{', '.join(busy)} still runs. First: of stop {busy[0]}")
        with f.lock():
            f.add("closed", why=why)
        tell_host(f)
        return show(f)
    code, now, _ = view(f)
    bad = [i for i, v in code.items() if v not in ("ok", "note")]
    if unread := [f"{e['name']} lines {ranges(left)}" for e, left, _ in f.plans() if left]:
        show(f)
        raise Stop(f"NOT CLOSED: no requirement has {'; '.join(unread)}", 1)
    if not bad:
        from direct import loop
        on, dirty, _ = loop.status(f)
        if on and dirty:
            raise Stop(f"NOT CLOSED: the loop is on, and {spans(dirty)} has no clean pass. next: of loop", 1)
        loop.restore(f)
        rows = [(i, e) for i, x in now.items() if i in code for e in x["all"] if e["k"] == "proof"]
        for cmd in dict.fromkeys(e["cmd"] for _, e in rows):
            ok, out = shell(cmd, f.root)
            if not ok:
                with f.lock():
                    for i, e in rows:
                        if e["cmd"] == cmd:
                            f.add("proof", lines=[i], cmd=cmd, ok=False, **{k: e[k] for k in ("by", "files", "case") if k in e})
                            bad.append(i)
                print(f"fails now: {cmd}\n{out[-1500:]}")
    with f.lock():  # the user can add a line while the proofs run
        code, now, _ = view(f)
        bad += [i for i, v in code.items() if v not in ("ok", "note")]
        if not bad:
            f.add("closed")
    table(f)
    if bad:
        show(f)
        if out := [i for i, why in f.excepts().items() if why and i in bad and code[i] == "open"]:
            print(f"{spans(out)}: the exception is stored. The rest of the line still needs a proof: of prove {spans(out)} 'TEST COMMAND'")
        raise Stop(f"NOT CLOSED: {spans(set(bad))}. Only the user can drop a line (of amend).", 1)
    tell_host(f)
    print("CLOSED. Tell the user which lines have no executable proof:")
    seen: dict[str, list[int]] = {}
    left: dict[str, list[int]] = {}
    for i, w in f.excepts().items():
        for why in w if i in code else []:
            left.setdefault(why, []).append(i)
    for i, e in now.items():
        if e["k"] == "note" and i in code:
            seen.setdefault(e["why"] + "".join(f" ({p})" for p in e.get("seen", {})), []).append(i)
    print("\n".join(f"  {spans(v)}: {k}" for k, v in seen.items()) or "  none")
    if rejected := [e for e in f.events() if e["k"] == "reject"]:
        print("Tell the user which findings of the loop you rejected, and why:")
        print("\n".join(f"  {e['case']}: {e['why']}" for e in rejected))
    if gone := [e for e in f.events() if e["k"] == "drop"]:
        print("Tell the user which requirements you dropped, and why:")
        print("\n".join(f"  {label(e['id'])} {e['text']}: {e['why']}" for e in gone))
    if left:
        print("Tell the user what stays out of the request, and why:")
        print("\n".join(f"  {spans(v)}: {k}" for k, v in left.items()))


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


MODULES = {"run": "run", "stop": "run", "team": "team", "loop": "loop", "hook": "hook", "issue": "issue"}


def parser(first: str = "") -> argparse.ArgumentParser:
    """All verbs, or only what the first word needs: each module costs time in each command."""
    p = argparse.ArgumentParser(prog="of", description=__doc__.split("\n")[0],
                                epilog="For a field from 1.14 or earlier (ORDER.json): references/kernel-1x.md.")
    p.add_argument("--version", action="version", version=VERSION)
    s = p.add_subparsers(dest="verb", required=True, metavar="VERB")

    def verb(name, fn, text):
        q = s.add_parser(name, help=text, description=text)
        q.set_defaults(fn=fn)
        return q

    a = verb("start", start, "store the user's message from stdin; a closed request goes to .orderfield/done")
    a.add_argument("--loop", action="store_true", help="close only after new reviewers find no defect in each line")
    a.add_argument("--migrate", action="store_true", help="continue the open 1.x field that is here in this engine; reads no message")
    a.add_argument("--new", action="store_true", help="a different request, while another one is open here")
    a = verb("new", start, "the same as of start --new")
    a.add_argument("--loop", action="store_true", help="as in of start")
    a.set_defaults(new=True, migrate=False)
    a = verb("amend", amend, "add a later message from stdin; it wins over earlier lines")
    a.add_argument("--changes", metavar="LINES", help="earlier lines that it changes; they open again")
    a = verb("need", need, "store the requirements that a line of the user, or its source, demands; each needs a proof")
    a.add_argument("line"), a.add_argument("texts", nargs="+", metavar="REQUIREMENT")
    a.add_argument("--from", dest="source", help="where you found it: a URL, a file, a photo")
    a.add_argument("--drop", action="store_true", help="LINE is a wrong requirement and the text is the reason; close prints it")
    a = verb("plan", plan, "store plan files: each list item becomes a requirement; close refuses while a line was not read")
    a.add_argument("files", nargs="+", metavar="FILE", help="a file, or a directory of .md files")
    a.add_argument("--line", help="the line of the user that asks for this plan")
    a = verb("keep", keep, "store a decision or a finding that the next agent and the children need")
    a.add_argument("text"), a.add_argument("--from", dest="source")
    a = verb("split", split, "give each rule or step of one line its own proof; the user's words stay")
    a.add_argument("line"), a.add_argument("parts", nargs="+", metavar="PART")
    for name in ("resume", "status"):
        a = verb(name, resume, "print the order, the state of each line, and the next step")
        a.add_argument("request", nargs="?", metavar="N", help="the number of the request, if more than one is open")
        a.add_argument("--json", action="store_true")
    a = verb("prove", prove, "run a command from the project root and record the result for LINES")
    a.add_argument("lines"), a.add_argument("command"), a.add_argument("-v", "--verbose", action="store_true")
    a = verb("note", note, "record lines that no command can prove")
    a.add_argument("lines"), a.add_argument("why")
    a.add_argument("--evidence", action="append", metavar="FILE", help="what you looked at; the line opens again if this file changes")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--gap", action="store_true", help="the line is NOT done; close refuses")
    g.add_argument("--except", dest="out", action="store_true",
                   help="WHY names what stays out of a line that has proof; close prints it. An empty WHY removes it")
    a = verb("close", close, "run each proof again; refuse while one line is open")
    a.add_argument("--abandon", metavar="WHY", help="only if the user cancels the request: close it with no proof, and keep its records")
    a = verb("watch", watch, "live view for the user")
    a.add_argument("--line", action="store_true", help="one line, for a status line")
    core = first in s.choices
    for name in dict.fromkeys([MODULES[first]] if first in MODULES else [] if core else MODULES.values()):
        importlib.import_module(f"direct.{name}").register(verb)
    return p


def main(argv=None) -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    o = parser(argv[0] if argv else "").parse_args(argv)
    try:
        o.fn(o)
    except KeyboardInterrupt:
        raise SystemExit(130)
    except BrokenPipeError:
        os._exit(0)
