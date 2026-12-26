# Architecture — Orderfield kernel

The field lives on disk. Children are coding CLIs. This page names who may change the plan, what the lock covers, and what stays reserved. Form docs do not invent a regime.

Map to `scripts/of/{field,wal,learn,retain,spec,pack,regime}.py` and `scripts/of/cli/`. `MUTATING_COMMANDS` is the lock set — includes `spec`, `checkpoint`, and `gc`; not spawn, handoff, learn, or worktree. The list is `mutating_commands_prose()` from `scripts/of/field.py`. Read-only `of spec` is a view read: it skips the writer lock and child-forge refusal.

> Hub: [AGENTS.md](../AGENTS.md) · Consumer surface: [README](../README.md) (install + first close) · Use cases: [README typical problems](../README.md#typical-problems--what-orderfield-does) · Compared-to: [README Compared-to](../README.md#compared-to) · Code: [`scripts/of.py`](../scripts/of.py), [`scripts/of/`](../scripts/of/), [`scripts/of_adapters.py`](../scripts/of_adapters.py)

**Status:** Active · **Stack:** Python 3.11+ stdlib · **Version:** `1.15.3` — see [`VERSION`](../VERSION)

## C4 — context, container, regime

The first public artifact for a mortal reader is [README](../README.md): install, first close, then [typical problems](../README.md#typical-problems--what-orderfield-does). Compared-to stays below. This page follows those names; this is not a second dialect.

Orderfield is a **portable contract of authority** across coding CLIs on PATH (detect ≠ credentials or session authority). The **harness** is USB: process transport that starts a child. It is **not a fleet**, **not an LLM graph**, and **not a vendor primitive**. Orca orchestrates work; Orderfield orchestrates **authority over the plan**.

| C4 view | Shows | Compared-to name |
|---------|--------|------------------|
| Context | Who uses the kernel, and what sits beside it | portable contract; harness is USB; not a fleet / graph / vendor primitive |
| Container | What the kernel is made of | stdlib CLI + adapters + disk JSON; harness starts processes |
| Regime | Closed menu after `of integrate` | who may change the plan; children cannot redefine ORDER |

Canonical contract words (ORDER, packet, residual, regime, contrast) stay in [docs/glossary.md](glossary.md). They are not redefined here.

### Context

```mermaid
C4Context
    title Orderfield context — portable contract of authority
    Person(leader, "Leader", "Designs ORDER. Only they may change the plan.")
    Person(child, "Child coding CLI", "PATH present; detect ≠ auth. Packet in, residual out. Cannot redefine the plan.")
    System(kernel, "Orderfield", "Portable contract of authority on disk: ORDER, packets, residuals, closed regime.")
    System_Ext(harness, "Harness CLI", "USB / process transport. Starts the child. Does not choose the regime.")
    System_Ext(orca, "Orca", "Orchestrates work. May transport a packet. Must not choose phase, mission, or regime.")
    Rel(leader, kernel, "of pack / of patch")
    Rel(kernel, child, "packet")
    Rel(child, kernel, "residual")
    Rel(kernel, harness, "spawn argv")
    Rel(harness, child, "starts process")
    Rel(orca, kernel, "optional transport")
```

Neighbors that are **not** Orderfield (same names as the README matrix):

| System | What it orchestrates | Orderfield is instead |
|--------|----------------------|------------------------|
| **planning-with-files** | Disk markdown + hooks that re-inject a plan after `/clear` | Who may change the plan. Same category (disk plan), different product (authority kernel through `of`, not a jail). |
| **Orca** | Work: process bus, workers, gates, DAGs | Authority over the plan. Orca may carry a packet; it must not choose the phase, patch the mission, or invent a regime. |
| **AWS CAO** | Vendor supervisor plus workers | Not a vendor primitive. Uses CLIs already on PATH (detect ≠ credentials or session authority). No supervisor process, no AWS workflow. |
| **Claude Agent Teams** | Vendor fleet inside one harness | Portable across PATH-present CLIs (detect ≠ auth). ORDER remains if you turn Claude off. Not a team of processes. |
| **CrewAI / LangGraph** | An LLM graph: nodes, edges, tools, memory | Not an LLM graph. Children are coding CLIs with packets. The kernel is stdlib JSON plus a closed regime menu. |
| **Dual-harness skills** | Which runtime does the work | Who may change the plan. Multi-harness only if the user asks. |

Evidence can change the plan without swallowing child transcripts. Disk is the session.

### Container

Inside the kernel boundary: CLI, adapters, public schemas, and the disk field. The harness stays outside — it is the USB plug, not a container of the contract.

```mermaid
C4Container
    title Orderfield containers — kernel, not a fleet
    Person(leader, "Leader", "Who may change the plan")
    Container_Ext(child, "Child coding CLI", "PATH-present CLI", "Executes one packet; writes a residual; cannot redefine ORDER")
    System_Ext(harness, "Harness", "USB / process transport")
    System_Boundary(ofb, "Orderfield") {
        Container(cli, "of CLI", "Python 3.11+ stdlib", "pack, spawn, collect, integrate, contrast, close")
        Container(adp, "Adapters", "of_adapters.py", "Headless argv per PATH-present CLI")
        ContainerDb(disk, "Disk field", "JSON on .orderfield/", "ORDER, SPEC, packets, residuals, state, session")
        Container(sch, "Public schemas", "JSON Schema", "Runtime validation of artifacts")
    }
    Rel(leader, cli, "CLI")
    Rel(cli, adp, "build_spawn_argv")
    Rel(adp, harness, "headless argv")
    Rel(harness, child, "process")
    Rel(cli, disk, "read and write")
    Rel(child, disk, "writes residual")
    Rel(sch, cli, "validate")
```

There is no worker pool, no model graph, and no vendor supervisor in this boundary. `of spawn` asks the harness to start one coding CLI with a packet already on disk. Caps bind at `of pack`. Product-file exclusivity is a pack/cut concern, not a kernel lock.

### Regime

After `of collect`, `of integrate` runs `decide_regime`. The harness does not invent a menu. Children vote with residual `status`, `wants_to_change`, and metrics; they do not select the next phase.

```mermaid
flowchart TD
    residuals["residuals<br/>status · wants_to_change · metrics"]
    decide["of integrate · decide_regime<br/>closed menu — harness does not invent one"]
    residuals --> decide
    decide --> eu["escalate_up<br/>field insufficient<br/>spawn in this wave stops until the leader patches ORDER"]
    decide --> so["scale_out<br/>same plan · more copies"]
    decide --> hold["hold<br/>wait — missing residuals, landed-complete with siblings in flight, or wave closed and done_when still open"]
    decide --> phaseR["phase<br/>done_when closed · still an explicit of phase"]
    decide --> human["human<br/>repeated mission change, irreversible action, or caps exhausted"]
```

Who may change the plan:

| Signal | Who acts | What does **not** happen |
|--------|----------|---------------------------|
| Residual `done` | Leader integrates; regime may be `hold`, `phase`, or `scale_out` | Child transcripts are not ingested into ORDER |
| Residual `threshold` naming mission / phase / constraints / done_when / workspace | Kernel selects `escalate_up`; leader patches ORDER | Child does not rewrite the field; spawn in that wave stops |

Loop on disk (same objects as the context diagram): leader → pack → packet → harness starts child → residual → collect → integrate → ORDER'. Compacted chat does not own this loop.

## Shape

One leader-designed field (`.orderfield/ORDER.json`) constrains fresh-context children through packets. The harness CLI is process transport; Orderfield is the disk contract and regime kernel.

```
leader → of resume → of pack → packet → of spawn|handoff → child → residual → of collect → of integrate → ORDER'
                 ↑ disk (SPEC.md lossless / packets / residuals / state / session.json) is the session
```

## Authority

| Concern | Owner |
|---------|--------|
| Mission / phase / constraints / done_when | Leader via `of patch` / `of phase` / `integrate --apply` (safe keys only) |
| Regime menu | `decide_regime` in kernel — closed set |
| Caps | Bind at `of pack` (and collect), not only spawn |
| Kernel state serialization | `.orderfield/field.lock` + atomic JSON replacement for mutating CLI commands |
| Packet/residual execution identity | Canonical live packet path + packet hash + exact ORDER revision + echoed residual identity |
| Phase/wave movement | Current integration digest, closure, revision-after-escalation, and in-flight guards |
| Product file exclusivity | Cut plan + constraints — **not** a kernel lock |
| Binding specification | `.orderfield/SPEC.md` current brief (original + amendments) + `spec_hash`; ingest is disposable; `spec-log` is episodic |
| Binding requirements | `.orderfield/REQUIREMENTS.json`; pack `--owns-requirement` (refused while unowned and the packet owns none); `of contrast` / `of close`; deliver blocked while UNOWNED / VERIFIED_INTERNAL / PAIR / FAILED |
| Role/workspace compliance and metric truth | Child/leader contract — values are shape-checked, not attested |

## Key modules (code)

| Symbol / area | Role |
|---------------|------|
| `scripts/of.py` + `scripts/of/{field,wal,learn,retain,spec,pack,regime}.py` + `scripts/of/cli/` | Public CLI entry; 0.6 form split, 0.6.2 command groups, SCOPE-GODSPLIT shipped (`wal` / `learn` / `retain`; `field` re-exports public names via `FieldWal` / `FieldLearnings` / `FieldRetain`; remaining `field.py` is the field I/O owner, not a leftover god-module). `of eval` fixtures live in `cli/eval_cmd.py` (not `spec_cmd`). HITL `of issue` lives in `cli/issue_cmd.py` (not `ops`). Protocol unchanged vs 0.5.7. 1.13.2 adds `constants.py` for shared parser/kernel constants and `lazyattr.py` for shared lazy CLI compatibility. |
| `scripts/of_adapters.py` | `ADAPTER_ORDER` / `ADAPTER_BINS` / `ADAPTER_TOOLS` / `build_spawn_argv` / `AdapterDetect` / detect+pick |
| `done_when_for` / `mission_done_when` / `phase_done_when` / `done_when_closed` | Mission vs phase criteria; Option B prefixes + closed phases |
| `cmd_patch --done-when` / `--done-when-mission` / `--evaluator-consent` / `--reopen` / `--constraints-rm` | Phase-scoped replace, reopen, prune; start consent for adversary+verifier (`ORDER.evaluator_consent`) |
| `cmd_unpack` | Release packed child that never reported; refunds `children_spawned` |
| `cmd_collect` + `integrate --partial` | Survive missing residuals; reduce what landed. Implementer / owns-path `status=done` with zero writes under owns-path or the recorded worktree since spawn is INVALID (`OwnedWrite`) |
| `ORDER.harness` / `ORDER.backlog` | First-class fields (not prose constraints) |
| `validate_residual` | Reject malformed metric types/ranges before regime selection |
| `validate_public_schema` / `dump_json` | Runtime/public-schema parity (Draft 2020-12 subset: type/const/enum/minLength/maxLength/pattern/minimum/maximum/minItems/uniqueItems/items/required/additionalProperties/properties/patternProperties/anyOf) and durable atomic JSON replacement |
| `field_lock` / `MUTATING_COMMANDS` | Cross-process serialization of kernel mutations; OS releases dead owners. Read-only `of spec` is a view read without the lock or child-forge refusal |
| `packet_digest` / `require_registered_packet` / `require_packet_artifact_paths` | Immutable packet identity, exact live revision, canonical paths, and symlink rejection |
| `validate_residual_for_packet` | Residual identity binding, existing in-project `done.result_ref`, `CloseEvidence`, implementer / owns-path owned write since spawn (`OwnedWrite`), and published-artifact fail-closed when FACTIBLE/CUMPLE (`SkillArtifactProve`) |
| `integration_input_digest` / `reconcile_integration_state` | Idempotent replay and interrupted-state repair; changed inputs use `--recompute` |
| `phase_transition_errors` / `wave_transition_errors` | Sequential closed phase movement and complete current-digest wave movement; empty waves skip the phase integrate requirement |
| `cmd_resume` / `cmd_checkpoint` | Session-cut: one-screen brief from disk; parked agents + `agents_note`; optional `--summary` |
| `HandoffReport` / `cmd_handoff` | Mid-epic field packet (no `--packet`): next + in-flight packet paths; `--json` machine object. Child `--packet` still writes the prompt. Does not unpack |
| `session.json` auto-snapshot | Facts only: `wave`, `last_cmd`, `in_flight`, `updated_at` (+ optional summary). Written from pack/unpack/spawn/collect/integrate/patch/phase/next-wave/spec/close/gc/learn/migrate/checkpoint |
| in-flight | Packed child with missing residual; `of status` surfaces count and `packed_age` past the 7-day SLA; `of status --json` is the same live snapshot as one object; `reported_usage` copies optional `residual.usage` provenance only (no budget/score); `contract` / `evidence` / `budget` lines (and JSON keys) show requirement checklist, last evidence age with SILENT past the silence threshold, and the elapsed time against the packet estimate; `of resume` lists `parked` + `parked_reason` |
| `render_prompt` / `INLINE_CONTRACT_ADAPTERS` | Reference-load field `.orderfield/SLAVE.md` (synced from skill `CHILD.md`); repo-relative by default; for a child of any adapter with a recorded `of worktree`, every field path in the prompt is absolute and the prompt names the checkout (the worktree holds no `.orderfield/`); compact prompt ORDER view (id/rev/mission/phase/spec_ref); continuation note when scratch nonempty |
| `cmd_eval` | Recovery fixtures under `evals/recovery/`; optional `--kernel` unittest modules |
| `of --json` / `OF_JSON=1` | Optional machine-readable stderr events — see [events.md](events.md) |
| `cmd_pulse` | Child verdict from spawn metadata + packet/scratch only (0.10.0: no `repo_newest_mtime` / `git ls-files` repo walk); ALIVE requires an open spawn; leftover PULSE after `ended_at` is `done_without_residual`; shared-repo mtime is not read or displayed as child evidence; `--wait [--timeout N]` polls bounded (default 60s; exit 0 idle/settled, exit 2 timeout while in flight; not a daemon); ORDER/state/session/wave artifacts stay unchanged, while update throttling may write its user cache |
| `cmd_detect` | PATH inventory via `AdapterDetect`: present / missing / `auth=not-verified` / `honesty: PATH≠auth (Partial)`. Not login. Not credentials or session authority. Not readiness. |
| `cmd_doctor` | Local prereqs, adapter PATH/version, writable field, schemas, lock, skill VERSION skew, ACTIVE pointer/stub, stale packs in one pass; PATH ≠ auth/credentials/session authority/ready; missing dests silent. Version probes use bounded `Popen` calls and a stat-keyed cache at `~/.cache/orderfield/adapter-versions.json` (24 h positive, 10 min negative). Adapters section reuses `AdapterDetect` labels. 0.10.0: local-only by default (no repo metrics, `gh`, or network); `--online` adds the read-only repo revert/rewrite/PR block; closed unarchived fields print `unarchived <id> ... next: of gc --archive-field <id>` (informational, no delete or move). |
| `of.cli` help + errors | 0.10.0 groups `of --help` verbs by lifecycle (start / plan, run / wave, close / verify, admin); an unknown verb suggests the closest verb via `difflib` plus `next: of <verb> --help`; deliberate refusals keep an actionable `next`. Handlers load on dispatch; common valid invocations use the fast parser without `argparse`, and fallback output stays byte-identical. |
| `of.notify` / `spawn_progress` | 0.10.0: `of spawn --json` / `OF_JSON=1` emits bounded, redacted `spawn_progress` stderr events during wait plus the final `spawn` event. `OF_NOTIFY_CMD` is an opt-in hook (`shlex.split`, no shell, 5s timeout) receiving one bounded, redacted JSON event on stdin after spawn settle / successful collect / successful close; failures warn (`notify_failed`) without changing exit; skipped under `OF_CHILD` / `OF_HANDOFF_CHILD`. Not a supervisor. |
| `scripts/bench_of.py` / `scripts/of_dashboard.py` | Outside the kernel boundary (stdlib, not installed). `bench_of.py` is the before/after timing + WAL-bytes harness and the opt-in N=50 scale gate (`--scale-gate --json`: `resume` / `status` / `pulse` ≤0.20 s, `doctor` ≤0.25 s; exit 1 on failure); `of_dashboard.py` renders one read-only self-contained HTML file from `of fields --json` + `of status --json` (inline CSS, no JS, `html.escape`). `scripts/run_tests.py` drives the suite with a safe in-process CLI runner (real subprocess for signals, locks, argv0, timeouts, quickstart) and `--fast` is the curated 8-module smoke tier; full/default behavior unchanged. |
| Transient read cache (0.11.0, SCL-001) | One authenticated WAL snapshot (`CURRENT` + MANIFEST + verified bytes) per command invocation, invalidated on write/commit; `newest_mtime` reads filesystem stats without a per-child `git ls-files` subprocess; `packed_children`, verdicts, `load_packet`, and `require_packet_artifact_paths` are cached per command; `of doctor` verifies in one pass. At 50 children: `resume` 0.087 s, `status` 0.093 s, `doctor` 0.136 s, `pulse` 0.063 s median (`docs/plans/scale-100x/after.md`). 1.13.2 extends the command-scoped cache to resolved paths, directory checks, JSON objects, `wal_drift`, manifest checks, and immutable verified blob hashes; writes clear mutable entries. |
| Child-forge guard batch (0.11.0, SCL-003) | Process ancestry reads `libproc`/`sysctl` on macOS and `/proc` on Linux (`process_table` keeps one cached `ps` fallback batch at most); `spawned_child_id` resolves once and the guard keeps `OF_CHILD` / `OF_HANDOFF_CHILD` / ancestor / registry / session refusals. Current small-field medians and N=50 read/write numbers are in `docs/performance.md`. `ScopeWrite` keeps git's own config scope resolution. |
| Compact resume (0.11.0, SCL-005) | Default `of resume` text prints the summary plus action rows when more than 10 children are in flight (2,613 B at 50 children, ≤4 KB); `next` / `speak` stay; `--json` keeps full child and verdict detail. |
| Containment boundary (0.11.1, #460) | `write_field_bytes` / `append_field_text` / `dump_bytes` under `.orderfield/` traverse via `dir_fd` + `O_NOFOLLOW` and temp+rename inside the pinned parent directory on POSIX; non-`dir_fd` platforms keep the documented check-only fallback. Leader-key create (`create_private_nofollow`), `CURRENT`/`MANIFEST`/`MATERIALIZED` synced writes (`_write_synced`), WAL generation blobs (`_write_generation_blob`), and hardlink reuse pin the same parents so a symlink swap cannot redirect bytes outside. See `docs/audit/invariants.md` law 5. |
| Case-folded ownership (0.11.1, #459) | `require_owns_paths` dedupes case-folded spellings on Darwin/Windows (Linux keeps both); `ScopeWrite._within` and collect match owned/pinned paths case-folded on case-insensitive hosts while Linux stays case-sensitive. See `docs/audit/invariants.md` law 8. |
| Read-only baseline / `of new` (0.11.1, #464) | `collect` accepts a read-only explorer residual when unchanged tracked, untracked, or ignored generated paths were already dirty at baseline (churn on any still fails `ScopeWrite`); `of new` mid-flight keeps the finisher home and writes one residual. A stale previous-field `plan-baseline.json` no longer invent-holds a new sibling field (SCL-010). |
| Handoff cut notes (0.12.0) | Implementer packets without `--verify-cmd` print advisory `implementer_verify_cmd` at pack (packet still written). A native Codex child with a recorded `of worktree` gets the resolved `.orderfield/SLAVE.md` field-copy path instead of the repo-relative one. `of status --json` `reported_usage` is optional `residual.usage` provenance only. Session budgets/hooks/CI routing live in the harness/repo ([recipe](harness-budget-handoff.md)), not the kernel. |
| `cmd_learn` | Protocol lessons (user cache + field pin) vs field lessons (this ORDER). `--list` without a bound field reads the protocol store (0 open + 2+ closed is not a `--field` refuse). Resume lists both; render injects ≤8 protocol lines; not SPEC |
| `cmd_retain` / `cmd_gc` | Walk every field home; 7-day safe TTL; closed-field ephemeral immediate; tree budget + HITL `--audit` / `--keep-field` / `--archive-field` / `--drop-field`; `gc` is locked; never copies transcripts. `--archive-field` moves a closed home to `.orderfield/archive/<id>/` and keeps `CLOSE.json`. `--drop-field` dies while `CLOSE.json` exists unless `--force --reason`. Orphan packed children (`OrphanPacked`) dump on explicit `gc` with `gc-stamp.json` `orphans[]`; resume auto-gc skips packets |
| `cmd_migrate` | Versioned rewrite of pre-0.4.2 packets/state and protocol writable aliases; does not invent integration hashes or rename `SLAVE.md` |
| `cmd_worktree` | Opt-in detached git worktree helper (`add`/`land`/`remove`/`list`); `remove` refuses work that is not landed without `--force`; honesty surface, not a security guarantee; not a process manager. Spawn does not create a worktree, but it starts the child in the recorded one |
| `cmd_spec` / `cmd_spec_diff` / `cmd_contrast` / `cmd_close` | Binding-requirement ledger (index over SPEC: `origin` + line range), SPEC↔ORDER omissions, public-surface close gate (`VERIFIED_CONTRACT`; pair `--both-sides`; webhook HMAC + replay via `WebhookPair`; timeout / idempotency / health / version via `ContractSurface`). `of contrast --diff` is the `ContrastDiff` narrative of those facts (RESOLVED is not CLOSED). `of close --checklist` is contrast + residual empty (`CloseChecklist`) plus `speak_line` (do not claim shipped unless RESOLVED and residual empty); leaders must quote that `speak` line before claiming shipped (protocol); write path refuses residual MISSING. Living map: checklist → of contrast / of close / residual (Prod§7 `ContractSurface`; Prod§11 `/version` / release header `ContractSurface` + residual `CloseEvidence`; Prod§15 `RunbookPath` in `done_when`; ship `CloseChecklist`). Not a second checklist |
| `cmd_pack` `--owns-path` | Same-wave exclusive product paths; packet workspace union; not a file lock; `SharedWorktree` refuses when a second implementer lacks a recorded worktree (`of pack --force` overrides) |
| `phase_deliver_errors` / verifier evidence | `--force` to deliver still requires SPEC close; verifier `done` needs identifying evidence |
| Retired runtime keys | Removed in 0.9.12 (W7b): `scale_up`, `scale_across`, across caps/counters, token budget, local-budget threshold, inherited depth. `of migrate` strips them from old ORDER/state/packet files |
| `argv_preview` / `redact_text` / `ArgvRedact` | Secrets and escalated approval flags stripped from spawn previews and logs; long `--output-schema` / `--json-schema` / path tokens keep a basename so a deep skill dest (`~/.claude` / `~/.agents` / `~/.cursor`) still names `residual.codex.schema.json` |
| `OutputSchema` | Codex `--output-schema` and agy `--json-schema` reuse `residual.codex.schema.json` (type unions unique; `usage` is `[object,null]`). Codex-null optionals are omit (`CodexNullOmit`). Invalid stdout extract names `$.path`. Claude omit (inline-only; keep stream-json PULSE). Qwen omit (structured_output tool, not residual delivery) |
| `packets_all_stale` / `complete_stale_wave_recoverable` | Fully stale wave: `next-wave` without a report; complete stale wave may still integrate |
| Activity lines (0.12.1) | `of status` / `of resume` print `contract` (`verified/total verified · in flight · unowned`), `evidence` (last spawn/scratch signal age, `SILENT` past `--silence-after`, default 300 s), and `budget` (soonest in-flight packet `budget.seconds` vs spawn clock: elapsed / estimate / left, or past the estimate); additive JSON keys `contract`/`evidence`/`budget` and `requirements.in_flight`; no percent bar, no invented data, no daemon. |
| Audit-repair cut (0.12.2) | #469 review witness refreshes on a real respawn/force-spawn (fresh `attempt_id` + completed `review_start`; bare stamp/recollect/failed/dry-run/no-completed-review never refresh; later-wave same-role packs inherit stale witness paths; review roles not refused by unrelated unowned IDs). #472/HARDEN-001 HostMcp builds a private temp `spawn-home` overlay outside repo/`$HOME` (`tempfile.mkdtemp("of-spawn-home-")`, fallback `/tmp`/`/var/tmp`, lexical `_repo_root`, cleaned by `HostMcp.cleanup`) with fail-closed `_subtree_overlaps` (`max_dirs=4096` / shared `max_entries=20000`, scandir/iteration `OSError` skip, deep/nested symlink chains) while large HOME dirs still link. #473 `of init --force` archives and refreshes the plan baseline. PULSE-001 nested-field spawn milestones land on the active physical scratch PULSE and plain-mode spawn prints readable progress. OPENCODE-001..005 opencode v2 NDJSON `tool`/`cmd` milestones and per-spawn `OPENCODE_CONFIG_CONTENT` V2 `permissions` sensor allowlist (`of` removed from every sensor shell allowlist, `subagent` deny unless `allow_nested`, `_orderfield_trust` replaces inherited rules, refused config `unconfined`). |
| Harness changelog cut (0.12.3) | 30-day official-harness changelog review (claude/codex/grok/agy/qwen/orca) enforced as adapter trust/sensor/resume/stream fixes (F1–F9): Grok `--permission-mode` profiles + `--allow`/`--deny` sensor allowlist, Codex `exec --approve-for-me` write-floor + `--json` warning/hook/subagent parsing, Qwen `auto`→`auto-edit`, agy `--no-server`/conservative no `--mode default`/stale `--conversation` loud nonzero/bundled schema probe, Claude `keep_alive` skip + `is_error` nonzero + account-switch guard, Grok exit-code and Orca cleanup-order notes; `model_enrich` family tokens + `tier_note` fast-variant guard, `agy models` effort suffixes, live 2026-12-22 catalog rows (Claude 5.6 / Codex 6.3), and the agy Orchestrator/swarm boundary (user-side Orchestrator, `/swarm` preview not spawned/supervised). No new verb, schema, or regime. Proof: `tests/test_spawn_trust.py`; `tests/test_stream_json.py`; `tests/test_adapter_resume.py`; `tests/test_output_schema.py`; `tests/test_adapter_hints.py`; `tests/test_model_discovery.py`; `tests/test_packaging.py::ModelCatalogHonesty`. |
| Replay / empty-wave repair (0.12.4) | #476: `DiscoveryReplay._escalated` counts any wave report with `regime == "escalate_up"` for every requirement of that wave even when `reason` names a field residual rather than a requirement id; `wave_transition_blockers` raises `NOT_INTEGRATED` only when the current wave has packets, so `of next-wave` advances an empty unintegrated wave while a wave with packets still requires integrate; after `of patch`, `of resume` / `of resume --json` report CONTINUE instead of ESCALATE and guarded `of next-wave` advances. No new verb, schema, or regime. Proof: `tests/test_replay_policy.py`; `tests/test_kernel_regime.py`; `tests/test_resume_next.py`. |
| Skill surface (0.11.0, SCL-006; 0.13.0 TOKEN-002) | `SKILL.md` is the short protocol; the 1.x contract `references/kernel-1x.md` stays ≤19,000 B target / 20,000 B cap (18,588 B). `references/skill-appendix.md` is a 1,044 B verb index routing `references/leader-card.md` + `references/verbs/{resume,pack,spawn,collect,close,reference}.md`; each verb reads index + one file ≤30,000 B (max 29,366 B route load, close; before 117,666 B single file). `SkillSurface.verb_errors` enforces the budget and routes; `SkillHalfLife` bounds the combined surface (126,695 B = index + leader card + verb files); `LivingMap` / `SkillArtifactProve` scan the combined surface through the single `SkillSurface.APPENDIX_PAGES` order (the installed oracle keeps an identical fallback tuple without `skill_surface.py`); claims honesty scans the index, card, and every verb file. Install payload size is measured by `tests/test_packaging.py` (2,126,368 B / 86 files measured, 2,126,568 B ceiling = +200 B) |
| Token diet (0.13.0, TOKEN-001..004) | Mutating `of spec` prints a compact rev + requirement-count summary by default (`--verbose` restores rows); read-only `of spec` still lists rows. `of contrast --brief` and `of resume --brief` print compact gate/next output; default and `--json` unchanged. The leader read diet is `references/leader-card.md` (1,194 B, ≤2 KB) linked from `SKILL.md` + one verb file, taught in `docs/context-control.md` and the verb docs; never re-read raw `ORDER.json/REQUIREMENTS.json`. `docs/harness-budget-handoff.md` documents the measured Grok `usage.json` / `grok-session-tally` cut recipe (context ≥150 k, 2 compactions, or 10 M input tokens → `of handoff`, fresh session `of resume`) and polling rules. Outside the kernel: `scripts/bench_token_diet.py` runs a blind A/B battery (22,832 → 15,620 stdout bytes, 95 → 32 rows, `after_better: true`, `docs/plans/token-diet-1223/after.md`) and `scripts/session_budget.py` prints the cut verdict + `of handoff`. Proof: `tests/test_token_diet.py`; `tests/test_leader_card.py`; `tests/test_token_tools.py`. |
| Writing standard (1.13.1, STE-001..003) | `docs/design/writing-standard.md` defines the ASD-STE100-aligned rules, scope, machine-contract exemptions, and input-language rule; `docs/glossary.md` holds approved terms and the avoid list; `AGENTS.md` records the standard. `scripts/check_writing.py` lints normative prose and `of` human string literals, runs in `scripts/validate-skill.sh`, and has tests in `tests/test_writing_standard.py`. `of` human text follows the standard; machine output stays unchanged (`docs/plans/ste100-standard/after.md`: 15,620 → 15,610 stdout bytes, `after_better: true`). Proof: `tests/test_writing_standard.py`; `python3 scripts/check_writing.py`; `bash scripts/validate-skill.sh`. |
| First-principles acceleration (1.13.2, ACCEL-001..004) | Lazy CLI dispatch and a fast parser avoid `argparse` on common invocations; command-scoped read caches memoize paths, JSON, manifest checks, immutable blobs, and drift; read-only `of spec` uses the shared verified view without lock or child-forge refusal; macOS/Linux process identity uses `libproc`/`sysctl` or `/proc` with one cached `ps` fallback. Write materialization trusts the verified head, reads one `lstat`/`O_NOFOLLOW` pass, settles orphans early, and starts `git status` and `git config` together. Doctor probes use bounded `Popen` processes with a stat-keyed cache, cached wave packets, and `os.sysconf`. Final medians and the N=50 quick scale gate are in `docs/performance.md`; the single-process CLI boundary is retained. Proof: `tests/test_cli_parser.py::FastParserParity`; `tests/test_kernel_cli.py`; `tests/test_field_wal.py`; `tests/test_hotpath_cuts.py`; `tests/test_field_lock_race.py`; `tests/test_security_run1.py`; `tests/test_properties.py`; `docs/plans/accel-100x/after.md`. |
| Capability docs and skill sync (1.13.3, DOCS-001..003) | Ships the 1.13.2 capability corrections in the tag-pinned surface: read-only `of spec` view boundary, command-scoped read cache, bounded doctor version cache (`~/.cache/orderfield/adapter-versions.json`; 24 h positive, 10 min negative), and `bench_of.py --scale-gate [--quick]`. No kernel behavior change; appendix bound 122,847 B; install payload re-measured in `tests/test_packaging.py`. Proof: `tests/test_field_lock_race.py::MutatingCommandsHonesty`; `tests/test_packaging.py`; `tests/test_skill_half_life.py`; `tests/test_claims_honesty.py`; `python3 docs/audit/check-claims.py`. |
| Direct engine (1.15.0) | `scripts/direct/`: `core.py` keeps `ORDER.md` (the request, verbatim) and the append-only `log.jsonl`, and derives all other state from them, including `REQUIREMENTS.md` for people; `trail.py` reads the records of earlier sessions for `of resume`; `loop.py` runs the reviewers of `of loop`; `run.py` starts one child and runs its check; `harness.py` has the argv and the stream reader of each harness; `hook.py` serves Claude Code and Orca; `migrate.py` moves an open 1.x field to this engine. `scripts/direct/__init__.py` (`owns`) selects this engine or the 1.x kernel from the field on disk. Tests: `tests/test_direct_*.py` |
| Guarantees and supervision (1.14.0) | `scripts/of/supervise.py` (`ChildTree`, `ChildWatch`, `StopRequest`) judges a child by output, scratch writes and process work; `scripts/of/progress.py` and `scripts/of/cli/progress_cmd.py` hold the requirement report, `of progress` and `of stop`. `ChildWorktree` starts every adapter in the recorded worktree. `CloseRecheck` runs proof commands again. Proof: `tests/test_supervision.py`; `tests/test_guarantees.py`; `tests/test_worktree_proof.py`; `tests/test_hint_flags.py`. |
| `install.sh` + `of/SKILL.md` | Skill copies, static `/of` alias, and `of` PATH → installed kernel. One-sitting mortal demo: `docs/demo/mortal-install.sh` + `of doctor` |

## Durability and concurrency boundary (0.4.2)

`MUTATING_COMMANDS` in `scripts/of/field.py` is the lock set: `init`, `new`, `pack`, `unpack`, `collect`, `integrate`, `phase`, `patch`, `next-wave`, `migrate`, `spec`, `checkpoint`, `close`, `gc`. `spec` is inside the lock because it rewrites `ORDER.json` and `REQUIREMENTS.json` (the authority ledger); `checkpoint` because it rewrites `session.json`; `gc` because it walks and may drop field homes (SAT-006; unlinks field artifacts). `of.cli.main` takes one advisory OS file lock for mutating invocations in that set before calling the handler. Read-only `of spec` is a view read: it skips the lock and child-forge refusal, binds the shared verified view, and writes nothing. JSON writes (`dump_json`) fsync a sibling temporary file, atomically replace the destination, then fsync the directory. Mutations that publish more than one field artifact (ORDER, state, session, REQUIREMENTS, packet, prompt, SPEC, phase Markdown, unpack tombstones) additionally stage one generation under `wal/<id>/`, write a MANIFEST (paths+hashes), then flip `wal/CURRENT.json` as the only reader-visible generation. Ordinary CLI readers (`status` / `resume` / `render` / `wave`) recover through CURRENT. A crash before the pointer flip leaves the previous generation; a crash after it is coherent. Landed in [PR #45](https://github.com/pedroknigge/orderfield/pull/45) (WAL-001). Public JSON schemas stay the store. The publisher of those snapshot paths is `field_generation` (`dump_json` / `dump_text` stage into it; `commit_open_generation` finishes an open generation before SystemExit). `scripts/check_agent_lessons.py` rejects every other write of them, and any import of an underscore-private `of.wal` name, outside `scripts/of/wal.py`.

**Causal chain (0.9.0).** Generations are named `<seq:08d>-<rand12>` (12 random hex chars, not a content hash). MANIFEST carries `seq`, `parent`, `parent_manifest_sha256`, `order_sha256`; `CURRENT.json` carries `{generation, seq, manifest_sha256, order_sha256}`. Recovery rolls forward only the single generation whose `parent` is CURRENT, whose `parent_manifest_sha256` matches, whose `seq` is CURRENT+1, whose files hash to the MANIFEST, and whose HMAC verifies (`LeaderKey.verify_candidate`); any other complete generation is quarantined to `wal/orphans/` and never published. No code path orders generations by mtime, so `git clone`, `cp -R` and sync tools cannot roll a field back. A torn CURRENT generation is quarantined (never rmtree'd) and writers refuse (`kind=wal-broken`) — as do a missing `wal/` of a field that committed before, at any ORDER rev, and a CURRENT whose `manifest_sha256` does not match its MANIFEST — until the leader adopts live with `OF_WAL_ADOPT_LIVE=1` (refused under `OF_CHILD`) or `of init --force`. `wal/MATERIALIZED.json` records which generation live files reflect; any process that sees it differ from CURRENT finishes the copy, so a crash after the flip still exits 0. Live snapshot-path files not in CURRENT are quarantined, not inherited. CURRENT is written with `durable_fsync` (`F_FULLFSYNC` on darwin) and is the barrier for the generation; MANIFEST and copied files get plain `fsync`. `FieldWal.drift(root)` lists live paths that differ from CURRENT (shown as `LIVE!=CURRENT`; `of patch --from-current` restores). Spawn and handoff commit their prompts, `session.json`, `SLAVE.md` and `children_spawned` in a locked generation too. A v0.8.34 CURRENT is adopted as the chain head without rollback. Signed heads require the field’s matching key on recovery and on committed reads. For unsigned pre-chain v1 records, the pointer and manifest must agree and the requested file must match its digest. An explicit leader key requires authentication. The chain is tamper-evident and, by default, authenticated: the per-field leader key signs it (HMAC over MANIFEST / CURRENT / CLOSE shipped in `0.9.1`; `0.9.4` v2 also binds the generation file-content digests and fails closed for a chained unsigned head — `scripts/of/wal.py` `LeaderKey`, `tests/test_security_run1.py::WalHmac`). The key file is created with `create_private_nofollow` (lstat from the field home, not from `/`, so a macOS `/var` symlink is not a refusal; `O_NOFOLLOW`, `O_EXCL`, mode `0600`; on POSIX the create pins the enclosing parent through `dir_fd` + `O_NOFOLLOW`, 0.11.1 #460). A symlink at the key path is refused; the create does not truncate the target. The honest remaining limit: in default mode a same-user process can read `.orderfield/wal/.leader_key` (`0600`) and hand-write a correctly chained, correctly signed generation, so that one case is not prevented unless the host sandbox hides the key; moving the key outside the repo, epoch/takeover and `--if-rev` compare-and-swap stay deferred ([roadmap](roadmap.md)).

**Blob reuse (0.10.0).** An unchanged parent blob (same relative path and equal parent-manifest SHA-256) is copied into the new generation with `os.link` instead of rewriting it. `_link_reused_blob` first rejects a symlink component or non-regular file (`lstat`) and re-hashes the source against the digest, then links; any `OSError` (e.g. `EXDEV`, permission, filesystem without hardlinks) falls back to the normal write + fsync path. Causal chain, MANIFEST digests, HMAC signing, recovery, materialize, and prune are unchanged; tests assert shared inodes for unchanged blobs, fresh inodes for changed/new blobs, and byte survival after pruning or removing a parent generation (`tests/test_wal_incremental.py`). Honest limits: hardlinks share one inode, so a same-OS-user process with write access inside `wal/<generation>/` could mutate parent and child bytes through the shared inode; the kernel never mutates generation blobs in place and still verifies hashes and HMAC on recovery, and the standing same-user threat-model limit is unchanged (C-155). Hardlink reuse is same-filesystem byte reuse, not compression, not cross-blob deduplication, and not a security boundary. Measured on this repo: mean 19,266.7 B written/commit baseline (0 linked) → mean 4,225.7 B written/commit after (15,041 B reused/commit, 44 linked file entries over 7 commits); steady checkpoint ~426 B written / ~26,857 B reused (`scripts/bench_of.py`; evidence in `docs/plans/quality-100x/`).

Commands that also write artifacts but are **not** in that set — `spawn`, `handoff`, `learn`, `worktree` — do not enter the CLI lock wrapper. They still use atomic JSON replacement where they write JSON. `spawn` takes `field.lock` to claim `waves/<n>/spawns/<id>.json` (live `dump_bytes`, not WAL), to write the child's pin file, and to commit its snapshot paths (prompt, `session.json`, `children_spawned`) in a WAL generation; `handoff` takes it to write `waves/<n>/claims/<id>.json`. `worktree add`, `land`, and `remove` take the field lock in the handler. Forced removal of an unlanded worktree commits withdrawal of affected verification stamps. `worktree list` can run while a writer holds the lock. The lock serializes cooperating mutations on the ORDER/state core path. It does not prevent a child or editor from modifying files directly, and it does not serialize product-code writes.

## Advisory fields

| Field/surface | Behavior |
|---------------|----------------|
| `budget.seconds` | The leader's estimate, shown by `of status`. It stops nothing. `ChildWatch` judges a child by signs of life; `of spawn --timeout` is the optional hard limit |
| `residual.usage` | Optional harness-reported `{tokens?, model?}`. Provenance, not a budget. Never a token ceiling. `of status --json` copies present values from the live wave into `reported_usage` (rows with `child_id` + reported fields; omitted when none) |
| `residual.denied_actions` | Optional agy-reported refused tools under conservative trust. Provenance, not approval. Omit when the harness did not report any. Codex `--output-schema` omits the key (not a Codex output field) |
| `residual.session_id` | Optional harness-reported session id. `AdapterResume` emits `--resume ID` (claude/cursor) only when this key is already nonempty. Cold residual is a fresh spawn. Never invent. Never `--continue`. Not `ORDER.origin.session_id`. Codex `--output-schema` omits the key |
| `ModelCatalog` | Advisory `docs/model-catalog.md` + `.json`. Skill consults before cheap/frontier or mix. Not a router. Not a token budget |
| `caps.max_depth` | Permission check for `--allow-nested`; inherited depth is not tracked |

No new telemetry. `of migrate` drops the retired W7b keys from older artifacts. `workspace.writable_by_slaves` and `.orderfield/SLAVE.md` are frozen protocol keys (`of migrate` maps writable aliases onto the protocol key).

## Reversible field (0.3.0+)

| Move | Command |
|------|---------|
| Undo a pack that never reported | `of unpack --child-id <id>` |
| Collect despite stragglers | `of collect` prints `MISSING…`, exit 2; `of integrate --partial` |
| Reopen closure | `of patch --reopen` (or new `--mission` / `--done-when-mission`) |
| Drop a constraint | `of patch --constraints-rm <exact\|unique substring\|1-based index>` |

Detail: [references/principles.md](../references/principles.md), [references/adapters.md](../references/adapters.md). Ops: [troubleshooting.md](troubleshooting.md), [performance.md](performance.md). Audit: [docs/audit/claims-matrix.md](audit/claims-matrix.md).
