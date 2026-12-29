"""Random sequences of commands against fixed rules. A seed always gives the same commands.

`Model` is a second, small description of a request: what each line must be after each command. `of` must agree with it.
For a long search before a release: python3 -m tests.test_direct_random SEED [HOW MANY]
"""
import contextlib
import io
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests.test_direct_core import OF

from direct import core

ENV = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OPENCODE", "GROK", "ANTIGRAVITY", "OF_", "ORCA"))}
WORDS = ["keep  two spaces", "ítem ñ", "\ttab first", "- a dash", "# a heading", "a\u2028b", "`x` && \"y\"", "L1.2", "50%", "{\"k\": 1}", "🙂", "--gap"]


class Model:
    """One request. A line is [state, command or file, content of the file, plan item, text]; a dropped part has the state None."""

    def __init__(self, text):
        self.text, self.parts, self.own, self.end = text, {}, {}, ""
        self.amend("", "")

    def amend(self, text, changes):
        if text:
            self.text = self.text.rstrip("\n") + "\n\n" + text
        self.own = {n: self.own.get(n) or ["open"] for n, s in enumerate(self.text.split("\n"), 1) if s.strip()}
        whole = {n for n, k in changes or () if not k or self.parts[n][k - 1][3] is None}  # a step of a split is not a requirement
        for n, k in changes or ():
            if n not in whole:
                self.parts[n][k - 1][0] = None
        for n in whole:
            self.own[n] = ["open"]
            if any(r[3] is not None for r in self.parts.get(n, [])):
                self.parts[n] = [r if r[0] is None else ["open", *r[1:]] for r in self.parts[n]]
            else:
                self.parts.pop(n, None)
        self.end = ""

    def leaves(self):
        out = {}
        for n, own in self.own.items():
            rows = {(n, k): r for k, r in enumerate(self.parts.get(n, []), 1) if r[0] is not None}
            out.update(rows or {(n, 0): own})
        return out

    def below(self, n, rows):
        self.parts.setdefault(n, []).extend(rows)
        self.own[n] = ["open"]
        self.end = ""

    def state(self, row, root):
        stale = row[0] in ("note", "gap") and row[1] and row[2] != (root / row[1]).read_text() and not self.end
        return "open" if stale else row[0]


def name(key):
    return f"L{key[0]}.{key[1]}" if key[1] else f"L{key[0]}"


