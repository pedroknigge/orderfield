# Findings — harness 30-day changelog review (2026-11-22 → 2026-12-22)

Mission: `ord_48049683` — review supported headless harness changelogs/release notes and select
actionable orderfield adapter/process fixes for 0.12.3. `opencode` was completed in 0.12.2 and
`cursor` is excluded (unified Grok Build CLI `agent` / `cursor-agent` / `grok`).
Sources used are listed in [sources.md](sources.md).

## Coverage

| Harness | Releases reviewed in window | Notes |
| --- | --- | --- |
| claude | v2.1.331–v2.1.355 (21 stable releases, 2026-11-23 → 2026-12-22) | GitHub releases API; local `~/.local/bin/claude` is 2.1.346 (behind latest). |
| codex | rust-v0.172.0, v0.173.0, v0.174.0, v0.175.0, v0.176.1, v0.177.0/1/3/4, v0.178.0, v0.179.0 (2026-11-24 → 2026-12-17) | GitHub releases API; alpha releases from v0.171+ ignored as prerelease. |
| grok | 2.0.16–2.0.21 (2026-12-07 → 2026-12-11) | Local `~/.grok/CHANGELOG.md`; local `~/.grok/README.md` documents headless flags/rules. |
| agy | 1.5.15–1.5.32, 1.6.0–1.6.2 (2026-11-23 → 2026-12-22) | Upstream `CHANGELOG.md` (commit dates from GitHub API). Local cache is stale at 1.5.25. |
| orca | v1.4.271–v1.4.318 (2026-11-22 → 2026-12-22) | `orca.dev/changelog` plus GitHub releases (`stablyai/orca`). |
| qwen | v0.28.4–v0.31.0 (23 stable releases, 2026-11-22 → 2026-12-22) | GitHub releases API; local `qwen` is 0.29.4 (behind latest). |

## Actionable findings (ordered)

### F1 — agy `OF_TRUST=conservative` emits no mode; agy's default Agent Mode is `auto` (high)

- Upstream: antigravity-cli `CHANGELOG.md` 1.6.2 (2026-12-22, commits API) says:
  “Changed the default option of `Agent Mode` in `/config` to read `request review`, since `auto`
  is the actual default mode; saved settings, behavior, and `--mode` values are unchanged.”
  1.5.8 (earlier, still current) also changed default from Default to Auto including headless `-p`.
- Code: `_TRUST_FLAGS["agy"]` defines only `plan`, `auto-edit`, `auto`
  (`scripts/of_adapters.py:244-248`); `trust_flags("agy", "conservative")` therefore returns `[]`
  and `build_spawn_argv` emits no `--mode` (`scripts/of_adapters.py:2672-2691`). The trust table
  claims `conservative` is the opt-out (`references/adapters.md:74-80`), while the Qwen row
  explicitly emits `--approval-mode default` to avoid user-config escalation
  (`references/adapters.md:76`, `scripts/of_adapters.py:254-261`).
- Fix: make agy conservative explicit (`--mode default` after probing `agy --help` for the exact
  documented value), keep `plan`/`auto-edit`/`auto` rows, and add a trust-matrix test for agy
  conservative (`tests/test_spawn_trust.py:344-357` currently only checks no accept-edits token).

### F2 — agy 1.6.0 shared local CLI server: spawn argv has no `--no-server` hard isolation (medium-high)

- Upstream: antigravity-cli `CHANGELOG.md` 1.6.0 (2026-12-17) added a shared local CLI server
  (`agy server`, `/detach`, `Shared Server` setting `off`/`attach`/`auto-start`, and `--server` /
  `--no-server` flags); bare `agy` is standalone only while the setting default is `off`.
- Code: `build_spawn_argv` agy branch emits `*trust, *model, *schema, *resume, *print_timeout,
  "--output-format", "json", "-p", prompt` (`scripts/of_adapters.py:2672-2691`) with no
  `--no-server`. `HostMcp` links real `~/.gemini` files except MCP configs
  (`references/adapters.md:197-219`), so a user setting of `Shared Server=attach` / `auto-start`
  can still influence a spawned child.
- Fix: if `--no-server` is accepted with `-p`, add it to agy spawn argv (trust-neutral isolation),
  update argv tests and `references/adapters.md` agy section (`:388-433`).

