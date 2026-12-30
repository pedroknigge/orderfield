"""What each earlier session on this field found, from the records that each harness keeps on this machine.

An agent that is cut writes no notes. So `of resume` reads the sessions itself, for all harnesses, and stores a
copy in .orderfield/trail/. It costs no tokens until an agent reads it.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from direct import core as of
from direct.redact import redact_text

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
        return ("file", "\n".join(files)) if files else ("run", data[:4000])
    if not isinstance(data, dict):
        return None
    path = next((str(data[k]) for k in ("file_path", "path", "filePath", "target_file", "TargetFile", "notebook_path") if data.get(k)), "")
    if name.lower() in FILES and path:
        return "file", path
    cmd = data.get("command") or data.get("cmd") or data.get("CommandLine")
    return ("run", " ".join(cmd) if isinstance(cmd, list) else str(cmd)[:4000]) if cmd else None


def short(v) -> str:
    """A tool result, or the parts of it that cut() needs. An image or a structure gives nothing."""
    if isinstance(v, list):
        v = "\n".join(b.get("text") or "" for b in v if isinstance(b, dict))
    v = v.strip() if isinstance(v, str) else ""
    if "PRIVATE KEY" in v:
        v = redact_text(v, personal=False)
    return v if len(v) <= 6000 else v[:2000] + v[-4000:]


def cut(kind: str, x: str) -> str:
    """The text for a copy. A cut can remove the name of a secret and leave its value, so the redaction comes first."""
    if kind == "run":
        return redact_text(x[:4000], personal=False)[:300]
    if kind != "out" or len(x) <= 600:
        return redact_text(x, personal=False)
    return f"{redact_text(x[:2000], personal=False)[:300]}\n…\n{redact_text(x[-4000:], personal=False)[-300:]}"


def blocks(content, kind: str):
    for b in [{"type": "text", "text": content}] if isinstance(content, str) else content or []:
        if not isinstance(b, dict):
            continue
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


def fresh(path: Path, since: float) -> bool:
    with contextlib.suppress(OSError):  # the harness can delete a record at any time
        return path.stat().st_mtime >= since
    return False


INDEX = ".index.json"
HEAD_BYTES = 4096
FAIL_OUT = re.compile(r"traceback|error|failed|exit [1-9]|assert|exception|not found|denied", re.I)


def cwd(path: Path) -> str | None:
    """The directory where the session started."""
    with contextlib.suppress(OSError):
        for j in rows(path):
            p = j.get("payload")
            if d := j.get("cwd") or (p.get("cwd") if isinstance(p, dict) else None):
                return d
    return None


def _cached_cwd(path: Path, idx: dict) -> str | None:
    entry = idx.get(str(path))
    if isinstance(entry, dict) and "cwd" in entry:
        with contextlib.suppress(OSError):
            st = path.stat()
            if (not st.st_ino or entry.get("ino") == st.st_ino) and entry.get("size") == st.st_size and entry.get("mtime_ns") == st.st_mtime_ns:
                return entry["cwd"]
    return cwd(path)


def _extract_row(name: str, j: dict, fallback_t: float):
    if name == "claude":
        if j.get("type") in ("user", "assistant") and not j.get("isMeta") and not j.get("isSidechain"):
            for x in blocks((j.get("message") or {}).get("content"), "say" if j["type"] == "assistant" else "user"):
                yield when(j.get("timestamp")), *x
    elif name == "codex":
        p, t = j.get("payload") or {}, when(j.get("timestamp"))
        if j.get("type") != "response_item":
            return
        if p.get("type") == "message" and p.get("role") in ("user", "assistant"):
            for x in blocks(p.get("content"), "say" if p["role"] == "assistant" else "user"):
                yield t, *x
        elif p.get("type") == "reasoning":
            yield t, "think", "\n".join(s.get("text", "") for s in p.get("summary") or [])
        elif p.get("type") in ("custom_tool_call", "function_call") and (x := tool(p.get("name", ""), p.get("input") or p.get("arguments"))):
            yield t, *x
        elif str(p.get("type")).endswith("_call_output"):
            yield t, "out", short(p.get("output"))
    elif name == "grok":
        kind = j.get("type")
        if kind == "user" and not j.get("synthetic_reason"):
            for k, s in blocks(j.get("content"), "user"):
                yield fallback_t, k, s
        elif kind == "reasoning":
            yield fallback_t, "think", "\n".join(s.get("text", "") for s in j.get("summary") or [])
        elif kind == "tool_result":
            yield fallback_t, "out", short(j.get("content"))
        elif kind == "assistant":
            yield fallback_t, "say", j.get("content") or ""
            for c in j.get("tool_calls") or []:
                if x := tool(c.get("name", ""), c.get("arguments")):
                    yield fallback_t, *x
    elif name == "agy":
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


def _norm_item(k: str, s: str) -> tuple[str, str] | None:
    s = s.encode("utf-8", "replace").decode()
    if not s or not s.strip():
        return None
    s = clean(s) if k == "user" else s.strip()
    if not s or (k == "user" and MACHINE.match(s)):
        return None
    return k, cut(k, s)


def _load_index(f: of.Field) -> dict:
    with contextlib.suppress(OSError, ValueError, TypeError):
        data = json.loads((f.home / "trail" / INDEX).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    return {}


def _save_index(f: of.Field, idx: dict) -> None:
    if not idx or not f.home.exists():
        return
    with contextlib.suppress(OSError):
        d = f.home / "trail"
        d.mkdir(exist_ok=True)
        path = d / INDEX
        tmp = d / f".index.{os.getpid()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(fd, "w", encoding="utf-8") as out:
            out.write(json.dumps(idx, ensure_ascii=False, separators=(",", ":")))
        os.replace(tmp, path)


def _read_jsonl(name: str, path: Path, idx: dict) -> tuple[list[tuple[float, str, str]], bool]:
    target = path / "chat_history.jsonl" if name == "grok" else path
    fallback_t = path.stat().st_mtime if name == "grok" else 0.0
    st = target.stat()
    key = str(target)
    entry = idx.get(key)
    same = isinstance(entry, dict) and (not st.st_ino or entry.get("ino") == st.st_ino) and isinstance(entry.get("items"), list)
    if same and entry.get("size") == st.st_size and entry.get("mtime_ns") == st.st_mtime_ns:
        return [(float(t), k, s) for t, k, s in entry["items"]], False
    offset = int(entry.get("offset") or 0) if same else 0
    items: list[list] = [[float(t), k, s] for t, k, s in entry["items"]] if offset else []
    first_cwd = entry.get("cwd") if offset else None
    head_sha = entry.get("head") if offset else ""
    with open(target, "rb") as fh:
        if offset:
            head_len = min(HEAD_BYTES, offset)
            if st.st_size < offset or hashlib.sha256(fh.read(head_len)).hexdigest() != head_sha:
                offset, items, first_cwd, head_sha = 0, [], None, ""
        fh.seek(offset)
        chunk = fh.read(max(0, st.st_size - offset))
        last_nl = chunk.rfind(b"\n")
        complete = chunk[:last_nl + 1] if last_nl >= 0 else b""
        tail = chunk[last_nl + 1:] if last_nl >= 0 else chunk
        for raw in complete.split(b"\n"):
            if not raw.strip():
                continue
            with contextlib.suppress(ValueError):
                j = json.loads(raw.decode("utf-8", errors="replace"))
                if not isinstance(j, dict):
                    continue
                if first_cwd is None:
                    p = j.get("payload")
                    first_cwd = j.get("cwd") or (p.get("cwd") if isinstance(p, dict) else None)
                for t, k, s in _extract_row(name, j, fallback_t):
                    if norm := _norm_item(k, s):
                        items.append([t, norm[0], norm[1]])
        new_offset = offset + len(complete)
        if new_offset and (not head_sha or offset < HEAD_BYTES):
            fh.seek(0)
            head_sha = hashlib.sha256(fh.read(min(HEAD_BYTES, new_offset))).hexdigest()
    provisional: list[tuple[float, str, str]] = []
    if tail.strip():
        with contextlib.suppress(ValueError):
            j = json.loads(tail.decode("utf-8", errors="replace"))
            if isinstance(j, dict):
                for t, k, s in _extract_row(name, j, fallback_t):
                    if norm := _norm_item(k, s):
                        provisional.append((float(t), norm[0], norm[1]))
    # Hold size/mtime back when an unterminated tail exists so the next scan retries it.
    saved_size = new_offset if tail.strip() else st.st_size
    saved_mtime = 0 if tail.strip() else st.st_mtime_ns
    idx[key] = {"ino": st.st_ino, "size": saved_size, "mtime_ns": saved_mtime,
                "offset": new_offset, "head": head_sha, "cwd": first_cwd, "items": items}
    return [(float(t), k, s) for t, k, s in items] + provisional, True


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


def found(f: of.Field, since: float, only, idx: dict | None = None):
    """(harness, session id, source, started in the root of the field and not above it).

    By id for the sessions that used `of`, and by directory for all others.
    """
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
    new = lambda p: fresh(p, since)  # noqa: E731
    slug = lambda d: re.sub(r"[^A-Za-z0-9]", "-", str(d))  # noqa: E731
    idx = idx if idx is not None else {}
    for b in bases["claude"]:
        slugs = {slug(d) for d in dirs}
        for p in b.glob("projects/*/*.jsonl"):  # my-app and my_app have the same directory of records
            if only("claude", p.stem) and (p.stem in ids or (p.parent.name in slugs and new(p) and _cached_cwd(p, idx) in (None, *map(str, dirs)))):
                yield "claude", p.stem, (p,), p.parent.name == slug(root) and _cached_cwd(p, idx) in (None, str(root))
    for b in bases["codex"]:
        for p in b.glob("sessions/*/*/*/*.jsonl"):
            if only("codex", p.stem[-36:]) and new(p) and (any(p.stem.endswith(i) for i in ids) or _cached_cwd(p, idx) in map(str, dirs)):
                yield "codex", p.stem[-36:], (p,), _cached_cwd(p, idx) == str(root)
    for d in dirs:
        for p in (home / ".grok/sessions" / quote(str(d), safe="")).glob("*/chat_history.jsonl"):
            if only("grok", p.parent.name) and new(p):
                yield "grok", p.parent.name, (p.parent,), d == root
    past = home / ".gemini/antigravity-cli"
    if (past / "history.jsonl").exists() and new(past / "history.jsonl"):
        for i, d in {j.get("conversationId"): j.get("workspace") for j in rows(past / "history.jsonl") if j.get("workspace") in map(str, dirs)}.items():
            p = past / f"brain/{i}/.system_generated/logs/transcript.jsonl"
            if i and only("agy", i) and new(p):
                yield "agy", i, (p,), d == str(root)
    db = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share") / "opencode/opencode.db"
    if db.exists():
        with contextlib.suppress(sqlite3.Error), contextlib.closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=2)) as c:
            for sid, d in c.execute("select id, directory from session_v2 where time_updated >= ?", (since * 1000,)).fetchall():
                if only("opencode", sid) and (sid in ids or d in map(str, dirs)):
                    yield "opencode", sid, (opencode, db, sid), d == str(root)


# What a harness writes in the place of the user. A text such as `<Button> must be blue` is of the user.
MACHINE = re.compile(r"# AGENTS|<(?:task-notification|system-reminder|local-command-|command-|bash-|ci-monitor-event|environment_context|user_instructions|"
                     r"INSTRUCTIONS|permissions|turn_aborted|subagent_notification|skill|user_info|git_status|project_layout|collaboration_mode)")


def clean(text: str) -> str:
    m = re.search(r"<(user_query|USER_REQUEST|command-args)>(.*?)</\1>", text, re.S)
    return (m[2] if m else re.sub(r"<(system-reminder|ide_\w+)>.*?</\1>", "", text, flags=re.S)).strip()


def sessions(f: of.Field, since: float | None = None, only=lambda name, sid: True, kinds=tuple(NAME)) -> list[dict]:
    events = f.events()
    if since is None:
        since = (events[0]["t"] if events else time.time()) - BEFORE
    ids, out, idx, dirty = {e.get("sid") for e in events}, [], _load_index(f), False
    named = re.compile(re.escape(str(f.root)) + r"(?![\w-]|\.\w)")  # not /work/app-old for /work/app
    for name, sid, source, at_root in found(f, since, only, idx):
        with contextlib.suppress(OSError, sqlite3.Error, ValueError, TypeError, AttributeError, KeyError):
            if name == "opencode":
                reader, *args = source
                items = [(t, norm[0], norm[1]) for t, k, s in reader(*args) if t >= since and (norm := _norm_item(k, s))]
            else:
                all_items, changed = _read_jsonl(name, source[0], idx)
                dirty = dirty or changed
                items = [x for x in all_items if x[0] >= since]
            items.sort(key=lambda x: x[0])
            text = "\n".join(s if k != "out" else f"{s[:300]}\n{s[-300:]}" for _, k, s in items)
            if not items or any(c in text[:20000] for c in CHILD) or (sid not in ids and not at_root and not named.search(text)):
                continue
            out.append({"h": name, "sid": sid, "t0": items[0][0], "t1": items[-1][0], "items": items})
    if dirty:
        _save_index(f, idx)
    out = sorted(out, key=lambda s: s["t1"])[-KEEP:]
    for s in out:
        s["items"] = [(t, k, x) for t, k, x in s["items"] if k in kinds]
    return out


def chat(f: of.Field) -> int:
    """Keep the talk of this session before the request, because "do it" can mean a plan from that talk."""
    from direct.harness import detect
    me, name, now = of.session()[1], detect(), time.time()
    top, old = f.root / of.DIR, []
    for x in [x for x in of.Field.all(top) if x.n != f.n] + [of.Field(p.parent, f.root) for p in [*top.glob("done/*/log.jsonl"), *top.glob("requests/*/done/*/log.jsonl")] if p.parent.name.isdigit()]:
        events = x.events()
        if any(e.get("sid", "") == me for e in events):  # an earlier request of this session has its own talk
            old.append((x.end() or events[0])["t"])
    mine = sessions(f, max(old, default=1.0) if me else max([now - 7 * 86400, *old]), only=lambda h, sid: sid == me if me else h == name, kinds=("user", "say"))
    rows_ = [s for s in mine if me or now - s["t1"] < BEFORE]
    if not rows_:
        return 0
    order = " ".join(f.order.read_text(encoding="utf-8").split())
    talk = [(t, k, x) for t, k, x in rows_[-1]["items"] if t < now]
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
    old = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    if len(old) > len(body):  # the harness can delete or compact its own copy
        body = redact_text(old, personal=False).rstrip("\n")  # an earlier version of `of` knew fewer forms of secrets
    if body + "\n" != old:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(fd, "w", encoding="utf-8") as out:
            out.write(body + "\n")
    return path


def ago(t: float) -> str:
    n = max(0, int(time.time() - t))
    return f"{n}s" if n < 120 else f"{n // 60} min" if n < 7200 else f"{n // 3600} h" if n < 172800 else f"{n // 86400} days"


def _last_failure(items: list[tuple[float, str, str]]) -> tuple[str, str] | None:
    for i in range(len(items) - 1, -1, -1):
        if items[i][1] != "run":
            continue
        cmd = items[i][2]
        for _, rk, res in items[i + 1:]:
            if rk in ("run", "user"):
                break
            if rk == "out" and FAIL_OUT.search(res):
                return cmd, res
    return None


def tell(f: of.Field) -> None:
    """For the agent that continues: who worked here, what the user said, what was concluded, which files changed."""
    me = of.session()[1]
    past = sessions(f, only=lambda _, sid: not me or sid != me)  # this session knows its own talk; the next one stores it
    paths = {s["sid"]: store(f, s) for s in past}
    old = [p for p in sorted((f.home / "trail").glob("*.md")) if p not in paths.values() and not p.stem.endswith(me or "-")]
    if old:
        print("records of older sessions: " + ", ".join(str(p.relative_to(f.root)) for p in old))
    if not past:
        return
    order = " ".join(f.order.read_text(encoding="utf-8").split())
    print(f"earlier sessions on this work: {len(past)}. Do not repeat what they found; search their records first.")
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
        if last and (fail := _last_failure(s["items"])):
            print(f"  last failed command: {' '.join(fail[0].split())[:140]} -> {' '.join(fail[1].split())[-250:]}")
        for _, k, x in s["items"]:
            for p in x.split("\n") if k == "file" else ():
                p = p.replace(str(f.root) + "/", "")
                files.pop(p, None)
                files[p] = None
    if files:
        print("files that they wrote, latest last: " + ", ".join(list(files)[-30:]))
    if busy := [s for s in past if time.time() - s["t1"] < 180]:
        print(f"NOTE: {', '.join(s['h'] + ' ' + s['sid'][:12] for s in busy)} was active in the last 3 minutes. If it still works, do not change its files.")