class Walk:
    """One random walk in one process, because a process for each command is 50 times slower."""

    def __init__(self, seed, root):
        self.r, self.root, self.n, self.story = random.Random(seed), root, 0, []
        self.open, self.old, self.logs = {}, [], {}
        for x in "abc":
            (root / x).write_text("0")

    def of(self, *a, text="", request=""):
        """(exit code, output)"""
        self.story.append(f"{f'OF_REQUEST={request} ' if request else ''}of {' '.join(map(repr, a))}" + (f" <<< {text!r}" if text else ""))
        os.environ.pop("OF_REQUEST", None)
        if request:
            os.environ["OF_REQUEST"] = str(request)
        out, stdin = io.StringIO(), io.TextIOWrapper(io.BytesIO(text.encode()))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            old, sys.stdin = sys.stdin, stdin
            try:
                core.main(list(a))
                code = 0
            except SystemExit as e:
                code = e.code or 0
            finally:
                sys.stdin = old
        self.story[-1] += f"  -> {code}"
        return code, out.getvalue()

    def words(self):
        self.n += 1
        return f"{self.r.choice(WORDS)} w{self.n}"

    def message(self):
        return "\n".join(self.r.choice(["", self.words(), self.words()]) for _ in range(self.r.randint(1, 4))).strip("\n") or self.words()

    def pick(self, m, many=True):
        rows = list(m.leaves())
        return self.r.sample(rows, self.r.randint(1, min(3, len(rows))) if many else 1)

    def step(self):
        r = self.r
        if not self.open or r.random() < .04:
            return self.start()
        n = r.choice(list(self.open))
        m = self.open[n]
        verb = r.choice(["amend", "need", "need", "drop", "split", "plan", "prove", "prove", "prove", "prove", "note", "note", "gap", "keep", "except",
                         "close", "close", "file", "file", "cut", "edit", "blind", "finish", "finish"] + ["cancel"] * (r.random() < .3))
        cancelled = m.end == "cancelled"
        if cancelled and r.random() < .3:
            verb = "amend"
        keys = self.pick(m)
        spec = r.choice([",", " "]).join(map(name, keys))
        if verb == "amend":
            text = self.message()
            keys = [k if k[1] and r.random() < .6 else (k[0], 0) for k in keys] if r.random() < .5 else None
            assert self.of("amend", *(["--changes", ",".join(map(name, keys))] if keys else []), text=text, request=n)[0] == 0
            m.amend(text + "\n", keys)
            assert "nothing was added" in self.of("amend", text=text, request=n)[1]
        elif verb in ("need", "split"):
            line, rows = keys[0][0], [self.words() for _ in range(r.randint(1, 3) + (verb == "split"))]
            busy = verb == "split" and any(x[3] is not None and x[0] is not None for x in m.parts.get(line, []))
            code, _ = self.of(verb, f"L{line}", *(["--from", "a.md"] if verb == "need" else []), "--", *rows, request=n)
            assert code == (2 if cancelled or busy else 0)
            if not code:
                if verb == "split":
                    m.parts.pop(line, None)
                m.below(line, [["open", "", "", "" if verb == "need" else None, " ".join(x.split())] for x in rows])
        elif verb == "drop":
            key = keys[0]
            code, _ = self.of("need", name(key), "--drop", "why", request=n)
            assert code == (2 if cancelled or not key[1] else 0)
            if not code:
                m.leaves()[key][0], m.end = None, ""
        elif verb == "plan":
            file = r.choice(["p.md", "q.md"])
            path, line = self.root / file, keys[0][0]
            path.write_text((path.read_text() if path.exists() else "") + "".join(f"- item w{self.n + k}x\n" for k in range(r.randint(0, 2))))
            self.n += 2
            code, out = self.of("plan", file, "--line", f"L{line}", request=n)
            assert code == (2 if cancelled else 0), out
            if not code:
                have = {x[4] for rows in m.parts.values() for x in rows if x[3] == file and x[0] is not None}
                here = {x[4] for x in m.parts.get(line, []) if x[3] in (file, "", None)} | {x[4] for x in m.parts.get(line, []) if x[3] == file}
                new = [t for t in (s[2:] for s in path.read_text().splitlines()) if t not in have | here]
                if new:
                    m.below(line, [["open", "", "", file, t] for t in new])
                m.end = ""
        elif verb == "prove":
            file = r.choice("abc")
            code, _ = self.of("prove", spec, f"test -s {file}", request=n)
            good = (self.root / file).stat().st_size > 0
            assert code == (2 if cancelled else 0 if good else 1)
            if not cancelled:
                for k in keys:
                    m.leaves()[k][:3] = ["ok" if good else "fail", file, ""]
                m.end = m.end if good else ""
        elif verb in ("note", "gap"):
            seen = r.choice(["", "", *"abc"])
            bare = any(k[1] and m.leaves()[k][3] is not None for k in keys) and not seen and verb == "note"
            code, _ = self.of("note", spec, "why", *(["--gap"] if verb == "gap" else []), *(["--evidence", seen] if seen else []), request=n)
            assert code == (2 if cancelled or bare else 0)
            if not code:
                for k in keys:
                    m.leaves()[k][:3] = [verb, seen, (self.root / seen).read_text() if seen else ""]
                m.end = m.end if verb == "note" else ""
        elif verb in ("keep", "except"):
            code, _ = self.of(*(["keep", "x"] if verb == "keep" else ["note", spec, "why", "--except"]), request=n)
            assert code == (2 if cancelled else 0)
        elif verb == "blind":
            assert self.of("prove", spec, r.choice(["test -s a || true", "test -s a | cat", "", "test -s a; echo x"]), request=n)[0] == 2
        elif verb == "cancel":
            assert self.of("close", "--abandon", "no", request=n)[0] == 0
            m.end = "cancelled"
        elif verb == "finish":  # a random proof seldom closes a request
            for k, x in list(m.leaves().items()) if not cancelled else ():
                (self.root / "a").write_text("1")
                assert self.of("prove", name(k), "test -s a", request=n)[0] == 0
                x[:3] = ["ok", "a", ""]
            self.close(n, m, cancelled)
        elif verb == "close":
            self.close(n, m, cancelled)
        elif verb == "file":
            (self.root / r.choice("abc")).write_text(r.choice(["", "0", "1", str(self.n)]))
        else:
            home = self.home(n)
            if verb == "cut":  # half a line, and the text of the order one version before
                with open(home / "log.jsonl", "ab") as f:
                    f.write(b'{"t": 1, "k": "clo')
            os.chmod(home / "ORDER.md", 0o644)
            (home / "ORDER.md").write_text("other words\n")
            self.of("resume", str(n))

    def close(self, n, m, cancelled):
        code, out = self.of("close", request=n)
        rows = m.leaves()
        if cancelled:
            assert code == 2
        elif any(m.state(x, self.root) not in ("ok", "note") for x in rows.values()) and m.end != "closed":
            assert code == 1 and "NOT CLOSED" in out
        else:
            m_end, m.end = m.end, ""
            bad = [x for x in rows.values() if m.state(x, self.root) not in ("ok", "note")]
            fails = [x for x in rows.values() if x[0] == "ok" and not (self.root / x[1]).read_text()] if not bad else []
            for x in fails:
                x[0] = "fail"
            assert code == (1 if bad or fails else 0), out
            m.end = "closed" if not bad and not fails else m_end if not fails else ""

    def start(self):
        r, text, live = self.r, self.message(), [m for m in self.open.values() if not m.end]
        verb = r.choice(["start", "new"])
        code, out = self.of(verb, "--no-loop", text=text)
        if live and verb == "start":
            assert code == (0 if len(live) == 1 else 3) and ("nothing was replaced" in out or code), out
            return
        assert code == 0, out
        n = int(os.environ["OF_REQUEST"].split("@")[0])
        if n in self.open:
            assert self.open[n].end, "an open request was replaced"
            self.old.append(self.open[n])
        self.open[n] = Model(text + "\n")
        self.logs.pop(self.home(n), None)

    def home(self, n):
        return self.root / ".orderfield" / (f"requests/{n}" if n > 1 else "")

    def look(self):
        """The rules, after each command."""
        texts = [p.read_text() for p in (self.root / ".orderfield").rglob("ORDER.md")]
        for m in [*self.open.values(), *self.old]:
            assert m.text in texts, "the words of the user are not there"
        for n, m in self.open.items():
            log = (self.home(n) / "log.jsonl").read_bytes()
            assert log.startswith(self.logs.get(self.home(n), b"")), "the log lost an event"
            self.logs[self.home(n)] = log
            story = self.story[:]
            code, out = self.of("status", str(n), "--json")
            self.story = story
            j = json.loads(out[out.index("{"):])
            got = {x["name"]: x["state"] for x in j["lines"]}
            want = {name(k): m.state(x, self.root) for k, x in m.leaves().items()}
            texts = {x["name"]: x["text"] for x in j["lines"]}
            assert all(m.parts[a][b - 1][4] in " ".join(texts[name((a, b))].split()) for a, b in m.leaves() if b), "a requirement has other words"
            assert got == want, f"request {n}: {({k: (got.get(k), want.get(k)) for k in got.keys() | want.keys() if got.get(k) != want.get(k)})} (of, model)"
            assert (j["closed"], j["abandoned"]) == (bool(m.end), "no" if m.end == "cancelled" else None), f"request {n}: {j['closed']}, {j['abandoned']}, {m.end}"


