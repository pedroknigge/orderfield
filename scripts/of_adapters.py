#!/usr/bin/env python3
"""Harness adapter tables and headless spawn argv. Stdlib only."""
from __future__ import annotations

import json
import math
import os
import re
import shlex
import shutil
import tempfile
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path

from of.constants import ADAPTER_ORDER, ADAPTER_TOOLS, KNOWN_TOOLS


def die(msg: str, code: int = 1) -> None:
    """Kernel refusal boundary. Redaction and the ``error`` event live in ``of.field.die``."""
    from of.field import die as kernel_die

    kernel_die(msg, code)


def skill_root() -> Path:
    return Path(__file__).resolve().parent.parent


# Same flags as of.field.GIT_HARDEN (this module does not import of.field):
# child-writable repository config and hooks never run in leader-side git.
GIT_HARDEN = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")


ADAPTER_BINS = {
    "claude": ["claude"],
    "codex": ["codex"],
    "cursor": ["agent", "cursor-agent"],
    "opencode": ["opencode"],
    "orca": ["orca"],
    "grok": ["grok", "grok-cli"],
    "agy": ["agy"],
    "qwen": ["qwen"],
    "generic": [],
}

# One headroom row per harness. argv is appended to the binary; the parser
# reads stdout. Codex is a protocol read (parser None). Missing stays sin dato.
SIN_DATO = "sin dato"
USAGE_ORDER = ("claude", "codex", "cursor", "grok", "agy")
_WINDOW_MINUTES = {
    "session": 300, "five_hour": 300, "fiveHour": 300,
    "weekly": 10080, "seven_day": 10080, "sevenDay": 10080, "fableWeekly": 10080,
    "monthly": 43200,
}


def _usage_num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _usage_reset(value: Any) -> str | None:
    if isinstance(value, str):
        text = value.strip()
        if not text or len(text) > 80 or "@" in text or "token" in text.lower():
            return None
        return text
    number = _usage_num(value)
    if not number or number <= 0:
        return None
    if number > 10_000_000_000:
        number /= 1000.0
    try:
        return datetime.fromtimestamp(number, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return None


def usage_windows(node: Any, inherited: float | None = None, out: list | None = None) -> list:
    """Smallest-window candidates from an undocumented usage blob."""
    found = out if out is not None else []
    if isinstance(node, dict):
        used = _usage_num(node.get("usedPercent", node.get("used_percent", node.get("used_percentage"))))
        if used is None:
            util = _usage_num(node.get("utilization"))
            used = None if util is None else util * 100
        mins = _usage_num(node.get("windowMinutes", node.get("windowDurationMins", node.get("window_minutes"))))
        if mins is None:
            named = _WINDOW_MINUTES.get(str(node.get("rateLimitType") or ""))
            mins = inherited if named is None else named
        if used is not None or mins is not None:
            found.append((math.inf if mins is None else mins, used, _usage_reset(
                node.get("resetsAt", node.get("resets_at")))))
        for key, child in node.items():
            if key in {"accounts", "error", "usageMetadata", "extraUsage"}:
                continue
            usage_windows(child, _WINDOW_MINUTES.get(key), found)
    elif isinstance(node, list):
        for child in node:
            usage_windows(child, inherited, found)
    return found


def parse_usage(text: str) -> tuple[float | None, str | None] | None:
    """Best-effort stdout parser. No window → None (caller says sin dato)."""
    blobs: list[Any] = []
    raw = text.strip()
    if not raw:
        return None
    try:
        blobs.append(json.loads(raw))
    except ValueError:
        for line in raw.splitlines():
            try:
                blobs.append(json.loads(line))
            except ValueError:
                continue
    found: list = []
    for blob in blobs:
        usage_windows(blob, out=found)
    if not found:
        return None
    _mins, used, reset = min(found, key=lambda item: item[0])
    return used, reset


def orca_rate_limits(payload: Any) -> dict | None:
    """Return the rateLimits object, or None when this payload is not Orca's."""
    if not isinstance(payload, dict):
        return None
    nodes = [payload]
    result = payload.get("result")
    if isinstance(result, dict):
        nodes.append(result)
    for node in nodes:
        limits = node.get("rateLimits")
        if isinstance(limits, dict):
            return limits
    return None


# (argv, parser). Codex handshake lives in probe_usage; parser stays None.
USAGE = {
    # Same isolation as model discovery, and no saved session.
    "claude": (["-p", "ping", "--output-format", "stream-json", "--verbose", "--tools", "",
                "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
                "--setting-sources", "", "--no-session-persistence"], parse_usage),
    "codex": (["app-server"], None),
    "cursor": (["-p", "/usage"], parse_usage),
    "grok": (["-p", "/usage"], parse_usage),
    "agy": (["-p", "/usage", "--output-format", "json"], parse_usage),
}

# Coarse capability map. Used only by --requires-tool at pack/spawn.
# generic is permissive: OF_AGENT can be anything.
# Adapters that do not reliably read a local path before acting: inline the contract.
INLINE_CONTRACT_ADAPTERS = {"orca", "generic"}

# Trust profiles (OF_TRUST). Default is the residual write-floor (auto-edit):
# documented non-yolo write flags so a child can land `.orderfield/` residual.
# Explicit OF_TRUST=conservative is the opt-out. yolo stays OperatorAction.
# Kernel verifies: PATH binary, argv spawned, residual file exists, residual schema.
# Harness merely promises: approval honored, sandbox, auth, model readiness.
TRUST_ENV = "OF_TRUST"
DEFAULT_TRUST_PROFILE = "auto-edit"
TRUST_PROFILES = ("conservative", "plan", "auto-edit", "auto", "yolo")
KERNEL_VERIFIES = (
    "binary_on_path",
    "spawn_argv",
    "residual_file",
    "residual_schema",
)
HARNESS_PROMISES = (
    "approval_honored",
    "sandbox",
    "auth",
    "model_ready",
)
# Escalated (bypass) flags per adapter. Emitted ONLY under OF_TRUST=yolo.
# conservative never emits any of these; plan/auto-edit/auto map onto the
# harness's closest non-bypass mode when one exists (see _TRUST_FLAGS), else
# behave as conservative. Adding a flag here is a trust decision, not a fix.
YOLO_FLAGS = {
    "claude": ["--dangerously-skip-permissions"],
    "codex": ["--dangerously-bypass-approvals-and-sandbox"],
    "cursor": ["--force"],
    "opencode": ["--auto"],
    "grok": ["--always-approve"],
    "agy": ["--dangerously-skip-permissions", "--mode", "accept-edits"],
    "qwen": ["--approval-mode", "yolo"],
    "orca": [],
    "generic": [],
}

# Non-bypass trust flags per adapter and profile. Missing entry = conservative.
_TRUST_FLAGS: dict[str, dict[str, list[str]]] = {
    "claude": {
        "plan": ["--permission-mode", "plan"],
        "auto-edit": ["--permission-mode", "acceptEdits"],
        # classifier --permission-mode auto is account/model/admin gated;
        # emitting it fails many headless spawns. Closest universal non-bypass
        # stays acceptEdits (same as auto-edit).
        "auto": ["--permission-mode", "acceptEdits"],
    },
    "codex": {
        "plan": ["--sandbox", "read-only"],
        # codex exec --approve-for-me (0.177+): route approval requests
        # through automatic review under the workspace-write sandbox, so a
        # conserved user/project approval policy cannot decline a headless
        # residual write (0.174+ honors configured approvals).
        # It selects that sandbox itself: codex 0.180 exits 2 when --sandbox
        # stands beside it.
        "auto-edit": ["--approve-for-me"],
        "auto": ["--approve-for-me"],
    },
    "cursor": {
        "plan": ["--mode", "plan"],
        # auto-edit/auto: no accept-edits flag; --force is yolo only
    },
    "agy": {
        # 1.6.2 --mode accepts accept-edits|auto|plan only (no explicit
        # default/request-review value; `--mode default` warns unrecognized).
        # Conservative therefore omits --mode rather than inventing one.
        "plan": ["--mode", "plan"],
        "auto-edit": ["--mode", "accept-edits"],
        "auto": ["--mode", "accept-edits"],
    },
    "grok": {
        # Documented --permission-mode values (grok 2.0.21):
        # default|acceptEdits|auto|dontAsk|bypassPermissions|plan.
        # Conservative is explicit default. acceptEdits refuses every shell
        # command in a headless run; auto lets grok review each one. Neither
        # is --always-approve, which is yolo only.
        "conservative": ["--permission-mode", "default"],
        "plan": ["--sandbox", "read-only", "--permission-mode", "plan"],
        "auto-edit": ["--permission-mode", "acceptEdits"],
        "auto": ["--permission-mode", "auto"],
    },
    # Qwen-owned --approval-mode. Always passed (even conservative) so a user
    # setting such as tools.approvalMode=yolo cannot silently escalate.
    # `auto` maps to auto-edit: 0.31.0 auto declines outside-workspace reads in
    # non-interactive runs and 0.30.5 can enter proactive Plan mode.
    "qwen": {
        "conservative": ["--approval-mode", "default"],
        "plan": ["--approval-mode", "plan"],
        "auto-edit": ["--approval-mode", "auto-edit"],
        "auto": ["--approval-mode", "auto-edit"],
    },
}

# Environment allowlist for spawned children (OF_SPAWN_ENV extends; `inherit` opts out).
SPAWN_ENV_VAR = "OF_SPAWN_ENV"
SPAWN_ENV_BASE_NAMES = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "TERM",
    "LANG",
    "TZ",
    "TMPDIR",
    # network egress: corporate proxies and private CAs, else child auth fails
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "all_proxy",
    "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS",
    "SSH_AUTH_SOCK",
    # Windows: Node-based CLIs die without these
    "SYSTEMROOT",
    "SystemRoot",
    "COMSPEC",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "PATHEXT",
    "TEMP",
    "TMP",
    # kernel: only what a child's own `of` calls need. Not OF_TRUST (nested
    # spawns re-choose their trust), not OF_LEARNINGS / OF_DEBUG / OF_AGENT /
    # OF_SPAWN_ENV / OF_SPAWN_MCP (leader knobs; the cross-repo store path
    # stays private).
    "OF_FIELD",
    "OF_JSON",
    "OF_NO_UPDATE_CHECK",
)
SPAWN_ENV_BASE_PREFIXES = ("LC_", "XDG_", "SSL_CERT_")
# Credential / config prefixes each harness needs to authenticate.
SPAWN_ENV_ADAPTER_PREFIXES = {
    # Claude via Bedrock / Vertex needs AWS_* / GOOGLE_APPLICATION_CREDENTIALS:
    # opt in with OF_SPAWN_ENV rather than forwarding cloud credentials by default.
    "claude": ("ANTHROPIC_", "CLAUDE_"),
    "codex": ("OPENAI_", "CODEX_"),
    "cursor": ("CURSOR_",),
    "opencode": ("OPENCODE_", "ANTHROPIC_", "OPENAI_", "GOOGLE_", "GEMINI_", "OPENROUTER_"),
    "orca": ("ORCA_",),
    "grok": ("XAI_", "GROK_"),
    "agy": ("GOOGLE_", "GEMINI_", "AGY_", "ANTIGRAVITY_"),
    "qwen": ("DASHSCOPE_", "QWEN_", "OPENAI_", "GEMINI_", "ANTHROPIC_", "OLLAMA_"),
    "generic": (),
}


def missing_tools(adapter: str, required: list[str]) -> list[str]:
    have = ADAPTER_TOOLS.get(adapter, set(KNOWN_TOOLS))
    return [t for t in required if t not in have]


def resolve_trust_profile() -> str:
    raw = (os.environ.get(TRUST_ENV) or DEFAULT_TRUST_PROFILE).strip().lower()
    aliases = {
        "": DEFAULT_TRUST_PROFILE,
        "default": DEFAULT_TRUST_PROFILE,
        "escalated": "yolo",
    }
    profile = aliases.get(raw, raw)
    if profile not in TRUST_PROFILES:
        die(
            f"unknown {TRUST_ENV}={raw!r}; expected one of {', '.join(TRUST_PROFILES)}"
        )
    return profile


def trust_flags(adapter: str, profile: str | None = None) -> list[str]:
    """Flags OF_TRUST adds for `adapter`. write-floor (auto-edit) is default."""
    profile = profile or resolve_trust_profile()
    if profile == "yolo":
        return list(YOLO_FLAGS.get(adapter, []))
    table = _TRUST_FLAGS.get(adapter, {})
    return list(table.get(profile) or table.get("conservative") or [])


