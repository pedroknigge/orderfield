# Session budget hook → handoff (harness recipe)

A long-lived session is a meter that keeps running. Every new task re-reads the
same context. A loop that wakes the session pays that context again. The
fix has two layers.

- **Harness / repo layer (owns the cut):** a session-budget hook or wrapper
  reads the harness usage (for example the Claude JSONL or the Orca usage
  export). It warns near the limit and stops the turn at the cut. The same layer
  owns CI event routing, Stop/goal circuit breakers, and process supervision.
- **Orderfield layer (owns the continuation):** the field on disk is the
  session. `of handoff` writes the bounded handoff packet, and a fresh session
  runs `of resume` and executes the printed `next`.

Orderfield does **not** measure tokens, run harness hooks, route CI events, or
run a background supervisor. `budget.seconds` is an estimate and stops nothing.
`of spawn` waits for its own child and judges it by signs of life.
`of status --json` `reported_usage` copies optional `residual.usage` from the
current wave as provenance only; it is not a budget, score, or ledger. The
`budget` activity line on `of status` / `of resume` is the declared packet
`budget.seconds` estimate against the spawn clock (elapsed / estimated / left, or
past its estimate). It is an estimate, not paid usage or a second ledger. Keep the
measured baseline in the harness/Orca export (see `pnpm agent:audit` in the
consumer repo), not in the kernel.

## 1. Budget hook thresholds (harness/repo side)

A hook (`UserPromptSubmit` / `PreCompact` / `Stop` in Claude Code, or the
equivalent wrapper around Codex/Orca workers) computes at least:

- current context tokens,
- compaction markers in this session,
- accumulated session tokens (main + subagents),
- repeated Stop/goal iterations.

Example policy (tune in the repo, not in Orderfield):

| Signal | Action |
|---|---|
| context ≥ 100k, or 1 compaction | warn the leader: finish the current bounded step and hand off |
| context ≥ 150k, or 2 compactions, or 10M input tokens | cut: leader runs `of handoff`, or the child writes its residual, then stop the turn |
| same Stop/goal condition fails 3 times | write `.tmp/BLOCKED.md` with what is missing, then stop; never re-send the full context |

The condition of a `Stop`/goal check must be an executable command with an
exit code (for example `pnpm gate` or a packet `--verify-cmd`), not prose. A
prose condition can never fail closed: the hook re-sends the full context and
the loop gets more expensive each time.

### 1a. Measured Grok Build recipe (`usage.json` + `grok-session-tally`)

The measured 2026-12-23 Grok Build audit sets the cut at **context proxy
≥ 150k, or 2 compactions, or 10M input tokens**. The raw thresholds are context
>= 150k, compactions >= 2, or input tokens >= 10M. Grok Build writes each session
under `~/.grok/agent-host/sessions/<session-id>/` (or under `$GROK_HOME`):

- `usage.json`: `session.inputTokens` (session total), `session.modelCalls`,
  `session.turnCount`, and `turns[]` with per-turn `inputTokens`, `modelCalls`,
  `cachedReadTokens`. `inputTokens` includes cached read tokens.
- `grok-session-tally`: one JSON line, `{"toolCalls": N, "compactions": N}`.

A stdlib recipe for a session-budget hook or a turn-boundary check:

```python
import json, pathlib
s = pathlib.Path.home() / ".grok/agent-host/sessions" / "<session-id>"
u = json.loads((s / "usage.json").read_text())
tally = json.loads((s / "grok-session-tally").read_text())
turns = [t for t in u.get("turns", []) if t.get("modelCalls")]
last = turns[-1] if turns else {}
context = last.get("inputTokens", 0) // max(1, last.get("modelCalls", 0))
total = u.get("session", {}).get("inputTokens", 0)
compactions = tally.get("compactions", 0)
cut = context >= 150_000 or compactions >= 2 or total >= 10_000_000
print(f"context~{context} compactions={compactions} input={total} "
      f"-> {'CUT: of handoff' if cut else 'continue'}")
```

