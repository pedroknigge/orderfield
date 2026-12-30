# Findings — harness changelog review (2026-12-22 → 2026-12-29)

Scope: new entries after 2026-12-22 for claude, codex, grok, opencode, orca, agy and qwen.
The checkout is Orderfield 2.0.1, so the 1.x adapter/catalog/claims files named in the 0.12.3
audit do not exist. Cursor is excluded (unified Grok Build CLI).

## Coverage

| Harness | New entries reviewed | Notes |
| --- | --- | --- |
| claude | v2.1.356–v2.1.358 | v2.1.356/357 are general bug fixes; v2.1.358 is a Windows Git Bash auto-mode fix. |
| codex | rust-v0.180.0 | Adds `--effort` to `codex exec` (also `--verbosity`, `--reasoning-summary`, `--web-search`, `--approvals-reviewer`). `-c` is documented as deprecated. |
| grok | 2.0.28–2.0.30 | `--effort` accepts modes (2.0.29); mode/effort fixes; 2.0.30 nested subagent UI fixes. Local CLI is 2.0.30. |
| opencode | v2.6.7, v2.7.0 | v2.7.0 adds `opencode_api` permission and moves web fetching into Code Mode; existing wildcard deny covers the new permission. `opencode run` queued-prompt hang fix in v2.6.7. |
| orca | v1.4.319–v1.4.326 | Product/UI/agent-account changes; no change to `orca account list --json` or `orca worktree ... --json` used by Orderfield. |
| agy | 1.6.2–1.6.5 | Headless streaming, permission/hook fixes, `--no-server`/`--settings` unchanged. Local CLI is 1.6.4; upstream 1.6.5 released 2026-12-29. |
| qwen | v0.31.1, v0.32.0, v0.33.1, v0.34.0 | Not a 2.0.1 child harness (Qwen was removed with the 1.x kernel). Review only; no adapter action. |

## Actionable finding

### A1 — Codex `exec` still passes effort through deprecated `-c` instead of `--effort` (medium)

- Upstream: `rust-v0.180.0` (2026-12-23) adds `--effort <LEVEL>` to `codex exec` and `codex review`,
  and `codex exec --help` marks `-c, --config` as “Deprecated. Override a legacy configuration key.
  Prefer a dedicated flag”.
- Code: `Codex.argv` in `scripts/direct/harness.py` emits
  `-c model_reasoning_effort="<effort>"` when an effort is set. The other harnesses already use
  documented `--effort` flags.
- Fix: emit `--effort <effort>` for Codex and keep `-c approval_policy="never"` because
  `codex exec` has no dedicated approval-policy flag (`--ask-for-approval`/`-a` is rejected by
  `codex exec` on 0.180.0). Add `test_codex_uses_the_documented_effort_flag`.
- No version bump: this is a chore PR; `VERSION`/CHANGELOG stay at 2.0.1.

## Reviewed changes with no Orderfield 2.0.1 action

- **claude:** release notes contain only general fixes and a Windows Git Bash auto-mode change;
  current argv (`-p --restricted --tools ... --permission-mode dontAsk --permission-prompts none`)
  is unchanged.
- **codex (other entries):** automatic approval review for eligible `workspace-write` sessions
  respects the explicit `approval_policy="never"` already passed; MCP task progress, cloud/session
  switches and TUI features are provider-side. No new model promotion or `--fast` variants.
- **grok:** `--effort` continues to pass through; the 2.0.29 mode/effort fix is provider-side.
  Local `grok models` parsing still returns the expected model list.
- **opencode:** the new `opencode_api` permission is denied by the existing `*` deny rule; the
  removed `webfetch` tool is not in the allowlist. The `opencode run` hang fix needs no adapter
  change. Local model list comes from the existing recent-models file.
- **orca:** changes are app/UI/agent-account features; Orderfield calls `orca account list --json`
  and `orca worktree ... --json`, which have no breaking change in this window.
- **agy:** 1.6.3–1.6.5 are headless/permission/streaming fixes; current `--no-server`, `--mode
  accept-edits`, `--settings` permission rules and stream reader stay valid. The local CLI is
  1.6.4 vs upstream 1.6.5; no adapter change is needed.
- **qwen:** not supported as a child harness in 2.0.1; no action.