def walk(seed, steps=60):
    with tempfile.TemporaryDirectory() as t:
        here, env, root = os.getcwd(), dict(os.environ), Path(t).resolve() / "p"
        root.mkdir()
        os.environ.clear()
        os.environ.update(ENV, HOME=t, USERPROFILE=t)
        os.chdir(root)
        w = Walk(seed, root)
        try:
            for _ in range(steps):
                w.step()
                w.look()
        except Exception as e:
            raise AssertionError(f"seed {seed}: {type(e).__name__} {e}\n" + "\n".join(w.story[-25:])) from e
        finally:
            os.chdir(here)
            os.environ.clear()
            os.environ.update(env)


CHILD = """#!{py}
import fcntl, json, os, subprocess, sys, time
sys.stdin.read()
name = os.environ["OF_CHILD"]
held = open("held-" + name[0], "a")
try:
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)  # the system releases it when this process ends
except OSError:
    open("OVERLAP", "a").write(name + " ")
tool = subprocess.Popen(["sleep", f"50.{{os.getpid()}}"], start_new_session=True)
open("pids", "a").write(f"{{name}} {{os.getpid()}} {{tool.pid}}\\n")
print(json.dumps(dict(type="assistant", message=dict(content=[dict(type="tool_use", name="Write", input={{}})]))), flush=True)
launcher = os.getppid()
while os.getppid() == launcher and f'"{{tool.pid}}"' not in open(f".orderfield/live/{{name}}.json").read():
    time.sleep(.1)  # after this, a tool that stays is a defect of `of`
time.sleep(int(name[1:]) % 5 * .3)
open(name[0] + ".py", "w").write(name)
print(json.dumps(dict(type="result", is_error=False, result="done", usage={{}})), flush=True)
"""


