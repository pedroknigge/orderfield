"""The direct engine: the user's request, verbatim, and proof for each line of it.

ORDER.md changes only through `start` and `amend`. log.jsonl is append-only.
Everything else is derived from those two files.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import importlib
import itertools
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from direct import has_direct, homes, nearest, open_1x

HERE = Path(__file__).resolve()
VERSION = (HERE.parents[2] / "VERSION").read_text(encoding="utf-8").strip()
ENTRY = str(HERE.parents[1] / "of.py")
DIR = ".orderfield"
OWN = (f"{DIR}/", ".orderfield-loop/")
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


def chosen(home: Path) -> str:
    """The number in OF_REQUEST. A check can use `of` in another project: a number that `of` stored is only for its own home."""
    n, _, where = os.environ.get("OF_REQUEST", "").partition("@")
    return n if where in ("", str(home.resolve())) else ""


class Field:
    """One request. The first is in .orderfield/, others that are open at the same time in .orderfield/requests/N/."""

    def __init__(self, home: Path, root: Path | None = None):
        self.home, self.root = home, root or home.parent
        self.n = int(home.name) if root else 1
        self.order, self.log = home / "ORDER.md", home / "log.jsonl"
        self.live = home / "live"
        self.seen: list[dict] | None = None

    @staticmethod
    def find() -> "Field":
        home = nearest(Path.cwd())
        if home and has_direct(home):
            f = Field.select(home, session()[1])
            if not f:
                raise Stop("more than one request is open here:\n" + "\n".join(x.title() for x in Field.all(home) if not x.closed())
                           + "\nAsk the user which one, then: of resume N. With no session id: put OF_REQUEST=N before each command", 3)
            os.environ["OF_REQUEST"] = f"{f.n}@{home.resolve()}"  # for the children and the reviewers
            return f
        if home:
            if open_1x(home):
                raise Stop(f"{home} is a field of version 1. next: of start --migrate")
            raise Stop("the request here is closed (version 1). next: of start <<'EOF' (the user's message, verbatim)", 3)
        raise Stop("no field here. next: of start <<'EOF' (the user's message, verbatim)", 3)

    @staticmethod
    def all(home: Path) -> list["Field"]:
        more = [p for p in (home / "requests").glob("*") if p.name.isdigit() and (p / "log.jsonl").exists()]
        first = [Field(home)] if not more or (home / "log.jsonl").is_file() or (home / "ORDER.md").is_file() else []
        return first + [Field(p, home.parent) for p in sorted(more, key=lambda p: int(p.name))]

    @staticmethod
    def select(home: Path, sid: str) -> "Field | None":
        """The request of this session, else the only open one. None: the user must select."""
        rows = Field.all(home)
        if n := chosen(home):
            if hit := [f for f in rows if str(f.n) == n]:
                return hit[0]
            raise Stop(f"OF_REQUEST={n}, but no request {n} is here:\n" + "\n".join(x.title() for x in rows), 3)
        mine = [(e["t"], f.n, f) for f in rows for e in f.events() if sid and e.get("sid") == sid]
        if mine:
            return max(mine, key=lambda x: x[:2])[2]
        live = [f for f in rows if f.events() and not f.closed()]
        return live[0] if len(live) == 1 else None if live else rows[0]

    def text(self) -> str:
        """The words of the user. The log has them; the file is for people."""
        text = next((e["text"] for e in reversed(self.events()) if "sha" in e), None)
        return self.order.read_text(encoding="utf-8") if text is None else text  # a damaged log

    def title(self) -> str:
        text = next((x.strip() for x in self.text().split("\n") if x.strip()), "")
        return f"request {self.n}: {text[:100]}"

    @contextlib.contextmanager
    def lock(self):
        while True:
            with self.locked() as f:
                same = os.name == "nt"
                with contextlib.suppress(FileNotFoundError):  # `of start --migrate` can replace the home during the wait
                    same = same or os.path.samestat(os.fstat(f.fileno()), (self.home / "lock").stat())
                if same:
                    yield
                    return

    def opened(self):
        for left in range(50, -1, -1):
            try:
                return open(self.home / "lock", "a+")
            except FileNotFoundError:  # between the two renames of `of start --migrate`
                if not left:
                    raise
                time.sleep(0.02)

    @contextlib.contextmanager
    def locked(self):
        with self.opened() as f:
            if os.name == "nt":
                _win_lock(f.fileno())
                try:
                    yield f
                finally:
                    _win_lock(f.fileno(), unlock=True)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX)
                yield f

    def frozen(self) -> "Field":
        """The field as it is now. Another command can write while a view reads it more than one time."""
        f = copy.copy(self)
        f.seen = self.events()
        return f

    def events(self) -> list[dict]:
        if self.seen is not None:
            return self.seen
        out = []
        for raw in self.log.read_text(encoding="utf-8", errors="replace").split("\n") if self.log.exists() else []:  # not splitlines: U+2028
            with contextlib.suppress(ValueError):  # a cut can leave half a line
                if isinstance(e := json.loads(raw), dict) and "k" in e:
                    out.append(e)
        return out

    def mark(self) -> tuple[float, int]:
        """The request and its number of events now, for ended() and moved()."""
        events = self.events()
        return events[0]["t"] if events else 0, len(events)

    def ended(self, before: tuple[float, int]) -> bool:
        """After the mark, the user cancelled the request, or a new one took its place."""
        return self.mark()[0] != before[0] or any(e["k"] == "closed" and "why" in e for e in self.events()[before[1]:])

    def moved(self, before: tuple[float, int], ids) -> set[int]:
        """Which of `ids` changed after the mark `before`: new words of the user, new requirements, or a dropped one."""
        if self.ended(before):
            return set(ids)
        new = {i for e in self.events()[before[1]:] for i in (*e.get("changes", []), *e.get("ends", []))}
        have = self.lines()
        return {i for i in ids if i in new or base(i) in new or i not in have}

    def add(self, _kind: str, **data) -> None:
        if _kind not in ("start", "amend", "join", "chat") and not (_kind in ("closed", "loop") and "why" in data):
            self.going()  # the user can cancel the request while a command waits for the lock, or before its first look
        name, sid = session()
        who = {"sid": sid} if sid else {}
        if sid and not any(e.get("sid") == sid for e in self.events()):
            who.update(h=name, base=os.environ.get(SESSION[name][1], ""))
        line = json.dumps({"t": round(time.time(), 3), "k": _kind, **who, **data}, ensure_ascii=False)
        with open(self.log, "ab") as f:
            if f.tell() and not self.log.read_bytes().endswith(b"\n"):
                f.write(b"\n")
            f.write(line.encode("utf-8", "replace") + b"\n")
            f.flush()
            os.fsync(f.fileno())

    def record(self, before: tuple[float, int], ids: list[int], **data) -> list[int]:
        """Add a proof, but not for a line that the user changed after the mark `before`. Returns those lines."""
        with self.lock():
            late = self.moved(before, ids)
            if keep := [i for i in ids if i not in late]:
                self.add("proof", lines=keep, **data)
        return sorted(late)

    def write_order(self, text: str, kind: str, **data) -> None:
        tmp = self.home / f"ORDER.{os.getpid()}.tmp"
        tmp.write_text(text, encoding="utf-8")
        # The hash goes first: a cut between the two steps is finished by check().
        self.add(kind, sha=digest(tmp.read_bytes()), text=text, **data)
        self.put(tmp)

    def put(self, tmp: Path) -> None:
        if os.name == "posix":
            os.chmod(tmp, 0o444)
        elif self.order.exists():  # Windows does not replace a file that is read-only, and 1.15 made it so
            os.chmod(self.order, 0o666)
        os.replace(tmp, self.order)

    def sound(self) -> "Field":
        with self.lock():  # `of amend` writes the log and then the file
            self.check()
        return self

    def check(self) -> None:
        """The log holds each version of the order, so a changed file is restored. The caller has the lock."""
        private(self.root / DIR)
        last = next((e for e in reversed(self.events()) if "sha" in e), None)
        if last and (not self.order.exists() or digest(self.order.read_bytes()) != last["sha"]):
            tmp = self.home / f"ORDER.{os.getpid()}.tmp"
            tmp.write_text(last["text"], encoding="utf-8")
            self.put(tmp)
            print("of: ORDER.md was changed outside `of amend`; restored", file=sys.stderr)

    def parts(self) -> dict[int, list[dict]]:
        """What is below each line of the user: the parts of a split, or the requirements that an agent found in it.

        New words of the user for the line remove its parts, and open its requirements again. A dropped requirement
        keeps its number.
        """
        out: dict[int, list[dict]] = {}
        for e in self.events():
            for i in e.get("changes", []):
                if "ends" not in e or not any("from" in p for p in out.get(i, [])):  # 1.15 wrote no "ends", and removed all
                    out.pop(i, None)
            for i, n in map(order, e.get("ends", [])):  # new words for one requirement; the others stay
                if n <= len(out.get(i, [])):  # a damaged line of the log can lose a requirement
                    out[i][n - 1]["drop"] = f"changed by L{e['at']}"
            if e["k"] == "split":
                out[e["changes"][0]] = [{"text": p} for p in e["parts"]]
            elif e["k"] == "need":
                out.setdefault(e["to"], []).extend({"text": p, "from": e["from"]} for p in e["needs"])
            elif e["k"] == "plan":
                out.setdefault(e["to"], []).extend(e.get("needs", []))
            elif e["k"] == "drop":
                i, n = order(e["id"])
                if n <= len(out.get(i, [])):
                    out[i][n - 1]["drop"] = e["why"]
        return out

    def rows(self) -> list[tuple[int, str, bool]]:
        """(id, text, open to proof). A line with parts stays as their title."""
        parts, out = self.parts(), []
        for i, s in enumerate(self.text().split("\n"), 1):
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

    def _plan_scan(self) -> list[tuple[dict, set[int], dict[str, set[int]]]]:
        """(plan, lines covered by requirements, {decision text: lines covered only by `of keep`})."""
        out, events, kept = [], self.events(), self.facts()  # a decision that was removed does not count
        last = {e["name"]: (n, e) for n, e in enumerate(events) if e["k"] == "plan"}
        names = "|".join(map(re.escape, sorted(last, key=len, reverse=True)))  # docs/plan.md:3 is not plan.md:3

        def refs(source: str, target: str) -> set[int]:
            hit: set[int] = set()
            for name, spans_ in re.findall(rf"(?<![\w./\\-])(?:\./)?({names}):(\d+(?:[-,]\d+)*)", source or ""):
                for part in spans_.split(",") if name == target else ():
                    ends = part.split("-")
                    hit |= set(range(int(ends[0]), int(ends[-1]) + 1))
            return hit

        for n, e in last.values():
            need_read = set(e["read"])
            # the line numbers of an earlier version are not those of this one
            for x in events[n:]:
                if x["k"] == "need":
                    need_read |= refs(x.get("from") or "", e["name"])
            by_why: dict[str, set[int]] = {}
            for x in kept:
                if x["t"] >= e["t"] and (hit := refs(x.get("from") or "", e["name"]) & set(e["lines"]) - need_read):
                    by_why.setdefault(x["text"], set()).update(hit)
            out.append((e, need_read, by_why))
        return out

    def plans(self) -> list[tuple[dict, list[int], bool]]:
        """(plan, its lines that no requirement and no decision names, changed on disk after it was stored)"""
        out = []
        for e, need_read, by_why in self._plan_scan():
            read = need_read.union(*by_why.values())
            path = self.root / e["path"]
            out.append((e, [n for n in e["lines"] if n not in read], os.path.exists(path) and sha(path) != e["file_sha"]))
        return out

    def plan_kept(self) -> list[tuple[str, list[int], str]]:
        """(plan name, lines covered only by `of keep`, decision text)."""
        return [(e["name"], sorted(lines), why) for e, _, by_why in self._plan_scan() for why, lines in by_why.items()]

    def facts(self) -> list[dict]:
        out: list[dict] = []
        for e in self.events():
            if e["k"] == "keep":
                out.append(e)
            elif e["k"] == "unkeep":
                out = [x for x in out if x["text"] != e["text"]]
        return out

    def lines(self) -> dict[int, str]:
        return {i: s for i, s, leaf in self.rows() if leaf}

    def excepts(self) -> dict[int, list[str]]:
        """What stays out of a line that has proof, and why."""
        out: dict[int, list[str]] = {}
        for e in self.events():
            for i in [i for i in out if base(i) in e.get("changes", []) and (i >= PART or e["k"] != "split")]:
                del out[i]
            for i in e.get("except", []):
                out[i] = [*(w for w in out.get(i, []) if w != e["why"]), e["why"]] if e["why"] else []
        return {i: w for i, w in out.items() if w}

    def pick(self, spec: str) -> list[int]:
        have, out = self.lines(), []
        for part in filter(None, re.split(r"[,\s]+", spec)):
            m = re.fullmatch(r"L?(\d+)(?:\.([1-9]\d*))?(?:-L?(\d+)(?:\.([1-9]\d*))?)?", part, re.I)
            if not m:
                raise Stop(f"bad line list {spec!r}; use L3,L5-L9 or L3.1")
            a = (int(m[1]), int(m[2] or 0))
            b = (int(m[3]), int(m[4] or PART)) if m[3] else (a[0], a[1] or PART)
            if m[2] and m[3] and not m[4] and "L" not in part.upper().split("-")[1]:  # L1.2-4 is L1.2-L1.4
                b = (a[0], int(m[3]))
            hit = [i for i in have if a <= order(i) <= b]
            if not hit:
                raise Stop(f"{part} names no line of the order")
            out += hit
        if not out:
            raise Stop("the line list is empty; use L3,L5-L9 or L3.1")
        return sorted(set(out))

    def state(self) -> tuple[dict[int, dict], dict[int, int]]:
        """What each line has now, and the later line that changed it.

        Children can share a line, so it holds one proof for each of them ("all"). A proof of the leader replaces
        those. A case of the loop stays until the user changes the line or the leader rejects the case: if the line gets
        parts or requirements, the first of them has it.
        """
        have: dict[int, list[dict]] = {}
        cases: dict[int, dict[str, dict]] = {}
        kept: dict[int, dict[str, dict]] = {}
        changed: dict[int, int] = {}
        titles = {i: i * PART + n for i, p in self.parts().items() for n, x in reversed([*enumerate(p, 1)]) if "drop" not in x}
        for e in self.events():
            if e["k"] == "need" or e["k"] == "plan" and e.get("needs"):  # the line can lose these requirements, and its earlier proof did not look at them
                have.pop(e["to"], None)
            for d in (have, cases):
                for i in [i for i in d if base(i) in e.get("changes", [])]:
                    old = d.pop(i)
                    if d is cases and e["k"] == "split":  # these are not new words of the user
                        kept.setdefault(base(i), {}).update(old)
            while kept:
                cases.update([kept.popitem()])
            if "at" in e:
                changed.update(dict.fromkeys([*e.get("changes", []), *({base(i) for i in e.get("ends", [])} - {*titles})], e["at"]))
            for c in cases.values() if e["k"] == "reject" else ():
                c.pop(e["case"], None)
            for i in e.get("lines", []) if e["k"] != "plan" else ():  # those are lines of the file
                if "case" in e:
                    for rows in [cases.setdefault(i, {})] if "text" in e else cases.values():  # its line can have parts now
                        if "text" in e or e["case"] in rows:  # a result can come after the end of its case
                            rows[e["case"]] = {**rows.get(e["case"], {}), **e}
                elif "by" in e and e.get("files"):
                    have[i] = [x for x in have.get(i, []) if x.get("files") and not clash(x["files"], e["files"])] + [e]
                else:
                    have[i] = [e]
        for i in titles.keys() & cases.keys():
            cases[titles[i]] = {**cases.pop(i), **cases.get(titles[i], {})}
        now = {}
        for i in [*have, *(i for i in cases if i not in have)]:
            rows = have.get(i, []) + list(cases.get(i, {}).values())
            bad = [e for e in rows if e["k"] == "proof" and not e.get("ok")]
            if not bad and i not in have:  # a good case is no proof of the line
                continue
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
            elif e["k"] in ("start", "amend", "split", "need", "plan", "gap", "drop", "unkeep") or e.get("loop") or e.get("ok") is False:
                out = None
        return out

    def closed(self) -> bool:
        return self.end() is not None

    def going(self) -> "Field":
        """Refuse work on a request that the user cancelled."""
        if why := (self.end() or {}).get("why"):
            raise Stop(f"the user cancelled this request: {why}. Only new words of the user open it again: of amend")
        return self

    def policy(self) -> dict:
        out: dict = {"base_sha": "", "budget_usd": 0.0, "budget_tokens": 0, "protect": []}
        for e in self.events():
            if e.get("base_sha") and not out["base_sha"]:
                out["base_sha"] = str(e["base_sha"])
            if e.get("budget_usd") is not None:
                out["budget_usd"] = float(e["budget_usd"])
            if e.get("budget_tokens") is not None:
                out["budget_tokens"] = int(e["budget_tokens"])
            if isinstance(e.get("protect"), list):
                out["protect"] = [str(x) for x in e["protect"] if str(x).strip()]
        return out

    def archive(self) -> None:
        """Keep a closed request in done/, so that its proofs do not run again for the next one."""
        done = (self.home if self.n == 1 else self.home.parents[1]) / "done"  # one place for all requests
        done.mkdir(exist_ok=True)
        to = done / str(max((int(p.name) for p in done.iterdir() if p.name.isdigit()), default=0) + 1)
        to.mkdir()
        for p in (self.live, self.home / "cases", self.home / "notes", self.home / "trail", self.home / "sources", self.home / "REQUIREMENTS.md", self.log, self.order):  # a cut before the log leaves the old field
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


def private(home: Path) -> None:
    """The request and the talk can hold private data. An earlier version made the directory with mode 0755."""
    with contextlib.suppress(OSError):  # the directory of another user
        if os.name == "posix" and home.stat().st_mode & 0o077:
            home.chmod(0o700)


def base(i: int) -> int:
    return i // PART if i >= PART else i


def order(i: int) -> tuple[int, int]:
    return (i // PART, i % PART) if i >= PART else (i, 0)


def label(i: int) -> str:
    return f"L{i // PART}.{i % PART}" if i >= PART else f"L{i}"


def overlap(a: str, b: str) -> bool:
    a, b = (x.replace("\\", "/").strip("/").casefold() for x in (a, b))
    return a == b or "." in (a, b) or a.startswith(b + "/") or b.startswith(a + "/")


def clash(a: list[str], b: list[str]) -> bool:
    return any(overlap(x, y) for x in a for y in b)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha(path: Path) -> str:
    """The hash of a file. Empty if `of` cannot read it."""
    try:
        return digest(path.read_bytes()) if path.is_file() else ""  # a read of a pipe never ends
    except OSError:
        return ""


def stale(root: Path, e: dict) -> str:
    """The first evidence file that changed after an agent looked at it."""
    return next((p for p, was in e.get("seen", {}).items() if sha(root / p) != was), "")


def refs(e: dict) -> str:
    """The evidence files of a note. A note from 1.x can have all files of a product."""
    names = list(e.get("seen", {}))
    return "".join(f" ({p})" for p in names[:3]) + (f" and {len(names) - 3} more files" if len(names) > 3 else "")


def _win_lock(fd: int, unlock: bool = False) -> None:
    import ctypes
    import msvcrt

    class _Overlapped(ctypes.Structure):
        _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p),
                    ("Offset", ctypes.c_uint32), ("OffsetHigh", ctypes.c_uint32), ("hEvent", ctypes.c_void_p)]

    h = msvcrt.get_osfhandle(fd)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ov = _Overlapped()
    if unlock:
        k32.UnlockFileEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(_Overlapped)]
        k32.UnlockFileEx.restype = ctypes.c_int
        k32.UnlockFileEx(h, 0, 1, 0, ctypes.byref(ov))
        return
    k32.LockFileEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(_Overlapped)]
    k32.LockFileEx.restype = ctypes.c_int
    if not k32.LockFileEx(h, 0x2, 0, 1, 0, ctypes.byref(ov)):
        raise ctypes.WinError(ctypes.get_last_error())


def _win_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    k32.GetExitCodeProcess.restype = ctypes.c_int
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = ctypes.c_int
    h = k32.OpenProcess(0x1000, 0, int(pid))
    if not h:
        return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED means alive
    try:
        code = ctypes.c_uint32()
        return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
    finally:
        k32.CloseHandle(h)


def alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        return _win_alive(pid)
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
        return " ".join(subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                                       env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout.split())
    except OSError:
        return ""


def same(pid: int, when: str) -> bool:
    """The process is alive, and its number was not given to a new process."""
    return bool(pid) and alive(pid) and near(born(pid), when)


def near(a: str, b: str) -> bool:
    """Two start times of one process. Linux counts them from the start of the machine, so a correction of the clock moves them."""
    if not a or a == b:
        return True
    try:
        x, y = (time.mktime(time.strptime(t, "%a %b %d %H:%M:%S %Y")) for t in (a, b))
    except ValueError:
        return False
    return abs(x - y) <= 5


def busy(f: Field) -> list[str]:
    """The children that still work, also if their launcher ended."""
    rows = [c for c in f.children() if c["state"] in ("running", "lost")]
    return [c["name"] for c in rows if c["state"] == "running" or importlib.import_module("direct.run").orphan(c)]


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


QUIET = {"true", ":", "echo", "printf", "trap"}  # these do not fail
FILTER = set("tail head cat tee less more sort uniq wc nl tr cut column fold rev sed awk".split())  # after a pipe
WEAK = FILTER | set("rm rmdir mkdir touch cp mv ls cd pwd popd pushd date sleep kill unset".split())  # they can fail, but they are no test
HERE_DOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(['\"\\]?)(\w+)['\"]?([^\n]*)\n(?:.*?\n)??[ \t]*\2(?=\n|$)", re.S)
WORDS = re.compile(r"""\\.|'[^']*'|"(?:\\.|[^"\\])*"|`[^`]*`|(?:^|(?<=[\s;&|(]))#[^\n]*""", re.S)  # one pass: a comment can hold an apostrophe


