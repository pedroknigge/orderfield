# Adapters and headless modes

Each harness has different headless flags. Mixing them silently escalates trust.

Spawn, wait, kill, share translate through `scripts/of_adapters.py`. Detect order, reference-load vs inline, kernel vs harness for Qwen.

`of spawn --adapter <name>` matches this file. PATH is not login. `of detect` present:none is HOLD (`SpawnAdapterMissing`): a second pack WARNs and implicit spawn refuses. Explicit `--adapter generic` without `OF_AGENT` stays paste-handoff. Handoff-to-self is not a spawned child wave.

A cut, a resume, a different model — the argv table still holds. The results do not have to change.

Adapter tables and `build_spawn_argv` live in [`scripts/of_adapters.py`](../scripts/of_adapters.py) (imported by the CLI). The kernel speaks four verbs. Each adapter translates them.

```
spawn(adapter, packet) -> child_id
wait(child_id)         -> envelope
kill(child_id)
share(path)            -> the child can see .orderfield/
```

`of pack` accepts `--requires-tool` to gracefully gate explore phase requests if the chosen adapter lacks specific capabilities.

`of spawn` writes the rendered prompt to
`.orderfield/waves/NNN/prompts/<child_id>.md`,
the log to
`.orderfield/waves/NNN/logs/<child_id>.log`,
and spawn metadata to
`.orderfield/waves/NNN/spawns/<child_id>.json`.
Spawn metadata is finalized on **every** outcome. Simple outcomes are `ok`,
`nonzero_exit`, `missing_binary`, `error`, `interrupted`, and `dry_run`.
`done_without_residual` means exit 0 with no residual file.
`residual_invalid` means exit 0 with a residual file that fails the gate; next is REPAIR.
`quota_exhausted` means a documented quota or rate-limit stop and no schema-valid
residual; next is HOLD on that same packet, with no automatic retry.
`timeout` means the `--timeout` limit ended the child's process tree, so no grandchild can
write a residual afterwards. `hung` means no sign of life for the hang window, and
spawn stopped the child. `stopped` means `of stop` ended it. Each record carries `outcome`, `ok`, `ended_at`,
the trust profile, and env mode. Spawn exits 1 for each failed outcome and, under
`--json`, emits a `{"event":"spawn","ok":false,"outcome":...}` line. A
started-only record is a crash, not a state.

In a sibling field (`of new`), those paths live under
`.orderfield/fields/<id>/…`. Packets keep the canonical `.orderfield/…`
`residual_path`; `of pack` prints the physical packet path and `handoff`,
`render`, `spawn`, `collect` resolve the canonical path onto the field home.

Note: `of render` and `of handoff` use a reference-load for `CHILD.md` (field copy `.orderfield/SLAVE.md`) instead of pasting the full document. Native adapters receive an absolute path directive, while fallback or generic adapters may inline it. When the child's scratch directory is nonempty, render/handoff add a continuation note: continue from scratch; do not restart the slice.

The child **must** write the residual to
`.orderfield/waves/NNN/residuals/<child_id>.json`.

## Detection

```bash
python3 scripts/of.py detect
```

There is no default by PATH order. Spawn uses the first name that somebody chose:
`--adapter` > `ORDER.harness` (`of patch --harness`) > `OF_ADAPTER` > `OF_AGENT` (generic) >
the `session:` harness when its CLI is on PATH. With none of these, spawn refuses. A pinned `ORDER.harness` outranks `OF_ADAPTER`; spawn warns (`adapter_pin`) on the conflict.

Custom command: `OF_AGENT='my-binary --flags'` plus `--adapter generic`.
`OF_AGENT` is a shell-quoted argv (`shlex.split`). Quote paths with spaces
(`--add-dir "/path/with spaces/.git"`). Dry-run prints `shlex.join` of the
real list so a space path stays one token.

## Trust profiles (`OF_TRUST`)

`OF_TRUST` is authoritative for **every** adapter. Default is the residual
**write-floor** (`auto-edit`): documented non-yolo write flags so a child can
land `.orderfield/` residual. Explicit `OF_TRUST=conservative` is the opt-out.
`yolo` stays an audited operator action (`OperatorAction`) — ask first, never
implied. Spawn records `trust` + `write_floor` per child (`WriteFloor`).

| `OF_TRUST` | claude | codex | cursor | opencode | grok | agy | qwen | orca |
|---|---|---|---|---|---|---|---|---|
| `conservative` (opt-out) | — | — | — | — | `--permission-mode default` | — | `--approval-mode default` | — |
| `plan` | `--permission-mode plan` | `--sandbox read-only` | `--mode plan` | — | `--sandbox read-only --permission-mode plan` | `--mode plan` | `--approval-mode plan` | — |
| `auto-edit` (default / write-floor) | `--permission-mode acceptEdits` | `--approve-for-me` | WARN | WARN | `--permission-mode acceptEdits` | `--mode accept-edits` | `--approval-mode auto-edit` | WARN |
| `auto` | `--permission-mode acceptEdits` | `--approve-for-me` | WARN | WARN | `--permission-mode auto` | `--mode accept-edits` | `--approval-mode auto-edit` | WARN |
| `yolo` | `--dangerously-skip-permissions` | `--dangerously-bypass-approvals-and-sandbox` | `--force` | `--auto` | `--always-approve` | `--dangerously-skip-permissions --mode accept-edits` | `--approval-mode yolo` | — |