def storm(seed, rounds=6, width=5):
    """Commands at the same time on one request, and a signal for some of them. The seed gives the commands and not the times."""
    r = random.Random(seed)
    with tempfile.TemporaryDirectory() as t:
        root = Path(t).resolve() / "p"
        (root / "bin").mkdir(parents=True)
        fake = root / "bin/claude"
        fake.write_text(CHILD.format(py=sys.executable))
        fake.chmod(0o755)
        (root / "a").write_text("1")
        env = {**ENV, "HOME": t, "OF_HARNESS": "claude", "PATH": f"{root / 'bin'}:/usr/bin:/bin"}

        all_ = []

        def of(*a, text=""):
            p = subprocess.Popen([sys.executable, OF, *a], cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            p.stdin.write(text)
            p.stdin.close()
            p.stdin = None
            all_.append(p)
            return p

        def end(p):
            out = p.communicate(timeout=60)[0]
            return p.returncode, out

        def living():
            """{process: child} of the children and the tools that live. A number can belong to a new process, so the command must be ours."""
            rows = [x.split() for x in (root / "pids").read_text().splitlines()] if (root / "pids").exists() else []
            ours = {x: name for name, *both in rows for x in both}
            out = subprocess.run(["ps", "-axo", "pid=,stat=,command="], capture_output=True, text=True).stdout
            return {int(a): ours[a] for a, stat, what in (x.split(None, 2) for x in out.splitlines() if len(x.split(None, 2)) == 3)
                    if a in ours and stat[0] != "Z" and (str(fake) in what or any(what == f"sleep 50.{kid}" for _, kid, _ in rows))}

        def stored(child):
            """The processes that a launcher wrote before it was killed. Nobody knows the others."""
            try:
                return {int(x) for x in json.loads((root / f".orderfield/live/{child}.json").read_text()).get("known", {})}
            except (OSError, ValueError):
                return set()

        assert end(of("start", text="line one\nline two\nline three\n"))[0] == 0
        log, before, n, sure, maybe, dead, story = root / ".orderfield/log.jsonl", b"", 0, [], [], {}, []
        try:
            for _ in range(rounds):
                live = []
                for _ in range(width):
                    n += 1
                    word, line = f"w{n}x", f"L{r.choice([1, 2, 3])}"
                    a, text = r.choice([
                        (("amend", *r.choice([(), ("--changes", line)])), f"{word}\n"), (("need", line, word), ""), (("prove", "L1-L3", "test -s a"), ""),
                        (("prove", "L1-L3", "sleep .4; test -s a"), ""), (("close",), ""), (("note", "L2", word, "--gap"), ""), (("keep", word), ""),
                        (("close", "--abandon", "no"), ""), (("resume",), ""), *[((
                            "run", f"{r.choice('bc')}{n}", line, word, "--files", "FILE", "--check", "test -s a"), "")] * 5])
                    a = tuple(f"{a[1][0]}.py" if x == "FILE" else x for x in a)
                    live.append((of(*a, text=text), a, word, r.choice([None, None, None, signal.SIGTERM, signal.SIGKILL])))
                    time.sleep(r.random() * .2)
                for p, _, _, sig in live:
                    if sig:
                        time.sleep(r.random() * .3)
                        p.send_signal(sig)
                for p, a, word, sig in live:
                    code, out = end(p)
                    story.append(f"of {' '.join(a)}  signal {sig and sig.name} -> {code}")
                    assert "Traceback" not in out and code in (0, 1, 2, 3, 130, -signal.SIGTERM, -signal.SIGKILL) and (sig or code in (0, 1, 2, 3)), f"{a} {code}\n{out}"
                    if code == -signal.SIGKILL and a[0] == "run":
                        dead[a[1]] = stored(a[1])
                    if a[0] in ("amend", "need"):
                        (maybe if code else sure).append(word)
                assert not (root / "OVERLAP").exists(), "two children had one file"
                for c in core.Field(root / ".orderfield").children():
                    assert c["state"] != "running", f"{c['name']} runs and its command ended"
                    if c["state"] == "lost":
                        end(of("stop", c["name"]))
                for _ in range(100):
                    if not (stay := [x for x, child in living().items() if child not in dead or x in dead[child]]):
                        break
                    time.sleep(.1)
                assert not stay, f"processes of children stay: {stay}"
                assert end(of("resume"))[0] == 0
                now = log.read_bytes()
                assert now.startswith(before.rstrip(b"\n")), "the log lost an event"
                before = now
                laws(root, now)
                every = [e.get("msg", "") + " ".join(e.get("needs", [])) for e in core.Field(root / ".orderfield").events()]
                for x in sure:
                    assert sum(x in e.split() for e in every) == 1, f"{x} was accepted, and it is not there one time"
                for x in maybe:
                    assert sum(x in e.split() for e in every) <= 1, f"{x} is there two times"
        except (AssertionError, subprocess.TimeoutExpired) as e:
            raise AssertionError(f"storm {seed}: {e}\n" + "\n".join(story[-3 * width:])) from e
        finally:
            for p in all_:
                if p.poll() is None:
                    p.kill()
                    p.communicate()
                p.stdout.close()
            for x in living():
                with contextlib.suppress(OSError):
                    os.kill(x, signal.SIGKILL)


def laws(root, data):
    """What must be true of the log at each event."""
    f, seen, cancelled = core.Field(root / ".orderfield"), [], False
    for raw in data.split(b"\n"):
        with contextlib.suppress(ValueError):
            e = json.loads(raw)
            if e["k"] == "closed" and "why" not in e:
                f.seen = seen
                now, _ = f.state()
                left = [core.label(i) for i in f.lines() if not (now.get(i, {}).get("ok") or now.get(i, {}).get("k") == "note")]
                assert not left, f"closed, and {left} had no proof"
            assert not cancelled or e["k"] in ("amend", "join", "chat") or e["k"] == "closed" and "why" in e, f"{e} came after the user cancelled the request"
            cancelled = e["k"] == "closed" and (cancelled or "why" in e) or cancelled and e["k"] != "amend"
            seen = [*seen, e]
    f.seen = None
    assert f.order.read_text() == f.text(), "ORDER.md is not the text of the log"


@unittest.skipIf(os.name == "nt", "POSIX shell")
class Random(unittest.TestCase):
    def test_walks(self):
        for seed in range(1, 13):
            walk(seed)

    def test_more_walks(self):
        for seed in range(101, 113):
            walk(seed)

    def test_a_storm(self):
        storm(1)

    def test_another_storm(self):
        storm(2)


if __name__ == "__main__":
    first, many = int(sys.argv[1]), int((sys.argv[2:] or [1])[0])
    bad = done = 0
    for s in range(first, first + many):
        for what in (walk, storm) if s % 20 == 0 else (walk,):
            try:
                what(s)
            except AssertionError as e:
                bad += 1
                print(e, flush=True)
        done += 1
        if bad > 5:
            break
    print(f"{done} seeds, {bad} bad")
    sys.exit(bad > 0)