def plain(m: re.Match) -> str:
    """A quoted text, an escape or a comment as one word: OUTPUT holds a command, CODE is a program with its own exit code."""
    s = m[0]
    if s[0] == "#" or s == "\\\n":
        return " " * (s[0] != "#")
    if re.fullmatch(r"""(['"])[\w$?{}.\-]+\1""", s) and (s[0] == '"' or "$" not in s):
        return s[1:-1]
    return "OUTPUT" if s[0] == "`" or s[0] == '"' and re.search(r"\$\(|`", s) else "CODE" if re.search(r"\bexit\b|[qQ]\s*[1-9]", s) else "x"


def skeleton(cmd: str) -> tuple[str, dict[int, tuple[int, int]], int]:
    """The command with no program in it: `_t N` is step N. And {N: (0 a test, 1 a look for a file, 2 no test; its statement, or -1 after `if`)}.
    And the last statement."""
    while (t := HERE_DOC.sub(r" \3", cmd)) != cmd:  # its text is data
        cmd = t
    s = WORDS.sub(plain, cmd)
    while (t := re.sub(r"[$<>]\([^()]*\)", "OUTPUT", re.sub(r"\$\(\([^()]*\)\)", "MATH", s))) != s:
        s = t
    s = re.sub(r"\(\(\s*(?:\+\+(\w+)|(\w+)\s*(?:\+\+|\+?=(?!=)[^()]*))\s*\)\)|\blet\s+(?:\+\+)?(\w+)[^\s;&|]*", r"\1\2\3=1", s)
    s = re.sub(r"\(\([^()]*\)\)", " MATH ", s)  # a comparison is a test
    s = re.sub(r"&>>?\s*\S+|\d*[<>]+&?\s*[^\s;|&()]+", " ", s)
    names = set(re.findall(r"([A-Za-z]\w*)\s*\(\s*\)", s))
    sets = re.findall(r"\b(\w+)\+?=([^\s;&|()]*)", s)
    codes = {k for k, _ in sets} - {k for k, v in sets if not re.fullmatch(r"\$\?|\d+", v)} | {"?", "PIPESTATUS"}
    out, words, steps, loops, depth, part, end_, op, asks = [], [], {}, 0, 0, 0, 0, "", False
    rows = iter(re.findall(r"\n|;;|&&|\|\||\|&|[;&|()]|[^\s;&|()]+", s) + ["\n"])
    for x in rows:
        if x in ("(", ")", "\n") or re.match(r"[;&|]", x):
            end_ = part if words or x == "(" else end_
            if x == "(" and words:
                if len(words) > 1 or next(rows) != ")" or words[0] not in names:
                    raise ValueError("no usual form")
                out.append(f"_f_{words.pop()}()")
                continue
            if words and words[0] in ("fi", "done", "}"):
                depth -= 1
                out.append(words[0])
            elif words:
                out.append(step(words, names, codes, steps, (-1 if asks else part, loops > 0), op))
            depth += {"(": 1, ")": -1}.get(x, 0)
            part += x in (";", "&", "\n") and not depth and bool(words or op == ")")
            op = x if words or x != "\n" else op
            words = []
            out.append("|" if x == "|&" else x)
        elif not words and x in ("if", "then", "elif", "else", "!", "{"):
            depth += x in ("if", "{")
            asks = x in ("if", "elif") or asks and x in "!{"
            out.append(x)
        elif not words and x in ("for", "while", "until"):  # two turns
            while next(rows) != "do":
                pass
            loops, depth = loops + 1, depth + 1
            out.append("for _v in 1 2; do _n=$_v;" if loops == 1 else "for _w in 1 2; do")
        elif not words and x in ("case", "select", "function", ";;"):
            raise ValueError("no usual form")
        else:
            loops -= not words and x == "done"
            words.append(x)
    for n in [n for n, (kind, _) in steps.items() if kind == 1]:  # `test -d app || exit 1` is a guard. `test -f out; r=$?` is a test
        i = next(i for i, x in enumerate(out) if x.startswith(f"_t {n} "))
        if steps[n][1] >= 0 and not (out[i + 1] == "||" and re.match(r"(exit|return|\{)", out[i + 2])):
            steps[n] = (0, steps[n][1])
    return " ".join(out), steps, end_