### F3 — Grok permission-rule syntax is now documented; repo still treats it as undocumented (high)

- Upstream: `~/.grok/README.md:555-591` documents headless flags including `--permission-mode`,
  `--tools`, `--disallowed-tools`, `--max-turns`, `--reasoning-effort`/`--effort`, `--allow`, and
  `--deny`; `~/.grok/README.md:675-710` documents the rule syntax
  `ToolPrefix(glob)` (`Bash`, `Edit`, `Write`, `Read`, `Grep`, `WebFetch`, `MCPTool`), `--allow` /
  `--deny` repeatability, and deny precedence. `~/.grok/CHANGELOG.md` 2.0.18:163 says invalid
  `--deny`/`--allow` rules are reported in the session.
- Code: `_TRUST_FLAGS["grok"]` has only `plan: ["--sandbox", "read-only"]`
  (`scripts/of_adapters.py:249-253`); `WriteFloor.NEXT["grok"]` says “no accept-edits flag”
  (`scripts/of_adapters.py:475-478`); `SensorTrust.NEXT["grok"]` still says
  “grok has --allow/--deny/--permission-mode … but their rule syntax is undocumented; not wired”
  (`scripts/of_adapters.py:680-685`). `references/adapters.md:384` says “Do not invent a Grok
  permission flag”; sensor mode for grok is expected `unsupported`
  (`tests/test_spawn_trust.py:2033-2037`).
- Fix: wire Grok `SensorTrust` using documented `--allow`/`--deny` rules (or at minimum update the
  stale claim + probe exact `--permission-mode` values), add a sensor allowlist test parallel to
  Claude/Qwen/opencode (`tests/test_spawn_trust.py:1973-2038`), and update
  `references/adapters.md:384` + `docs/audit/claims-matrix.md` C-145/C-148.

### F4 — Qwen non-interactive `auto` behavior regressed vs write-floor: outside-workspace reads declined; proactive Plan mode in auto-edit/auto (high)

- Upstream Qwen releases: v0.31.0 (2026-12-22) — “In AUTO approval mode, tools reading paths
  outside the active workspace now require manual confirmation, hide always-allow, and are
  declined in non-interactive runs.” v0.30.5 (2026-12-17) — “Qwen Code can proactively enter
  read-only Plan mode in default, auto-edit, and auto when scope or approach is ambiguous, then
  restore the previous permission after plan approval.” v0.30.0 (2026-12-13) — headless/SDK
  terminal reasons and StopFailure were added; v0.28.6 (2026-11-26) moved headless sessions onto
  the event-bus kernel by default.
- Code: Qwen maps `auto` to `--approval-mode auto` and `auto-edit` to `--approval-mode auto-edit`
  (`scripts/of_adapters.py:254-261`, `references/adapters.md:78-79`); spawn passes no stdin
  (`references/adapters.md:157-166`). The `auto` row therefore does not provide the same
  non-interactive write-floor guarantee as `auto-edit` for outside-workspace reads, and
  proactive Plan mode may wait for approval in a headless run.
- Fix: probe Qwen 0.30.5+ behavior in a no-stdin child; either map `OF_TRUST=auto` to
  `--approval-mode auto-edit` (like Claude maps `auto` to `acceptEdits` at
  `scripts/of_adapters.py:227-234` and `references/adapters.md:93-98`) or document/guard the
  out-of-workspace decline; update `references/adapters.md:74-80`, C-039
  (`docs/audit/claims-matrix.md:163`) and trust tests.

### F5 — Codex 0.174+ `codex exec` honors configured approvals and can decline interactive-required calls (medium-high)

- Upstream: `rust-v0.174.0` (2026-12-04) — “`codex exec` honors configured approvals for new chats
  and inherits the saved policy and reviewer when resuming or forking. It warns when a human
  reviewer is required and declines requests that need interactive approval.” `rust-v0.178.0`
  (2026-12-15) — `codex exec resume`/`fork` retain saved model/provider/effort unless overridden;
  `rust-v0.175.0` (2026-12-09) deprecated `-c`/`--config` to legacy keys.
- Code: Codex `auto-edit`/`auto` emit only `--sandbox workspace-write`
  (`scripts/of_adapters.py:235-239`, `references/adapters.md:78-79`); docs explicitly say
  `--ask-for-approval` is not a reliable `exec` flag (`references/adapters.md:93-98`). With a
  user/project approval policy that requires human review, a headless residual pack can now be
  declined rather than write its residual even under the write-floor.