`context` is a proxy: the latest non-empty turn's `inputTokens` divided by its
`modelCalls` (average prompt size per model call). Measured examples:
`de2373ee-1c93-4935-9ef3-273672f32421` has last turn 474,123 input / 3 calls =
158,041 proxy. It has 154 compactions and 240,529,971 session input, so it hits
CUT on every threshold. The second audited session `3764a5e9-75bb-4145-b383-433ec85bf923`
exceeded 190M input, 60 compactions, and 290k proxy. It also hits CUT. A long session
crosses 10M input tokens well before a compaction; the input floor catches it
without waiting for one.

At the cut: the leader runs `of handoff` (stop this turn), then a fresh session
runs `of resume` and executes the printed `next`. A packed child writes its
residual; if the cut lands before it, nonempty scratch stays in flight and the
leader continues the same packet (`of handoff --packet` or `of spawn --packet`).

## 2. What happens at the cut

**Leader session (open field):**

```bash
of handoff        # writes the mid-epic field packet (next + in-flight paths)
# stop this session; start a fresh one
of resume         # prints next; execute it this turn
```

**Packed child session:**

- The child writes its residual. If the cut lands before the residual exists,
  the nonempty scratch stays on disk and the child is still in flight.
- After the process exits, the leader continues the **same packet**:
  `of handoff --packet <packet.json>` for an interactive agent, or
  `of spawn --packet <packet.json>`. Do not pack a new sibling and do not
  restart the slice from scratch unless the packet says so.

**New task after the cut:** open a fresh field or phase, not a new message in
the old session. Use `of new --mission "…"` for an unrelated task. Use
`of new --parent` for another phase of the same epic. One task per session and
one issue/PR per field.

### 2a. Polling discipline (bounded, not a loop)

- **One bounded wait:** run `of pulse --wait --timeout 90` once (or the default
  60s), read the printed `PULSE` / `speak` line, and stop. Do not repeat 90 s
  timeouts in a loop — that is polling with extra steps and pays context again.
- **Prefer harness `notify_on_output` shells:** a background shell that wakes
  the turn when output arrives beats timed waits. Quote one PULSE line; do not
  claim done while a residual is MISSING.
- **Batch read-only calls:** issue independent read-only commands (`of status`,
  `of pulse`, file reads/searches) in one turn or one shell batch; do not spend
  a turn per call.
- No background daemon, cron auto-continue, or unbounded watch. `of pulse
  --watch` exits when idle (prints next; do not sleep).

## 3. CI events and autonomous loops

- **CI monitor events:** do not inject an event into a live session. Dedupe by
  `(repo, PR, head SHA, check)` in the event router, then open a fresh field
  (`of new --mission "<repo> PR <n> <check>"`) or a nested phase (`of new
  --parent`) and run it with a short budget. A fresh child has no parent
  transcript: its `CONTEXT` is `spec_ref`, paths, and tool pointers.
- **Subagent notifications:** batch them per wave; do not wake the parent once
  per finished child. Orderfield caps `caps.max_children` (default 4; set with
  `--agent-band`), children cannot run `of pack` / `of spawn`, and nested
  children are refused unless the packet sets `allow_nested: true`.
- **Deterministic verification:** bind repo entrypoints (`intake`, `verify`,
  `qa`, `merge-ready`) as packet `--verify-cmd` and `--verify-req`. The kernel
  runs the command at `of collect`, archives exact bytes, and validates the
  `evidence_receipt:`. A missing `--verify-cmd` on an implementer packet gets
  an advisory `implementer_verify_cmd` warning at pack.

## 4. What stays outside Orderfield

- Session token budgets, context thresholds, and cost ceilings (removed in
  0.9.12; `SCOPE-COST` in `docs/audit/out-of-scope.md`).
- Harness hooks, CI workers, event injection, daemons, and process supervision.
- Browser MCP gating, `CLAUDE.md` / `AGENTS.md` diet checks, and output-log
  wrappers (`run-logged.mjs`) — these are repo scripts around Orderfield.

A cut is cheap only when the contract is already on disk. If the field is
current, `of resume` reconstructs the work from `.orderfield/` without the old
chat.