def step(words: list[str], names: set[str], codes: set[str], steps: dict, at: tuple[int, bool], op: str) -> str:
    """What the shell runs for one step after the operator `op`: the step itself if it holds no program, or its stand-in."""
    def stand(kind: int) -> str:
        steps[len(steps) + 1] = (kind, at[0])
        return f"_t {len(steps)} {int(at[1])}"
    keyword = words[0] in ("export", "local", "declare", "readonly", "typeset")
    text = " ".join(words[keyword:])
    used = set(re.findall(r"\$\{?(\w+|\?)", text))
    if words[0] in names or re.fullmatch(r"(exit|return|break|continue)( -?\d+)?|wait|set( [-+]\w+| pipefail| errexit| nounset)+", text):
        return f"_c _f_{words[0]}" if words[0] in names else text
    if words[0] in ("exit", "return"):
        if used and used <= codes:
            return text
        return f"{words[0]} 1" if op == "||" else f"{{ {stand(0)} || {words[0]} 1; {words[0]} 0; }}"
    if re.fullmatch(r"\w+\+?=\S*( \w+\+?=\S*)*", text) and (keyword or "OUTPUT" not in text):  # `export X=$(test)` has the code of `export`
        return re.sub(r"=(?!\$\?|\$\w+(?!\S)|\d+(?!\S))\S*", "=x", text)
    if used and used <= codes and re.fullmatch(r"(\[|test) [\w$?{}!=\- ]+\]?", text):
        return text
    prog = [x for x in words if not re.match(r"\w+=", x) and x not in ("command", "builtin", "time", "env", "export")]
    name = prog[0].rsplit("/", 1)[-1] if prog else ""
    if name == "trap" and "ERR" in words:
        raise ValueError("no usual form")
    tests = name in ("sed", "awk") and ("CODE" in text or "-f" in prog) or name == "kill" and "-0" in prog or name == "sort" and re.search(r"\s(-[a-zA-Z]*[cC]|--check)", text)
    if name in QUIET or op in ("|", "|&") and name in FILTER and not tests:
        return ":"
    look = re.match(r"(\[\[?|test)\s+(!\s+)?-[a-zA-Z]\s|(command\s+-v|which|type|hash)\s", text)
    shows = re.match(r"git (status|log|show|diff|branch)(?![\w-])(?!.*--(exit-code|quiet|check|no-index))", text)
    return stand(0 if tests else 2 if name in WEAK or shows else 1 if look else 0)