- Fix: probe installed `codex exec --help`/config behavior for `--ask-for-approval`/stored policy;
  if a documented non-yolo approval flag exists, add it for `auto-edit`/`auto`; otherwise detect
  the human-review warning in `StreamJson`/spawn metadata and surface a clear diagnostic; add
  tests/docs and update C-066/C-148.

### F6 — Claude stream-json `keep_alive` lines are not in `StreamJson.SKIP_TYPES` (medium)

- Upstream: `v2.1.333` (2026-11-30) — “stream-json adds `keep_alive` lines” when SDK/background
  wait behavior is configured; `v2.1.353` (2026-12-18) adds `earlier_results` to
  `claude -p --output-format json`; `v2.1.352` (2026-12-17) fixes headless resume losing earlier
  conversation.
- Code: Claude stream-json is parsed by `StreamJson.parse_line` / `milestone`
  (`scripts/of_adapters.py:2013-2164`). `SKIP_TYPES` contains `system`, `init`, `ping`, `usage`,
  etc. (`scripts/of_adapters.py:2027-2044`) but not `keep_alive`; a JSON event with
  `type: "keep_alive"` falls through to `milestone()` and appends “keep alive” to PULSE.
- Fix: add `"keep_alive"` to `SKIP_TYPES`, add a fixture in `tests/test_stream_json.py`
  (`:115-140`), and keep `--verbose` argv tests green (`tests/test_stream_json.py:47-113`).

### F7 — Codex `exec --json` 0.178 event/warning additions need parser regression fixtures (medium)

- Upstream: `rust-v0.178.0` (2026-12-15) — “`codex exec --json` reports previously missing tool
  calls, hook prompts, and subagent activity. It also labels warnings so scripts can distinguish
  them from errors.” `rust-v0.172.0` (2026-11-24) — `codex exec resume` restores saved sandbox
  permissions/working directory/workspace roots unless explicitly overridden.
- Code: `StreamJson.looks_residual` only accepts `status` + dict `residual`
  (`scripts/of_adapters.py:2071-2075`); `milestone` maps unknown `type`/`item.type`
  generically (`:2106-2164`). No fixture covers codex warning items, hook prompts, or subagent
  activity.
- Fix: add fixtures asserting warning events never parse as residuals/errors and tool/subagent
  events yield honest ≤10-word milestones; add a resume test asserting explicit trust flags
  override saved sandbox (Codex `exec resume <id>` splice at `scripts/of_adapters.py:2329-2333`).

### F8 — agy stale `--conversation` and `--json-schema` contract changes need explicit probes/tests (medium)

- Upstream antigravity-cli: 1.5.20 (2026-11-29) changed unknown `--conversation` from exit 0 new
  session to immediate non-zero `conversation "<id>" not found`; 1.5.29 (2026-12-11) improved
  `--json-schema` validation by blocking external `file://`, relative-path, and remote `$ref` /
  `$schema` loads while preserving embedded metaschemas/internal `#/$defs`; 1.5.22 (2026-12-02)
  fixed `-p --output-format json` error overwriting; 1.6.1/1.6.2 fixed headless `/dev/tty`, pipe
  hanging, and `--print-timeout` on slash commands.
- Code: `AdapterResume.ARGV["agy"] = ["--conversation"]` (`scripts/of_adapters.py:2246-2253`);
  `OutputSchema` passes `schemas/residual.codex.schema.json` via `--json-schema`
  (`scripts/of_adapters.py:2187-2220`); schema has top-level `$schema` URL and `$id`
  (`schemas/residual.codex.schema.json:1-7`) and no external `$ref`.
- Fix: add regression tests/probes for (a) a stale agy prior-session `--conversation` producing a
  loud nonzero outcome (or intentional fallback) and (b) agy 1.5.29+ accepting the bundled schema
  with its standard `$schema` URL; refresh local agy cache/version (local cache top 1.5.25 vs
  upstream 1.6.2) before the release gate.

### F9 — Claude resume account-switch guard and Grok headless exit code are behavior changes to document/test (low-medium)