def spawn_env_mode(parent: dict[str, str] | None = None) -> str:
    """'inherit' when OF_SPAWN_ENV=inherit, else 'allowlist'. One decision,
    used by spawn_env() and recorded in spawns/<child>.json as env_mode."""
    src = os.environ if parent is None else parent
    raw = (src.get(SPAWN_ENV_VAR) or "").strip().lower()
    return "inherit" if raw == "inherit" else "allowlist"


class OperatorAction:
    """yolo + inherit are explicit audited operator actions. Not silent defaults.

    Reuse: resolve_trust_profile / spawn_env_mode already classify; spawn meta
    already records trust + env_mode. The remaining gap is a silent agent
    export that looks like a default or an undocumented escape. Speak +
    meta.operator_actions + spawn/warning events name the action.
    Conservative + allowlist stay quiet. No TTY lock (the env var is the
    operator token). No new CLI / schema / supervisor.
    """

    YOLO = "yolo"
    INHERIT = "inherit"
    KIND = "operator_action"
    SPEAK = (
        "explicit audited operator action; not a silent default; "
        "ask the human; never invent"
    )

    @staticmethod
    def actions(
        trust: str | None = None,
        env_mode: str | None = None,
        parent: dict[str, str] | None = None,
    ) -> list[str]:
        profile = (
            trust
            if trust is not None
            else resolve_trust_profile()
        )
        mode = (
            env_mode
            if env_mode is not None
            else spawn_env_mode(parent)
        )
        out: list[str] = []
        if profile == OperatorAction.YOLO:
            out.append(OperatorAction.YOLO)
        if mode == OperatorAction.INHERIT:
            out.append(OperatorAction.INHERIT)
        return out

    @staticmethod
    def speak_line(actions: list[str] | None = None) -> str | None:
        names = (
            actions if actions is not None else OperatorAction.actions()
        )
        if not names:
            return None
        return f"operator action: {','.join(names)} ({OperatorAction.SPEAK})"

    @staticmethod
    def apply_meta(meta: dict[str, Any]) -> list[str]:
        actions = OperatorAction.actions(
            str(meta.get("trust") or ""),
            str(meta.get("env_mode") or ""),
        )
        if actions:
            meta["operator_actions"] = actions
        return actions

    @staticmethod
    def event_fields(actions: list[str] | None = None) -> dict[str, list[str]]:
        names = (
            actions if actions is not None else OperatorAction.actions()
        )
        if not names:
            return {}
        return {"operator_actions": names}

    @staticmethod
    def doctor_lines(
        trust: str | None = None,
        env_mode: str | None = None,
        parent: dict[str, str] | None = None,
    ) -> list[str]:
        lines = [
            "operator      yolo + inherit are audited operator actions "
            "(not silent defaults)"
        ]
        active = OperatorAction.actions(
            trust=trust, env_mode=env_mode, parent=parent
        )
        if active:
            lines.append(f"active        {','.join(active)}")
        return lines


class WriteFloor:
    """Residual packs get a documented non-yolo write-floor by default.

    Reuse: TRUST_PROFILES / _TRUST_FLAGS / YOLO_FLAGS / OperatorAction /
    resolve_trust_profile. Opening a field that requires residuals is the
    consent — no ORDER key, no new CLI. Explicit OF_TRUST=conservative
    opts out. yolo stays ask-first OperatorAction for every harness.

    Capable adapters (those with _TRUST_FLAGS auto-edit): apply those
    flags in build_spawn_argv. Unsupported adapters: speak WARN + named
    next — never invent Cursor/OpenCode/Orca permission flags,
    never silent fail, never edit/commit host settings.
    """

    PROFILE = "auto-edit"
    WANT = frozenset({"auto-edit", "auto"})
    KIND = "write_floor"
    UNSUPPORTED_KIND = "write_floor_unsupported"
    HOST_KIND = "host_allowlist"
    CLAUDE_SETTINGS = ".claude/settings.local.json"
    NEXT = {
        "cursor": (
            "no accept-edits flag; residual write depends on host Write "
            "(#200). next: ask OF_TRUST=yolo (--force) or residual-capable "
            "OF_AGENT --adapter generic"
        ),
        "opencode": (
            "--auto is yolo-only. next: ask OF_TRUST=yolo or "
            "residual-capable OF_AGENT --adapter generic"
        ),
        "orca": (
            "task-create has no trust argv; real perms are on the Host "
            "interactive worker path (not a fake --permission). next: "
            "residual-capable OF_AGENT"
        ),
        "generic": (
            "OF_TRUST is OF_AGENT's job. residual-capable OF_AGENT must "
            "include write approvals"
        ),
    }

    @staticmethod
    def capable(adapter: str) -> bool:
        return bool((_TRUST_FLAGS.get(adapter) or {}).get(WriteFloor.PROFILE))

    @staticmethod
    def wants(profile: str | None = None) -> bool:
        return (profile or resolve_trust_profile()) in WriteFloor.WANT

    @staticmethod
    def applied(adapter: str, profile: str | None = None) -> bool:
        return WriteFloor.capable(adapter) and WriteFloor.wants(profile)

    @staticmethod
    def next_action(adapter: str) -> str | None:
        return WriteFloor.NEXT.get(adapter)

    @staticmethod
    def speak_line(adapter: str, profile: str | None = None) -> str | None:
        if WriteFloor.applied(adapter, profile):
            return None
        if not WriteFloor.wants(profile):
            return None
        nxt = WriteFloor.next_action(adapter)
        if not nxt:
            return None
        return f"write-floor unsupported for {adapter}: {nxt}"

    @staticmethod
    def host_advisory(adapter: str, root: Path | None = None) -> str | None:
        """Read-only Claude allow-list check. Never create or edit the file."""
        if adapter != "claude":
            return None
        path = (root or Path.cwd()) / WriteFloor.CLAUDE_SETTINGS
        try:
            if not path.is_file():
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError):
            return None
        perms = data.get("permissions") if isinstance(data, dict) else None
        if not isinstance(perms, dict):
            return None
        deny = perms.get("deny")
        if not isinstance(deny, list):
            return None
        hits: list[str] = []
        for item in deny:
            text = str(item).strip()
            if not text:
                continue
            lower = text.lower()
            tool = lower.split("(", 1)[0]
            if tool not in {"write", "edit", "bash"}:
                continue
            scoped = "(" in lower
            covers = (not scoped) or "orderfield" in lower or "(*)" in lower
            if covers:
                hits.append(text)
            if len(hits) >= 4:
                break
        if not hits:
            return None
        return (
            f"{WriteFloor.CLAUDE_SETTINGS} deny may block residual under "
            f".orderfield/ ({', '.join(hits)}); advisory only — do not "
            "edit/commit host settings"
        )

    @staticmethod
    def apply_meta(
        meta: dict[str, Any], adapter: str, profile: str | None = None
    ) -> bool:
        resolved = profile or str(meta.get("trust") or resolve_trust_profile())
        applied = WriteFloor.applied(adapter, resolved)
        meta["write_floor"] = applied
        nxt = WriteFloor.next_action(adapter)
        if WriteFloor.wants(resolved) and nxt and not applied:
            meta["write_floor_next"] = nxt
        return applied

    @staticmethod
    def event_fields(
        adapter: str, profile: str | None = None
    ) -> dict[str, Any]:
        resolved = profile or resolve_trust_profile()
        fields: dict[str, Any] = {
            "write_floor": WriteFloor.applied(adapter, resolved),
        }
        nxt = WriteFloor.next_action(adapter)
        if WriteFloor.wants(resolved) and nxt and not fields["write_floor"]:
            fields["write_floor_next"] = nxt
        return fields

    @staticmethod
    def doctor_lines() -> list[str]:
        capable = [
            name
            for name in ADAPTER_ORDER
            if name != "generic" and WriteFloor.capable(name)
        ]
        unsupported = [
            name for name in ADAPTER_ORDER if WriteFloor.next_action(name)
        ]
        return [
            f"write-floor   {WriteFloor.PROFILE} default for residual packs "
            f"({','.join(capable)})",
            f"opt-out       {TRUST_ENV}=conservative",
            f"unsupported   {','.join(unsupported)} speak WARN + named next",
            f"host          {WriteFloor.CLAUDE_SETTINGS} advisory only; "
            "never edit",
        ]