`WARN` means no documented non-yolo write mode. Spawn speaks + names the next step (cursor
host Write `#200`; opencode `--auto` is yolo-only; orca `task-create` has no
trust argv — real perms are `worker-start` Host path, not a fake
`--permission`). Aliases: `` / `default` → `auto-edit` (write-floor),
`escalated` → `yolo`. Unknown values die before anything is spawned.
`generic` passes `OF_AGENT` verbatim; a residual-capable `OF_AGENT` must include
write approvals (skill). The table is `YOLO_FLAGS` / `_TRUST_FLAGS` /
`WriteFloor` in `scripts/of_adapters.py`; adding a flag there is a trust
decision, not a fix. Host `.claude/settings.local.json` is read-only advisory
— never edit or commit host settings.

Honesty (do not invent flags): Claude `auto` stays `acceptEdits` — classifier
`--permission-mode auto` is account/model/admin gated and would fail many
headless spawns. Codex `--ask-for-approval` is not a reliable `exec` flag;
sandbox plus the documented `exec --approve-for-me` automatic-review route
(0.177+, for 0.174+ approval policies) is the write-floor. Cursor / OpenCode
have no accept-edits flag (`--force` / `--auto` are yolo only). Grok uses its
documented `--permission-mode` values (`default`, `acceptEdits`, `auto`,
`dontAsk`, `bypassPermissions`, `plan`); conservative is explicit `default`,
`auto-edit` maps to `acceptEdits` (it refuses each shell command in a headless
run), `auto` maps to `auto`, and `--always-approve` stays yolo only. agy `1.6.2 --mode` accepts only `accept-edits`, `auto`, `plan`
(`--mode default` warns unrecognized), so conservative emits no mode; `agy
--no-server` keeps a child on an embedded server instead of a shared one.
Qwen `auto` maps to `--approval-mode auto-edit`: 0.31.0 `auto` declines
outside-workspace reads in non-interactive runs and 0.30.5 can enter
proactive read-only Plan mode.

Observable via `of spawn --dry-run` (argv preview; approval flags render as
`<approval>`) and recorded in `spawns/<child_id>.json` as `trust`.

## Model hints (`ORDER.adapter_hints` / `packet.adapter_hints`)

Opt-in. The kernel never invents a model. Before any model recommendation, the `/of` leader runs `of models --adapter HARNESS --json`; only successful live rows support model availability. [docs/model-catalog.md](../docs/model-catalog.md) supplements prices with `last_checked`, not current availability or newly resolved prices. Propose a cheap vs frontier split in chat before a multi-role pack. On yes, write. Never a silent switch.

`of models` starts Codex app-server (`initialize` + paginated visible `model/list`), Claude stream-json control initialization (`response.models`, no user messages, tools/MCP/settings disabled), `grok models`, `agent models` / `cursor-agent models`, or `agy models`. Optional `--adapter` selects one; otherwise every adapter reports explicitly. OpenCode, Orca, Qwen and generic report unsupported. `--timeout` bounds each query (15s default, max 120s). JSON stdout includes source, checked_at, IDs/resolution, descriptions, provider default/recommendation metadata, efforts and unknown price. Missing/error/unsupported never falls back to invented or static models. Provider internal caches remain possible; no inference, home scrape, routing or ORDER mutation. Processes terminate on success and failure; stderr/account banners are not exposed. Selected failure exits 2; all-adapter inventory tolerates missing/unsupported but exits 2 on errors. See the model catalog for the full output contract. `of models --headroom --json` (opt-in, before fan-out only) adds `headroom` and `roster`. It returns Orca `rateLimits`, else a native usage probe that may spend a harness turn. That is the one exception to "no inference" above; Claude runs isolated with no session saved. Missing is `sin dato` and does not change the exit. The user does not run the command.

```bash
of patch --model-hints field|wave|off
of pack --model-tier cheap|frontier --model NAME
```

Field consent inherits onto later packs (explorer/synthesizer → cheap;
implementer/adversary/verifier → frontier) unless the pack overrides.
Wave consent matches `state.wave` only. Pack flags are consent for that
packet even without a field write. No write → spawn argv is unchanged.

| Adapter | Spawn |
|---|---|
| claude | `--model` (tier aliases cheap=`haiku`, frontier=`opus`, or the named model) |
| codex | `--model NAME` when the packet names one; tier-only is no-op |
| cursor | `--model NAME` when the packet names one; no cheap/frontier alias (catalog: no frontier row); tier-only **refuses** |
| grok | `--model NAME` when the packet names one; before `-p`; tier-only is no-op |
| agy | `--model NAME` when named; one effort channel — a trailing `low\|medium\|high\|xhigh\|max` owns it and `--effort` is omitted, otherwise `--effort` (hint or medium); a mismatch dies; `--print-timeout 0s`, or the `of spawn --timeout` limit; flags before `-p`; tier-only is no-op |
| opencode | `--model NAME` when the packet names one; before the positional prompt; tier-only is no-op. Propose subscription ids (`opencode-go/*`), never the free `opencode/*` rows. Children run `--standalone --archived` with `OPENCODE_DISABLE_FREE_MODELS=1` default (`OF_SPAWN_FREE_MODELS=1` opts in) |
| orca | no-op (`task-create` has no `--model`; hint stays on disk) |
| qwen, generic | no-op |