def blind(cmd: str) -> bool:
    """The exit code of `cmd` does not depend on its test. The shell itself tells: it runs the skeleton of the command,
    first with each step good, and then with some steps bad. No program runs here: PATH is empty, and each name is one of `of`.
    """
    if os.name != "posix":
        return cmd.split()[0].lower() in QUIET and not re.search(r"[|&]", cmd)
    try:
        text, steps, end_ = skeleton(cmd)
    except (ValueError, StopIteration):  # `case`, or an error of syntax: the real run tells
        return False
    after = max((n for n, (kind, _) in steps.items() if not kind), default=0)  # `test -d app || exit 1; make test`: not a test. `make x; test -f x`: a test
    kinds = {n: 0 if kind == 1 and n > after else kind for n, (kind, _) in steps.items()}
    tests = [n for n, kind in kinds.items() if kind == min(kinds.values())][-40:]
    looks = [n for n, kind in kinds.items() if kind and n not in tests]
    if len(tests) <= 5:
        sets = [list(k) for size in range(len(tests) + 1) for k in itertools.combinations(tests, size)]
    else:  # not all, but each one with a neighbor, and all but one
        sets = [[], tests, *([n] for n in tests), *map(list, zip(tests, tests[1:])), *([x for x in tests if x != n] for n in tests)]
    codes = sorted({1, 2} | {int(x) for x in re.findall(r"(?:\[|test) [^;&|\n]*?\b([1-9]\d{0,2})\b", text)})[-4:]  # `[ $? -lt 2 ]`
    turns = range(3 if "for _v" in text else 1)  # the steps of a set are bad in all turns of a loop, only in the first one, or only in the last one
    head = ('PATH=/nonexistent; exec 3>&1\n_t() { [ -z "$_s" ] || echo "@$1" >&3; case "$_k" in *" $1 "*) ;; *) return 0;; esac\n'
            "[ $_m = 0 ] || [ $2 = 0 ] || [ $_n = $_m ] || return 0; return $_e; }\n"
            f'_c() {{ _d="x$_d"; [ ${{#_d}} -lt 99 ] || {{ echo "@deep" >&3; exit 1; }}; "$1"; }}\n_all() {{\n{text}\n}}\n')
    for base in ([], looks):  # `if [ ! -d app ]; then exit 1; fi` is good if the look is bad
        runs = [(k, m, e) for e in codes for k in sets for m in turns]
        script = "".join(f"(_k='{''.join(f' {n} ' for n in k + base)}'; _m={m}; _e={e}; _n=0; _d=; _s={'' if i else 1}\n_all\n)\necho \"=$?\"\n" for i, (k, m, e) in enumerate(runs))
        try:
            _, out = execute(head + script, Path("/"), 20)
        except OSError:
            return False
        got = [x != "0" for x in re.findall(r"^=(\d+)$", out, re.M)]
        if len(got) != len(runs) or "@deep" in out:  # an error of syntax, or a function that calls itself: the real run tells
            return False
        if not got[0]:
            red = {(frozenset(k), m, e): x for (k, m, e), x in zip(runs, got)}
            tells = {(k, e): x and not (len(turns) > 1 and red[k, 2, e] and not red[k, 1, e]) for (k, m, e), x in red.items() if not m}
            if not any(tells.values()):
                return True
            # `make && sh t.sh | tail`: the last test of the last statement must count for some results of the others
            ran = [n for n in tests if steps[n][1] == end_ and f"@{n}\n" in out][-1:]
            return bool(ran) and not any(x != tells.get((k ^ {ran[0]}, e), x) for (k, e), x in tells.items())
    return False


def testing(cmd: str) -> None:
    """Refuse a command that cannot fail."""
    if not re.sub(r"(?m)(^|\s)#.*$", "", cmd).strip():
        raise Stop("this command is empty, so it proves nothing")
    if blind(cmd):
        raise Stop("the exit code of this command does not depend on its test, so it cannot fail, and it proves nothing. "
                   "The test itself must be the last command. In a loop, write `|| exit 1` after the test. `of` prints only the end of the output")


def borrowed(cmd: str, f: Field) -> dict[Path, dict]:
    """{temporary file or directory that the command names: the state of its files before it runs}"""
    own = {p for e in f.events() if e.get("cmd") == cmd for p in e.get("made", [])}
    if any(e.get("cmd") == cmd and e.get("ok") for e in f.events()):  # it passed before, so it makes the file itself
        return {}
    tmp = {Path(p).resolve() for p in (tempfile.gettempdir(), "/tmp", "/var/tmp") if Path(p).is_dir()}
    out = {}
    for name in re.findall(r"(?:(?<![\w.~$}\])/\\-])|(?<=\s-\w))(?:[A-Za-z]:)?[\\/][^\s'\"`;|&<>()]+", cmd):  # build/tmp/x is not /tmp/x
        path = Path(name).resolve()
        if path in tmp or path.is_relative_to(f.root) or not any(path.is_relative_to(t) for t in tmp):
            continue
        if str(path) in own:
            continue
        if not path.exists():
            out[path] = {}
        elif path.is_file():
            out[path] = marks(path)
        elif path.is_dir() and re.search(rf"(?:\b(?:cd|pushd)|\s-C)\s+['\"]?{re.escape(name)}", cmd) and (old := marks(path)):
            out[path] = old
    return out


def marks(path: Path) -> dict[str, tuple]:
    out = {}
    for x in [path] if path.is_file() else itertools.islice(path.rglob("*"), 1000):
        with contextlib.suppress(OSError):
            if x.is_file():
                out[str(x)] = ((v := x.stat()).st_ino, v.st_ctime_ns, v.st_size)
    return out


def lent(before: dict[Path, dict]) -> str:
    """The proof is good, but it read a temporary file that it did not write. Later, or for another agent, that file is gone."""
    for path, old in before.items():
        if old and old.items() <= marks(path).items():
            return (f"{path} is in a temporary directory and the command does not write it, so the proof cannot run again later. "
                    f"Move it to the tests of the project or to {DIR}/checks")
    return ""


def made(before: dict[Path, dict]) -> dict:
    """What the command itself put in the temporary directory. If it failed, its next run can find that there."""
    out = [str(p) for p, old in before.items() if not old and marks(p)]
    return {"made": out} if out else {}


LATE = 1000  # the code of a check that did not end in its time; a signal gives a number below 0
FULL = 2**30  # bytes that a check can print
RUNNING: set[int] = set()  # the checks of this process
CHECKS: list[int] = []  # one for each check that starts or runs now
HITS: list[int] = []  # the signals that came during a check. An exception inside `Popen` can lose its process or its lock


def interrupt(*_) -> None:
    """The handler of a signal. A check has its own process group, and it must end with `of`."""
    if CHECKS:
        return HITS.append(1)
    raise KeyboardInterrupt


def abort() -> None:
    """End the checks that run in other threads."""
    HITS.append(1)
    for pid in list(RUNNING) if os.name == "posix" else ():
        with contextlib.suppress(OSError):
            os.killpg(pid, signal.SIGKILL)


def shell(cmd: str, root: Path, started=lambda pid: None) -> tuple[bool, str]:
    code, out = execute(cmd, root, started=started)
    return code == 0, out