- Upstream Claude: `v2.1.341` (2026-12-09) — “`claude -p` to stop before continuing another
  account's or API key's session … `--allow-account-switch` or
  `CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG=1` lets it continue”; `v2.1.348` (2026-12-15) repeats the
  guard for a Claude plan chat continuing on a Console API key. `v2.1.337` (2026-12-04) makes
  `claude -p`/SDK end with `is_error: true` and exit 1 when auto mode could not check an action
  (`CLAUDE_CODE_DISABLE_UNCHECKED_ACTIONS_ERROR=1` opts out). Code: `AdapterResume` emits only
  `--resume` (`scripts/of_adapters.py:2246-2253`); no account-switch flag/env is set.
- Upstream Grok: `grok` 2.0.17 (`~/.grok/CHANGELOG.md:184`) “Headless runs use the final turn
  after a failed prompt for the exit code”; 2.0.21 (`~/.grok/CHANGELOG.md:35`) `grok -p` waits
  briefly for team plugin-import setting. Code: Grok spawn passes only trust/resume/model/stream
  flags (`scripts/of_adapters.py:2665-2671`).
- Upstream Orca: `v1.4.314` docs clarify `orca worktree rm` stops terminals and agent sessions
  even without `--force`; `v1.4.318` adds orchestration start-refusal/gate fixes; `v1.4.317`
  mentions shared setup approval in `worker-start --help` and Codex read-only probe approval
  policy. Code/docs: Orca is substrate `task-create` only (`scripts/of_adapters.py:2697-2708`),
  docs already require worker-stop/release then worktree cleanup (`references/adapters.md:357`).
- Fix: document the Claude resume guard and Grok exit-code behavior in the adapter/ops notes;
  add a resume fixture for the new Claude `is_error`/nonzero path and an Orca cleanup-order note
  (stop/release workers and close panes before `orca worktree rm`).

## Reviewed changes with no orderfield action required (context)

- Claude: `--allowedTools`/`--tools` single-value requirement (v2.1.333/337) is already satisfied
  by `SensorTrust.claude_allowed` comma-joining into one value (`scripts/of_adapters.py:730-738`,
  `tests/test_spawn_trust.py:1982-1994`). `--json-schema` remains intentionally omitted for
  Claude (`scripts/of_adapters.py:2180-2184`); `earlier_results` only affects JSON output; MCP
  forms/schema/MCP fixes are provider-side.
- Codex: `-c`/`--config` deprecation (v0.175.0) does not touch current argv (no `-c` config
  flags); `--add-dir` preservation matches `CodexWorktree` (`scripts/of_adapters.py:2559-2563`);
  saved resume settings are overridden explicitly by `trust_flags`.
- Grok: `streaming-json` remains the documented stream value (`~/.grok/README.md:582`,
  `scripts/of_adapters.py:2053`); `--json-schema` remains omitted/unprobed
  (`scripts/of_adapters.py:2200`); 2.0.16–2.0.21 otherwise are sandbox/login/UI fixes.
- Qwen: 0.29.2 root-flag translation (`-y`/`--approval-mode`) and unsupported-usage exit 1 does
  not break current argv; 0.29.6 removed the legacy headless loop (no adapter change); 0.29.8
  Monitor default-off in one-shot YOLO is provider-side; 0.30.0 terminal reasons / 0.30.1
  post-update exit code 79 / 0.30.8 managed runtime asset notice are outside the headless adapter
  contract.
- Agy: `--json-schema` reuse of the Codex strict schema remains the documented path
  (`references/adapters.md:392-425`); `autoReview` ACP metadata, `--json-schema` validation,
  headless timeout fixes, and agy model catalog changes are provider-side except F1/F2/F8.
- Orca: changelog entries are app/UI/orchestration product changes; no documented
  `orchestration task-create` argv or trust contract change found in window.

## Review deliverable

- Window covered: 2026-11-22 → 2026-12-22 for claude, codex, grok, agy, orca, qwen.
  `opencode` was completed in 0.12.2; `cursor` is excluded (unified Grok Build CLI).
- Proposed exclusive implementation packs are recorded in
  `.orderfield/fields/ord_48049683/work/scratch/changelog-review/proposed-packs.md`
  (Pack 1 `adapter-trust-code-0123`, Pack 2 `adapter-docs-claims-0123`,
  Pack 3 `release-0.12.3`).