`of doctor` prints that table plus one advisory `catalog` pointer.
Version probes use bounded `Popen` calls and a stat-keyed cache at
`~/.cache/orderfield/adapter-versions.json` (24 h positive, 10 min
negative). Delete that cache file to force fresh probes.
This is argv translation like `OF_TRUST`, not a silent router and not
a token budget. The living intelligence×cost sheet is
[docs/model-catalog.md](../docs/model-catalog.md) (`ModelCatalog`).
Class: `AdapterHints` in `scripts/of_adapters.py`.

## Quota stop (`quota_exhausted`)

`SpawnRecord.outcome_for` is the only classifier. On a nonzero exit, a hang
stop, or a `--timeout` stop, a documented stop phrase and no schema-valid residual
stamps `quota_exhausted` instead of `nonzero_exit` or `timeout`. Exit 0
stays the residual outcome. `of status` prints `outcome=quota_exhausted`.
`next` is HOLD with an empty target argv. The packet file stays. The leader
relaunches later (`of spawn --packet`) or switches harness
(`of patch --harness`). Nothing retries.

Cited stop text (`QuotaSignal`): Claude Code usage-limit and 429 messages
([error reference](https://code.claude.com/docs/en/errors),
[headless](https://code.claude.com/docs/en/headless)); Antigravity prepaid
balance and AI-credits sentences
([headless](https://antigravity.google/docs/cli/headless),
[changelog](https://github.com/google-antigravity/antigravity-cli/blob/main/CHANGELOG.md)).
Codex, Cursor, Grok, OpenCode, Orca, Qwen, and generic have no documented
CLI stop string and keep the old outcome. A live QUIET child is not
finalized. The same door runs when that child exits, or when spawn stops it
as hung or at `--timeout`.

A conservative child (`OF_TRUST=conservative`) runs with the harness's own
approval policy and **no stdin**. `of spawn` passes `/dev/null`, so a prompt
fails fast instead of hanging on the leader's terminal. Print-mode harnesses
cannot prompt at all. `claude -p` denies permission-gated tools, `codex exec`
stays in its read-only sandbox, and `agent -p` (cursor) does not apply edits.
A conservative child that must write a residual or product files exits
with `no residual yet`. Residual packs now default to the write-floor
(`auto-edit`) instead. Explicit conservative is the opt-out; never `yolo` by
reflex. `spawns/<child_id>.json` records `trust` + `write_floor` so a lost
child is explainable.

## Spawn environment (`OF_SPAWN_ENV`)

`of spawn` does **not** hand the child the parent's environment. It builds an
allowlist:

- base: `PATH HOME USER LOGNAME SHELL TERM LANG LC_* TZ TMPDIR XDG_* SSL_CERT_*`,
  proxies and private CAs (`HTTP_PROXY HTTPS_PROXY NO_PROXY ALL_PROXY` and
  lowercase, `REQUESTS_CA_BUNDLE CURL_CA_BUNDLE NODE_EXTRA_CA_CERTS`),
  `SSH_AUTH_SOCK`, and the Windows set (`SYSTEMROOT COMSPEC USERPROFILE
  APPDATA LOCALAPPDATA PATHEXT TEMP TMP`)
- kernel: `OF_FIELD` (set to the ORDER id), `OF_CHILD` (set to the packet child id), `OF_JSON` — not `OF_TRUST` (a nested `of spawn` re-chooses its trust), not `OF_LEARNINGS` / `OF_DEBUG` / `OF_AGENT` / `OF_SPAWN_ENV`
- per adapter: `claude` `ANTHROPIC_* CLAUDE_*` (Bedrock / Vertex users add `AWS_*` / `GOOGLE_APPLICATION_CREDENTIALS` via `OF_SPAWN_ENV`).
  Then `codex` `OPENAI_* CODEX_*`;
  `cursor` `CURSOR_*`; `opencode` `OPENCODE_* ANTHROPIC_* OPENAI_* GOOGLE_*
  GEMINI_* OPENROUTER_*`; `orca` `ORCA_*`; `grok` `XAI_* GROK_*`; `agy`
  `GOOGLE_* GEMINI_* AGY_* ANTIGRAVITY_*`; `qwen` `DASHSCOPE_* QWEN_* OPENAI_*
  GEMINI_* ANTHROPIC_* OLLAMA_*`; `generic` nothing extra.

`OF_SPAWN_ENV=NAME1,NAME2` adds names. Spawn always removes `OF_LEADER_KEY` and
`OF_LEADER_TOKEN`, including case variants, before applying named extras or
`OF_SPAWN_ENV=inherit`. Inherit passes the remaining environment and records
`env_mode: inherit`. Spawn prints `operator action: inherit`. Kernel verification
uses a separate allowlist that drops inherited runtime code-loading settings.
The child always receives `OF_FIELD=<ORDER id>` so its own `of` calls bind the
same field in a multi-field tree, and `OF_CHILD=<child_id>` so `of learn --protocol` / `--promote` refuse (leader-only). `generic` forwards no credential prefixes:
an `OF_AGENT` harness needs `OF_SPAWN_ENV` for its API keys.
Table: `SPAWN_ENV_*` in `scripts/of_adapters.py`.

## Host global MCP (`OF_SPAWN_MCP`)

agy and grok headless `-p` load the host user's global MCP servers
(`~/.gemini/config/mcp_config.json`, `~/.gemini/antigravity-cli/mcp_config.json`,
`~/.grok/config.toml`, plus grok's Claude/Cursor compat imports) and **block**
until they start. agy has no `--no-mcp`. Same packets on `--adapter claude`
do not hang this way.

`of spawn --adapter agy|grok` **isolates** those host configs by default
(`HostMcp`; `mcp_mode: isolate` on spawn metadata). A private temp overlay
(`tempfile.mkdtemp("of-spawn-home-")`) is created outside the repo and
`$HOME` (fallback `/tmp`, `/var/tmp`; `_repo_root` reads `.orderfield`
ancestry lexically before resolve; `_temp_overlay` excludes the repo root).
`HostMcp.cleanup` cleans the overlay on success, timeout, error, missing
binary, or interrupt. Empty MCP files are written there, `HOME` is pointed
there, and other `~/.gemini` / `~/.grok` files are linked so auth and skills
still resolve. Linking is cycle-guarded and fail-closed.
`_subtree_overlaps` returns overlap/skip on budget exhaustion
(`max_dirs=4096` / shared `max_entries=20000`) and on scandir/iteration
`OSError`. Thus entries or subtrees overlapping the overlay, an ancestor, or
inside it are never symlinked into the overlay. That includes direct or
nested symlink chains, including deep/late symlinks to TMPDIR. Normal large
HOME dirs (2100 files) still link. Inverse of `OF_SPAWN_ENV=inherit`:
`OF_SPAWN_MCP=inherit` keeps host MCP — ask first; spawn prints the inherit
note. Other adapters are `n/a` (HOME unchanged). Not a fake argv flag. Not
a supervisor.

`of pulse` prints `cpu=` next to `no writes yet` when a live pid exists so
hung (0%) vs starting is visible without leaving the tool.

## Claude Code

Binary: `claude`.

Headless (conservative; add `--dangerously-skip-permissions` only via
`OF_TRUST=yolo`):

```bash
claude -p --output-format stream-json --verbose \
  "$(python3 scripts/of.py render --packet PACKET.json)"
```

`of spawn` parses that NDJSON into the same `scratch/<id>/PULSE` (`StreamJson`). `keep_alive` lines are skipped (never a milestone). Residual extract from stdout stays. `--resume ID` only when `residual.session_id` is set or the prior spawn record of the same child holds a session id (`AdapterResume`). Never `--continue`. Claude 2.1.341+/2.1.348+ guard a cross-account or API-key resume; orderfield never emits `--allow-account-switch` or the `CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG` opt-out, so a cross-account resume fails loudly instead of continuing another account. A `result` with `is_error: true` (2.1.337+, for example auto mode could not check an action) exits 1 and is not a residual; the fixture keeps that nonzero outcome. Not a supervisor.

Claude `--json-schema` is **omit**. The CLI takes an inline JSON Schema string (not a file path) and pairs it with `--output-format json`, which would drop stream-json PULSE. Do not pass `residual.codex.schema.json` as a path. Do not inline a second schema stack. Residual still lands at `packet.residual_path` (child write or stdout extract).

Inside an interactive Claude Code session, prefer the native `Agent` primitive: pack first, then `of handoff --packet PACKET.json`. The message to the child is **that prompt file** (or the full stdout of `of render`). Because of reference-load, the child is instructed to read the child contract (`CHILD.md` / field `.orderfield/SLAVE.md`) on its own. Do not truncate the handoff envelope. Do not tell the child to re-run render. Do not copy history. After pack, caps bind even if you never call `of spawn`.

Skills: copy this folder to `.claude/skills/orderfield/`.

## Codex

Binary: `codex`.

Headless:

```bash
codex exec --json \
  --output-schema schemas/residual.codex.schema.json \
  -o .orderfield/waves/NNN/logs/CHILD.last.json \
  "$(python3 scripts/of.py render --packet PACKET.json)"
```

`--json` is the event stream. Spawn appends stream milestones to the same PULSE.
`-o` is codex's last message, a sidecar log, never the residual path (#361):
the child writes `.orderfield/waves/NNN/residuals/CHILD.json` and that file is
the residual. At spawn end, if that file is missing or fails the
`of validate --packet` gate and the sidecar passes it, spawn promotes the
sidecar. It then prints `residual source=harness_sidecar` (a rejected child file is
kept as `logs/CHILD.rejected.json`). A valid child file always wins.

Write-floor default / `OF_TRUST=auto-edit` adds `--approve-for-me` so the child can write the residual without bypassing
approvals. Codex 0.174+ honors configured approval policy and can decline
interactive-required calls in `exec`. `--approve-for-me` routes those
requests through automatic review inside the workspace-write sandbox
(worktree `-C` / `--add-dir` stay). Explicit `OF_TRUST=conservative` passes
no sandbox flag. `OF_TRUST=yolo` is
`--dangerously-bypass-approvals-and-sandbox`. Codex 0.178+ `--json` labels
warnings so scripts can distinguish them from errors. Warning events never
parse as residuals, and hook-prompt / subagent events feed honest ≤10-word
PULSE milestones. Resume keeps the saved model/provider/effort unless the
write-floor flags explicitly override the sandbox (0.178+).

If `of worktree add --child-id CHILD` recorded a worktree for this packet,
spawn also passes `-C <recorded-worktree>`, `--add-dir
<canonical-field-home>` for residual/PULSE writes, and `--add-dir` for the
worktree’s private Git directory and existing shared `objects`, `refs`, and
`logs` directories. Git supplies the private and Git common paths through
`rev-parse`. A missing, malformed, or non-Git record refuses before launch and
tells the leader to remove/re-add it. Without a record, Codex argv is
unchanged. Class: `ChildWorktree`.

The same record binds every other adapter. Spawn starts the process in the
worktree. Claude, Cursor, agy and Qwen get `--add-dir <field-home>`. Grok writes there without it, and refuses an extra folder that is not in its trust list.
OpenCode has no such flag, so its `external_directory` permission allows the
field home. The prompt then names field files with absolute paths.

Skills: `.codex/skills/orderfield/` or `.agents/skills/orderfield/`.

## Cursor

Binaries: `agent` (official) or `cursor-agent`.

Headless:

```bash
agent -p --output-format stream-json \
  "$(python3 scripts/of.py render --packet PACKET.json)"
```

`of spawn` parses that NDJSON into the same `scratch/<id>/PULSE`. Residual extract from stdout stays. `--resume ID` only when `residual.session_id` is set or the prior spawn record of the same child holds a session id (`AdapterResume`). Never `--continue`.

`--force` only under `OF_TRUST=yolo`. `OF_TRUST=plan` adds `--mode plan`.
`auto-edit`/`auto` (including the write-floor default) have no accept-edits
flag: spawn WARNs and names next (host Write `#200` / yolo ask / `OF_AGENT`).
Do not invent a Cursor permission flag.
Consented `adapter_hints` with a named model add `--model NAME`. Cursor has
no cheap/frontier alias (catalog: no frontier row); a consented tier
without `--model` refuses before launch. Do not invent an alias.

Cursor has no reliable `--append-system-prompt`. Default render/handoff is **reference-load**: the prompt points at the field `.orderfield/SLAVE.md` or the skill `CHILD.md` path (use `--inline` only when the child cannot read that path).

Skills: `.cursor/skills/orderfield/`.

## OpenCode

Binary: `opencode`.

Headless:

```bash
opencode run --format json \
  "$(python3 scripts/of.py render --packet PACKET.json)"
```

Spawn argv keeps `run --standalone --archived --format json`; `--auto`
(approve tools that are not denied) only under `OF_TRUST=yolo`. For a
persistent server: `opencode serve` then `opencode run --attach http://localhost:4096`.

NDJSON `--format json` events feed the same scratch `PULSE` (`StreamJson`
`tool <name> [basename]` / `cmd <command>` milestones; step / message.updated
/ noise skipped), and plain-mode `of spawn` prints readable
`spawn progress <child>: ...` lines while running.

Sensor roles (`explorer` / `adversary` / `verifier`) get per-spawn
`OPENCODE_CONFIG_CONTENT` V2 `permissions`. Edit denies, with allow only for
the child's scratch and residual path. Shell denies, with `SensorTrust.COMMANDS`
allows for exact read-only `git branch` forms. Deny rules cover redirects,
substitution, chaining, `--output`, and destructive flags. Webfetch and
websearch deny. `of` is not in any sensor shell allowlist. All opencode
children deny `subagent` unless `packet.allow_nested`. Generated configs
carry `_orderfield_trust` so a nested child replaces inherited per-spawn
rules while keeping the operator base. A refused or incompatible existing
`OPENCODE_CONFIG_CONTENT` reports `unconfined`, never a false allowlist.
OpenCode v2 `run` uses V2 `permissions` via `OPENCODE_CONFIG_CONTENT`
(not V1 `permission` / `bash` / `task`); tests cover config/env/milestones
as units, and `docs/audit/claims-matrix.md` (C-181, C-198) records the claim
scope. OpenCode 30-day changelog (v2.4.x–v2.6.6) was reviewed; enforced
items are NDJSON `tool`/`cmd` milestones, per-spawn V2 `permissions`
(including `subagent` deny unless `allow_nested`, reflecting upstream
default nesting depth 2), and kept `--standalone --archived --format json`
argv. Other entries are upstream context, not kernel claims. Those are cwd, `--auto` metadata, `-p` alias/model default, foreground shell cap, and non-interactive env defaults/quiet cancel. They also include immediate first delta and GUI/streaming perf.

Skills: `.opencode/skills/orderfield/`.

## Orca

Binary: `orca`.

Orca is **substrate**. Do not ask it to decide phase or regime.

`of spawn --adapter orca` is substrate only (`task-create` with the rendered prompt as `--spec`) — one-shot on the current worktree, no trust argv, not the interactive leak. Real write perms live on Host `worker-start`, not a fake `--permission`. Write-floor default WARNs and names `worker-start` / `OF_AGENT`. Prefer the interactive loop: pack first, `of render` as the worker prompt, then `of collect` on the residual. After pack, caps bind even if you never call `of spawn`. Do not let an Orca gate change phase or ORDER.

Interactive `worker-start` is a start↔stop/release pair. The skill opens workers; the leader must close them. Orderfield is not a process supervisor and does not auto-kill Orca processes.

| You ran | You then run |
|---|---|
| `orca orchestration worker-start …` | after residual + `of collect`, or on abandon: `worker-stop --dispatch <id>` then `worker-release --dispatch <id>` |
| settle / success | **release** (default). `worker-retain` only when the user asked to debug |
| accounting | `orca orchestration worker-list` (succeeded + `terminal=retained` is a leak) |
| `of worktree add` (opt-in) | after collect: `of worktree land --child-id <id>`, then `of worktree remove --child-id <id>`; on abandon: add `--force` to remove — `worker-stop` does not delete worktrees or Host panes |
| Orca-created child worktree (`--worktree new-child` / `orca worktree create`) | `orca worktree rm --worktree id:<repoId>::<path> --force` (current `orca` CLI). Leftover tabs: `orca terminal close --terminal <handle> --tab`. Prefer `--worktree current` |

Never leave retained unless the user asked. `of doctor` / close WARN when a recorded `of worktree` is orphaned vs a settled child. It does not poll Orca processes or close Host panes. Cleanup order: current `orca worktree rm` stops terminals and agent sessions even without `--force` (v1.4.314). Stop/release workers (`worker-stop` then `worker-release`) and close Host tabs first, then remove the worktree. Worktree lifecycle changes in the 30-day window stay upstream context, not a new orderfield supervisor.

Mapping:

| Orca | Orderfield |
|---|---|
| Run | process namespace, not ORDER |
| Task spec | the packet |
| worker_done body | residual JSON |
| gate | not a Haken threshold; human HITL only |

Official Orca skills (`orchestration`, `orca-cli`) can coexist. This skill owns *what* goes in the spec and *how* done is read. The leader still closes workers the skill opened.

## Grok

Candidate binaries: `grok`, `grok-cli`. Headless mode requires `-p`. Grok 2.0.21 documents `--permission-mode` values `default`, `acceptEdits`, `auto`, `dontAsk`, `bypassPermissions`, `plan`, plus repeatable `--allow`/`--deny` rules with `ToolPrefix(glob)` syntax (`Bash`, `Edit`, `Write`, `Read`, `Grep`, `WebFetch`, `MCPTool`; deny wins). Trust profiles map onto those documented modes: conservative is `--permission-mode default`, `plan` adds `--sandbox read-only --permission-mode plan`, `auto-edit` is `--permission-mode acceptEdits`, `auto` is `--permission-mode auto`, and `--always-approve` is added only under `OF_TRUST=yolo`. Sensor roles (`explorer`/`adversary`/`verifier`) get `--permission-mode dontAsk` with `--allow` rules for read tools (`Read`, `Grep`). They also allow read-only shell prefixes (`Bash(cmd)` / `Bash(cmd:*)`, exact read-only `git branch` forms only) and `Edit`/`Write` of the child's scratch plus exact residual path. `--deny` rules cover chaining/redirection/destructive shell tokens, write-shaped `git branch` flags, `WebFetch`, and `MCPTool`. `of` is never allowed. Consented `adapter_hints` with a named model add `--model NAME` before `-p` (Grok CLI `-m`/`--model`). Tier-only is no-op — do not invent a cheap/frontier id. `of spawn --adapter grok` also passes documented `--output-format streaming-json` before `-p` (`StreamJson`). Residual extract from stdout stays the same path as claude/cursor. Host global MCP is isolated by default (`HostMcp`; same path as agy). Spawn metadata is finalized on every outcome (`outcome` + `exit` + `ended_at`), including timeout when a grandchild keeps stdout open. 2.0.17 headless runs use the final turn after a failed prompt for the exit code (nonzero outcomes stay visible, never a silent ok). `--json-schema` is omit (no documented file-path residual schema). This is not a qwen-style residual no-op. If that CLI is missing, set `OF_AGENT` and `--adapter generic`. Interactive Grok sessions use `of pack` / `of handoff` (or full `of render`) and delegate with the native subagent primitive — the leader must not do the slice. Pack is the cap surface; Agent/render does not bypass it.

Skills: `.grok/skills/orderfield/` and `.agents/skills/orderfield/`.

## Antigravity (`agy`)

Binary: `agy`. Adapter name is `agy`, not `antigravity`.

`agy -p` consumes the next argv token as the prompt. Flags **must** precede `-p`. Claude-style `agy -p --output-format …` is wrong: `-p` takes `--output-format` as the prompt.

Headless:

```bash
agy --json-schema schemas/residual.codex.schema.json \
  --output-format json \
  -p "$(python3 scripts/of.py render --packet PACKET.json)"
```

`--json-schema` accepts a schema file path (agy CLI). Spawn reuses the same
`residual.codex.schema.json` Codex already uses (`OutputSchema`). Flags
**must** precede `-p`. `StreamJson.residual` reads `structured_output` on
that envelope when the child did not write the residual file. Invalid
extract names `$.path` + constraint (`SpawnResidual.refuse_line`).
Codex-null optional fields are omit (`CodexNullOmit`).

Consented `adapter_hints` with a named model insert `--model NAME` before
`-p`. Effort has one argv channel. When the model id's last segment is
`low`, `medium`, `high`, `xhigh`, or `max`, that segment is the effort and
spawn omits `--effort`. Otherwise spawn adds `--effort` (packet
`adapter_hints.effort`, or `medium`). A hint that names a different level
than the suffix dies before spawn, and pack dies the same way. Unknown
effort names die too. agy does not document which channel wins, so
spawn emits exactly one of them. `--print-timeout` is `0s` (wait until the
turn completes) unless `of spawn --timeout` sets a limit. Unknown slugs fail loudly — do not invent a
cheap/frontier id; tier-only is no-op. `OF_TRUST=plan` prepends `--mode plan`;
`OF_TRUST=auto-edit` prepends `--mode accept-edits`;
`OF_TRUST=yolo` prepends `--dangerously-skip-permissions --mode accept-edits`.
`of spawn --adapter agy` keeps that flag order (trust flags, optional
`--model` and at most one `--effort`, `--json-schema`, `--no-server`, optional
`--print-timeout`, then `--output-format json`, then `-p`). `--no-server` is
always passed. agy 1.6.0 added a shared local CLI server. An embedded
language server keeps a child off any user `Shared Server=attach`/`auto-start`
setting while still honoring the private MCP overlay. `1.6.2 --mode` accepts
only `accept-edits`, `auto`, `plan` (`--mode default` warns unrecognized), so
`OF_TRUST=conservative` emits no mode rather than inventing one; `auto-edit`
and `auto` use `--mode accept-edits`. A stale prior `--conversation <id>`
now fails loud immediate nonzero (`conversation "<id>" not found`, 1.5.20+;
probe 1.6.2) instead of opening a new session. Resume stays gated on minted
ids and never silently starts fresh. agy 1.5.29+ blocks external `file://`,
relative-path and remote `$ref`/`$schema` loads while preserving embedded
metaschemas and internal `#/$defs`. The bundled `residual.codex.schema.json`
uses only the standard draft `$schema` URL and internal refs (probe 1.6.2
accepted it). Host global MCP is isolated by default
(`HostMcp`) because print mode blocks on `~/.gemini` MCP and agy has no
`--no-mcp`. `OF_SPAWN_MCP=inherit` opts in. Under `OF_TRUST=conservative`, spawn
copies nonempty harness `denied_actions` from that JSON envelope into optional
`residual.denied_actions` (and prints `denied_actions=`). Missing or empty is
omit — not approval. `yolo` does not copy. Do not invent `[]`. Do not add
bypass flags to hide denials. Interactive Agent/subagent remains
valid transport after pack; pack remains the cap surface. The message is the
handoff file (or full `of render` stdout), never a pointer.

Discovery and Orchestrator boundary: `of models --adapter agy --json` reads
`agy models` tab-separated rows. It parses a trailing
`low|medium|high|xhigh|max` model-id suffix into `efforts` and
`default_effort`. Bare ids such as `gemini-pro-orchestrator` keep an empty
effort list; no default is guessed. `agy models` also lists
`gemini-pro-orchestrator` (Orchestrator Carbon) and
`gemini-pro-orchestrator-neon` (Orchestrator Neon). Family tier inference
treats `neon`/`carbon`/`argon`/`orchestrator` as frontier,
`helium`/`hydrogen` as cheap, and `sonnet`/`terra` as mid, with unknown price
unless a cited source exists. Inferred `-fast`/`-ultrafast` variants are never
promoted: they stay `cheap` when a cheap token is present, otherwise
`unknown`, and carry `tier_note` (they often use about 2x tokens). Orchestrator
is user/harness-side: consented `adapter_hints` may name it via `--model NAME`
like any agy slug; tier-only stays no-op and orderfield never selects it
silently. Antigravity `/swarm` is a **preview** interactive feature. It uses
workers/reviewers/monitor and a shared board; see
[swarm docs](https://antigravity.google/docs/swarm/). Orderfield does not pass
`/swarm`/swarm flags, does not launch or supervise swarm workers, and keeps
one headless `-p` child per packet. The leader may mention `/swarm` as an
interactive Antigravity option after pack, but pack/spawn/collect remain the
cap surface.

Skills: Global `~/.gemini/antigravity-cli/skills/orderfield/`; Shared `~/.gemini/skills/orderfield/`; `~/.gemini/config/skills/orderfield/` is optional legacy when that parent exists. Workspace generic is still `.agents/skills/orderfield/`. There is no `~/.agy/skills`. Skill `description` / `compatibility` frontmatter is double-quoted so agy / npx skills can parse it.

## Qwen Code

Binary: `qwen`. Adapter name is `qwen`.

Any Qwen Code install is valid: DashScope, OpenAI-compat, Gemini, Anthropic, local Ollama/vLLM, or whatever provider the user's `qwen` CLI already uses. Orderfield never passes `-m`/`--model`, `--openai-base-url`, `--openai-api-key`, or `--auth-type`. Those stay in the user's Qwen config.

Headless (Qwen-owned; `-p`/`--prompt` is deprecated in favor of the positional prompt):

```bash
qwen --output-format json --approval-mode default \
  "$(python3 scripts/of.py render --packet PACKET.json)"
```

`of spawn --adapter qwen` uses that argv. The child writes `packet.residual_path`. Qwen has no Codex-style `-o` residual file; `--json-schema` is a harness `structured_output` tool, not residual delivery.

### Trust profiles

Default trust is the residual **write-floor**: `--approval-mode auto-edit`, never `--yolo`. `auto` also maps to `auto-edit`. Qwen 0.31.0 `auto` declines tools reading outside the active workspace in non-interactive runs. Qwen 0.30.5 can enter proactive read-only Plan mode in default/auto-edit/auto. Thus `auto-edit` is the closest uniform headless write mode. Explicit `OF_TRUST=conservative` passes `--approval-mode default` so a user setting such as `tools.approvalMode=yolo` cannot silently escalate. Visible override: `OF_TRUST` (`auto-edit` (default), `conservative`, `plan`, `auto`, `yolo`) — see the table above.

Kernel vs harness verification boundary:

| Kernel verifies | Harness merely promises |
|---|---|
| binary on PATH | `--approval-mode` was honored |
| argv actually spawned | sandbox ran |
| residual file exists | auth succeeded |
| residual schema-validates | a model is ready |

`of detect` is PATH inventory (`present` / `missing` / `honesty: PATH≠auth`), not authentication, credentials, session authority, or readiness. Never read a path as a login.

Do not copy grok `--always-approve`, claude/agy `--dangerously-skip-permissions`, or codex `--dangerously-bypass-approvals-and-sandbox` onto Qwen. `OF_TRUST` governs every adapter (table above); Qwen is the one whose conservative mode is an explicit flag.

Skills: workspace generic is still `.agents/skills/orderfield/`.

## Generic (any other agent)

Unknown harnesses — Windsurf, Cline, Aider, a custom CLI, a web chat — all use the same adapter.

**Headless, if you have a binary:**

```bash
export OF_AGENT="my-agent --headless"
python3 scripts/of.py spawn --adapter generic --packet PACKET.json
```

Quote any path or flag that contains spaces. The kernel parses `OF_AGENT`
with `shlex.split` and dry-run prints `shlex.join` of the real argv:

```bash
export OF_AGENT='my-agent --add-dir "/path/with spaces/.git"'
```

The command receives the prompt as its last argument and the allowlisted
environment (`OF_SPAWN_ENV` to widen). It must write the residual to the
packet's `residual_path`. `OF_TRUST` is not translated for generic: a
residual-capable `OF_AGENT` must include write approvals. Spawn WARNs on the
write-floor default.

**Handoff, if you do not:**

```bash
python3 scripts/of.py spawn --adapter generic --packet PACKET.json
```

Writes the slave prompt to `.orderfield/waves/NNN/prompts/<child_id>.md` and prints the residual path. Paste that prompt into any agent. Collect still goes through the kernel.

Interactive leaders in an unsupported TUI pack first, then `of handoff --packet …` (or the full `of render` stdout) as the only message to the child. Caps bind at pack.

The portable skill path is always `.agents/skills/orderfield/` — that is the generic Agent Skills location.

## Inside vs outside

| Situation | What to do |
|---|---|
| Already inside Claude / Cursor / Grok / agy interactive | you = leader; pack first (cap surface); then native Agent + `of handoff` (or full `of render`) or headless spawn |
| CI / cron driver | `of spawn` headless for leader and slaves |
| Mix harnesses in one wave | **not default.** Same harness for all children. Multi only if the user explicitly asks; then `of detect` → PATH-present adapters only; record in constraints |

## File isolation

Default: every child in the same repo sees `.orderfield/` (shared field, scratch split by child_id).

`ORDER.workspace` (`readable` / `writable_by_slaves` / `forbidden`) is documentation packed into the packet. The kernel does not lock files or create worktrees. Collect's `ScopeWrite` checks product writes against `owns_paths` in the child's recorded worktree when that path is a worktree of this repository. Otherwise it checks the field checkout. A worktree/process bound is an honesty surface, not a security guarantee or a jail. Two slaves writing the same product path is a **cut error**: exclusive files belong in `--owns-path`. Do not add `of claim` (`of handoff` writes the only claim).

Scale-out that would collide on product files: the leader assigns non-overlapping slices, or uses an Orca worktree. Disjoint `--owns-path` does not isolate HEAD or the index: two implementers need two `of worktree add` records or must run in series (`shared_worktree`).

When the leader is also working in the same git repo, slaves use their own `git worktree` (or equivalent), not the leader's dirty tree. Opt-in helper: `of worktree add --child-id <id>` creates a detached worktree outside the project; after collect, `of worktree land --child-id <id>` and then `of worktree remove --child-id <id>` (`--force` for an abandoned child). Spawn does not create worktrees. Do not symlink the leader's `node_modules` (or other toolchain) into the worktree — that measures the leader's pre-refactor deps, not the field. Install inside the worktree (`pnpm install --frozen-lockfile` or the repo's equivalent). Remove the worktree when the slice closes. An Orca Host grey project row is a leftover Orca worktree: `orca worktree rm --worktree id:<repoId>::<path> --force` (verified against current `orca` CLI; `worker-stop` / `worker-release` close only the coordinator-owned agent terminal). Leftover tabs: `orca terminal close --terminal <handle> --tab`. Prefer `--worktree current` unless isolation is required. If **all** children need this, put it in `ORDER.constraints` via `of patch --constraints-add`, not in every `--slice`.

## Phasing and PATH

- **Session cut:** Leader starts with `of resume` when ORDER exists (do not re-init). In-flight = packed child, missing residual. `of checkpoint --summary` is optional one-screen narrative. Slaves continue from nonempty scratch. `session.json` is facts only, forbidden like `state.json`.
- **Mission vs phase `done_when`:** Untagged criteria are the stable mission checklist (`of patch --done-when-mission`). Phase-prefixed criteria (`"build: ..."`) belong to that phase; `of patch --done-when` replaces only the **current** phase's rows (auto-prefix). Active set = mission + current phase (`done_when_for`). `of status` shows `done_when_mission` / `done_when_phase`. Option B prefixes + legacy `done_when_closed` bool remain.
- **Optional cut:** When exclusive owners are already obvious, skip a cut wave and put owners in constraints. Cut pays when owners are disputed or an adversary would catch a missing write matrix.
- **PATH symlink:** The `install.sh` script automatically sets up an `of` symlink at `~/.local/bin/of` pointing to the installed skill copy (and cleans it up on uninstall). You can use `of` from anywhere if `~/.local/bin` is in your PATH.
- **Same-harness default:** One adapter for the ORDER. The name is the `session:` line from `of detect` (leader process, not PATH order, not `ORDER.origin`). Multi-harness only on explicit user ask; then `of detect` is PATH inventory (not auth).
