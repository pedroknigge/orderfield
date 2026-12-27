"""What each earlier session on this field found, from the records that each harness keeps on this machine.

An agent that is cut writes no notes. So `of resume` reads the sessions itself, for all harnesses, and stores a
copy in .orderfield/trail/. It costs no tokens until an agent reads it.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from direct import core as of

CHILD = ("Lines with >> are yours", "You did not write this project.")  # the prompts of `of run` and `of loop`
BEFORE = 120  # seconds before the start of the field
KEEP = 8  # sessions
FILES = {"write", "edit", "multiedit", "notebookedit", "search_replace", "create_file", "write_to_file", "replace_file_content", "write_file", "edit_file"}
NAME = {"user": "USER", "think": "THOUGHT", "say": "SAID", "run": "RAN", "out": "RESULT", "file": "WROTE"}


def when(v) -> float:
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e11 else float(v)
    with contextlib.suppress(ValueError, AttributeError):
        return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
    return 0.0


def tool(name: str, data) -> tuple[str, str] | None:
    if isinstance(data, str):
        with contextlib.suppress(ValueError):
            data = json.loads(data)
    if isinstance(data, str):  # the patch of Codex, or its script
        files = re.findall(r"\*\*\* (?:Add|Update) File: (.+?)(?:\\n|\n)", data)
        return ("file", "\n".join(files)) if files else ("run", data[:300])
    if not isinstance(data, dict):
        return None
    path = next((str(data[k]) for k in ("file_path", "path", "filePath", "target_file", "TargetFile", "notebook_path") if data.get(k)), "")
    if name.lower() in FILES and path:
        return "file", path
    cmd = data.get("command") or data.get("cmd") or data.get("CommandLine")
    return ("run", " ".join(cmd) if isinstance(cmd, list) else str(cmd)[:300]) if cmd else None


def short(v) -> str:
    """The start and the end of a tool result. An image or a structure gives nothing."""
    if isinstance(v, list):
        v = "\n".join(b.get("text") or "" for b in v if isinstance(b, dict))
    v = v.strip() if isinstance(v, str) else ""
    return v if len(v) <= 600 else f"{v[:300]}\n…\n{v[-300:]}"


def blocks(content, kind: str):
    for b in [{"type": "text", "text": content}] if isinstance(content, str) else content or []:
        if b.get("type") in ("text", "input_text", "output_text"):
            yield kind, b.get("text", "")
        elif b.get("type") == "thinking":
            yield "think", b.get("thinking", "")
        elif b.get("type") == "tool_result":
            yield "out", short(b.get("content"))
        elif b.get("type") == "tool_use" and (x := tool(b.get("name", ""), b.get("input"))):
            yield x


def rows(path: Path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            with contextlib.suppress(ValueError):
                j = json.loads(line)
                if isinstance(j, dict):
                    yield j


def claude(path: Path):
    for j in rows(path):
        if j.get("type") in ("user", "assistant") and not j.get("isMeta") and not j.get("isSidechain"):
            for x in blocks((j.get("message") or {}).get("content"), "say" if j["type"] == "assistant" else "user"):
                yield when(j.get("timestamp")), *x


def codex(path: Path):
    for j in rows(path):
        p, t = j.get("payload") or {}, when(j.get("timestamp"))
        if j.get("type") != "response_item":
            continue
        if p.get("type") == "message" and p.get("role") in ("user", "assistant"):
            for x in blocks(p.get("content"), "say" if p["role"] == "assistant" else "user"):
                yield t, *x
        elif p.get("type") == "reasoning":
            yield t, "think", "\n".join(s.get("text", "") for s in p.get("summary") or [])
        elif p.get("type") in ("custom_tool_call", "function_call") and (x := tool(p.get("name", ""), p.get("input") or p.get("arguments"))):
            yield t, *x
        elif str(p.get("type")).endswith("_call_output"):
            yield t, "out", short(p.get("output"))


def grok(path: Path):
    t = path.stat().st_mtime  # the lines have no time
    for j in rows(path / "chat_history.jsonl"):
        kind = j.get("type")
        if kind == "user" and not j.get("synthetic_reason"):
            for k, s in blocks(j.get("content"), "user"):
                yield t, k, s
        elif kind == "reasoning":
            yield t, "think", "\n".join(s.get("text", "") for s in j.get("summary") or [])
        elif kind == "tool_result":
            yield t, "out", short(j.get("content"))
        elif kind == "assistant":
            yield t, "say", j.get("content") or ""
            for c in j.get("tool_calls") or []:
                if x := tool(c.get("name", ""), c.get("arguments")):
                    yield t, *x


def agy(path: Path):
    for j in rows(path):
        t = when(j.get("created_at"))
        if j.get("source") == "USER_EXPLICIT":
            yield t, "user", j.get("content") or ""
        elif j.get("source") == "MODEL":
            yield t, "think", j.get("thinking") or ""
            if j.get("type") == "PLANNER_RESPONSE":
                yield t, "say", j.get("content") or ""
            else:
                yield t, "out", short(j.get("content"))
            for c in j.get("tool_calls") or []:
                if x := tool(c.get("name", ""), c.get("args") or c.get("arguments")):
                    yield t, *x


def opencode(db: Path, sid: str):
    with contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=2)) as c:
        for t, d in c.execute("select time_created, data from session_message where session_id=? and type='user'", (sid,)):
            yield when(t), "user", json.loads(d).get("text", "")
        cols = ("time_created", "type", "case when type='tool' then '' else json_extract(data,'$.text') end", "json_extract(data,'$.name')",
                "case when type='tool' then json_extract(data,'$.state.input') end", "json_extract(data,'$.state.content[0].text')")
        for t, kind, text, name, data, result in c.execute(f"select {','.join(cols)} from session_part where session_id=? order by time_created", (sid,)):
            if kind == "tool":
                if x := tool(name or "", data or ""):
                    yield when(t), *x
                yield when(t) + 0.001, "out", short(result)
            else:
                yield when(t), "think" if kind == "reasoning" else "say", text or ""


def found(f: of.Field, since: float):
    """(harness, session id, reader). By id for the sessions that used `of`, and by directory for all others."""
    home, root = Path.home(), f.root
    known: dict[str, set[str]] = {}
    bases: dict[str, set[Path]] = {"claude": {home / ".claude", Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")},
                                   "codex": {home / ".codex", Path(os.environ.get("CODEX_HOME") or home / ".codex")}}
    for e in f.events():
        if e.get("sid"):
            known.setdefault("", set()).add(e["sid"])
        if e.get("base"):
            bases.setdefault(e["h"], set()).add(Path(e["base"]))
    ids = known.get("", set())
    dirs = [d for d in (root, *root.parents) if d != home and d not in home.parents]  # a session can start above the field
    new = lambda p: p.stat().st_mtime >= since  # noqa: E731
    for b in bases["claude"]:
        slugs = {re.sub(r"[^A-Za-z0-9]", "-", str(d)) for d in dirs}
        for p in b.glob("projects/*/*.jsonl"):
            if p.stem in ids or (p.parent.name in slugs and new(p)):
                yield "claude", p.stem, (claude, p)
    for b in bases["codex"]:
        for p in b.glob("sessions/*/*/*/*.jsonl"):
            if new(p) and (any(p.stem.endswith(i) for i in ids) or (next(rows(p), {}).get("payload") or {}).get("cwd") in map(str, dirs)):
                yield "codex", p.stem[-36:], (codex, p)
    for d in dirs:
        for p in (home / ".grok/sessions" / quote(str(d), safe="")).glob("*/chat_history.jsonl"):
            if new(p):
                yield "grok", p.parent.name, (grok, p.parent)
    past = home / ".gemini/antigravity-cli"
    if (past / "history.jsonl").exists() and new(past / "history.jsonl"):
        for i in dict.fromkeys(j.get("conversationId") for j in rows(past / "history.jsonl") if j.get("workspace") in map(str, dirs)):
            p = past / f"brain/{i}/.system_generated/logs/transcript.jsonl"
            if i and p.exists() and new(p):
                yield "agy", i, (agy, p)
    db = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share") / "opencode/opencode.db"
    if db.exists():
        with contextlib.suppress(sqlite3.Error), contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=2)) as c:
            for sid, d in c.execute("select id, directory from session_v2 where time_updated >= ?", (since * 1000,)).fetchall():
                if sid in ids or d in map(str, dirs):
                    yield "opencode", sid, (opencode, db, sid)


def clean(text: str) -> str:
    m = re.search(r"<(user_query|USER_REQUEST)>(.*?)</\1>", text, re.S)
    return (m[2] if m else re.sub(r"<(system-reminder|ide_\w+)>.*?</\1>", "", text, flags=re.S)).strip()


def sessions(f: of.Field, since: float | None = None) -> list[dict]:
    from direct.redact import redact_text
    events = f.events()
    if since is None:
        since = (events[0]["t"] if events else time.time()) - BEFORE
    ids, out = {e.get("sid") for e in events}, []
    for name, sid, (reader, *args) in found(f, since):
        with contextlib.suppress(OSError, sqlite3.Error, ValueError, TypeError, AttributeError, KeyError):
            items = [(t, k, clean(s) if k == "user" else s.strip()) for t, k, s in reader(*args) if t >= since and s and s.strip()]
            items = sorted((x for x in items if x[2] and not (x[1] == "user" and x[2].startswith(("<", "# AGENTS")))), key=lambda x: x[0])
            text = "\n".join(s for _, _, s in items)
            if not items or any(c in text[:20000] for c in CHILD) or (sid not in ids and str(f.root) not in text and args[0] and not here(f, args[0], name)):
                continue
            out.append({"h": name, "sid": sid, "t0": items[0][0], "t1": items[-1][0], "items": [(t, k, redact_text(s)) for t, k, s in items]})
    return sorted(out, key=lambda s: s["t1"])[-KEEP:]


def here(f: of.Field, path: Path, name: str) -> bool:
    """The session started in the root of the field, and not only above it."""
    if name == "claude":
        return path.parent.name == re.sub(r"[^A-Za-z0-9]", "-", str(f.root))
    if name == "grok":
        return path.parent.name == quote(str(f.root), safe="")
    if name == "codex":
        return (next(rows(path), {}).get("payload") or {}).get("cwd") == str(f.root)
    return False


def chat(f: of.Field) -> int:
    """Keep the talk of this session before the request, because "do it" can mean a plan from that talk."""
    from direct.harness import detect
    old = [p.stat().st_mtime for p in f.home.glob("done/*/log.jsonl")]  # an earlier request has its own talk
    me, name, now = of.session()[1], detect(), time.time()
    rows_ = [s for s in sessions(f, max(old, default=1.0)) if s["sid"] == me or (not me and s["h"] == name and now - s["t1"] < BEFORE)]
    if not rows_:
        return 0
    order = " ".join(f.order.read_text(encoding="utf-8").split())
    talk = [(t, k, x) for t, k, x in rows_[-1]["items"] if k in ("user", "say") and t < now]
    last = next((n for n in range(len(talk) - 1, -1, -1) if talk[n][1] == "user" and (order in " ".join(talk[n][2].split()) or " ".join(talk[n][2].split()) in order)), len(talk))
    talk = talk[:last]
    if not any(k == "user" for _, k, _ in talk):
        return 0
    path = f.home / "sources/chat.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n\n".join(f"{NAME[k]}: {x}" for _, k, x in talk) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return len(talk)


def store(f: of.Field, s: dict) -> Path:
    d = f.home / "trail"
    d.mkdir(exist_ok=True)
    path = d / f"{s['h']}-{s['sid']}.md"
    body = "\n\n".join(f"[{time.strftime('%d %b %H:%M', time.localtime(t))}] {NAME[k]}: {x}" for t, k, x in s["items"])
    if not path.exists() or path.stat().st_size < len(body.encode()):  # the harness can delete or compact its own copy
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(fd, "w", encoding="utf-8") as out:
            out.write(body + "\n")
    return path


def ago(t: float) -> str:
    n = max(0, int(time.time() - t))
    return f"{n}s" if n < 120 else f"{n // 60} min" if n < 7200 else f"{n // 3600} h" if n < 172800 else f"{n // 86400} days"


def tell(f: of.Field) -> None:
    """For the agent that continues: who worked here, what the user said, what was concluded, which files changed."""
    all_, me = sessions(f), of.session()[1]
    paths = {s["sid"]: store(f, s) for s in all_}
    past = [s for s in all_ if s["sid"] != me]
    old = [p for p in sorted((f.home / "trail").glob("*.md")) if p not in paths.values() and not p.stem.endswith(me or "-")]
    if old:
        print("\nrecords of older sessions: " + ", ".join(str(p.relative_to(f.root)) for p in old))
    if not past:
        return
    order = " ".join(f.order.read_text(encoding="utf-8").split())
    print(f"\nearlier sessions on this work: {len(past)}. Do not repeat what they found; search their records first.")
    files: dict[str, None] = {}
    for n, s in enumerate(past):
        last = n >= len(past) - 2
        print(f"- {s['h']} {s['sid'][:12]}, last sign {ago(s['t1'])} ago: {paths[s['sid']].relative_to(f.root)}")
        said = [x for _, k, x in s["items"] if k == "user" and " ".join(x.split())[:200] not in order]
        for x in said[-3:]:
            print(f"  the user said there, and the order does not have it: {' '.join(x.split())[:300]}")
        for k, count, size in (("say", 1, 700), ("think", 2, 500)) if last else ():
            for x in [x for _, kind, x in s["items"] if kind == k][-count:]:
                print(f"  {NAME[k].lower()}: {' '.join(x.split())[-size:]}")
        for _, k, x in s["items"]:
            for p in x.split("\n") if k == "file" else ():
                p = p.replace(str(f.root) + "/", "")
                files.pop(p, None)
                files[p] = None
    if files:
        print("files that they wrote, latest last: " + ", ".join(list(files)[-30:]))
    if busy := [s for s in past if time.time() - s["t1"] < 180]:
        print(f"NOTE: {', '.join(s['h'] + ' ' + s['sid'][:12] for s in busy)} was active in the last 3 minutes. If it still works, do not change its files.")