def execute(cmd: str, root: Path, limit: int = CHECK_TIMEOUT_S, started=lambda pid: None) -> tuple[int, str]:
    """(exit code, output). The output goes to a file: a pipe stays open while a background process has it."""
    with tempfile.TemporaryFile() as f:
        CHECKS.append(1)
        try:
            p = subprocess.Popen(cmd, shell=True, cwd=root, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=os.name == "posix")
            RUNNING.add(p.pid)
            try:
                started(p.pid)
                until, pause = time.monotonic() + limit, .001
                while (code := p.poll()) is None and not HITS and time.monotonic() < until and os.fstat(f.fileno()).st_size < FULL:
                    time.sleep(pause)
                    pause = min(pause * 2, .05)
            finally:  # also what the check left in the background
                if os.name == "nt" and p.poll() is None:  # `kill` ends only the shell
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
                with contextlib.suppress(OSError):
                    os.killpg(p.pid, signal.SIGKILL) if os.name == "posix" else p.kill()
                p.wait()
                RUNNING.discard(p.pid)
        finally:
            CHECKS.pop()
        if HITS:
            raise KeyboardInterrupt
        code = LATE if code is None else code
        size = os.fstat(f.fileno()).st_size
        f.seek(max(0, size - 2**20))  # only the end has a use
        out = f.read(2**20).decode("utf-8", "replace").strip()
    why = f"stopped: it printed more than {FULL >> 20} MB" if size >= FULL else f"no result after {limit} s"
    return code, out if code != LATE else f"{out[-2000:]}\n{why}".strip()


# --- views ---------------------------------------------------------------