class SensorTrust:
    """Read-only sensor trust for explorer / adversary / verifier (#294 part).

    Dogfood: the write-floor (claude ``acceptEdits``) denied ``npm test`` /
    lint / typecheck / ``gh`` / ``shasum`` in headless sensors, so every
    explorer ended ``blocked``. Sensors need to *run* read-only commands and
    write only their own scratch dir plus their exact residual path — never
    ORDER, state or wal/ (``write_globs``). Applies only when
    the resolved profile is the default write-floor (auto-edit / auto);
    explicit conservative / plan / yolo are never overridden.

    Per harness (argv/env only; host settings are never edited):
      claude   --permission-mode dontAsk + --allowedTools allowlist
      qwen     --approval-mode auto-edit + --allowed-tools=run_shell_command(...)
      grok     --permission-mode dontAsk + --allow/--deny rules
               (Bash prefix allowlist, read-only git branch forms,
                Edit/Write scratch+residual globs, destructive shell denies)
      opencode OPENCODE_CONFIG_CONTENT V2 ``permissions`` allowlist
               (read-only shell/edit floor; subagent deny unless allow_nested)
      codex    --sandbox workspace-write (commands run; writes not confined
               to the child's scratch — collect ScopeWrite is the backstop)
      cursor / agy / orca: no allowlist argv → write-floor as before
               plus a leader-directed WARN. generic: OF_AGENT's job.
    """

    ROLES = frozenset({"explorer", "adversary", "verifier"})
    KIND = "sensor_trust"
    # Read-only commands a sensor may run (prefix match per harness syntax).
    COMMANDS = (
        "npm test", "npm run test", "npm run lint", "npm run typecheck",
        "npm run check", "npm run build", "npm audit", "npm ls", "npx tsc",
        "npx eslint", "npx vitest run", "npx jest",
        "pnpm test", "pnpm run test", "pnpm lint", "pnpm run lint",
        "pnpm typecheck", "pnpm run typecheck", "pnpm audit",
        "yarn test", "yarn lint", "yarn typecheck", "yarn audit",
        "bun test", "pytest", "python -m pytest", "python3 -m pytest",
        "python3 -m unittest", "ruff check", "mypy", "cargo test",
        "cargo check", "cargo clippy", "go test", "go vet",
        "git status", "git log", "git diff", "git show", "git branch",
        "git rev-parse", "git ls-files", "git blame",
        "gh pr view", "gh pr list", "gh pr diff", "gh pr checks",
        "gh issue view", "gh issue list", "gh run view", "gh run list",
        # No bare `gh api`: a read-only sensor keeps the operator's gh credentials
        # (HOME is forwarded) and `gh api -X POST|DELETE` would mutate GitHub state.
        # The gh read subcommands above cover a sensor's needs.
        "shasum", "sha256sum", "ls", "cat", "wc", "head",
        "tail", "rg", "grep", "find",
    )
    # opencode shell rules are last-match-wins glob patterns. Exact read-only
    # branch forms only (no prefixes: extra flags like -D/-m/-c must fall to deny).
    OPENCODE_BRANCH_ALLOW = (
        "git branch", "git branch -a", "git branch --all",
        "git branch -r", "git branch --remotes",
        "git branch -v", "git branch -vv", "git branch -av", "git branch -rv",
        "git branch --list", "git branch -l", "git branch --show-current",
        "git branch --no-color", "git branch --no-column",
    )
    OPENCODE_SHELL_DENY = (
        # redirection, substitution, chaining and heredoc-free writes
        "*>*", "*<(*", "*$(*", "*`*", "*\n*", "*\r*",
        "*;*", "*&&*", "*||*",
        # write flags and destructive command tokens
        "*--output*", "*--ext-diff*", "*--textconv*",
        "find *-delete*", "find *-exec*", "find *-ok*",
        "find *-fprint*", "find *-fls*", "rg *--pre*",
        "*|*tee*", "*|*dd *", "*|*cp *", "*|*mv *", "*|*rm *",
        "*|*mkdir*", "*|*touch*", "*|*chmod*", "*|*chown*", "*|*ln *",
    )
    CLAUDE_TOOLS = ("Read", "Grep", "Glob", "LS")
    GROK_READ_RULES = ("Read", "Grep")
    # Grok deny rules win over allow rules (README --allow/--deny). Shell
    # globs are single-level * on the command string; deny chaining,
    # redirection, destructive tools and write-shaped git branch flags.
    GROK_SHELL_DENY = (
        "Bash(*;*)", "Bash(*&&*)", "Bash(*||*)", "Bash(*|*)",
        "Bash(*>*)", "Bash(*<(*)", "Bash(*$(*)", "Bash(*`*)",
        "Bash(*--output*)", "Bash(*--ext-diff*)", "Bash(*--textconv*)",
        "Bash(rm *)", "Bash(sudo *)",
        "Bash(find *-delete*)", "Bash(find *-exec*)", "Bash(find *-ok*)",
        "Bash(git branch -d*)", "Bash(git branch -D*)",
        "Bash(git branch -m*)", "Bash(git branch -M*)",
        "Bash(git branch -c*)", "Bash(git branch -C*)",
        "Bash(git branch -f*)", "Bash(git branch -t*)",
        "Bash(git branch -u*)", "Bash(git branch --set-upstream*)",
        "Bash(git branch --delete*)", "Bash(git branch --move*)",
        "Bash(git branch --copy*)", "Bash(git branch --force*)",
        "Bash(git branch --edit-description*)",
        "Bash(git branch --unset-upstream*)",
        "Bash(git branch --track*)", "Bash(git branch --no-track*)",
        "Bash(git branch --create-reflog*)",
        "Bash(git branch --color*)", "Bash(git branch --abbrev*)",
        "Bash(git branch --format*)",
    )
    NEXT = {
        "cursor": (
            "no allowlist argv; sensor keeps the write-floor (test/lint may "
            "be denied). next: leader re-runs the named sensor commands or "
            "packs this role on claude/qwen/codex"
        ),
        "agy": (
            "no allowlist argv (accept-edits only). next: leader re-runs the "
            "named sensor commands or packs this role on "
            "claude/qwen/codex"
        ),
        "opencode": (
            "opencode v2 OPENCODE_CONFIG_CONTENT permissions could not be "
            "injected (invalid or incompatible existing config); sensor runs "
            "unconfined. next: fix or unset OPENCODE_CONFIG_CONTENT, or pack "
            "this role on claude/qwen/codex"
        ),
        "orca": "task-create has no trust argv; sensor perms stay on the Orca worker",
        "generic": "OF_TRUST is OF_AGENT's job; include read-only command approvals",
    }

    @staticmethod
    def applies(adapter: str, profile: str | None, packet: Any) -> bool:
        role = str((packet or {}).get("role") or "") if isinstance(packet, dict) else ""
        resolved = profile or resolve_trust_profile()
        return role in SensorTrust.ROLES and resolved in WriteFloor.WANT

    @staticmethod
    def write_globs(packet: Any, home_rel: str = ".orderfield") -> list[str]:
        """The child's scratch dir and exact residual path, project-relative.

        ``home_rel`` maps canonical ``.orderfield/`` onto a nested field home.
        """
        def physical(rel: Any) -> str:
            text = str(rel or "").strip()
            if text.startswith(".orderfield/") and not text.startswith(".orderfield/fields/"):
                return home_rel.rstrip("/") + text[len(".orderfield"):]
            return text

        pkt = packet if isinstance(packet, dict) else {}
        out: list[str] = []
        scratch = physical(pkt.get("scratch_dir")).rstrip("/")
        if scratch:
            out.append(f"{scratch}/**")
        residual = physical(pkt.get("residual_path"))
        if residual:
            out.append(residual)
        return out

    @staticmethod
    def claude_allowed(writes: list[str]) -> str:
        rules = list(SensorTrust.CLAUDE_TOOLS)
        for cmd in SensorTrust.COMMANDS:
            rules.append(f"Bash({cmd})")
            rules.append(f"Bash({cmd} *)")
        for glob in writes:
            # Claude rule paths: ./ is the cwd, // is the filesystem root.
            ref = f"/{glob}" if glob.startswith("/") else f"./{glob}"
            rules.append(f"Edit({ref})")
            rules.append(f"Write({ref})")
        return ",".join(rules)

    @staticmethod
    def grok_rules(writes: list[str]) -> tuple[list[str], list[str]]:
        """Documented grok --allow / --deny rules for a read-only sensor."""
        allowed: list[str] = list(SensorTrust.GROK_READ_RULES)
        for cmd in SensorTrust.COMMANDS:
            if cmd == "git branch":
                # Prefix-matching git branch would allow -D/-m/-c writes;
                # allow only the exact read-only forms below.
                continue
            allowed.append(f"Bash({cmd})")
            allowed.append(f"Bash({cmd}:*)")
        for pat in SensorTrust.OPENCODE_BRANCH_ALLOW:
            allowed.append(f"Bash({pat})")
        for glob in writes:
            text = str(glob or "").strip()
            if text:
                ref = text if text.startswith("/") else f"./{text}"
                allowed.append(f"Edit({ref})")
                allowed.append(f"Write({ref})")
        denied = [*SensorTrust.GROK_SHELL_DENY, "WebFetch", "MCPTool"]
        return allowed, denied

    @staticmethod
    def flags(
        adapter: str,
        profile: str | None,
        packet: Any,
        writes: list[str] | None = None,
    ) -> list[str] | None:
        """Sensor argv replacing trust_flags, or None (use trust_flags)."""
        if not SensorTrust.applies(adapter, profile, packet):
            return None
        if adapter == "claude":
            return [
                "--permission-mode",
                "dontAsk",
                "--allowedTools",
                SensorTrust.claude_allowed(
                    SensorTrust.write_globs(packet) if writes is None else writes
                ),
            ]
        if adapter == "qwen":
            out = ["--approval-mode", "auto-edit"]
            for cmd in SensorTrust.COMMANDS:
                out.append(f"--allowed-tools=run_shell_command({cmd})")
            return out
        if adapter == "grok":
            globs = SensorTrust.write_globs(packet) if writes is None else writes
            allowed, denied = SensorTrust.grok_rules(globs)
            out = ["--permission-mode", "dontAsk"]
            for rule in allowed:
                out.extend(["--allow", rule])
            for rule in denied:
                out.extend(["--deny", rule])
            return out
        return None

    OPENCODE_ENV = "OPENCODE_CONFIG_CONTENT"
    OPENCODE_MARKER = "_orderfield_trust"

    @staticmethod
    def opencode_rules(
        profile: str | None,
        packet: Any,
        writes: list[str] | None = None,
        outside: Path | None = None,
    ) -> list[dict[str, str]]:
        """Ordered V2 permission rules; later matches win over base allow.

        ``outside`` is the field home of a child that runs in a recorded
        worktree: headless runs cannot answer the external_directory ask."""
        pkt = packet if isinstance(packet, dict) else {}
        rules: list[dict[str, str]] = []
        if outside is not None:
            rules.append({
                "action": "external_directory",
                "resource": f"{outside.resolve()}/*",
                "effect": "allow",
            })
        if SensorTrust.applies("opencode", profile, packet):
            globs = SensorTrust.write_globs(packet) if writes is None else writes
            rules.append({"action": "edit", "resource": "*", "effect": "deny"})
            for glob in globs:
                text = str(glob or "").strip()
                if text:
                    rules.append({"action": "edit", "resource": text, "effect": "allow"})
            rules.append({"action": "shell", "resource": "*", "effect": "deny"})
            for cmd in SensorTrust.COMMANDS:
                if cmd == "git branch":
                    continue
                rules.append({"action": "shell", "resource": f"{cmd} *", "effect": "allow"})
            for pat in SensorTrust.OPENCODE_BRANCH_ALLOW:
                rules.append({"action": "shell", "resource": pat, "effect": "allow"})
            for pat in SensorTrust.OPENCODE_SHELL_DENY:
                rules.append({"action": "shell", "resource": pat, "effect": "deny"})
            for action in ("webfetch", "websearch"):
                rules.append({"action": action, "resource": "*", "effect": "deny"})
        if not pkt.get("allow_nested"):
            rules.append({"action": "subagent", "resource": "*", "effect": "deny"})
        return rules

    @staticmethod
    def _opencode_plan(
        existing: str | None, rules: list[dict[str, str]]
    ) -> tuple[str, str | None]:
        """Plan the per-spawn OPENCODE_CONFIG_CONTENT update.

        Returns ``(action, value)`` with action set/keep/remove/refused.
        A config generated by this module carries the original operator base
        under OPENCODE_MARKER, so a nested child replaces inherited rules
        instead of stacking its parent's scratch/allowlist permissions.
        """
        raw = str(existing or "").strip()
        base: dict[str, Any] = {}
        marked = False
        if raw:
            try:
                loaded = json.loads(raw)
            except json.JSONDecodeError:
                return "refused", None
            if not isinstance(loaded, dict):
                return "refused", None
            marker = loaded.get(SensorTrust.OPENCODE_MARKER)
            if isinstance(marker, dict) and marker.get("v") == 1 and "base" in marker:
                marked = True
                stored = marker.get("base")
                if stored is None:
                    base = {}
                elif isinstance(stored, dict):
                    base = dict(stored)
                    base.pop(SensorTrust.OPENCODE_MARKER, None)
                else:
                    return "refused", None
            else:
                base = loaded
        prior = base.get("permissions")
        if prior is not None and not isinstance(prior, list):
            return "refused", None
        if not rules:
            if not marked:
                return "keep", existing
            if base:
                return "set", json.dumps(base, separators=(",", ":"))
            return "remove", None
        merged: list[Any] = list(prior or []) + list(rules)
        out = dict(base)
        out["permissions"] = merged
        out[SensorTrust.OPENCODE_MARKER] = {
            "v": 1,
            "base": dict(base) if base else None,
        }
        return "set", json.dumps(out, separators=(",", ":"))

    @staticmethod
    def env(
        adapter: str,
        profile: str | None,
        packet: Any,
        writes: list[str] | None = None,
        *,
        existing: str | None = None,
        outside: Path | None = None,
    ) -> dict[str, str | None]:
        if adapter != "opencode":
            return {}
        rules = SensorTrust.opencode_rules(profile, packet, writes, outside)
        raw = os.environ.get(SensorTrust.OPENCODE_ENV) if existing is None else existing
        action, value = SensorTrust._opencode_plan(raw, rules)
        if action == "set":
            return {SensorTrust.OPENCODE_ENV: value}
        if action == "remove":
            return {SensorTrust.OPENCODE_ENV: None}
        return {}

    @staticmethod
    def mode(
        adapter: str,
        profile: str | None,
        packet: Any,
        *,
        existing: str | None = None,
    ) -> str | None:
        """Meta label: allowlist / sandbox / unconfined / unsupported / None."""
        if not SensorTrust.applies(adapter, profile, packet):
            return None
        if adapter in {"claude", "qwen", "grok"}:
            return "allowlist"
        if adapter == "opencode":
            rules = SensorTrust.opencode_rules(profile, packet)
            raw = (
                os.environ.get(SensorTrust.OPENCODE_ENV)
                if existing is None
                else existing
            )
            action, _ = SensorTrust._opencode_plan(raw, rules)
            return "unconfined" if action == "refused" else "allowlist"
        if adapter == "codex":
            return "sandbox-workspace-write"
        return "unsupported"

    @staticmethod
    def speak_line(
        adapter: str,
        profile: str | None,
        packet: Any,
        *,
        existing: str | None = None,
    ) -> str | None:
        label = SensorTrust.mode(adapter, profile, packet, existing=existing)
        if label == "unconfined":
            return (
                f"sensor-trust unconfined for {adapter}: "
                f"{SensorTrust.NEXT.get(adapter)}"
            )
        if label != "unsupported":
            return None
        nxt = SensorTrust.NEXT.get(adapter)
        return f"sensor-trust unsupported for {adapter}: {nxt}" if nxt else None



