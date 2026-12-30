"""Who can work now: the model of this session, the quota of each harness, and the limit of children.

The default is this harness and this model, with no question. Only a low quota starts a proposal,
and the user selects from it. A value that is not known never blocks.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from direct.harness import HARNESS, detect

LOW = 85  # percent used: a swarm can need the rest
ORCA = {"claude": "claude", "codex": "codex", "grok": "grok", "agy": "antigravity", "opencode": "opencodeGo"}
TAIL = 2_000_000  # bytes of a transcript


def limit() -> int:
    """Children at the same time: one for each 4 GB of memory of the machine, from 2 to 16."""
    if (n := os.environ.get("OF_MAX_CHILDREN", "")).isdigit() and int(n):
        return int(n)
    try:
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (AttributeError, ValueError, OSError):  # Windows
        total = 16
    return max(2, min(16, round(total) // 4))


def transcript(root: Path, pattern: str) -> str:
    path = next(iter(root.glob(pattern)), None)
    if not path:
        return ""
    with open(path, "rb") as f:
        f.seek(max(0, path.stat().st_size - TAIL))
        return f.read().decode("utf-8", "replace")


def current(name: str) -> tuple[str, str]:
    """(model, effort) of the session that runs this command. Empty: the harness uses the default of the user."""
    import sqlite3
    home, env = Path.home(), os.environ
    with contextlib.suppress(OSError, ValueError, TypeError, sqlite3.Error):
        if name == "claude" and (sid := env.get("CLAUDE_CODE_SESSION_ID")):
            text = transcript(Path(env.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "projects", f"*/{sid}.jsonl")
            found = re.findall(r'"model":"(claude-[^"]+)"', text)
            return (found[-1] if found else ""), env.get("CLAUDE_EFFORT", "")
        if name == "codex" and (sid := env.get("CODEX_THREAD_ID")):
            text = transcript(Path(env.get("CODEX_HOME") or home / ".codex") / "sessions", f"*/*/*/*{sid}.jsonl")
            for line in reversed(text.split("\n")):
                if '"turn_context"' in line:
                    data = json.loads(line)["payload"]
                    return data.get("model") or "", data.get("effort") or ""
        if name == "opencode" and (sid := env.get("OPENCODE_SESSION_ID")):
            db = Path(env.get("XDG_DATA_HOME") or home / ".local/share") / "opencode/opencode.db"
            with contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=2)) as c:
                m = json.loads(c.execute("select model from session_v2 where id=?", (sid,)).fetchone()[0])
            effort = m.get("variant") or ""
            return f"{m['providerID']}/{m['id']}", "" if effort == "default" else effort
    return "", ""


def quotas() -> dict[str, tuple[float, float]]:
    """{harness: (percent used, time of reset)} for the window with the least left. Orca measures it; no Orca, no data."""
    out = {}
    if exe := shutil.which("orca"):
        with contextlib.suppress(OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
            r = subprocess.run([exe, "account", "list", "--json"], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
            data = json.loads(r.stdout)
            limits = (data.get("result") or data).get("rateLimits") or {}
            for name, key in ORCA.items():
                with contextlib.suppress(TypeError, ValueError, AttributeError):  # an unknown form of the numbers is an unknown quota
                    rows = [w for k in ("session", "weekly", "monthly") if isinstance(w := (limits.get(key) or {}).get(k), dict)]
                    rows = [(float(w["usedPercent"]), (w.get("resetsAt") or 0) / 1000) for w in rows if w.get("usedPercent") is not None]
                    rows = [(used, reset) for used, reset in rows if not reset or reset > time.time()]
                    if rows:
                        out[name] = max(rows)
    return out


def quota(name: str, model: str = "") -> tuple[float, float] | None:
    if name == "opencode" and model and not model.startswith("opencode-go/"):
        return None  # Orca knows only the plan of this provider
    return quotas().get(name)


def left(q: tuple[float, float] | None) -> str:
    if not q:
        return "quota unknown"
    return f"{max(0, 100 - q[0]):.0f}% left" + (time.strftime(", resets %a %H:%M", time.localtime(q[1])) if q[1] else "")


def models(name: str) -> list[str]:
    """Some models for the user to select from. The default is first if the harness tells it."""
    if name == "claude":
        return ["sonnet", "opus", "haiku", "fable"]
    if name == "opencode":
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            path = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "opencode/model.json"
            recent = [f"{m['providerID']}/{m['modelID']}" for m in json.loads(path.read_text(encoding="utf-8"))["recent"]]
            return recent[:5]
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
        text = ask(HARNESS[name].binary, name == "codex")
        if name == "codex":
            rows = next((j["result"]["data"] for j in map(json.loads, text.splitlines()) if j.get("id") == 2), [])
            rows = [(not m.get("isDefault"), m["id"]) for m in rows if not m.get("hidden")]
        elif name == "grok":
            rows = [(not m[2], m[1]) for m in re.finditer(r"(?m)^\s+[*-]\s+([\w./:-]+)(\s+\(default\))?\s*$", text) if m[1] != "default"]
        else:
            rows = [(False, m) for m in re.findall(r"(?m)^([\w./:-]+)\t", text)]
        return [m for _, m in sorted(rows, key=lambda r: r[0])[:5]]
    return []


def ask(binary: str, server: bool) -> str:
    """The list of models that a harness prints. Codex gives it only in its server protocol, and has no end of input."""
    calls = ({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "orderfield", "version": "2"}, "capabilities": {}}},
             {"method": "initialized", "params": {}}, {"id": 2, "method": "model/list", "params": {"limit": 100, "includeHidden": False}})
    p = subprocess.Popen([shutil.which(binary) or binary, "app-server" if server else "models"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", start_new_session=os.name == "posix")
    limit_, out = threading.Timer(10, kill, (p,)), []
    limit_.start()
    try:
        if server:
            p.stdin.write("".join(json.dumps(c) + "\n" for c in calls))
            p.stdin.flush()
        else:
            p.stdin.close()
        for line in p.stdout:
            out.append(re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line))
            if server and '"id":2' in line.replace(" ", ""):
                break
    finally:
        limit_.cancel()
        kill(p)
        p.wait()
    return "".join(out)


def kill(p: subprocess.Popen) -> None:
    with contextlib.suppress(OSError):
        os.killpg(p.pid, signal.SIGKILL) if os.name == "posix" else p.kill()


def refuse(name: str, model: str, chosen: bool) -> str:
    """Why a child must not start on this harness, or nothing. `chosen`: the user selected the harness."""
    q = quota(name, model)
    if q and q[0] >= 100:
        return f"{name} has no quota ({left(q)}). `of team` prints the other harnesses for the user"
    if q and q[0] >= LOW and not chosen:
        return f"{name} has a low quota ({left(q)}). `of team` prints the question for the user"
    return ""


def team(o) -> None:
    name, known = detect(), quotas()
    model, effort = current(name)
    here = quota(name, model)
    print(f"children  at most {limit()} at the same time (memory of this machine); `of run` holds the others")
    print(f"here      {name or 'no harness'} {' '.join(filter(None, (model or 'default model', effort)))}: {left(here)}")
    if name and not o.all and not (here and here[0] >= LOW):
        return print("next      start the children here; do not ask the user")
    others = [n for n, h in HARNESS.items() if n != name and shutil.which(h.binary) and known.get(n, (0, 0))[0] < LOW]
    others.sort(key=lambda n: known.get(n, (LOW, 0))[0])
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(5) as x:
        mine, *lists = x.map(lambda n: models(n) if n else [], [name, *others])
    offer = name and not (here and here[0] >= 100)
    if not others and not (offer and o.all):
        return print("next      no other harness has quota; do the work yourself, or wait")
    print("\nASK THE USER one question before you start a child: which harness and which model?")
    if offer:
        print(f"  {name:<9} {left(here):<28} --with {name} --model {' | '.join(mine) or '(its default)'}")
    for n, list_ in zip(others, lists):
        print(f"  {n:<9} {left(known.get(n)):<28} --with {n} --model {' | '.join(list_) or '(its default)'}")
    print("Without --model, a harness uses its default. Use the answer for all children of this request.\n"
          "Another harness uses a different account of the user. If the user does not answer, start no child: do the work yourself.")
    if others:
        print("For an independent review, the user can pick another harness: of loop --with HARNESS, or of loop --plan --with HARNESS.")


def register(verb) -> None:
    a = verb("team", team, "print the model, the quota and the limit of children; if the quota is low, the choices for the user")
    a.add_argument("--all", action="store_true", help="print the choices also when the quota is good")