def view(f: Field, strict: bool = False) -> tuple[dict[int, str], dict[int, dict], dict[int, int]]:
    """(state, evidence, later line) of each line. A closed request stays as it was at its close, if not `strict`."""
    now, changed = f.state()
    past = not strict and f.closed()
    busy = {i: c["name"] for c in f.children() if c["state"] == "running" for i in c["lines"]}
    code = {}
    for i in f.lines():
        e = now.get(i)
        code[i] = "run" if i in busy else "open" if not e or not past and stale(f.root, e) else {"note": "note", "gap": "gap"}.get(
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


def usage(f: Field) -> dict[str, float | int]:
    """Sum recorded token and cost metrics across proofs, loop passes, and plan audits."""
    out: dict[str, float | int] = {}
    for e in f.events():
        if e["k"] not in ("proof", "pass", "plan_review"):
            continue
        for k in ("usd", "tok_in", "tok_out", "cache_read"):
            v = e.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                out[k] = round(out.get(k, 0) + v, 6) if k == "usd" else int(out.get(k, 0) + v)
    return out


def usage_line(u: dict[str, float | int]) -> str:
    if not u:
        return ""
    parts = []
    if tin := u.get("tok_in"):
        pct = f" ({min(100, round(100 * u['cache_read'] / tin))}% cached)" if u.get("cache_read") else ""
        parts.append(f"{tin / 1000:.1f}k in{pct}" if tin >= 1000 else f"{tin} in{pct}")
    if tout := u.get("tok_out"):
        parts.append(f"{tout / 1000:.1f}k out" if tout >= 1000 else f"{tout} out")
    if usd := u.get("usd"):
        parts.append(f"${usd:.2f}")
    return "usage  " + ", ".join(parts) if parts else ""


def tell_host(f: Field) -> None:
    """Orca shows the status line on the workspace card. This costs no tokens and never delays."""
    from direct import team
    if os.environ.get("ORCA_WORKTREE_ID") and "OF_CHILD" not in os.environ and team.orca_bin():
        subprocess.Popen([sys.executable, ENTRY, "hook", "orca"], cwd=f.root, start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def table(f: Field) -> None:
    """REQUIREMENTS.md: the same state for people. The log is the source; each command writes this file again."""
    f = f.frozen()
    code, now, _ = view(f)
    left = f.excepts()
    word = {"open": "open", "ok": "proved", "fail": "FAILS", "note": "seen", "gap": "NOT DONE", "run": "in work"}
    out = ["# Requirements", "", "`of` writes this file. The words of the user are in ORDER.md.", ""]
    for i, text, leaf in f.rows():
        if not leaf:
            out += ["", f"**{label(i)}** {text}" + "".join(f" (stays out: {w})" for w in left.get(i, [])), ""]
            continue
        e = now.get(i, {})
        how = f"`{e['cmd']}`" if e.get("cmd") else e.get("why", "")
        how += refs(e) + (f" by {e['by']}" if e.get("by") else "")
        out.append(f"- {label(i)} **{word[code[i]]}** {text}" + (f"\n  - evidence: {how}" if how else "")
                   + "".join(f"\n  - stays out: {w}" for w in left.get(i, [])))
    if facts := f.facts():
        out += ["", "# Decisions and findings", ""] + [f"- {e['text']}" + (f"  [from: {e['from']}]" if e["from"] else "") for e in facts]
    tmp = f.home / f"REQUIREMENTS.{os.getpid()}.tmp"
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.replace(tmp, f.home / "REQUIREMENTS.md")


def show(f: Field, more=lambda f: None) -> None:
    """The state. `more` prints what only `of resume` tells. The next step is always the last line."""
    f = f.frozen()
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
        extra += "".join(f"   (stays out: {w})" for w in left.get(i, []))
        if not leaf:
            print(f"    {label(i)} {text}{extra}")
            continue
        if code[i] == "open" and i in now:
            extra += f"   ({stale(f.root, now[i])} changed after you looked at it; look again)"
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
    if ul := usage_line(usage(f)):
        print(ul)
    if facts := f.facts():
        print("decisions and findings:")
        print("\n".join(f"- {e['text']}" + (f"  [from: {e['from']}]" if e["from"] else "") for e in facts))
    for x in Field.all(f.root / DIR):
        if x.n != f.n and x.events() and not x.closed():
            if (sid := session()[1]) and any(e.get("sid") == sid for e in x.events()):
                print(f"also open here, from this session: {x.title()}. To continue it: of resume {x.n}")
                continue
            print(f"also open here, for another session: {x.title()}. Do not work on it. Its children write: "
                  + (", ".join(p for c in x.children() if c["state"] == "running" for p in c["files"]) or "nothing now"))
    plans = [] if end else f.plans()
    unread = [(e, left) for e, left, _ in plans if left]
    for e, left in unread:
        print(f"plan   {e['name']}: no requirement has lines {ranges(left)}")
    for e in [e for e, _, moved in plans if moved]:
        print(f"plan   {e['path']} changed after it was stored. next: of plan {e['path']}")
    talk = f.home / "sources/chat.md"
    more(f)
    if end:
        print(f"next   {CLOSED_HINT}")
    elif unread:
        name, left = unread[0][0]["name"], unread[0][1]
        print(f"next   read lines {ranges(left)} of {name}. Then: of need {label(unread[0][0]['to'])} --from {name}:{left[0]} 'REQUIREMENT', "
              f"or, if they demand nothing: of keep 'context' --from {name}:{left[0]}-{left[-1]}")
    elif talk.is_file() and not f.parts() and (bare := [i for i in f.bare() if i in todo]):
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


def _policy_kw(o) -> dict:
    kw: dict = {}
    if getattr(o, "budget_usd", None) is not None:
        kw["budget_usd"] = float(o.budget_usd)
    if getattr(o, "budget_tokens", None) is not None:
        kw["budget_tokens"] = int(o.budget_tokens)
    if getattr(o, "protect", None):
        kw["protect"] = [g.strip() for item in o.protect for g in item.split(",") if g.strip()]
    return kw


def start(o) -> None:
    if o.migrate:
        from direct.migrate import migrate
        return migrate()
    home = next((h for h in homes(Path.cwd()) if has_direct(h)), Path.cwd() / DIR)
    if old := [p for h in homes(Path.cwd()) for p in open_1x(h)]:
        raise Stop(f"an open field of version 1 is here: {old[0]}. next: of start --migrate")
    text = message()
    home.mkdir(mode=0o700, exist_ok=True)
    private(home)
    f, sid = Field(home), session()[1]
    pol_kw = _policy_kw(o)
    with f.lock():  # one lock for the number of the request and its first event
        rows = Field.all(home)
        if any(x.events() for x in rows):
            mine = Field.select(home, sid)
            others = [x for x in rows if not x.closed()]
            same_text = next((x for x in others if next((e["text"] for e in x.events() if e["k"] == "start"), "") == text), None)
            used = bool(mine and sid and any(e.get("sid") == sid for e in mine.events()))
            if same_text:
                f = same_text
            elif used and (mine.closed() or not o.new) or not o.new and not sid and len(others) == 1:
                f = mine
            elif not others:
                f = next(x for x in rows if x.closed())
            elif o.new and f.events():
                n = max(x.n for x in rows) + 1
                (home / "requests" / str(n)).mkdir(parents=True, exist_ok=True)
                f = Field(home / "requests" / str(n), home.parent)
            elif not o.new:
                raise Stop("another session has an open request here:\n" + "\n".join(x.title() for x in others)
                           + "\nTo continue it: of resume. For a different request at the same time: of start --new", 3)
        with f.lock() if f.n > 1 else contextlib.nullcontext():
            if f.closed():
                if left := busy(f):
                    raise Stop(f"{left[0]}, a child of the closed request, still runs. Wait for it, or: of stop {left[0]}")
                f.archive()
            if f.events():  # a second session, or a restart after a cut
                f.check()
                if o.loop:
                    f.add("loop", loop=True)
                if pol_kw:
                    f.add("policy", **pol_kw)
                print("a field exists here; nothing was replaced. New words from the user: of amend\n")
            else:
                if not (home / ".gitignore").exists():
                    (home / ".gitignore").write_text("*\n", encoding="utf-8")
                on = o.loop or (os.name == "posix" and not o.no_loop)
                from direct import proc
                sha0 = proc.base_sha(home.parent)
                extra = {**pol_kw, **({"base_sha": sha0} if sha0 else {})}
                f.write_order(text, "start", v=VERSION, **({"loop": True} if on else {"loop": False} if o.no_loop else {}), **extra)
    os.environ["OF_REQUEST"] = f"{f.n}@{home.resolve()}"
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
    told = session()[1] or (home := nearest(Path.cwd())) and chosen(home)
    f = Field.find()
    if not told and len(rows := Field.all(f.root / DIR)) > 1:  # never the words of the user in the wrong request
        raise Stop("this harness gives no session id, and more than one request is here:\n" + "\n".join(x.title() for x in rows)
                   + "\nPut the number before the command: OF_REQUEST=N of amend ...", 3)
    pol_kw = _policy_kw(o)
    if pol_kw and sys.stdin.isatty():
        with f.lock():
            f.check()
            f.add("policy", **pol_kw)
        return show(f)
    raw = sys.stdin.buffer.read().decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n").strip("\n") if pol_kw else ""
    if pol_kw and not raw.strip():
        with f.lock():
            f.check()
            f.add("policy", **pol_kw)
        return show(f)
    text = (raw + "\n") if pol_kw else message()
    with f.lock():
        f.check()
        old = f.order.read_text(encoding="utf-8").rstrip("\n")
        last = next((e for e in reversed(f.events()) if "sha" in e), {})
        later = {e["k"] for e in f.events() if e["t"] > last.get("t", 0)}  # the same words after some work: the user says it again
        same_ = text == last.get("msg", last.get("text")) and (not o.changes or o.changes == last.get("asked"))
        if same_ and not pol_kw and not later - {"join", "chat"}:  # the same command, sent again
            print("the order already holds this message; nothing was added\n")
        else:
            at = old.count("\n") + 3
            whole, ends, parts = set(), set(), f.parts()
            if o.changes is not None and o.changes.strip().casefold() == "all":
                whole = {base(i) for i in f.lines()}
            else:
                if o.changes is not None:
                    f.pick(o.changes)  # refuse a bad list
                for word in filter(None, re.split(r"[,\s]+", o.changes or "")):
                    for i in f.pick(word):
                        one = i >= PART and "." in word and "from" in parts[base(i)][order(i)[1] - 1]
                        ends.add(i) if one else whole.add(base(i))
            gone = [i for i in f.lines() if i >= PART and base(i) in whole and "from" in parts[base(i)][order(i)[1] - 1]]
            f.write_order(f"{old}\n\n{text}", "amend", at=at, msg=text, asked=o.changes, changes=sorted(whole),
                          ends=sorted(i for i in ends if base(i) not in whole), **pol_kw)
            if gone:
                print(f"{spans(gone)} are open again. If the new words end one of them: of need --drop {label(gone[0])} 'why'\n")
    show(f)
    print(NEED_HINT)
    print(SPLIT_HINT)


def need(o) -> None:
    f = Field.find()
    texts = [" ".join(t.split()) for t in o.texts]
    with f.lock():
        f.check()
        if o.drop:
            ids, have = f.pick(o.line), f.lines()
            if not all(re.fullmatch(r"L?\d+\.\d+(-(L?\d+\.)?\d+)?", w, re.I) for w in re.split(r"[,\s]+", o.line) if w) or any(i < PART for i in ids) or not texts[0]:
                raise Stop("give requirements and the reason: of need --drop L1.4,L1.6 'why'")
            for i in ids:
                f.add("drop", id=i, text=have[i], why=" ".join(texts))
        else:
            ids = {base(i) for i in f.pick(o.line)}
            if len(ids) != 1 or not all(texts):
                raise Stop("give one line of the user: of need L1 --from SOURCE 'REQUIREMENT' ...")
            have = {(p["text"].casefold(), p.get("from", "")) for p in f.parts().get(min(ids), []) if "drop" not in p}
            if new := [t for t in dict.fromkeys(texts) if (t.casefold(), o.source or "") not in have]:  # the same words from another place are other work
                f.add("need", to=min(ids), needs=new, **{"from": o.source or ""})
    show(f)


def bare_headings(text: list[str]) -> list[int]:
    """Headings with nothing below them: there the heading itself can be the requirement."""
    from direct.items import HEADING, blocks
    out, last, (marks, code) = [], (0, 0), blocks(text)
    for n, s in enumerate([*text, "# "], 1):
        m = None if n in code else HEADING.match(s)
        if m and last[0] >= len(m[1]):
            out.append(last[1])
        if m or n not in marks and re.search(r"\w", s):  # a rule (---) is no text
            last = (len(m[1]), n) if m else (0, 0)
    return out


def plan(o) -> None:
    """Each list item of a plan becomes a requirement, word for word. The other lines wait for an agent that reads them."""
    from direct.items import HEADING, blocks, items
    f, files, given = Field.find(), [], {}
    for p in map(Path, o.files):
        found_ = sorted(x for x in p.rglob("*.md") if not {DIR, ".orderfield-loop"} & {*x.relative_to(p).parts}) if p.is_dir() else []
        files += found_ or [p]
        given.update(dict.fromkeys(found_ or [p], str(p)))
    if bad := [str(p) for p in files if not sha(p)]:
        raise Stop(f"no such file, a file that `of` cannot read, or a directory with no .md file: {', '.join(bad)}. Give the files of the plan")
    with f.lock():
        f.check()
        text = {i: s for i, s, _ in f.rows() if i < PART}
        for p in files:
            data, rel = p.read_bytes(), os.path.relpath(p, f.root)
            body = data.decode("utf-8", "replace")
            name = rel.replace("\\", "/")
            to = base(f.pick(o.line)[0]) if o.line else next(
                (i for x, before in ((name, r"[\w./-]"), (given[p], r"[\w.-]"), (p.name, r"[\w.-]")) if x != "."
                 for i, s in text.items() if re.search(rf"(?<!{before})(?:\./)?{re.escape(x)}(?![\w-]|\.\w)", s)), min(text))
            (f.home / "sources").mkdir(exist_ok=True)
            flat = ".__" * (name.casefold() == "chat.md") + name.replace("/", "__")
            flat = digest(name.encode("utf-8", "replace"))[:8] + f".{flat}" if "__" in name else flat  # docs__a.md is not docs/a.md
            flat = flat if len(flat.encode("utf-8", "replace")) < 200 else digest(name.encode("utf-8", "replace")) + ".md"  # a file name has a limit
            store, known, plans = f.home / "sources" / flat, Counter(), f.plans()
            for e, left, _ in plans if store.is_file() else ():  # what was read in the earlier version, and did not change
                if e["name"] == name and digest(store.read_bytes()) == e["file_sha"]:
                    was = store.read_text(encoding="utf-8", errors="replace").split("\n")
                    known = Counter(was[n - 1].strip() for n in e["lines"] if n not in left and n <= len(was))
            found, text_ = items(body), body.split("\n")
            marks, code = blocks(text_)
            lines = [n for n, s in enumerate(text_, 1) if re.search(r"\w", s) and n not in marks and (n in code or not HEADING.match(s))]
            lines = sorted(lines + bare_headings(text_))
            read = {n for _, a, b in found for n in range(a, b + 1)}
            for n in lines:
                if known[s := text_[n - 1].strip()] > 0:  # a second copy of a known line is new
                    known[s] -= 1
                    read.add(n)
            other = tuple(f"{e['name']}:" for e, _, _ in plans if e["name"] != name)  # the same item of another plan is other work
            have = {x["text"].casefold() for x in f.parts().get(to, []) if not other or not x.get("from", "").startswith(other)}  # also the dropped ones: they stay out
            # An item of this plan that is below an earlier line stays there. With --line, the user can want a dropped one here.
            have |= {x["text"].casefold() for p in f.parts().values() for x in p if x.get("from", "").startswith(f"{name}:") and not (o.line and "drop" in x)}
            needs = [{"text": t, "from": f"{name}:{a}" + (f"-{b}" if b > a else "")} for t, a, b in found if t.casefold() not in have]
            # One event, so that a cut stores the complete plan or nothing. The copy comes after it.
            f.add("plan", name=name, path=rel, file_sha=digest(data), to=to, lines=lines, read=sorted(read), needs=needs)
            store.write_bytes(data)
    show(f)


def keep(o) -> None:
    f = Field.find()
    if not o.drop:
        from direct import board
        if board.handle_keep(f, o):
            return
    text = " ".join((o.text or "").split())
    with f.lock():
        if o.drop:
            hit = [e["text"] for e in f.facts() if text and text in e["text"]]
            hit = [text] if text in hit else hit
            if len(set(hit)) != 1:
                raise Stop(f"{len(set(hit))} decisions have these words; give the words of one: of keep --drop 'WORDS'")
            f.add("unkeep", text=hit[0])
        elif text:
            f.add("keep", text=text, **{"from": o.source or ""})
        else:
            raise Stop("the decision is empty")
    table(f)
    print(f"{'removed' if o.drop else 'kept'}   {status_line(f)}")


def split(o) -> None:
    f = Field.find()
    parts = [" ".join(p.split()) for p in o.parts]
    with f.lock():
        f.check()
        ids = {base(i) for i in f.pick(o.line)}
        if len(ids) != 1 or len(parts) < 2 or not all(parts):
            raise Stop("give one line and two or more parts: of split L1 'PART' 'PART'")
        if any("from" in p and "drop" not in p for p in f.parts().get(min(ids), [])):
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
        if o.verb == "resume" and sid and "OF_CHILD" not in os.environ and (o.request or not f.closed() and not any(e.get("sid") == sid for e in f.events())):
            f.add("join")  # `of amend` goes to the request that the user selected, also if it is closed
    if o.json:
        f = f.frozen()
        (code, now, changed), left, end = view(f), f.excepts(), f.end()
        return print(json.dumps({"root": str(f.root), "closed": bool(end), "abandoned": (end or {}).get("why"), "lines": [
            {"id": i, "name": label(i), "text": s, "state": code[i], "changed_by": changed.get(base(i)), "stays_out": left.get(i, []),
             "proof": now.get(i, {}).get("cmd"), "evidence": list(now.get(i, {}).get("seen", {}))} for i, s in f.lines().items()],
            "open": [i for i, v in code.items() if v not in ("ok", "note") and not end], "children": f.children(), "usage": usage(f)}, ensure_ascii=False))
    show(f, found if o.verb == "resume" else changes)


def found(f: Field) -> None:
    """For the agent that continues: the proofs, the files that have no commit, and the earlier sessions."""
    if len(Field.all(f.root / DIR)) > 1 and not session()[1]:
        print(f"This harness gives no session id. For this request put OF_REQUEST={f.n} before each command: OF_REQUEST={f.n} of amend ...")
    code, now, _ = view(f)
    seen: dict[str, list[int]] = {}
    for i in code:
        for how in dict.fromkeys(e["cmd"] if "cmd" in e else ", ".join(e["seen"]) for e in now.get(i, {}).get("all", []) if "case" not in e and ("cmd" in e or e.get("seen"))):
            seen.setdefault(how, []).append(i)
    if seen:
        rows = [f"  {spans(ids)}: {how[:200]}{'…' * (len(how) > 200)}" for how, ids in seen.items()]
        print("proofs and evidence:\n" + "\n".join(rows[:FIRST]) + (f"\n  … {len(rows) - FIRST} more in REQUIREMENTS.md" if len(rows) > FIRST else ""))
    changes(f)
    if not f.closed():
        from direct import trail
        trail.tell(f)


def changes(f: Field) -> None:
    out = ""
    with contextlib.suppress(OSError):  # no git
        out = subprocess.run(["git", "status", "--short", "-uall"], cwd=f.root, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    files = [x for x in out.splitlines() if not x[3:].strip('"').startswith(OWN)]
    if files:
        print("uncommitted files:\n" + "\n".join(files[:60]) + (f"\n… {len(files) - 60} more" if len(files) > 60 else ""))


def prove(o) -> None:
    f = Field.find().sound()
    before = f.mark()
    ids = f.pick(o.lines)
    testing(o.command)
    old = borrowed(o.command, f)
    ok, out = shell(o.command, f.root)
    if ok and (why := lent(old)):
        raise Stop(why)
    late = f.record(before, ids, cmd=o.command, ok=ok, **made(old))
    from direct import loop
    if bad := loop.again(f, [i for i in ids if i not in late]):
        ok, out = False, f"{out}\n{bad}"
    if not ok or o.verbose:
        print(out[-3000:])
    tell_host(f)
    table(f)
    print(f"{'proved' if ok else 'FAILED'} {spans(set(ids) - set(late))}   {status_line(f)}")
    if late:
        raise Stop("the request ended while the command ran, so nothing was stored" if f.ended(before) else
                   f"{spans(late)} changed while the command ran, so it has no proof. Read it again", 1)
    raise SystemExit(0 if ok else 1)


def note(o) -> None:
    f = Field.find()
    with f.lock():
        f.check()
        ids = f.pick(o.lines)
        why = " ".join(o.why.split())
        if not why and not o.out:
            raise Stop("give the reason: of note LINES 'why'")
        seen = {}
        for p in o.evidence or []:
            path = Path(os.path.abspath(p)) if Path(p).is_file() else f.root / p  # not the target of a link: it can change
            if not (now := sha(path)):
                raise Stop(f"--evidence {p}: no such file, or `of` cannot read it")
            seen[os.path.relpath(path, f.root)] = now
        if any(i >= PART and "from" in f.parts()[base(i)][order(i)[1] - 1] for i in ids) and not (seen or o.gap or o.out):
            raise Stop("a requirement needs a proof. A command: of prove LINES 'CMD'. Only the eye can judge it: "
                       "of note LINES 'what you see, and what the source shows' --evidence FILE")
        if o.out:  # this does not change the state of the line, which still needs its proof
            f.add("except", **{"except": ids}, why=why)
        else:
            f.add("gap" if o.gap else "note", lines=ids, why=why, **({"seen": seen} if seen else {}))
    from direct import loop
    bad = "" if o.gap or o.out else loop.again(f, ids)
    if bad:
        print(bad)
    table(f)
    print(f"{'stays out of' if o.out else 'not done' if o.gap else 'noted'} {spans(ids)}   {status_line(f)}")
    raise SystemExit(1 if bad else 0)


def close(o) -> None:
    f = Field.find().sound()
    if o.abandon is not None:
        why = " ".join(o.abandon.split())
        if not why or os.environ.get("OF_CHILD"):
            raise Stop("only the user can abandon a request: of close --abandon 'the words of the user'")
    def idle() -> None:
        if left := busy(f):
            raise Stop(f"{', '.join(left)} still runs. Wait for it, or: of stop {left[0]}")

    idle()
    if o.abandon is not None:
        with f.lock():
            idle()  # a child can start during the wait
            f.add("closed", why=why)
        tell_host(f)
        return show(f)
    before = f.mark()
    code, now, _ = view(f.frozen(), strict=True)
    bad = [i for i, v in code.items() if v not in ("ok", "note")]
    if unread := [f"{e['name']} lines {ranges(left)}" for e, left, _ in f.plans() if left]:
        show(f)
        raise Stop(f"NOT CLOSED: no requirement has {'; '.join(unread)}", 1)
    from direct import loop

    def looped() -> None:
        on, dirty, _ = loop.status(f)
        if on and dirty:
            raise Stop(f"NOT CLOSED: the loop is on, and {spans(dirty)} has no clean pass. next: of loop", 1)

    if not bad:
        looped()
        loop.restore(f)
        rows = [(i, e) for i, x in now.items() if i in code for e in x["all"] if e["k"] == "proof"]
        for cmd in dict.fromkeys(e["cmd"] for _, e in rows):
            ok, out = shell(cmd, f.root)
            if not ok:
                with f.lock():
                    have = {(i, e["case"]) for i, e in f.cases()}
                    for i, e in rows:  # not for words that changed, or a case that was rejected, while it ran
                        if e["cmd"] == cmd and not f.moved(before, [i]) and ("case" not in e or (i, e["case"]) in have):
                            f.add("proof", lines=[i], cmd=cmd, ok=False, **{k: e[k] for k in ("by", "files", "case") if k in e})
                            bad.append(i)
                print(f"fails now: {cmd}\n{out[-1500:]}")
    with f.lock():  # the user can add a line while the proofs run
        if f.ended(before):
            raise Stop("the request ended while its proofs ran, so nothing was stored", 1)
        looked = {i: now[i] for i, v in code.items() if v == "note"}
        code, now, _ = view(f.frozen(), strict=True)  # a proof can write the file that a note names; the note was good when the proofs began
        bad += [i for i, v in code.items() if v not in ("ok", "note") and not (v == "open" and i in looked and now.get(i) == looked[i])]
        late = [f"{e['name']} lines {ranges(x)}" for e, x, _ in f.plans() if x]  # a plan that came while the proofs ran
        if not bad and not late:
            looped()  # the user can turn the loop on while the proofs run
            f.add("closed")
    table(f)
    if bad:
        show(f)
        if out := [i for i, why in f.excepts().items() if why and i in bad and code[i] == "open"]:
            print(f"{spans(out)}: the exception is stored. The rest of the line still needs a proof: of prove {spans(out)} 'TEST COMMAND'")
        raise Stop(f"NOT CLOSED: {spans(set(bad))}. Only the user can drop a line (of amend).", 1)
    if late:
        raise Stop(f"NOT CLOSED: no requirement has {'; '.join(late)}", 1)
    tell_host(f)
    print("CLOSED. Tell the user which lines have no executable proof:")
    seen: dict[str, list[int]] = {}
    left: dict[str, list[int]] = {}
    titles = {i for i, _, _ in f.rows()}
    for i, w in f.excepts().items():
        for why in w if i in titles else []:
            left.setdefault(why, []).append(i)
    for i, e in now.items():
        if e["k"] == "note" and i in code:
            seen.setdefault(e["why"] + refs(e), []).append(i)
    print("\n".join(f"  {spans(v)}: {k}" for k, v in seen.items()) or "  none")
    if (last := next((e for e in reversed(f.events()) if "loop" in e), {})).get("loop") is False:
        print(f"The loop was turned off: {last.get('why') or 'at start (--no-loop)'}")
    if rejected := [e for e in f.events() if e["k"] == "reject"]:
        print("Tell the user which findings of the loop you rejected, and why:")
        print("\n".join(f"  {e['case']}: {e['why']}" for e in rejected))
    repaired = sorted(
        {(e["case"], i, e.get("rule", ""), e.get("why", "")) for i, x in now.items() if i in code for e in x["all"] if "case" in e and e.get("ok")},
        key=lambda x: (int(x[0][1:]) if x[0][1:].isdigit() else 0, order(x[1]), x[0]),
    )
    if repaired:
        print("Repaired loop defects. Ask the user if any needs a project test or repository rule; write nothing before yes:")
        for c, i, rule, why in repaired[:3]:
            print(f"  {c}  {label(i)}  {rule}" + (f": {why}" if why else ""))
        if len(repaired) > 3:
            print(f"  (+{len(repaired) - 3} more)")
    if gone := [e for e in f.events() if e["k"] == "drop"]:
        print("Tell the user which requirements you dropped, and why:")
        print("\n".join(f"  {label(e['id'])} {e['text']}: {e['why']}" for e in gone))
    if skipped := f.plan_kept():
        print("Tell the user which plan lines were kept with no requirement:")
        print("\n".join(f"  {name} lines {ranges(lines)}: {why}" for name, lines, why in skipped))
    if moved := [e["path"] for e, _, x in f.plans() if x]:
        print(f"Tell the user that these plans changed after they were stored, and that the new text was not read: {', '.join(moved)}")
    if left:
        print("Tell the user what stays out of the request, and why:")
        print("\n".join(f"  {spans(v)}: {k}" for k, v in left.items()))
    if ul := usage_line(usage(f)):
        print(ul)


def watch(o) -> None:
    f = Field.find()
    if o.json:
        from direct import board, proc
        code, _, _ = view(f)
        b_state, b_msg = proc.budget_state(f)
        rows = board.entries(f)
        return print(json.dumps({
            "root": str(f.root), "status": status_line(f),
            "counts": {"done": sum(v in ("ok", "note") for v in code.values()), "total": len(code),
                       "open": sum(v == "open" for v in code.values()), "fail": sum(v in ("fail", "gap") for v in code.values())},
            "usage": usage(f), "budget": {"state": b_state, "message": b_msg, **f.policy()},
            "children": f.children(), "board": [{"gid": r.get("gid", ""), "kind": r.get("kind", ""), "by": r.get("by", ""), "text": r.get("text", "")} for r in rows[-12:]],
        }, ensure_ascii=False))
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


MODULES = {"run": "run", "stop": "run", "wait": "proc", "swarm": "swarm", "team": "team", "loop": "loop", "hook": "hook", "issue": "issue"}


def parser(first: str = "") -> argparse.ArgumentParser:
    """All verbs, or only what the first word needs: each module costs time in each command."""
    p = argparse.ArgumentParser(prog="of", description=__doc__.split("\n")[0],
                                epilog="An open field from 1.x (ORDER.json): of start --migrate.")
    p.add_argument("--version", action="version", version=VERSION)
    s = p.add_subparsers(dest="verb", required=True, metavar="VERB")

    def verb(name, fn, text, rules=""):
        q = s.add_parser(name, help=text, description=text, epilog=rules, formatter_class=argparse.RawDescriptionHelpFormatter)
        q.set_defaults(fn=fn)
        return q

    def add_policy(q):
        q.add_argument("--budget-usd", type=float, metavar="USD", help="cost limit in USD")
        q.add_argument("--budget-tokens", type=int, metavar="N", help="input plus output token limit")
        q.add_argument("--protect", action="append", metavar="GLOB", help="file globs blocked from edits")

    a = verb("start", start, "store the user's message from stdin; a closed request goes to .orderfield/done")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--no-loop", action="store_true", help="only if the user does not want the loop: close needs no review pass")
    g.add_argument("--loop", action="store_true", help="turn the loop on (the default on POSIX; also turns it on again for an open request)")
    a.add_argument("--migrate", action="store_true", help="continue the open 1.x field that is here in this engine; reads no message")
    a.add_argument("--new", action="store_true", help="a different request, while another one is open here")
    add_policy(a)
    a = verb("new", start, "the same as of start --new")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--no-loop", action="store_true", help="as in of start")
    g.add_argument("--loop", action="store_true", help="as in of start")
    add_policy(a)
    a.set_defaults(new=True, migrate=False)
    a = verb("amend", amend, "add a later message from stdin; it wins over earlier lines")
    a.add_argument("--changes", metavar="LINES", help="earlier lines that it changes, or all; they open again")
    add_policy(a)
    a = verb("need", need, "store the requirements that a line of the user, or its source, demands; each needs a proof")
    a.add_argument("line"), a.add_argument("texts", nargs="+", metavar="REQUIREMENT")
    a.add_argument("--from", dest="source", help="where you found it: a URL, a file, a photo")
    a.add_argument("--drop", action="store_true", help="LINE is a wrong requirement and the text is the reason; close prints it")
    a = verb("plan", plan, "store plan files: each list item becomes a requirement; close refuses while a line was not read")
    a.add_argument("files", nargs="+", metavar="FILE", help="a file, or a directory of .md files")
    a.add_argument("--line", help="the line of the user that asks for this plan")
    a = verb("keep", keep, "store a decision or typed board entry for the team")
    a.add_argument("text", nargs="?", default=""), a.add_argument("--from", dest="source")
    a.add_argument("--drop", action="store_true", help="remove the decision that has these words, because it is wrong or changed")
    for flag in ("fail", "fact", "observed", "suggest", "summary", "claim"):
        a.add_argument(f"--{flag}", action="store_true", help=f"store as {flag.upper()} board entry")
    a.add_argument("--files", metavar="A,B", help="files linked to this board entry")
    a.add_argument("--work", metavar="LABEL", help="work label linking summary and failures")
    a.add_argument("--detail", metavar="FILE", help="store full detail under G-label")
    a.add_argument("--unfold", metavar="LABELS", help="print stored detail for G-labels")
    a.add_argument("--grep", metavar="EXPR", help="search board history with boolean & | ()")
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
    a.add_argument("--json", action="store_true", help="print one JSON snapshot")
    core = first in s.choices
    for name in dict.fromkeys([MODULES[first]] if first in MODULES else [] if core else MODULES.values()):
        importlib.import_module(f"direct.{name}").register(verb)
    return p


def main(argv=None) -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    if any(re.search("[\ud800-\udfff]", a) for a in argv):
        raise Stop("a word of this command is not UTF-8, so it cannot be stored")
    if bad := next((a for a in argv[:argv.index("--") if "--" in argv else None] if re.match(r"-h.*\s", a) or argv[0] == "need" and re.match(r"--(from|drop)=.*\s", a)), None):
        raise Stop(f"{bad!r} looks like an option. Put -- before a text that starts with a hyphen, and write --from SOURCE as two words before it")
    o = parser(argv[0] if argv else "").parse_args(argv)
    if (child := os.environ.get("OF_CHILD")) and o.verb not in ("resume", "status", "watch", "hook") and not (o.verb == "keep" and (o.unfold or o.grep is not None)):
        raise Stop(f"{child} is a child, and only the leader changes the field or posts. Put it in your report")

    try:
        for s in (getattr(signal, x) for x in ("SIGTERM", "SIGHUP", "SIGINT") if hasattr(signal, x)):
            if signal.getsignal(s) != signal.SIG_IGN:  # nohup keeps its meaning
                signal.signal(s, interrupt)
        if o.verb in ("need", "plan", "split", "keep", "prove", "note", "run", "swarm") or o.verb == "close" and o.abandon is None or o.verb == "loop" and o.off is None:
            Field.find().going()
        o.fn(o)
    except KeyboardInterrupt:
        raise SystemExit(130)
    except BrokenPipeError:
        os._exit(0)