def spawn_env(adapter: str, parent: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for a spawned child: allowlist, not the parent's whole env.

    Extra names and inherit mode still exclude the leader's WAL credentials."""
    from of.wal import OF_LEADER_KEY_ENV, OF_LEADER_TOKEN_ENV

    source = os.environ if parent is None else parent
    src = {
        key: value for key, value in source.items()
        if key.upper() not in (OF_LEADER_KEY_ENV, OF_LEADER_TOKEN_ENV)
    }
    extra_raw = (src.get(SPAWN_ENV_VAR) or "").strip()
    if spawn_env_mode(src) == "inherit":
        return src
    extra = {n.strip() for n in extra_raw.split(",") if n.strip()}
    prefixes = SPAWN_ENV_BASE_PREFIXES + tuple(SPAWN_ENV_ADAPTER_PREFIXES.get(adapter, ()))
    out: dict[str, str] = {}
    for key, value in src.items():
        if key in SPAWN_ENV_BASE_NAMES or key in extra or key.startswith(prefixes):
            out[key] = value
    if adapter == "opencode" and src.get(SPAWN_FREE_MODELS_VAR) not in SPAWN_FREE_MODELS_ON:
        # v2 native (probes 0.9.16): children run --standalone, so this env
        # applies per spawn. Default keeps free endpoints (they train on
        # request data) out of headless children — a loud billing/config
        # error beats a silent free fallback. OF_SPAWN_FREE_MODELS=1 opts in.
        out["OPENCODE_DISABLE_FREE_MODELS"] = "1"
    return out


# Opt-in to let orderfield opencode children use free endpoints (they may
# train on request data). Any other value keeps the default disable.
SPAWN_FREE_MODELS_VAR = "OF_SPAWN_FREE_MODELS"
SPAWN_FREE_MODELS_ON = ("1", "true", "yes")


# agy/grok headless -p blocks on host global MCP (agy has no --no-mcp).
# Inverse of OF_SPAWN_ENV=inherit: isolate is the default; inherit opts in.
SPAWN_MCP_VAR = "OF_SPAWN_MCP"
HOST_MCP_ADAPTERS = frozenset({"agy", "grok"})


class HostMcp:
    """agy/grok do not load host global MCP by default.

    Default ``isolate`` writes empty MCP configs under a private temp HOME and
    points ``HOME`` (and Windows ``USERPROFILE``) there. Real ``~/.gemini`` /
    ``~/.grok`` files are symlinked except the MCP configs.
    ``OF_SPAWN_MCP=inherit`` keeps the host HOME MCP files.
    Other adapters are ``n/a`` (claude already pulses; do not rewrite HOME).
    Not a supervisor. Not a fake ``--no-mcp`` argv. Not ``OF_SPAWN_ENV``.
    """

    ISOLATE = "isolate"
    INHERIT = "inherit"
    NA = "n/a"
    HOST = "host"
    KIND = "host_mcp"
    EMPTY_MCP = '{"mcpServers": {}}\n'
    GROK_ISOLATE_TOML = (
        "# orderfield HostMcp isolate — host global MCP off\n"
        "[compat.claude]\n"
        "mcps = false\n\n"
        "[compat.cursor]\n"
        "mcps = false\n"
    )
    AGY_MCP_RELS = (
        ".gemini/config/mcp_config.json",
        ".gemini/antigravity-cli/mcp_config.json",
    )
    OVERLAY_NAMES = frozenset({".gemini", ".grok", ".cursor"})
    GROK_SKIP_HOME = frozenset({".claude.json"})
    OVERLAY_PREFIX = "of-spawn-home-"

    @staticmethod
    def mode(adapter: str, parent: dict[str, str] | None = None) -> str:
        if adapter not in HOST_MCP_ADAPTERS:
            return HostMcp.NA
        src = os.environ if parent is None else parent
        raw = (src.get(SPAWN_MCP_VAR) or "").strip().lower()
        return HostMcp.INHERIT if raw == "inherit" else HostMcp.ISOLATE

    @staticmethod
    def speak_line(adapter: str, mode: str | None = None) -> str | None:
        chosen = mode if mode is not None else HostMcp.mode(adapter)
        if chosen != HostMcp.INHERIT:
            return None
        return (
            f"{SPAWN_MCP_VAR}=inherit: {adapter} will load host global MCP "
            f"(~/.gemini|~/.grok); isolate is the default"
        )

    @staticmethod
    def _overlaps_target(target: Path, overlay_res: Path) -> bool:
        return (
            target == overlay_res
            or target in overlay_res.parents
            or overlay_res in target.parents
        )

    @staticmethod
    def _overlaps_overlay(src: Path, overlay: Path) -> bool:
        """True when linking src could recurse into overlay or an ancestor."""
        try:
            return HostMcp._overlaps_target(src.resolve(), overlay.resolve())
        except (OSError, RuntimeError):
            return True

    @staticmethod
    def _subtree_overlaps(
        src: Path,
        overlay: Path,
        *,
        full_guard: bool = False,
        max_dirs: int = 4096,
        max_entries: int = 20000,
    ) -> bool:
        """True when the subtree holds a symlink overlapping overlay.

        Cycle-guarded traversal with generous budgets; exhausting either budget
        or failing to read a directory returns True (skip the entry, fail-closed),
        never fail-open. Normal large HOME directories (2100 files) still fit
        and link, while deep or late symlinks cannot be linked. ``full_guard``
        is kept for callers; both traversal modes use this fail-closed guard.
        """
        try:
            overlay_res = overlay.resolve()
        except (OSError, RuntimeError):
            return True
        try:
            if not src.is_dir():
                return False
        except OSError:
            return True
        queue: list[Path] = [src]
        seen: set[Path] = set()
        index = 0
        visited = 0
        entries = 0
        while index < len(queue):
            current = queue[index]
            index += 1
            try:
                resolved = current.resolve()
            except (OSError, RuntimeError):
                return True
            if resolved in seen:
                continue
            seen.add(resolved)
            if HostMcp._overlaps_target(resolved, overlay_res):
                return True
            visited += 1
            if visited > max_dirs:
                return True
            try:
                with os.scandir(current) as scan:
                    for entry in scan:
                        entries += 1
                        if entries > max_entries:
                            return True
                        try:
                            linked = entry.is_symlink()
                        except OSError:
                            return True
                        if linked:
                            try:
                                target = Path(entry.path).resolve()
                            except (OSError, RuntimeError):
                                return True
                            if HostMcp._overlaps_target(target, overlay_res):
                                return True
                            try:
                                if target.is_dir():
                                    queue.append(target)
                            except OSError:
                                return True
                        else:
                            try:
                                if entry.is_dir(follow_symlinks=False):
                                    queue.append(Path(entry.path))
                            except OSError:
                                return True
            except OSError:
                return True
        return False

    @staticmethod
    def _link_entry(
        src: Path, dest: Path, *, overlay: Path, full_guard: bool = False
    ) -> None:
        if HostMcp._overlaps_overlay(src, overlay):
            return
        if HostMcp._subtree_overlaps(src, overlay, full_guard=full_guard):
            return
        if dest.exists() or dest.is_symlink():
            return
        try:
            dest.symlink_to(src)
        except OSError:
            return

    @staticmethod
    def _link_tree(
        src: Path, dest: Path, skip: set[str], *, overlay: Path,
        full_guard: bool = False,
    ) -> None:
        if HostMcp._overlaps_overlay(src, overlay):
            return
        dest.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink():
            raise OSError(f"overlay dir is a symlink: {dest}")
        if not src.is_dir():
            return
        try:
            entries = list(src.iterdir())
        except OSError:
            return
        for entry in entries:
            if entry.name in skip:
                continue
            HostMcp._link_entry(
                entry, dest / entry.name, overlay=overlay, full_guard=full_guard
            )

    @staticmethod
    def _write_file(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or path.is_file():
            path.unlink()
        path.write_text(text, encoding="utf-8")

    @staticmethod
    def materialize(overlay: Path, real_home: Path) -> None:
        """Build an isolated HOME. Does not mutate real_home MCP files.

        Skips real paths whose resolved target is, inside, or above the overlay.
        """
        overlay.mkdir(parents=True, exist_ok=True)
        if overlay.is_symlink():
            raise OSError(f"overlay home is a symlink: {overlay}")
        try:
            home_entries = list(real_home.iterdir())
        except OSError:
            home_entries = []
        skip_home = HostMcp.OVERLAY_NAMES | HostMcp.GROK_SKIP_HOME
        for entry in home_entries:
            if entry.name in skip_home:
                continue
            HostMcp._link_entry(entry, overlay / entry.name, overlay=overlay)
        gemini = real_home / ".gemini"
        HostMcp._link_tree(
            gemini, overlay / ".gemini", {"config", "antigravity-cli"},
            overlay=overlay,
        )
        HostMcp._link_tree(
            gemini / "config", overlay / ".gemini" / "config", {"mcp_config.json"},
            overlay=overlay,
        )
        HostMcp._link_tree(
            gemini / "antigravity-cli",
            overlay / ".gemini" / "antigravity-cli",
            {"mcp_config.json"},
            overlay=overlay,
        )
        for rel in HostMcp.AGY_MCP_RELS:
            HostMcp._write_file(overlay / rel, HostMcp.EMPTY_MCP)
        HostMcp._link_tree(
            real_home / ".grok", overlay / ".grok", {"config.toml"},
            overlay=overlay,
        )
        HostMcp._write_file(overlay / ".grok" / "config.toml", HostMcp.GROK_ISOLATE_TOML)
        cursor = real_home / ".cursor"
        if cursor.is_dir():
            HostMcp._link_tree(
                cursor, overlay / ".cursor", {"mcp.json"}, overlay=overlay,
            )

    @staticmethod
    def _repo_root(scratch: Path) -> Path | None:
        """Repo root derived from scratch's .orderfield (or .git) ancestry."""
        # Lexical ancestry first: a symlinked .orderfield still marks the repo
        # root before scratch.resolve() follows the link elsewhere.
        lexical = Path(os.path.abspath(str(scratch)))
        for parent in (lexical, *lexical.parents):
            if parent.name == ".orderfield":
                return parent.parent
        try:
            resolved = scratch.resolve()
        except (OSError, RuntimeError):
            return None
        for parent in (resolved, *resolved.parents):
            if parent.name == ".orderfield":
                return parent.parent
            if (parent / ".git").exists():
                return parent
        return None

    @staticmethod
    def _temp_overlay(real: Path, scratch: Path) -> Path:
        """Private temp overlay outside real_home and the repo/scratch tree."""
        real_res = real.resolve()
        scratch_res = scratch.resolve()
        repo_root = HostMcp._repo_root(scratch)
        last: OSError | None = None
        for raw in (tempfile.gettempdir(), "/tmp", "/var/tmp"):
            if not raw:
                continue
            try:
                base = Path(raw).expanduser().resolve()
                if not base.is_dir():
                    continue
                if HostMcp._overlaps_target(base, real_res):
                    continue
                if HostMcp._overlaps_target(base, scratch_res):
                    continue
                if repo_root is not None and HostMcp._overlaps_target(
                    base, repo_root.resolve()
                ):
                    continue
                return Path(
                    tempfile.mkdtemp(prefix=HostMcp.OVERLAY_PREFIX, dir=str(base))
                )
            except OSError as exc:
                last = exc
                continue
        raise last or OSError("no temp overlay base outside HOME/repo")

    @staticmethod
    def cleanup(overlay: Path | str | None) -> None:
        """Remove a private temp overlay created by apply (never real HOME)."""
        if not overlay:
            return
        try:
            path = Path(overlay)
            if path.is_symlink():
                return
            resolved = path.resolve()
        except (OSError, RuntimeError):
            return
        if not resolved.name.startswith(HostMcp.OVERLAY_PREFIX):
            return
        bases: set[Path] = set()
        for raw in (tempfile.gettempdir(), "/tmp", "/var/tmp"):
            try:
                bases.add(Path(raw).resolve())
            except OSError:
                continue
        if resolved.parent not in bases:
            return
        shutil.rmtree(resolved, ignore_errors=True)

    @staticmethod
    def apply(
        adapter: str,
        env: dict[str, str],
        scratch: Path | None,
        *,
        home: Path | None = None,
        parent: dict[str, str] | None = None,
    ) -> str:
        """Rewrite HOME for isolate. Returns the applied mcp_mode.

        Mode is taken from ``parent`` (leader env) when given, else ``env``.
        After ``spawn_env`` the child dict has no ``OF_SPAWN_MCP``.
        """
        mode = HostMcp.mode(adapter, parent if parent is not None else env)
        if mode != HostMcp.ISOLATE:
            return mode
        if scratch is None:
            return HostMcp.HOST
        raw_home = home or env.get("HOME") or env.get("USERPROFILE")
        real = Path(raw_home) if raw_home else Path.home()
        overlay: Path | None = None
        try:
            real = real.expanduser()
            if not real.is_dir() or real.resolve() == Path("/"):
                return HostMcp.HOST
            overlay = HostMcp._temp_overlay(real, scratch)
            HostMcp.materialize(overlay, real)
        except OSError:
            if overlay is not None:
                HostMcp.cleanup(overlay)
            return HostMcp.HOST
        env["HOME"] = str(overlay)
        if "USERPROFILE" in env:
            env["USERPROFILE"] = str(overlay)
        return HostMcp.ISOLATE

    @staticmethod
    def doctor_lines() -> list[str]:
        return [
            "host-mcp      agy/grok isolate host global MCP by default",
            f"opt-in        {SPAWN_MCP_VAR}=inherit (ask; not a silent default)",
        ]


def which_bin(names: list[str]) -> str | None:
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    return None


def detect_adapters() -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    for name in ADAPTER_ORDER:
        if name == "generic":
            found[name] = GenericAgent.binary(os.environ.get("OF_AGENT"))
            continue
        found[name] = which_bin(ADAPTER_BINS[name])
    return found


def _adapter_by_bin() -> dict[str, str]:
    found: dict[str, str] = {}
    for name in ADAPTER_ORDER:
        for bin_name in ADAPTER_BINS.get(name, ()):
            found.setdefault(bin_name, name)
    return found


# Identity vars the harness puts on its own agent process.
# A config dir (CLAUDE_CONFIG_DIR, CURSOR_*) is not identity.
# Two hits at once is unknown — do not guess.
_SESSION_ENV = (
    ("OPENCODE_SESSION_ID", "opencode"),
    ("CLAUDECODE", "claude"),
)


def _env_marks_session(env: dict[str, str], key: str) -> bool:
    value = str(env.get(key) or "").strip().lower()
    return value not in ("", "0", "false", "no")


def session_harness_from(
    comms: Iterable[str], env: dict[str, str] | None = None
) -> str | None:
    """Nearest ancestor binary, else one identity env var. None when unknown.

    Not PATH order. Not ``ORDER.origin``. Not credentials.
    """
    bins = _adapter_by_bin()
    for comm in comms:
        base = Path(str(comm).strip().split()[0]).name
        if base in bins:
            return bins[base]
    source = os.environ if env is None else env
    hits = [
        name
        for key, name in _SESSION_ENV
        if _env_marks_session(source, key)
    ]
    if len(hits) == 1:
        return hits[0]
    return None


def parent_comms(limit: int = 16) -> Iterator[str]:
    """Executable names from the parent upward. Empty when lookup fails.

    Ends at the first process of another user (``login`` on macOS): the
    harness is not above it, and each lookup there costs a ``ps``.
    """
    from of.process_origin import _proc_comm, _proc_ppid, foreign_process

    pid = os.getppid()
    seen: set[int] = set()
    for _ in range(limit):
        if pid <= 1 or pid in seen:
            return
        seen.add(pid)
        if foreign_process(pid):
            return
        try:
            comm = _proc_comm(pid)
            ppid = _proc_ppid(pid)
        except OSError:
            return
        if not comm or ppid <= 0:
            return
        yield comm.strip()
        pid = ppid


def session_harness() -> str | None:
    """Adapter of this leader process. None when the walk and the env disagree or are empty."""
    return session_harness_from(parent_comms())


class AdapterDetect:
    """PATH inventory. Not authentication. Not credentials or session authority. Not readiness.

    present = binary on PATH (or OF_AGENT for generic). missing = not found.
    auth/ready stay not-verified. PATH is not a login.
    """

    PRESENT = "present"
    MISSING = "missing"
    AUTH = "not-verified"
    READY = "not-verified"
    HONESTY = "PATH≠auth"

    @staticmethod
    def inventory(
        detected: dict[str, str | None] | None = None,
        picked: str | None = None,
    ) -> list[dict[str, Any]]:
        found = detect_adapters() if detected is None else detected
        default = pick_adapter(None) if picked is None else picked
        rows: list[dict[str, Any]] = []
        for name in ADAPTER_ORDER:
            path = found.get(name)
            rows.append(
                {
                    "name": name,
                    "status": (
                        AdapterDetect.PRESENT if path else AdapterDetect.MISSING
                    ),
                    "path": path or "-",
                    "picked": name == default,
                    "auth": AdapterDetect.AUTH,
                    "ready": AdapterDetect.READY,
                }
            )
        return rows

    @staticmethod
    def names(rows: list[dict[str, Any]], status: str) -> list[str]:
        return [str(row["name"]) for row in rows if row.get("status") == status]

    @staticmethod
    def present_names(
        rows: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        rows = AdapterDetect.inventory() if rows is None else rows
        return AdapterDetect.names(rows, AdapterDetect.PRESENT)

    @staticmethod
    def none_present(rows: list[dict[str, Any]] | None = None) -> bool:
        return not AdapterDetect.present_names(rows)

    @staticmethod
    def detect_lines(
        rows: list[dict[str, Any]] | None = None,
        session: str | None = None,
    ) -> list[str]:
        rows = AdapterDetect.inventory() if rows is None else rows
        lines: list[str] = []
        picked = "none (of spawn --adapter <name> or of patch --harness <name>)"
        for row in rows:
            mark = "*" if row["picked"] else " "
            if row["picked"]:
                picked = str(row["name"])
            lines.append(
                f"{mark} {row['name']:10} {row['status']:8} {row['path']}  "
                f"auth={row['auth']}"
            )
        present = AdapterDetect.names(rows, AdapterDetect.PRESENT)
        missing = AdapterDetect.names(rows, AdapterDetect.MISSING)
        lines.append(f"present: {','.join(present) or 'none'}")
        lines.append(f"missing: {','.join(missing) or '-'}")
        lines.append(f"honesty: {AdapterDetect.HONESTY} (Partial)")
        lines.append(f"session: {session or 'unknown'}")
        lines.append(f"default: {picked}")
        if SpawnAdapterMissing.of(rows):
            lines.append(f"next: {SpawnAdapterMissing.LABEL}")
            lines.append(SpawnAdapterMissing.DETAIL)
        return lines

    @staticmethod
    def doctor_line(row: dict[str, Any], *, version: str, hint: str = "") -> str:
        mark = "*" if row["picked"] else " "
        extra = f"  {hint}" if hint else ""
        return (
            f"  {mark} {row['name']:10} {row['status']:8} path={row['path']}  "
            f"version={version}{extra}  "
            f"auth={row['auth']}  ready={row['ready']}"
        )


def default_adapter(session: str | None, detected: dict[str, str | None]) -> str:
    """What ``of spawn`` uses without --adapter. Empty: it refuses."""
    named = named_adapter(None, None, session)
    if named is not None:
        return named
    return "" if any(detected.values()) else "generic"


class SpawnAdapterMissing:
    """Zero PATH adapters and no OF_AGENT. Named next, not silent handoff.

    Implicit ``of spawn`` (pick fell to generic) refuses. Explicit
    ``--adapter generic`` / ``OF_ADAPTER=generic`` stays the paste path.
    A second ``of pack`` in the wave WARNs (pack is also Agent/handoff).
    Detect names HOLD. Handoff-to-self is not a spawned child wave.
    Not a supervisor.
    """

    KIND = "spawn_adapter_missing"
    ACTION = "hold"
    LABEL = "HOLD"
    DETAIL = (
        "no adapter on PATH; of detect then install a CLI or "
        "OF_AGENT=... --adapter generic; of handoff --packet is "
        "same-session or native Agent — not a spawned child wave"
    )
    PACK_WARN = (
        "no adapter on PATH (spawn_adapter_missing); a second packed "
        "child cannot spawn. of detect then install a CLI or "
        "OF_AGENT=... --adapter generic. of handoff --packet is "
        "same-session or native Agent — not a spawned child wave"
    )
    SPAWN_REFUSE = (
        "no adapter on PATH; HOLD: of detect then install a CLI or "
        "OF_AGENT=... --adapter generic. implicit spawn is not "
        "handoff-to-self. of spawn --adapter generic is the paste "
        "path; of handoff --packet is same-session or native Agent — "
        "not a spawned child wave"
    )

    @staticmethod
    def of(rows: list[dict[str, Any]] | None = None) -> bool:
        return AdapterDetect.none_present(rows)

    @staticmethod
    def next_lines() -> list[str]:
        return [SpawnAdapterMissing.LABEL, SpawnAdapterMissing.DETAIL]

    @staticmethod
    def explicit_generic(explicit: str | None) -> bool:
        if (explicit or "").strip() == "generic":
            return True
        return (os.environ.get("OF_ADAPTER") or "").strip() == "generic"

    @staticmethod
    def pack_notes(
        already: int, rows: list[dict[str, Any]] | None = None
    ) -> list[tuple[str, str]]:
        if already < 1 or not SpawnAdapterMissing.of(rows):
            return []
        return [(SpawnAdapterMissing.KIND, SpawnAdapterMissing.PACK_WARN)]

    UNNAMED_REFUSE = (
        "no harness is named, and PATH is not consent to launch one. "
        "On PATH: {found}. of spawn --adapter <name>, or pin it with "
        "of patch --harness <name>"
    )

    @staticmethod
    def refuse_implicit_spawn(
        *,
        explicit: str | None,
        picked: str,
        rows: list[dict[str, Any]] | None = None,
        named: str | None = "unchecked",
    ) -> None:
        if not SpawnAdapterMissing.of(rows):
            if named is None:
                found = [n for n, ok in detect_adapters().items() if ok and n != "generic"]
                die(SpawnAdapterMissing.UNNAMED_REFUSE.format(found=", ".join(found)))
            return
        if SpawnAdapterMissing.explicit_generic(explicit):
            return
        if (explicit or "").strip():
            return
        env = (os.environ.get("OF_ADAPTER") or "").strip()
        if env and env != "generic":
            return
        if picked != "generic":
            return
        die(SpawnAdapterMissing.SPAWN_REFUSE)


class _Missing:
    pass


_MISSING = _Missing()


def named_adapter(
    explicit: str | None,
    preferred: str | None = None,
    session: str | None | _Missing = _MISSING,
) -> str | None:
    """--adapter > ORDER.harness > OF_ADAPTER > OF_AGENT > session on PATH.

    ``None``: nobody chose a harness, so ``of spawn`` must not launch one.
    ``session`` is the leader process (``session_harness``). The disk pin
    outranks ambient env; spawn warns on the conflict. A session whose
    binary is missing stays off the default.
    """
    if explicit:
        return explicit
    if preferred in ADAPTER_ORDER:
        return preferred
    env = os.environ.get("OF_ADAPTER")
    if env:
        return env
    if (os.environ.get("OF_AGENT") or "").strip():
        return "generic"
    if isinstance(session, _Missing):
        session = session_harness()
    if (
        isinstance(session, str)
        and session in ADAPTER_ORDER
        and session != "generic"
        and detect_adapters().get(session)
    ):
        return session
    return None


def pick_adapter(
    explicit: str | None,
    preferred: str | None = None,
    session: str | None | _Missing = _MISSING,
) -> str:
    """``named_adapter``, else the first on PATH. ``of spawn`` refuses that
    fallback (``refuse_implicit_spawn``); it only labels a dry preflight."""
    named = named_adapter(explicit, preferred, session)
    if named is not None:
        return named
    detected = detect_adapters()
    for name in ADAPTER_ORDER:
        if detected.get(name):
            return name
    return "generic"


class AdapterHints:
    """Consented model/tier hints. Disk write, then argv passthrough.

    Not a model router, not a process supervisor, not a catalog of every
    provider id. Claude gets stable harness aliases for a tier. Codex,
    Grok, agy, and opencode pass ``--model`` only when the packet names
    one (tier-only is no-op). Cursor has no cheap/frontier alias (catalog
    has no frontier row) — a consented tier without ``--model`` refuses
    so spawn cannot go QUIET with no log. Orca ``task-create`` has no
    model flag — hint stays on disk, spawn no-ops. No invented
    cheap/frontier ids for cursor/grok/agy/opencode.
    """

    TIERS = ("cheap", "frontier")
    CONSENTS = ("field", "wave")
    MODEL_FLAG_ADAPTERS = frozenset({"claude", "codex", "cursor", "grok", "agy", "opencode"})
    TIER_ALIASES = {
        "claude": {"cheap": "haiku", "frontier": "opus"},
    }
    # Cursor CLI without --model after a consented tier hangs QUIET
    # (no log, no residual). Do not invent a frontier alias.
    TIER_NEED_MODEL = frozenset({"cursor"})
    ROLE_TIER = {
        "explorer": "cheap",
        "synthesizer": "cheap",
        "implementer": "frontier",
        "adversary": "frontier",
        "verifier": "frontier",
    }
    MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")

    @staticmethod
    def normalize_consent(raw: str) -> str:
        value = str(raw or "").strip().lower()
        if value in ("off", "-", "none", ""):
            return "off"
        if value not in AdapterHints.CONSENTS:
            die(f"--model-hints must be field, wave, or off; got {raw!r}")
        return value

    @staticmethod
    def normalize_tier(raw: str, *, flag: str = "--model-tier") -> str:
        value = str(raw or "").strip().lower()
        if value not in AdapterHints.TIERS:
            die(f"{flag} must be cheap or frontier; got {raw!r}")
        return value

    @staticmethod
    def normalize_model(raw: str, *, flag: str = "--model") -> str:
        value = str(raw or "").strip()
        if not AdapterHints.MODEL_RE.fullmatch(value):
            die(
                f"{flag} must be a harness model id (letters, digits, "
                f"._:/-; no spaces); got {raw!r}"
            )
        return value

    @staticmethod
    def role_tier(role: str) -> str:
        return AdapterHints.ROLE_TIER.get(str(role or ""), "frontier")

    @staticmethod
    def supports(adapter: str) -> bool:
        return adapter in AdapterHints.MODEL_FLAG_ADAPTERS

    @staticmethod
    def inherit_ok(order: dict[str, Any], wave: int) -> bool:
        hints = order.get("adapter_hints")
        if not isinstance(hints, dict):
            return False
        consent = str(hints.get("consent") or "")
        if consent == "field":
            return True
        if consent == "wave":
            return int(hints.get("wave") or 0) == int(wave)
        return False

    @staticmethod
    def document(*, tier: str | None = None, model: str | None = None) -> dict[str, str]:
        out: dict[str, str] = {}
        if tier:
            out["tier"] = AdapterHints.normalize_tier(tier)
        if model:
            out["model"] = AdapterHints.normalize_model(model)
        return out

    @staticmethod
    def resolve_pack(
        order: dict[str, Any],
        wave: int,
        role: str,
        pack_tier: str | None = None,
        pack_model: str | None = None,
    ) -> dict[str, str] | None:
        explicit_tier = str(pack_tier or "").strip() or None
        explicit_model = str(pack_model or "").strip() or None
        if explicit_tier or explicit_model:
            return AdapterHints.document(tier=explicit_tier, model=explicit_model)
        if not AdapterHints.inherit_ok(order, wave):
            return None
        raw = order.get("adapter_hints")
        hints = raw if isinstance(raw, dict) else {}
        field_tier = str(hints.get("tier") or "").strip() or None
        field_model = str(hints.get("model") or "").strip() or None
        return AdapterHints.document(
            tier=field_tier or AdapterHints.role_tier(role),
            model=field_model,
        )

    @staticmethod
    def apply_patch(
        order: dict[str, Any],
        wave: int,
        consent: str | None = None,
        tier: str | None = None,
        model: str | None = None,
    ) -> bool:
        has_consent = consent is not None
        has_tier = tier is not None
        has_model = model is not None
        if not (has_consent or has_tier or has_model):
            return False
        scope = AdapterHints.normalize_consent(consent) if has_consent else None
        if scope == "off":
            if has_tier or has_model:
                die("--model-hints off cannot set --model-tier or --model")
            if "adapter_hints" in order:
                del order["adapter_hints"]
                return True
            return False
        existing = order.get("adapter_hints")
        if not isinstance(existing, dict):
            existing = {}
        current = str(existing.get("consent") or "")
        if scope is None and current not in AdapterHints.CONSENTS:
            die(
                "consent first: of patch --model-hints field|wave "
                "(or of pack --model-tier / --model on one packet)"
            )
        hints: dict[str, Any] = dict(existing)
        if scope in AdapterHints.CONSENTS:
            hints["consent"] = scope
            if scope == "wave":
                hints["wave"] = int(wave)
            else:
                hints.pop("wave", None)
        if has_tier:
            hints["tier"] = AdapterHints.normalize_tier(tier or "")
        if has_model:
            hints["model"] = AdapterHints.normalize_model(model or "")
        if hints == existing:
            return False
        order["adapter_hints"] = hints
        return True

    @staticmethod
    def spawn_model(adapter: str, packet: dict[str, Any]) -> str | None:
        if not AdapterHints.supports(adapter):
            return None
        hints = packet.get("adapter_hints")
        if not isinstance(hints, dict):
            return None
        model = str(hints.get("model") or "").strip()
        if model:
            return model
        tier = str(hints.get("tier") or "").strip()
        aliases = AdapterHints.TIER_ALIASES.get(adapter) or {}
        return aliases.get(tier)

    @staticmethod
    def hints_of(packet_or_hints: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(packet_or_hints, dict):
            return None
        nested = packet_or_hints.get("adapter_hints")
        if isinstance(nested, dict):
            return nested
        if "tier" in packet_or_hints or "model" in packet_or_hints:
            return packet_or_hints
        return None

    @staticmethod
    def require_named_model(
        adapter: str | None,
        packet_or_hints: dict[str, Any] | None,
        *,
        verb: str = "spawn",
    ) -> None:
        """Refuse cursor tier-only. Named model or a documented alias is enough.

        Catalog has no cursor frontier row. Do not invent one. Claude
        aliases stay. Grok/agy/codex stay documented no-op.
        """
        if not adapter or adapter not in AdapterHints.TIER_NEED_MODEL:
            return
        hints = AdapterHints.hints_of(packet_or_hints)
        if not isinstance(hints, dict):
            return
        if AdapterHints.spawn_model(adapter, {"adapter_hints": hints}):
            return
        tier = str(hints.get("tier") or "").strip()
        if not tier:
            return
        die(
            f"{adapter} has no {tier} alias; pass --model NAME "
            f"(catalog: no {adapter} {tier} row). "
            f"refusing {verb} that would omit --model"
        )

    # Documented agy levels, lightest to heaviest. `max` is model-dependent;
    # the CLI still refuses a level that model does not publish.
    EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max")
    EFFORTS = frozenset(EFFORT_ORDER)
    DEFAULT_EFFORT = "medium"

    @staticmethod
    def effort_suffix(model: str) -> str | None:
        """Last hyphen segment when it is a documented effort. Else None."""
        text = str(model or "").strip()
        head, sep, tail = text.rpartition("-")
        if not sep or not head:
            return None
        folded = tail.casefold()
        if folded in AdapterHints.EFFORTS:
            return folded
        return None

    @staticmethod
    def normalize_effort(raw: str, *, where: str) -> str:
        """Blank stays blank. An unknown name dies before argv is built."""
        effort = str(raw or "").strip()
        if not effort:
            return ""
        if effort not in AdapterHints.EFFORTS:
            names = "|".join(AdapterHints.EFFORT_ORDER)
            if where.startswith("pack"):
                tail = "children default medium"
            else:
                tail = "refusing spawn that would omit a valid --effort"
            die(f"{where} must be {names} (got {effort!r}); {tail}")
        return effort

    @staticmethod
    def refuse_effort_conflict(model: str, effort: str, *, where: str) -> str | None:
        """Suffix and hint are one fact. Disagreement dies before argv."""
        suffix = AdapterHints.effort_suffix(model)
        if suffix and effort and effort != suffix:
            die(
                f"agy effort conflict: model {model!r} carries {suffix} "
                f"but adapter_hints.effort is {effort!r}; "
                f"refusing {where} that would emit both"
            )
        return suffix

    @staticmethod
    def agy_model_flags(model: str, packet: dict[str, Any]) -> list[str]:
        """One effort channel. A suffix owns it; a bare id gets --effort."""
        hints = packet.get("adapter_hints")
        raw = ""
        if isinstance(hints, dict):
            raw = str(hints.get("effort") or "")
        effort = AdapterHints.normalize_effort(raw, where="agy --effort")
        suffix = AdapterHints.refuse_effort_conflict(model, effort, where="spawn")
        if suffix:
            return ["--model", model]
        return [
            "--model",
            model,
            "--effort",
            effort or AdapterHints.DEFAULT_EFFORT,
        ]

    @staticmethod
    def agy_print_timeout(seconds: int | None) -> str:
        """agy's own print clock. 0s waits for the turn: of spawn watches it."""
        if not seconds or seconds <= 0:
            return "0s"
        mins, secs = divmod(int(seconds), 60)
        if not secs:
            return f"{mins}m"
        return f"{mins}m{secs}s" if mins else f"{secs}s"

    @staticmethod
    def spawn_flags(adapter: str, packet: dict[str, Any]) -> list[str]:
        name = AdapterHints.spawn_model(adapter, packet)
        if name:
            if adapter == "agy":
                return AdapterHints.agy_model_flags(name, packet)
            return ["--model", name]
        AdapterHints.require_named_model(adapter, packet, verb="spawn")
        return []

    @staticmethod
    def format_line(hints: Any) -> str:
        if not isinstance(hints, dict) or not hints:
            return ""
        parts: list[str] = []
        consent = str(hints.get("consent") or "").strip()
        if consent:
            extra = ""
            if consent == "wave" and hints.get("wave"):
                extra = f"@{hints.get('wave')}"
            parts.append(f"{consent}{extra}")
        if hints.get("tier"):
            parts.append(str(hints["tier"]))
        if hints.get("model"):
            parts.append(str(hints["model"]))
        if hints.get("effort"):
            parts.append(str(hints["effort"]))
        return " ".join(parts)

    @staticmethod
    def doctor_lines() -> list[str]:
        passing = ",".join(sorted(AdapterHints.MODEL_FLAG_ADAPTERS))
        return [
            f"pass        {passing} (--model)",
            "no-op       orca (task-create has no --model), qwen, generic",
            "aliases     claude cheap=haiku frontier=opus",
            "refuse      cursor tier-only (no alias; pass --model)",
            "default     off (of patch --model-hints field|wave)",
        ]


class QuotaSignal:
    """Documented harness stop text. Read only from ``SpawnRecord.outcome_for``.

    A phrase counts when that vendor's docs say the CLI shows it because a
    quota or a rate limit stopped the turn. Adapters with no such citation
    are absent and keep ``nonzero_exit`` / ``timeout`` / QUIET.

    Claude Code shows these after its own retries. Headless prints the
    failure on stdout and exits non-zero:
    https://code.claude.com/docs/en/errors
    https://code.claude.com/docs/en/headless

    Antigravity print mode writes the failure to stderr and, for json
    output, to ``status`` / ``error``. The changelog names the stop sentences:
    https://antigravity.google/docs/cli/headless
    https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md

    Not encoded (no documented CLI stop string): codex, cursor, grok,
    opencode, orca, qwen, generic.
    """

    PHRASES: dict[str, tuple[str, ...]] = {
        "claude": (
            "You've hit your session limit",
            "You've hit your weekly limit",
            "You've hit your Opus limit",
            "You've hit your Sonnet limit",
            "You've hit your monthly spend limit",
            "You've hit your individual spend limit",
            "You've hit your org's monthly spend limit",
            "You've hit your channel's monthly spend limit",
            "You've hit your team's shared budget",
            "You've hit your individual usage limit",
            "spend limit reached",
            "This request exceeds your group's budget",
            "Request rejected (429)",
            "Server is temporarily limiting requests",
            "Credit balance is too low",
            "Credit balance too low",
            "Usage credits ran out before the response was finished.",
        ),
        "agy": (
            "Your organization's prepaid balance is insufficient",
            "Your AI credits balance is too low to continue.",
        ),
    }

    @staticmethod
    def hit(adapter: str | None, text: str | None) -> bool:
        phrases = QuotaSignal.PHRASES.get(str(adapter or "").strip())
        if not phrases or not text:
            return False
        return any(phrase in text for phrase in phrases)


class StreamJson:
    """Harness JSON / NDJSON streams → milestone + residual. Not a supervisor.

    Reuses the one PULSE file (`PulseProgress`) and the existing stdout
    residual extract. stream-json / ``--json`` / grok ``streaming-json``
    is argv translation for harnesses that already document a live event
    stream. agy and qwen document stream-json since their recent CLIs
    (audit 0.9.16); the kernel keeps their JSON blobs until a probe
    proves the event shape. opencode ``run --format json`` already emits
    NDJSON events (part.type tool with state.input.command/path).
    """

    STATUSES = frozenset({"done", "blocked", "threshold"})
    MAX_WORDS = 10
    SKIP_TYPES = frozenset(
        {
            "system",
            "init",
            "ping",
            "usage",
            "token",
            "tokens",
            "thread.started",
            "turn.started",
            "message.updated",
            "message_updated",
            "step_start",
            "step_finish",
            "step-start",
            "step-finish",
            "keep_alive",
        }
    )
    # Documented live streams only. Other adapters keep their JSON blob.
    # Claude Code rejects -p/--print + stream-json unless --verbose is
    # also set (exit 1, empty residual). Cursor/codex do not.
    # Grok's documented value is streaming-json (not stream-json).
    ARGV = {
        "claude": ("--output-format", "stream-json", "--verbose"),
        "cursor": ("--output-format", "stream-json"),
        "codex": ("--json",),
        "grok": ("--output-format", "streaming-json"),
    }

    @staticmethod
    def argv_flags(adapter: str) -> list[str]:
        return list(StreamJson.ARGV.get(adapter) or ())

    @staticmethod
    def parse_line(line: str) -> dict[str, Any] | None:
        text = (line or "").strip()
        if not text.startswith("{"):
            return None
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            return None
        return obj if isinstance(obj, dict) else None

    @staticmethod
    def looks_residual(obj: dict[str, Any]) -> bool:
        return (
            obj.get("status") in StreamJson.STATUSES
            and isinstance(obj.get("residual"), dict)
        )

    @staticmethod
    def residual(event: dict[str, Any]) -> dict[str, Any] | None:
        if StreamJson.looks_residual(event):
            return event
        for key in ("result", "result_json", "output", "structured_output"):
            raw = event.get(key)
            if isinstance(raw, dict) and StreamJson.looks_residual(raw):
                return raw
            if isinstance(raw, str) and raw.lstrip().startswith("{"):
                try:
                    inner = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(inner, dict) and StreamJson.looks_residual(inner):
                    return inner
        return None

    @staticmethod
    def clip(text: str) -> str | None:
        words = " ".join(str(text).split())
        if not words:
            return None
        parts = words.split()
        if len(parts) > StreamJson.MAX_WORDS:
            words = " ".join(parts[: StreamJson.MAX_WORDS])
        return words

    @staticmethod
    def _warning_text(value: Any) -> str:
        if isinstance(value, dict):
            for key in ("message", "text", "detail", "reason", "error"):
                inner = value.get(key)
                if isinstance(inner, str) and inner.strip():
                    return inner.strip()
            return ""
        return value.strip() if isinstance(value, str) else ""

    @staticmethod
    def milestone(event: dict[str, Any]) -> str | None:
        if StreamJson.looks_residual(event):
            return None
        typ = str(
            event.get("type") or event.get("event") or event.get("kind") or ""
        ).strip()
        if typ.lower() in StreamJson.SKIP_TYPES:
            return None
        if typ.lower() in {"warning", "warn"}:
            msg = StreamJson._warning_text(
                event.get("message") or event.get("text") or event.get("detail")
                or event
            )
            return StreamJson.clip(f"warning {msg}" if msg else "warning")
        part = event.get("part")
        if isinstance(part, dict):
            ptype = str(part.get("type") or "").strip().lower()
            if ptype in {"step-start", "step-finish", "text", "reasoning"}:
                return None
            if ptype == "tool":
                tool = str(part.get("tool") or part.get("name") or "tool").strip()
                state = part.get("state")
                state = state if isinstance(state, dict) else {}
                inp = state.get("input")
                if not isinstance(inp, dict):
                    inp = part.get("input")
                inp = inp if isinstance(inp, dict) else {}
                cmd = inp.get("command") or inp.get("cmd")
                if cmd:
                    return StreamJson.clip(f"cmd {cmd}")
                path = inp.get("path") or inp.get("filePath") or inp.get("file")
                if path:
                    base = Path(str(path)).name
                    if base:
                        return StreamJson.clip(f"tool {tool} {base}")
                return StreamJson.clip(f"tool {tool}")
            return None  # unknown part type (patch/snapshot/...) is noise
        message = event.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    if part.get("type") == "tool_use":
                        name = str(part.get("name") or "tool").strip()
                        return StreamJson.clip(f"tool {name}")
        item = event.get("item")
        if isinstance(item, dict):
            cmd = item.get("command") or item.get("cmd")
            if cmd:
                return StreamJson.clip(f"cmd {cmd}")
            item_type = str(item.get("type") or "").strip()
            if item_type.lower() in {"warning", "warn"}:
                msg = StreamJson._warning_text(
                    item.get("message") or item.get("text") or item.get("detail")
                    or item
                )
                return StreamJson.clip(f"warning {msg}" if msg else "warning")
            if item_type:
                return StreamJson.clip(item_type.replace("_", " "))
        name = event.get("name") or event.get("tool")
        if name:
            return StreamJson.clip(f"tool {name}")
        if not typ:
            return None
        words = typ.replace("_", " ").replace(".", " ")
        subtype = str(event.get("subtype") or "").strip()
        if subtype:
            words = f"{words} {subtype}"
        return StreamJson.clip(words)


class OutputSchema:
    """Harness residual-schema flag. Reuse residual.codex.schema.json.

    The child-written ``packet.residual_path`` is the one residual channel
    (#361). Codex ``--output-schema PATH`` shapes its last message, and
    ``-o`` writes that message to a sidecar (``waves/<n>/logs/<child>.last.json``),
    never to the residual path: a final summary must not overwrite a
    residual the child already validated. Spawn promotes the sidecar only
    when the child's file is missing or fails the gate (``ResidualLanding``).
    agy ``--json-schema PATH`` is a documented file-path flag on the
    existing ``--output-format json`` envelope; extract still uses
    ``StreamJson.residual`` (now also ``structured_output``).

    Claude omit: ``--json-schema`` is an inline JSON string and pairs
    with ``--output-format json``, which would drop stream-json PULSE.
    Do not pass a file path (the CLI rejects it). Do not inline a
    parallel schema stack. Qwen omit: ``--json-schema`` is a
    structured_output tool, not residual delivery.

    agy 1.5.29+ blocks external file://, relative-path and remote ``$ref`` /
    ``$schema`` loads while preserving embedded metaschemas and internal
    ``#/$defs``. The bundled schema has only the standard draft ``$schema``
    URL and internal refs (no external refs), and probe 1.6.2 accepted it.
    """

    FILENAME = "residual.codex.schema.json"
    PATH_FLAGS = {
        "codex": "--output-schema",
        "agy": "--json-schema",
    }
    OMIT = {
        "claude": "inline --json-schema only; keep stream-json PULSE",
        "qwen": "structured_output tool, not residual delivery",
        "cursor": "no residual schema flag",
        "opencode": "no residual schema flag",
        "orca": "no residual schema flag",
        # grok --json-schema exists (CLI audit 0.9.16); string/path support
        # unverified, so the residual schema flag stays omitted until probed.
        "grok": "--json-schema exists; not wired (input form unverified)",
        "generic": "OF_AGENT owns flags",
    }

    @staticmethod
    def path() -> Path:
        return skill_root() / "schemas" / OutputSchema.FILENAME

    @staticmethod
    def flag(adapter: str) -> str | None:
        return OutputSchema.PATH_FLAGS.get(adapter)

    @staticmethod
    def argv_flags(adapter: str) -> list[str]:
        flag = OutputSchema.flag(adapter)
        if not flag:
            return []
        schema = OutputSchema.path()
        if not schema.exists():
            return []
        return [flag, str(schema)]

    SIDECAR_SUFFIX = ".last.json"

    @staticmethod
    def sidecar(residual_abs: Path) -> Path:
        """Harness last-message file for canonical ``waves/<n>/residuals/<child>.json``:
        ``waves/<n>/logs/<child>.last.json``, a log next to ``<child>.log``."""
        name = f"{residual_abs.stem}{OutputSchema.SIDECAR_SUFFIX}"
        return residual_abs.parent.parent / "logs" / name


class AdapterResume:
    """Resume/continue a harness session when a session id already exists.

    Do not invent ids. Do not emit ``--continue`` / ``-c`` (latest-session,
    no id). Cold residual (missing file / missing / blank ``session_id``)
    is a no-op: spawn stays a fresh prompt — unless the prior spawn record
    of the SAME child carries a session id the SAME adapter minted
    (harvested from that child's own stdout, e.g. after a timeout kill).
    Not ``ORDER.origin.session_id`` (leader provenance). Not ``session.json``.
    """

    KEY = "session_id"
    ADAPTER_KEY = "session_adapter"
    # Documented resume-by-id only. --continue is id-less; never emit.
    # Claude 2.1.341+/2.1.348+ guard cross-account / API-key resume; keep
    # --resume same-account (never emit --allow-account-switch or the env
    # opt-out). agy 1.5.20+: unknown --conversation fails loud nonzero
    # (probe 1.6.2) rather than opening a new session; do not fall back.
    ARGV = {
        "claude": ["--resume"],
        "cursor": ["--resume"],
        "grok": ["--resume"],
        "agy": ["--conversation"],
        "qwen": ["--resume"],
        "opencode": ["--session"],
    }
    # codex resume is a subcommand: `codex exec resume <id> ...` (CLI audit
    # 0.9.16). Tokens spliced right after `exec`.
    # Honest omit: not wired on these adapters.
    OMIT = {
        "orca": "task-create has no resume id",
        "generic": "OF_AGENT owns flags",
    }
    FAKE_IDS = frozenset({"-1", "0"})
    # A session id goes into the spawn argv after --resume. Restrict it to an
    # opaque token (never starting with '-'), so a child-written residual cannot
    # smuggle a harness option flag (e.g. a permission-bypass flag) as the value.
    ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")

    @staticmethod
    def _clean_id(text: str) -> str:
        text = str(text or "").strip()
        if not text or text in AdapterResume.FAKE_IDS or not AdapterResume.ID_RE.match(text):
            return ""
        return text

    @staticmethod
    def session_id(residual: dict[str, Any] | None) -> str:
        if not isinstance(residual, dict):
            return ""
        return AdapterResume._clean_id(str(residual.get(AdapterResume.KEY) or ""))

    @staticmethod
    def load(path: Path) -> dict[str, Any] | None:
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def prior_adapter(residual_abs: Path, packet: dict[str, Any]) -> str:
        """Adapter of the last kernel spawn of this child (minted the session)."""
        child = str((packet or {}).get("child_id") or "")
        if not child or "/" in child:
            return ""
        meta = AdapterResume.load(residual_abs.parent.parent / "spawns" / f"{child}.json")
        return str((meta or {}).get("adapter") or "").strip()

    @staticmethod
    def argv_flags(
        adapter: str,
        residual: dict[str, Any] | None,
        minted_by: str = "",
        prior_meta: dict[str, Any] | None = None,
    ) -> list[str]:
        """Resume tokens for a session the SAME adapter minted.

        Sources, in order: ``residual.session_id`` (the child's own file),
        then the prior spawn record of the same child — a session id the
        kernel harvested from that child's stdout (timeout kill). Unknown
        provenance keeps legacy resume. Returns tokens to splice into the
        adapter's argv; codex returns the ``resume`` subcommand pair.
        """
        sid = AdapterResume.session_id(residual)
        minted = str(
            (residual or {}).get(AdapterResume.ADAPTER_KEY) or minted_by or ""
        ).strip()
        if not sid and isinstance(prior_meta, dict):
            sid = AdapterResume._clean_id(
                str(prior_meta.get(AdapterResume.KEY) or "")
            )
            minted = str(
                prior_meta.get(AdapterResume.ADAPTER_KEY)
                or prior_meta.get("adapter")
                or ""
            ).strip()
        if not sid:
            return []
        if adapter == "codex":
            # resume is a subcommand: it follows the exec-only options.
            if minted and minted != adapter:
                return []
            return ["resume", sid]
        tokens = AdapterResume.ARGV.get(adapter)
        if not tokens:
            return []
        if minted and minted != adapter:
            return []
        return [*tokens, sid]

    @staticmethod
    def from_event(event: dict[str, Any] | None) -> str:
        if not isinstance(event, dict):
            return ""
        for key in ("session_id", "sessionId", "sessionID", "thread_id", "chat_id"):
            text = AdapterResume._clean_id(str(event.get(key) or ""))
            if text:
                return text
        for nest in ("session", "result"):
            inner = event.get(nest)
            if isinstance(inner, dict):
                found = AdapterResume.from_event(inner)
                if found:
                    return found
        return ""

    @staticmethod
    def from_stdout(text: str) -> str:
        for line in (text or "").splitlines():
            event = StreamJson.parse_line(line)
            found = AdapterResume.from_event(event)
            if found:
                return found
        return ""

    @staticmethod
    def merge(
        residual: dict[str, Any], session_id: str, adapter: str = ""
    ) -> dict[str, Any]:
        """Add a reported session id (never overwrite) and, when given, the
        adapter that minted it. Returns ``residual`` itself when unchanged."""
        sid = str(session_id or "").strip()
        if not sid or sid in AdapterResume.FAKE_IDS:
            return residual
        out = dict(residual)
        if not AdapterResume.session_id(residual):
            out[AdapterResume.KEY] = sid
        if adapter and not str(residual.get(AdapterResume.ADAPTER_KEY) or "").strip():
            out[AdapterResume.ADAPTER_KEY] = adapter
        return out if out != residual else residual


class AgyDeniedActions:
    """Copy agy JSON ``denied_actions`` into residual under conservative trust.

    Reuses ``StreamJson.parse_line`` on the existing ``--output-format json``
    envelope. Never invents ``[]`` (that would look like approval). Never
    emits bypass flags. yolo does not copy — skip-permissions is not a
    clean conservative run.
    """

    KEY = "denied_actions"
    ADAPTER = "agy"
    MAX_ITEMS = 64
    MAX_CHARS = 256
    NAME_KEYS = ("action", "tool", "name", "allow_rule", "rule")

    @staticmethod
    def from_event(event: dict[str, Any] | None) -> list[str] | None:
        if not isinstance(event, dict) or AgyDeniedActions.KEY not in event:
            return None
        raw = event.get(AgyDeniedActions.KEY)
        if not isinstance(raw, list):
            return None
        out: list[str] = []
        seen: set[str] = set()
        for item in raw:
            name = AgyDeniedActions.item_name(item)
            if not name or name in seen:
                continue
            seen.add(name)
            out.append(name)
            if len(out) >= AgyDeniedActions.MAX_ITEMS:
                break
        return out or None

    @staticmethod
    def item_name(item: Any) -> str | None:
        if isinstance(item, str):
            text = item.strip()
            return text[: AgyDeniedActions.MAX_CHARS] if text else None
        if not isinstance(item, dict):
            return None
        action = ""
        for key in AgyDeniedActions.NAME_KEYS:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                action = value.strip()
                break
        target = item.get("target")
        if action and isinstance(target, str) and target.strip() and "(" not in action:
            action = f"{action}({target.strip()})"
        if action:
            return action[: AgyDeniedActions.MAX_CHARS]
        if isinstance(target, str) and target.strip():
            return target.strip()[: AgyDeniedActions.MAX_CHARS]
        return None

    @staticmethod
    def from_stdout(text: str) -> list[str] | None:
        denied: list[str] | None = None
        for line in (text or "").splitlines() or [text or ""]:
            event = StreamJson.parse_line(line)
            if event is None:
                continue
            found = AgyDeniedActions.from_event(event)
            if found:
                denied = found
        if denied:
            return denied
        event = StreamJson.parse_line((text or "").strip())
        return AgyDeniedActions.from_event(event)

    @staticmethod
    def reported(adapter: str, profile: str, stdout: str) -> list[str] | None:
        if adapter != AgyDeniedActions.ADAPTER or profile != "conservative":
            return None
        return AgyDeniedActions.from_stdout(stdout)

    @staticmethod
    def merge(residual: dict[str, Any], denied: list[str]) -> dict[str, Any]:
        existing = residual.get(AgyDeniedActions.KEY)
        if isinstance(existing, list) and any(
            str(item).strip() for item in existing
        ):
            return residual
        out = dict(residual)
        out[AgyDeniedActions.KEY] = list(denied)
        return out


class GenericAgent:
    """OF_AGENT is a shell-quoted argv string, not whitespace tokens.

    ``str.split`` breaks ``--add-dir "/path/with spaces/.git"``.
    ``shlex.split`` is the stdlib parse. Detect uses ``binary`` and
    stays silent on unquoted garbage. Spawn uses ``split`` and dies.
    """

    @staticmethod
    def tokens(command: str | None) -> list[str] | None:
        text = str(command or "").strip()
        if not text:
            return None
        try:
            parts = shlex.split(text, posix=True)
        except ValueError:
            return None
        return parts or None

    @staticmethod
    def binary(command: str | None) -> str | None:
        parts = GenericAgent.tokens(command)
        return parts[0] if parts else None

    @staticmethod
    def split(command: str, *, moved: bool = False) -> list[str]:
        """The agent argv. ``moved``: the child starts in another directory,
        so a relative script of the leader becomes absolute."""
        text = str(command or "").strip()
        if not text:
            die("OF_AGENT is empty")
        try:
            parts = shlex.split(text, posix=True)
        except ValueError as exc:
            die(f"OF_AGENT is not a valid shell argv: {exc}")
        if not parts:
            die("OF_AGENT is empty")
        if moved:
            parts = [
                str(Path(part).resolve()) if os.sep in part and Path(part).is_file()
                or (part.endswith((".py", ".sh", ".js")) and Path(part).is_file())
                else part
                for part in parts
            ]
        return parts


class ChildWorktree:
    """The checkout ``of worktree add`` recorded for a child.

    Every adapter launches in it. ScopeWrite, OwnedWrite and verify_cmd
    judge the same checkout, so the child and its gates see one tree.
    """

    # Extra writable roots beside the child's cwd. codex has its own form
    # (-C + --add-dir), opencode a permission rule; orca and generic none.
    # grok needs none: acceptEdits writes there, and grok refuses to start
    # when an --add-dir folder is not in its own trust list.
    ADD_DIR = frozenset({"claude", "cursor", "agy", "qwen"})

    @staticmethod
    def refuse(child_id: str, detail: str) -> None:
        die(
            f"recorded worktree for {child_id} cannot be honored: {detail}; "
            f"run 'of worktree remove --child-id {child_id}', then re-add it"
        )

    @staticmethod
    def recorded_path(records: dict[str, Any], child_id: str) -> Path | None:
        record = (records.get("trees") or {}).get(child_id)
        if record is None:
            return None
        if not isinstance(record, dict):
            ChildWorktree.refuse(child_id, "record is not an object with a path")
        raw = record.get("path")
        if not isinstance(raw, str) or not raw.strip():
            ChildWorktree.refuse(child_id, "record has no path")
        return Path(raw)

    @staticmethod
    def verified(
        worktree: Path,
        field_home: Path | None,
        child_id: str,
    ) -> tuple[Path, Path, Path]:
        """(worktree root, git common dir, private git dir), or refuse."""
        path = worktree.expanduser().resolve()
        if not path.is_dir():
            ChildWorktree.refuse(child_id, f"path is missing or not a directory: {path}")
        if field_home is None:
            ChildWorktree.refuse(child_id, "canonical field home is unavailable")
        top, common, gitdir = ChildWorktree._rev_parse(path, child_id)
        if top != path:
            ChildWorktree.refuse(
                child_id,
                f"recorded path is not the worktree root ({path}; Git root is {top})",
            )
        if not common.is_dir():
            ChildWorktree.refuse(
                child_id,
                f"Git common directory is missing or not a directory: {common}",
            )
        ChildWorktree._require_field_repo(path, common, field_home, child_id)
        return path, common, gitdir

    @staticmethod
    def argv_flags(
        worktree: Path | None,
        field_home: Path | None,
        child_id: str,
        adapter: str = "codex",
    ) -> list[str]:
        """Flags that let ``adapter`` write the field home from the worktree."""
        if worktree is None:
            return []
        path, common, gitdir = ChildWorktree.verified(worktree, field_home, child_id)
        assert field_home is not None
        if adapter in ChildWorktree.ADD_DIR:
            return ["--add-dir", str(field_home.resolve())]
        if adapter != "codex":
            return []
        # Grant only what a commit writes. config and hooks stay out of reach:
        # they execute in leader-side git (core.fsmonitor, hooks).
        argv = ["-C", str(path), "--add-dir", str(field_home.resolve())]
        for extra in (gitdir, common / "objects", common / "refs", common / "logs"):
            if extra.is_dir():
                argv += ["--add-dir", str(extra)]
        return argv

    @staticmethod
    def _rev_parse(cwd: Path, child_id: str) -> tuple[Path, Path, Path]:
        """(toplevel, common dir, absolute git dir) for cwd, all resolved."""
        import subprocess
        git = shutil.which("git")
        if not git:
            ChildWorktree.refuse(child_id, "git is not on PATH")
        proc = subprocess.run(
            [git, "-C", str(cwd), *GIT_HARDEN, "rev-parse", "--show-toplevel",
             "--git-common-dir", "--absolute-git-dir"],
            capture_output=True,
            text=True,
        )
        lines = (proc.stdout or "").splitlines()
        if proc.returncode != 0 or len(lines) != 3:
            detail = (proc.stderr or proc.stdout or "git rev-parse failed").strip()
            ChildWorktree.refuse(child_id, f"{cwd} is not a usable Git worktree ({detail})")
        common = Path(lines[1]).expanduser()
        common = common if common.is_absolute() else cwd / common
        return (
            Path(lines[0]).expanduser().resolve(),
            common.resolve(),
            Path(lines[2]).expanduser().resolve(),
        )

    @staticmethod
    def _require_field_repo(path: Path, common: Path, field_home: Path, child_id: str) -> None:
        """The recorded path is child-writable state: it must be a linked
        worktree of the field's own repository, never another repo or the main tree."""
        home_top, home_common, _ = ChildWorktree._rev_parse(field_home, child_id)
        if common != home_common:
            ChildWorktree.refuse(child_id, f"{path} is not a worktree of this field's repository")
        if path == home_top:
            ChildWorktree.refuse(child_id, f"{path} is the main worktree, not a child worktree")


def build_spawn_argv(
    adapter: str,
    prompt: str,
    packet: dict[str, Any],
    residual_abs: Path,
    dry_run: bool = False,
    residual: dict[str, Any] | None = None,
    worktree: Path | None = None,
    field_home: Path | None = None,
    sensor_writes: list[str] | None = None,
    prior_meta: dict[str, Any] | None = None,
    timeout_s: int | None = None,
) -> list[str]:
    profile = resolve_trust_profile()  # unknown OF_TRUST dies for every adapter
    sensor = SensorTrust.flags(adapter, profile, packet, sensor_writes)
    trust = sensor if sensor is not None else trust_flags(adapter, profile)
    model = AdapterHints.spawn_flags(adapter, packet)
    landed = residual if isinstance(residual, dict) else AdapterResume.load(residual_abs)
    resume = AdapterResume.argv_flags(
        adapter, landed, minted_by=AdapterResume.prior_adapter(residual_abs, packet),
        prior_meta=prior_meta,
    )
    roots = ChildWorktree.argv_flags(
        worktree,
        field_home,
        str(packet.get("child_id") or "orderfield-slice"),
        adapter,
    )
    env_agent = os.environ.get("OF_AGENT")
    stream = StreamJson.argv_flags(adapter)
    schema = OutputSchema.argv_flags(adapter)
    if adapter == "generic" and env_agent and str(env_agent).strip():
        return GenericAgent.split(env_agent, moved=worktree is not None) + [prompt]
    if adapter == "claude":
        bin_ = which_bin(["claude"]) or "claude"
        # --add-dir is variadic: an option must follow it, never the prompt.
        return [bin_, *model, *resume, *roots, "-p", prompt, *stream, *trust]
    if adapter == "codex":
        bin_ = which_bin(["codex"]) or "codex"
        argv = [
            bin_,
            "exec",
            # Sandbox, -C and --add-dir belong to exec: `exec resume` rejects
            # them after the subcommand.
            *trust,
            *roots,
            *resume,  # ["resume", <id>] when a minted session exists
            *model,
            *stream,
            "-o",  # last message -> sidecar log, never the residual (#361)
            str(OutputSchema.sidecar(residual_abs)),
        ]
        argv += schema
        argv.append(prompt)
        return argv
    if adapter == "cursor":
        bin_ = which_bin(["agent", "cursor-agent"]) or "agent"
        return [bin_, *model, *resume, *roots, "-p", *trust, *stream, prompt]
    if adapter == "opencode":
        # v2 native: a fresh server per child (--standalone) so child env
        # (OPENCODE_DISABLE_FREE_MODELS) and config files apply per spawn —
        # the background service bakes both at start (probes 0.9.16). A
        # consented named --model still wins; flags precede the positional
        # prompt. --archived keeps one-shot children out of session lists
        # (documented scripted-run flag).
        bin_ = which_bin(["opencode"]) or "opencode"
        return [
            bin_, "run", "--standalone", "--archived", *resume, "--format", "json",
            *trust, *model, prompt,
        ]
    if adapter == "grok":
        bin_ = which_bin(["grok", "grok-cli"]) or "grok"
        # headless: bare `grok <prompt>` opens the TUI and dies on no tty.
        # --model NAME and --output-format streaming-json are grok CLI flags;
        # keep them before -p like trust flags. Residual extract reuses
        # StreamJson + stdout (same path as claude/cursor).
        return [bin_, *trust, *resume, *model, *roots, *stream, "-p", prompt]
    if adapter == "agy":
        # agy -p consumes the next argv token as the prompt. Flags MUST precede -p.
        # One effort channel; --print-timeout follows of spawn --timeout.
        bin_ = which_bin(["agy"]) or "agy"
        return [
            bin_,
            *trust,
            *model,
            *schema,
            *resume,
            *roots,
            # 1.6.0 shared local server: embedded server, never attach to
            # or start a shared one (trust-neutral isolation).
            "--no-server",
            "--print-timeout",
            AdapterHints.agy_print_timeout(timeout_s),
            "--output-format",
            "json",
            "-p",
            prompt,
        ]
    if adapter == "qwen":
        # Qwen-owned headless: positional prompt (`-p` is deprecated).
        # Provider/model/credentials stay in the user's qwen CLI config.
        bin_ = which_bin(["qwen"]) or "qwen"
        return [bin_, *roots, "--output-format", "json", *resume, *trust, prompt]
    if adapter == "orca":
        bin_ = which_bin(["orca"]) or "orca"
        # substrate only: a one-shot worker; the prompt names its checkout
        return [
            bin_,
            "orchestration",
            "task-create",
            "--spec",
            prompt,
            "--task-title",
            packet.get("child_id", "orderfield-slice"),
        ]
    if env_agent and str(env_agent).strip():
        return GenericAgent.split(env_agent) + [prompt]
    if dry_run:
        return [adapter, "<prompt>"]
    die(
        f"adapter {adapter} not found. Install the CLI or set OF_AGENT=... --adapter generic"
    )
    return []
