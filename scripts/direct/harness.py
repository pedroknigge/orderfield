"""One class for each headless harness: argv, least privilege, and stream format.

A child can edit its files and run its check. It gets no bypass flag.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path


def load(line: str) -> dict:
    try:
        j = json.loads(line)
        if "\\ud" in line.lower():  # half of a surrogate pair, which a cut of the harness can leave, cannot go to a file
            j = json.loads(json.dumps(j, ensure_ascii=False).encode("utf-8", "replace"))
    except ValueError:
        return {}
    return j if isinstance(j, dict) else {}


def step(tool: str, data) -> str:
    data = data if isinstance(data, dict) else {}
    for key in ("file_path", "filePath", "path", "target_file", "TargetFile", "AbsolutePath", "command", "CommandLine", "cmd", "pattern", "query"):
        if data.get(key):
            v = data[key] if isinstance(data[key], str) else " ".join(map(str, data[key]))
            v = " ".join(v.split()) if key.lower().startswith(("command", "cmd", "pattern", "query")) else os.path.basename(v)
            return f"{tool} {v}"[:120]
    return tool


def wrote(tool: str, data) -> list[str]:
    """The file that an edit tool changes. A shell command does not tell its files."""
    if not re.search(r"edit|write|replace|create|patch", tool, re.I) or not isinstance(data, dict):
        return []
    return [str(data[k]) for k in ("file_path", "filePath", "path", "target_file", "TargetFile", "AbsolutePath") if data.get(k)][:1]


VERSION_WAIT_S = 8  # a cold CLI can take more than 2 s; a short wait would skip the check


def installed_version(exe: str) -> str | None:
    """The first x.y.z in `--version`. None: `--version` did not end. Empty: no version that this check can read.

    OpenCode prints `v2.7.0`. Grok prints `2.0.31` and later `1.0.122`; the first number is the CLI.
    """
    text = None
    for _ in range(2):
        try:
            r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=VERSION_WAIT_S, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            continue
        except OSError:
            return ""
        text = (r.stdout or "") + "\n" + (r.stderr or "")
        break
    if text is None:
        return None
    m = re.search(r"(?<![0-9.])v?(\d+\.\d+\.\d+)(?![0-9.])", text)
    return m.group(1) if m else ""


class Harness:
    binary = ""
    drop_env: tuple = ()
    close_s = 3  # time to close after SIGTERM
    model = effort = ""  # empty: the default of the user
    effort_needs_model = False
    min_version = ""  # empty: no minimum. A later harness can set this.
    own: tuple = ()  # where its edit tool keeps plans and notes, below the home of the user
    live_capable = False

    def env(self, o, root) -> dict:
        return {}

    def live_argv(self, exe, o, root) -> list:
        return self.argv(exe, o, root, "")

    def live_turn(self, text: str) -> str:
        return self.feed(text)

    def live_first(self, text: str, root=None) -> str:
        return self.live_turn(text)

    def live_cancel(self) -> str | None:
        return None

    def too_old(self, exe: str) -> str:
        """Empty if this CLI can run. Else the stop message. Unreadable text does not stop: it is not proof of an old CLI."""
        if not self.min_version:
            return ""
        got = installed_version(exe)
        name = self.binary.capitalize()
        if got is None:
            return f"{self.binary} did not give a version. Update {name}."
        if not got or tuple(map(int, got.split("."))) >= tuple(map(int, self.min_version.split("."))):
            return ""
        return f"{self.binary} {got} is older than {self.min_version}. Update {name}."

    def argv(self, exe, o, root, text) -> list:
        raise NotImplementedError

    def feed(self, text) -> str:
        return text

    def read(self, line) -> dict:
        """{step, wrote, denied, idle, report, error, last, cost}: only the keys that the line gives."""
        raise NotImplementedError

    def tail(self, path: Path) -> str:
        lines = [s for s in path.read_text(encoding="utf-8", errors="replace").splitlines() if s.strip()]
        return "\n".join(s[:400] for s in lines[-5:])


def _extra_cost(cost: dict, *, cache_create: int = 0, reasoning: int = 0) -> dict:
    if cache_create and cache_create > 0:
        cost["cache_creation"] = cache_create
    if reasoning and reasoning > 0:
        cost["reasoning_tokens"] = reasoning
    return cost


def _codex_trust(root) -> list[str]:
    return ["-c", f'projects={{ {json.dumps(str(Path(root).resolve()))} = {{ trust_level = "trusted" }} }}']


class Claude(Harness):
    binary = "claude"
    min_version = "2.1.333"
    model, effort = "sonnet", "medium"  # only if the leader is not Claude
    drop_env = ("CLAUDECODE", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_SESSION_ID")
    live_capable = True

    def argv(self, exe, o, root, text):
        name = lambda x: re.sub(r"([\\\[\]*?!])", r"\\\1", x)  # noqa: E731  # app/[id]/page.tsx is a name, not a pattern
        ends = lambda p: ["/**"] if p.is_dir() else [""] if p.is_file() else ["", "/**"]  # noqa: E731  # a new name can be a file or a directory
        edit = [r for x in o.files for r in (["Edit(./**)"] if x == "." else [f"Edit(./{name(x)}{e})" for e in ends(Path(root) / x)])]
        rules = {"permissions": {"allow": ["Read(./**)", *edit, f"Bash({o.command})"], "deny": ["Edit(./.orderfield/**)"]}}
        a = [exe, "-p", "--restricted", "--tools", "Bash,Read,Edit,Write,Grep,Glob", "--strict-mcp-config", "--permission-mode", "dontAsk",
             "--permission-prompts", "none", "--settings", json.dumps(rules), "--no-session-persistence",
             "--output-format", "stream-json", "--verbose"]
        return a + (["--model", o.model] if o.model else []) + (["--effort", o.effort] if o.effort else [])

    def live_argv(self, exe, o, root):
        return [*self.argv(exe, o, root, ""), "--input-format", "stream-json"]

    def live_turn(self, text: str) -> str:
        return json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n"

    def read(self, line):
        j = load(line)
        t = j.get("type")
        if t == "keep_alive":
            return {"idle": True}
        if t == "rate_limit_event":
            info = j.get("rate_limit_info") if isinstance(j.get("rate_limit_info"), dict) else j
            status = str(info.get("status") or "")
            raw_reset = info.get("resetsAt") or info.get("resets_at") or j.get("resetsAt") or j.get("resets_at")
            retry_after = info.get("retry_after") or j.get("retry_after")
            if isinstance(j.get("rate_limit_info"), dict) or raw_reset is not None or retry_after is not None or status == "rejected":
                ts = 0.0
                if isinstance(raw_reset, (int, float)) and raw_reset > 0:
                    ts = float(raw_reset) / 1000 if raw_reset > 1e11 else float(raw_reset)
                elif isinstance(retry_after, (int, float)) and retry_after > 0:
                    ts = time.time() + float(retry_after)
                return {"idle": True, "limit": {"status": status, "resets_at": ts}}
            return {"idle": True}
        msg = j.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        items = content if isinstance(content, list) else ()
        if t == "assistant":
            for x in items:
                if isinstance(x, dict) and x.get("type") == "tool_use":
                    return {"step": step(x.get("name", "tool"), x.get("input"))}
        elif t == "system" and j.get("subtype") == "permission_denied":
            return {"denied": j.get("tool_name", "tool")}
        elif t == "system" and j.get("subtype") == "api_error":
            err = j.get("error")
            why = (err.get("message") if isinstance(err, dict) else err) or j.get("message") or j.get("result") or "API error"
            return {"step": f"api_error: {why}"[:120]}
        elif t == "user":
            for x in items:
                if isinstance(x, dict) and x.get("is_error") and "denied by your permission" in str(x.get("content")):
                    return {"denied": "a file outside its slice"}
        elif t == "result":
            u = j.get("usage") if isinstance(j.get("usage"), dict) else {}
            cache_read = u.get("cache_read_input_tokens") or 0
            cache_create = u.get("cache_creation_input_tokens") or 0
            tokens = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            cost = _extra_cost({"usd": j.get("total_cost_usd"), "tok_in": tokens, "tok_out": u.get("output_tokens")},
                               cache_create=cache_create)
            if cache_read > 0:
                cost["cache_read"] = cache_read
            return {"report": str(j.get("result") or j.get("subtype")), "error": bool(j.get("is_error")), "last": True, "cost": cost}
        return {}


class OpenCode(Harness):
    binary = "opencode"
    min_version = "2.4.4"
    effort_needs_model = True
    text = ""

    def env(self, o, root):
        def rule(action, resource, effect="allow"):
            return {"action": action, "resource": resource, "effect": effect}
        edit = [rule("edit", r) for x in o.files for r in ((x, x + "/*") if x != "." else ("*",))]
        rules = [rule("*", "*", "deny"), rule("read", "*"), rule("glob", "*"), rule("grep", "*"), *edit,
                 rule("edit", ".orderfield/*", "deny"), rule("external_directory", "*", "deny"), rule("shell", o.command)]
        # With no model, OpenCode can select a free one, and those train on the text that they get.
        return {**({} if o.model else {"OPENCODE_DISABLE_FREE_MODELS": "1"}), "OPENCODE_CONFIG_CONTENT": json.dumps(
            {"agents": {"ofchild": {"mode": "primary", "description": "one slice", "permissions": rules}}})}

    def argv(self, exe, o, root, text):
        # Without --standalone the shared service ignores the rules above and allows all.
        a = [exe, "run", "--standalone", "--format", "json", "--archived", "--agent", "ofchild"]
        return a + (["--model", o.model + (f"#{o.effort}" if o.effort else "")] if o.model else [])

    def read(self, line):
        j = load(line)
        t = j.get("type")
        part = j.get("part") if isinstance(j.get("part"), dict) else {}
        if t == "tool_use":
            state = part.get("state") if isinstance(part.get("state"), dict) else {}
            what = step(part.get("tool", "tool"), state.get("input"))
            if "Permission denied" in str(state.get("error")):
                return {"denied": what}
            return {"step": what}
        if t == "text":
            self.text = str(part.get("text") or "")
        elif t == "step_finish":
            u = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
            cache = u.get("cache") if isinstance(u.get("cache"), dict) else {}
            for k, n in (("usd", part.get("cost")), ("tok_in", (u.get("input") or 0) + (cache.get("read") or 0)),
                         ("tok_out", u.get("output")), ("cache_read", cache.get("read") or 0),
                         ("cache_creation", cache.get("write") or 0)):
                if k not in ("cache_read", "cache_creation") or n:
                    self.sum[k] = self.sum.get(k, 0) + (n or 0)
            out = {"cost": dict(self.sum)}
            if part.get("reason") == "stop":  # the process ends by itself, after its background jobs
                out["report"] = self.text
            return out
        elif t == "error":
            err = j.get("error") if isinstance(j.get("error"), dict) else {}
            return {"report": str(err.get("message") or j.get("error") or ""), "error": True, "last": True}
        return {}

    def __init__(self):
        self.sum: dict = {}


class Codex(Harness):
    """The sandbox limits writes to the project. Codex reads files through the shell, so commands stay open."""
    binary = "codex"
    min_version = "0.180.0"  # --effort on `codex exec` starts here
    text = ""
    thread_id = ""
    pending_text = ""
    live_capable = True

    def argv(self, exe, o, root, text):
        a = [exe, "exec", "--json", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "-C", str(root),
             "-s", "workspace-write", "-c", 'approval_policy="never"', *_codex_trust(root)]
        return (a + (["-m", o.model] if o.model else [])
                + (["--effort", o.effort] if o.effort else []) + ["-"])

    def live_argv(self, exe, o, root):
        a = [exe, "app-server", "--listen", "stdio://", "-c", 'approval_policy="never"',
             "-c", 'sandbox_mode="workspace-write"', *_codex_trust(root)]
        return a + (["-c", f'model={json.dumps(o.model)}'] if o.model else [])

    def live_first(self, text: str, root=None) -> str:
        self.pending_text = text
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"clientInfo": {"name": "orderfield", "version": "2"}, "capabilities": {}}}
        inited = {"jsonrpc": "2.0", "method": "initialized", "params": {}}
        tstart = {"jsonrpc": "2.0", "id": 2, "method": "thread/start", "params": {"cwd": str(root or ".")}}
        return "".join(json.dumps(m) + "\n" for m in (init, inited, tstart))

    def live_turn(self, text: str) -> str:
        params: dict = {"input": [{"type": "text", "text": text}]}
        if self.thread_id:
            params["threadId"] = self.thread_id
        return json.dumps({"jsonrpc": "2.0", "id": 10, "method": "turn/start", "params": params}) + "\n"

    def live_cancel(self) -> str | None:
        params = {"threadId": self.thread_id} if self.thread_id else {}
        return json.dumps({"jsonrpc": "2.0", "id": 11, "method": "turn/interrupt", "params": params}) + "\n"

    def read(self, line):
        j = load(line)
        if j.get("id") == 2 and isinstance(j.get("result"), dict):
            th = j["result"].get("thread")
            if isinstance(th, dict) and th.get("id"):
                self.thread_id = str(th["id"])
            if self.pending_text:
                msg = self.live_turn(self.pending_text)
                self.pending_text = ""
                return {"reply": msg}
            return {}
        t = j.get("type")
        m = j.get("method")
        if m == "item/completed":
            p = j.get("params") if isinstance(j.get("params"), dict) else {}
            item = p.get("item") if isinstance(p.get("item"), dict) else {}
            if item.get("type") == "agentMessage":
                self.text = str(item.get("text") or "")
            return {}
        if m == "turn/completed":
            p = j.get("params") if isinstance(j.get("params"), dict) else {}
            u = p.get("usage") if isinstance(p.get("usage"), dict) else {}
            cost = _extra_cost({"tok_in": u.get("input_tokens"), "tok_out": u.get("output_tokens")},
                               reasoning=u.get("reasoning_tokens") or 0)
            if (cr := u.get("cached_input_tokens") or 0) > 0:
                cost["cache_read"] = cr
            return {"report": self.text, "last": True, "cost": cost}
        x = j.get("item") if isinstance(j.get("item"), dict) else {}
        kind = x.get("type")
        if t == "turn.completed":
            u = j.get("usage") if isinstance(j.get("usage"), dict) else {}
            out_d = u.get("output_tokens_details") if isinstance(u.get("output_tokens_details"), dict) else {}
            cost = _extra_cost({"tok_in": u.get("input_tokens"), "tok_out": u.get("output_tokens")},
                               reasoning=out_d.get("reasoning_tokens") or u.get("reasoning_tokens") or 0)
            if (cr := u.get("cached_input_tokens") or 0) > 0:
                cost["cache_read"] = cr
            return {"report": self.text, "last": True, "cost": cost}
        if t == "turn.failed":
            err = j.get("error") if isinstance(j.get("error"), dict) else {}
            return {"report": str(err.get("message") or j.get("error") or ""), "error": True, "last": True}
        if t == "item.completed" and kind == "agent_message":
            self.text = str(x.get("text") or "")
        elif t == "item.completed" and x.get("status") == "declined":
            return {"denied": step("Shell", x)}
        elif t == "item.started" and kind == "command_execution":
            c = str(x.get("command") or "")
            return {"step": step("Shell", {"command": c.split(" -lc ", 1)[-1].strip("'\"")})}
        elif t == "item.started" and kind == "file_change":
            paths = [c["path"] for c in (x.get("changes") if isinstance(x.get("changes"), list) else ()) if isinstance(c, dict) and c.get("path")]
            return {"step": "Edit " + ", ".join(map(os.path.basename, paths))[:100], "wrote": paths}
        return {}


class Grok(Harness):
    """A refused command ends the run with exit 0 and no result line, so only a result line is a report."""
    binary = "grok"
    min_version = "2.0.6"  # headless `--output-format stream-json` starts here
    close_s = 12
    own = (".grok/sessions",)

    def env(self, o, root):  # without this, defaultMode "auto" of Claude Code wins over dontAsk
        return {"GROK_AUTO_PERMISSION_MODE": "false"}

    def argv(self, exe, o, root, text):
        a = [exe, "-p", "-", "--cwd", str(root), "--output-format", "stream-json", "--permission-mode", "dontAsk",
             "--no-subagents", "--no-memory", "--no-auto-update"]
        for rule in ("Read", "Grep", "Edit", "Write", f"Bash({o.command})"):
            a += ["--allow", rule]
        return a + (["-m", o.model] if o.model else []) + (["--effort", o.effort] if o.effort else [])

    def read(self, line):
        j = load(line)
        if j.get("type") == "result":
            u = j.get("usage") if isinstance(j.get("usage"), dict) else {}
            cr = u.get("cacheReadTokens") or 0
            cw = u.get("cacheWriteTokens") or 0
            cost = _extra_cost({"tok_in": (u.get("inputTokens") or 0) + cr + cw, "tok_out": u.get("outputTokens")},
                               cache_create=cw, reasoning=u.get("thoughtTokens") or 0)
            if cr > 0:
                cost["cache_read"] = cr
            return {"report": str(j.get("result") or ""), "error": bool(j.get("is_error")), "last": True, "cost": cost}
        tc = j.get("tool_call")
        if j.get("type") != "tool_call" or not isinstance(tc, dict):
            return {}
        name, call = next(iter(tc.items()), ("tool", {}))
        call = call if isinstance(call, dict) else {}
        args, name = call.get("args"), name.removesuffix("ToolCall")
        if "arguments" in call:
            name, args = call.get("name", name), load(str(call["arguments"]))
        res = call.get("result") if isinstance(call.get("result"), dict) else {}
        sp = res.get("spawnError") if isinstance(res.get("spawnError"), dict) else {}
        refused = str(sp.get("error") or "")
        if "approve" in refused:
            return {"denied": step(name, args)}
        return {"step": step(name, args), "wrote": wrote(name, args)} if j.get("subtype") == "started" else {}


class Agy(Harness):
    """A refused command ends the run with SUCCESS and an empty response, so an empty response is a failure."""
    binary = "agy"
    min_version = "1.5.22"
    own = (".gemini/antigravity-cli/brain", ".gemini/antigravity-cli/scratch")
    live_capable = True

    def argv(self, exe, o, root, text):
        # agy allows a write in the complete project; no rule can limit it to a list of files (tested with 1.6.4).
        files = [f"write_file({Path(root) / x})" for x in o.files]
        rules = {"toolPermission": "request-review", "permissions": {"allow": [f"command({o.command})", *files], "deny": [f"write_file({Path(root) / '.orderfield'})"]}}
        return ([exe, "--no-server", "--input-format", "stream-json", "--output-format", "stream-json", "--mode", "accept-edits",
                 "--settings", json.dumps(rules)]
                + (["--model", o.model] if o.model else []) + (["--effort", o.effort] if o.effort else []))

    def feed(self, text):
        return json.dumps({"event": "user", "message": {"content": text}}) + "\n"

    def read(self, line):
        j = load(line)
        if j.get("event") == "result":
            r = j.get("result") if isinstance(j.get("result"), dict) else {}
            u = r.get("usage") if isinstance(r.get("usage"), dict) else {}
            text = str(r.get("response") or "")
            cost = _extra_cost({"tok_in": u.get("input_tokens"), "tok_out": u.get("output_tokens")},
                               cache_create=u.get("cache_creation_input_tokens") or 0,
                               reasoning=u.get("reasoning_tokens") or u.get("thought_tokens") or 0)
            return {"report": text or str(r.get("error") or "The run ended with no report."), "error": r.get("status") != "SUCCESS" or not text,
                    "last": True, "cost": cost}
        x = j.get("step_update")
        if not isinstance(x, dict) or x.get("step_type") != "tool":
            return {}
        info = x.get("tool_info") if isinstance(x.get("tool_info"), dict) else {}
        what = step(x.get("tool_name", "tool"), info.get("parameters"))
        err = info.get("error") if isinstance(info.get("error"), dict) else {}
        if "permission" in str(err.get("message") or ""):
            return {"denied": what}
        return {"step": what, "wrote": wrote(x.get("tool_name", ""), info.get("parameters"))} if x.get("state") == "ACTIVE" else {}


class Fx(Harness):
    """Advisory: `fx ask` has no per-run file allowlist."""
    binary, min_version = "fx", "0.0.21"

    def argv(self, exe, o, root, text):
        return [exe, "ask", "--stream-events", "--auto", *(["--model", o.model] if o.model else []),
                *(["--effort", o.effort] if o.effort else [])]

    def read(self, line):
        j = load(line)
        args = j.get("arguments") if isinstance(j.get("arguments"), dict) else {}
        data = {**args, **({"path": j["target"]} if j.get("target") else {})}
        if j.get("type") == "tool_start":
            return {"step": step(j.get("name", "tool"), data), "wrote": wrote(j.get("name", ""), data)}
        if j.get("type") == "tool_end" and j.get("status") == "denied":
            return {"denied": step(j.get("name", "tool"), data)}
        if j.get("type") != "result":
            return {}
        u = j.get("usage") if isinstance(j.get("usage"), dict) else {}
        text = str(j.get("final_output") or j.get("output") or j.get("error") or "")
        cost = _extra_cost({"tok_in": u.get("input_tokens"), "tok_out": u.get("output_tokens")},
                           cache_create=u.get("cache_creation_input_tokens") or 0,
                           reasoning=u.get("reasoning_tokens") or 0)
        return {"report": text or "The run ended with no report.", "error": bool(j.get("exit_code")) or not text,
                "last": True, "cost": cost}


HARNESS: dict[str, Harness] = {"claude": Claude(), "codex": Codex(), "grok": Grok(), "agy": Agy(), "opencode": OpenCode(), "fx": Fx()}


def detect() -> str:
    """The harness that runs this command. Empty: not known, and another one uses a different account of the user."""
    if os.environ.get("OF_HARNESS"):
        return os.environ["OF_HARNESS"]
    if os.environ.get("AI_AGENT") == "fx":
        return "fx"
    for name, key in (("opencode", "OPENCODE"), ("grok", "GROK_AGENT"), ("agy", "ANTIGRAVITY_AGENT"),
                      ("codex", "CODEX_THREAD_ID"), ("claude", "CLAUDECODE")):
        if os.environ.get(key):
            return name
    return ""
