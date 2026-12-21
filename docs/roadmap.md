# Roadmap

The current line is 0.12.1. This cut adds the `contract` / `evidence` / `budget` activity lines (and additive JSON keys) to `of status` and `of resume`, with `--silence-after` and `requirements.in_flight`. The 0.12.0 line added the implementer `--verify-cmd` advisory, the resolved field-contract path for native Codex children in recorded worktrees, `reported_usage` provenance in `of status --json`, and the harness session-budget → handoff recipe. The 0.11.1 line closed the #464/#459/#460 audit gaps; the 0.11.0 line remains: one authenticated WAL snapshot per command makes `of resume` / `of status` / `of doctor` O(1) reads at 50 children (0.087 s / 0.093 s / 0.136 s vs 1.14 s / 2.18 s / 0.79 s), `scripts/bench_of.py --scale-gate` enforces the N=50 thresholds, the child-forge guard resolves ancestry in one cached batch (mutating verbs ≤0.12 s), `scripts/run_tests.py` runs safe CLI tests in-process and finishes the full suite in ≤60 s, `of resume` stays compact at 50 children (2,613 B, `--json` keeps detail), and the skill appendix is split by verb (≤30 KB each). Deferred work is still deferred.

This page keeps the current line, deferred work, and the protocol decisions. Shipped lines before 0.9.21 live in [roadmap-history.md](roadmap-history.md). Not a second regime.

`RUNTIME_OWNERSHIP` lives in `scripts/of/regime.py`. Test C is harness QA, not kernel CI.

A cut, a resume, a different model — the deferred work is still deferred. The results do not have to change.

> Hub: [AGENTS.md](../AGENTS.md) · Current architecture: [architecture.md](architecture.md) · Release history: [CHANGELOG.md](../CHANGELOG.md) · [Roadmap history](roadmap-history.md)

**Status:** Shipped · **Current release line:** `0.12.1`

Orderfield remains a portable contract kernel: the harness owns processes, while ORDER, packets, residuals, validation, and regime decisions remain disk-backed and harness-neutral. The 0.5.0 operational contract preserves that boundary; runtime accounting stays reserved.

## Deferred work (canonical)

Not shipped. Each item needs a product decision before code. Do not claim any of it in SKILL / README.

- **W9 — leader authority (external key / epoch takeover).** `.orderfield/wal/.leader_key` (`0600`) and `OF_LEADER_KEY` HMAC-SHA256 signing over WAL `MANIFEST.json`, `CURRENT.json`, `CLOSE.json`, and kernel-attested receipts shipped in `0.9.1` along with `OF_HANDOFF_CHILD` refusal; moving the default key outside the repo (`~/.config/orderfield/keys/<order_id>`), `.orderfield/LEADER.json {holder_harness, session, epoch}`, `of patch --takeover`, and `--if-rev` compare-and-swap stay deferred. Honest limit even after external keys: a child running as the same OS user can read the key unless the host sandbox hides it.
- **W7b — deletions.** DONE in 0.9.12: `AdapterBalance`, `EfficiencySignal`, `UpdateAsk`; `contest.py` / `contend_cmd.py`; `scale_across` / `scale_up`, the across caps and counters, `budget.tokens`, `local_budget_pct`, and inherited depth, with an `of migrate` step. Deferred (moves, not deletions): `Plan*` extraction from `regime.py`; `host_ram.py` / `model_catalog.py` / `model_discovery.py` behind `doctor --advice`. Decision: `learn` and `issue` stay in the runtime.
- **`OF_FIELD_STRICT` default-on.** Today strict field binding is opt-in (`OF_FIELD_STRICT=1`); default-on would make every mutation in a multi-field tree name its field.
- **`eval_cmd` out of the runtime.** The 60 recovery eval fixture builders (~80 KB) moved out of `scripts/of/` into `scripts/eval_fixtures.py` in `0.9.1` so they do not bloat the installed skill surface; moving the remaining CLI runner to `tests/` or `tools/` stays optional.

## 0.12.1 — activity lines

- **Contract checklist:** `of status` / `of resume` print `contract N/M verified · X in flight · Y unowned` (plus `failed` when >0; `0/0 verified — no binding requirements` when none) from `verified_contract` and active requirements; a count of checkpoints, never a percent bar. `of status --json` adds `requirements.in_flight` and top-level `contract`. Proof: `tests/test_kernel_field.py::ActivityReportHonesty`.
- **Evidence age + SILENT warning:** `evidence last evidence <age> ago · silent past <threshold>` from the freshest spawn/scratch signal across flying children; past the threshold (default 300 s, `--silence-after SECONDS`) it prints `SILENT past <threshold> — quote the last PULSE line or of pulse --watch`. No signal omits the line; the kernel never invents activity. Proof: `tests/test_kernel_field.py::ActivityReportHonesty`.
- **Budget line:** `budget <used> used of <total> · <left> left` (or `over budget`) for the soonest in-flight packet `budget.seconds` against the spawn clock; `soonest <child_id>:` prefix when several fly; omitted when no spawned packet. A deadline signal, not paid usage or a kill. Top-level `budget`/`evidence` on `status --json` and `resume --json` (and status/resume events). Proof: `tests/test_kernel_field.py::ActivityReportHonesty`; `tests/test_hotpath_cuts.py::HotPathCutTests`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/claims at 0.12.1; install payload re-measured in `tests/test_packaging.py`.
- **Proof:** `python3 scripts/run_tests.py`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`.

## 0.12.0 — handoff cut and provenance

- **Implementer verify note:** `of pack --role implementer` without `--verify-cmd` emits an advisory `implementer_verify_cmd` note (plain `of: note —`; JSON warning kind); the packet is still written. A supplied `--verify-cmd` stays silent. Proof: `tests/test_kernel_pack.py::ImplementerVerifyCmdNote`.
- **Recorded-worktree contract path:** a native Codex spawn with a recorded `of worktree` renders the resolved field `.orderfield/SLAVE.md` path in its prompt (the field home is granted with `--add-dir`); pack/handoff prompts stay repo-relative. Proof: `tests/test_spawn_trust.py::CodexRecordedWorktree`.
- **`reported_usage` provenance:** `of status --json` copies optional harness-reported `residual.usage` (`tokens?`, `model?`) from live-wave residuals as `reported_usage` (rows carry `child_id` plus reported fields; omitted when none). Provenance only — not a budget, score, or ledger. Proof: `tests/test_kernel_field.py::StatusReportJson`.
- **Harness budget recipe:** [docs/harness-budget-handoff.md](harness-budget-handoff.md) documents the harness session-budget hook → `of handoff` / `of resume` cut, CI event routing, and Stop/goal circuit breakers; budgets, hooks, and process supervision stay outside the kernel.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/claims at 0.12.0; install payload re-measured in `tests/test_packaging.py`.
- **Proof:** `python3 scripts/run_tests.py`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`.

## 0.11.1 — audit closure for #464/#459/#460

- **#464 dirty-baseline collect:** `collect` accepts a read-only explorer residual when the worktree held unchanged tracked, untracked, or ignored generated paths at baseline; churn on any of those still fails `rule=ScopeWrite`; `of new` mid-flight keeps the finisher home with one residual. Proof: `tests/test_kernel_field.py::ReadOnlyExplorerDirtyBaseline`; `tests/test_kernel_new.py::NewMidFlightFinisher`.
- **#459 case-folded owns-path enforcement:** `require_owns_paths` dedupes case-folded spellings on case-insensitive hosts (Linux keeps both); `ScopeWrite._within` and collect match owned and pinned-contract paths case-folded on Darwin/Windows while Linux stays case-sensitive. Proof: `tests/test_kernel_pack.py::CaseFoldOwnsPathCollision`; `tests/test_reaudit_gaps.py::CaseFoldCollectMatching`.
- **#460 dir_fd pinned field writes:** leader-key create (`create_private_nofollow`), synced `CURRENT`/`MANIFEST`/`MATERIALIZED` writes (`_write_synced`), WAL generation blobs (`_write_generation_blob`), and hardlink reuse traverse via `dir_fd` + `O_NOFOLLOW` pinned parents on POSIX so a symlink swap cannot redirect bytes outside; non-`dir_fd` platforms keep the documented check-only fallback. Proof: `tests/test_hotpath_cuts.py::HotPathCutTests`; `tests/test_security_run1.py::NoFollowWrites`; `tests/test_properties.py::PathContainmentProperties`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/alias/PUBLISH/docs/claims at 0.11.1; `bash scripts/validate-skill.sh`, `python3 scripts/run_tests.py`, `python3 docs/audit/check-claims.py`, `python3 scripts/check_packaging_bump.py` green; install payload measured in `tests/test_packaging.py` (≤ measured + 200 B). Tag/release publication is the leader's step.

## 0.11.0 — scale 100x cuts (SCL-001..SCL-011)

- **O(1) reads per command (SCL-001):** one authenticated WAL snapshot (`CURRENT` + MANIFEST + verified bytes) cached per invocation and invalidated on write/commit; `newest_mtime` spawns no `git ls-files` per child; `packed_children`, verdicts, `load_packet`, and `require_packet_artifact_paths` read once; `of doctor` verifies in one pass. 50 children: `resume` 1.14–1.17 s → 0.087 s, `status` 2.18–2.71 s → 0.093 s, `doctor` 0.79–1.01 s → 0.136 s, `pulse` 0.15–0.18 s → 0.063 s median (`docs/plans/scale-100x/after.md`). Proof: `tests/test_hotpath_cuts.py::HotPathCutTests`; `tests/test_read_path_total.py`; WAL/HMAC tests.
- **N=50 scale gate (SCL-002):** `python3 scripts/bench_of.py --scale-gate --json` measures 50 packed children and exits 1 above `resume`/`status`/`pulse` 0.20 s or `doctor` 0.25 s; `--quick` keeps 50 packs with 2 runs; documented in `docs/performance.md`. Proof: `tests/test_bench_scale.py`; gate run exit 0.
- **One child-forge ancestry batch (SCL-003):** cached process table per invocation, at most one `spawned_child_id` per verb, refusals preserved (`OF_CHILD` / `OF_HANDOFF_CHILD` / ancestor / registry / session). Small-field medians: `init` 0.092 s, `spec --add` 0.082 s, `pack` 0.085 s, `patch` 0.079 s, `collect` 0.086 s, `integrate` 0.093 s, `close --checklist` 0.069 s, `close` 0.070 s (all ≤0.12 s). Proof: `tests/test_kernel_cli.py::ChildForgeBatchAndCache`; `tests/test_security_run1.py::ScopeWriteConfigSemantics`.
- **Fast test runner (SCL-004):** safe in-process CLI tests with isolated cwd/env/stdout/stderr; real subprocesses stay for signals, locks, argv0, timeouts, quickstart. Full suite 266.9 s baseline → ≤60 s, `--fast` green. Proof: `tests/test_fast_runner.py`; `python3 scripts/run_tests.py`.
- **Compact resume (SCL-005):** default text summary + action rows above 10 in-flight children (2,613 B at 50 vs 20,651 B baseline, ≤4 KB), `next`/`speak` kept, `--json` full detail. Proof: `tests/test_hotpath_cuts.py::HotPathCutTests`.
- **Verb-split skill appendix (SCL-006):** the 117,666 B single `references/skill-appendix.md` is now a 1,028 B index plus `references/verbs/{resume,pack,spawn,collect,close,reference}.md`. Each verb reads index + one file ≤30,000 B (max 28,711 B for close). `SkillSurface.verb_errors` enforces the budget and routes; `SKILL.md` stays 18,948 B under the 19,000 B target / 20,000 B cap; the half-life fixture bounds the combined surface (117,798 B); `LivingMap` and `SkillArtifactProve` read the combined surface from the single `SkillSurface.APPENDIX_PAGES` order (`SkillArtifactProve` keeps an identical fallback tuple so installed dests without `skill_surface.py` still import); claims honesty scans the index and every verb file. Proof: `tests/test_skill_half_life.py`; `tests/test_claims_honesty.py`; `scripts/skill_surface.py`; `python3 scripts/living_map.py`.
- **Correctness fixes (SCL-007..SCL-010):** #464 read-only explorer residuals with an unchanged dirty baseline collect (dirty churn fails `ScopeWrite`) and `of new` mid-flight keeps the finisher home with one residual; #459 case-folded owns-path collisions fail closed on case-insensitive hosts; #460 POSIX `.orderfield/` writes use `dir_fd` + `O_NOFOLLOW` pinned-dir temp+rename (check-only fallback elsewhere); a stale previous-field `plan-baseline.json` no longer invent-holds `of new`. Proof: `ReadOnlyExplorerDirtyBaseline`; `NewMidFlightFinisher`; `CaseFoldOwnsPathCollision`; `HotPathCutTests.test_write_field_bytes_pins_dir_fd_across_symlink_swap`; `NewFieldPlanBaseline`.
- **Release lockstep (SCL-011):** VERSION/CHANGELOG/README/SKILL/alias/PUBLISH/docs/claims at 0.11.0; `bash scripts/validate-skill.sh`, `python3 scripts/run_tests.py`, `python3 docs/audit/check-claims.py`, `python3 scripts/check_packaging_bump.py` green; install payload measured in `tests/test_packaging.py` (≤ measured + 200 B). Tag/release publication is the leader's step.

## 0.10.0 — 100x quality cuts

- **Local-first doctor (CUT-001):** no `gh`, repo metrics, or network by default; `--online` adds the repo revert/rewrite/PR block. Local path ~0.1–0.25 s warm (target <0.5 s).
- **Pulse without repo walk (CUT-002) + bounded wait (CUT-003):** verdicts use spawn metadata and scratch only; `--wait [--timeout N]` (default 60 s) exits 0 idle/settled, 2 timeout while in flight; not a daemon.
- **Progress events + notify hook (CUT-004, CUT-005):** `spawn_progress` JSON on stderr during `of spawn --json` / `OF_JSON=1`; opt-in `OF_NOTIFY_CMD` gets one bounded redacted JSON event on stdin after spawn settle / successful collect / successful close (`shlex.split`, no shell, 5 s timeout, best-effort warning, never under `OF_CHILD` / `OF_HANDOFF_CHILD`).
- **CLI help (CUT-007):** `of --help` groups verbs by lifecycle (start/plan, run/wave, close/verify, admin); an unknown verb suggests the closest verb and `next: of <verb> --help`.
- **WAL blob reuse (CUT-006):** unchanged parent blobs hardlink via `os.link` after a regular non-symlink file check and matching manifest digest; write + fsync fallback. Mean written/commit 19,266.7 B → 4,225.7 B (15,041 B reused, 44 linked entries over 7 commits); steady checkpoint ~426 B written / ~26,857 B reused. Causal chain, HMAC, recovery, materialize, prune unchanged; inode-sharing limit documented in [audit/invariants.md](audit/invariants.md) and [architecture.md](architecture.md).
- **Fast tier (CUT-008):** `scripts/run_tests.py --fast` runs 8 modules (55 tests, ~3.1 s); full/default unchanged.
- **Closed-field hygiene (CUT-009):** `of doctor` / `of fields` report closed unarchived fields with `next: of gc --archive-field <id>` (informational, no move/delete).
- **Tools outside the kernel (CUT-011, CUT-012):** `scripts/bench_of.py` before/after harness (`--json`, `--quick`, `--label`, `--repo`, `--with-repo`, `--with-fast-tier`, `--runs 50 --packs 50`); `scripts/of_dashboard.py` read-only single-file HTML (inline CSS, no JS, escaped) from `of fields --json` + `of status --json`.
- **Release lockstep (CUT-010, CUT-013):** VERSION/CHANGELOG/README/SKILL/docs/claims-matrix 0.10.0; existing pulse/doctor tests updated for the new defaults.
- No new regime; `RUNTIME_OWNERSHIP` stays reserved. Proof: `tests/test_hotpath_cuts.py`, `tests/test_notify_cuts.py`, `tests/test_tools_cuts.py`, `tests/test_wal_incremental.py`; `scripts/validate-skill.sh`; `docs/audit/check-claims.py`.

## 0.9.21 — nine cuts

- `of eval --kernel` resolves the 117-name manifest (416 tests) without re-running the split modules; the 61 fixtures run with `--jobs` and a step timeout. Local eval 754 s → 10 s.
- `PUBLISH.md` uses `scripts/run_tests.py` (6.15 min) instead of serial discovery (58.8 min).
- 0.9.0 and earlier CHANGELOG and pre-0.9.21 roadmap lines are archived; the working pages keep the current line.
- `of doctor` repo metrics run concurrently and cache by HEAD (5.74 s → 3.25 s cold, 0.82 s warm).
- `scripts/set_version.py`, `tests/_fixtures.py`, the pack/spec/spawn preflight splits, and `install.sh --link`.
- The ninth audit item, local `.orderfield` GC, refused `wal-broken` and stayed an operator decision; no tracked change.
- No contract change.

## Grok Bot contrast (protocol pick; not a bot org)

Grok Bot is an engineering org of persistent domain bots that manage cloud agents, share Notion, auto-merge, and poll P0 every 5 minutes. Orderfield is a disk-backed contract kernel. The two are not the same product. Managing 200 cloud agents is `RUNTIME_OWNERSHIP` in `scripts/of/regime.py` — reserved, not this path.

An external reader should use this table plus [external-brief.md](external-brief.md). The pick is protocol, not a clone.

| Grok Bot pattern | Orderfield surface | Reserved kernel |
|---|---|---|
| Domain-owned persistent bots | `of pack --owns-path` / `--owns-requirement`; explorer/implementer/adversary/verifier/synthesizer | not a bot org chart |
| Leader manages coding agents | pack + `of spawn` / `of handoff`; residual `result_ref`; `of contrast` | no process supervisor, PIDs, cancellation, child supervision, `scale_up` |
| Complete feedback loop (screenshots) | SPEC + `done_when` + VERIFIED_CONTRACT; slogan evidence forbidden | no screenshot runtime |
| Shared Notion DB every 30 min | `of pulse`, `of resume` roster, `ORDER.backlog` | no Notion, no 30-min kernel poll |
| Ops bot (Jenny) | `of learn --protocol` after a real miss | no ops-bot regime |
| Nightly audits | `of new --mission` if asked | no 3 a.m. supervisor |
| P0 transcript every 5 min | tighter `--stale-min` / `budget.seconds` on a named packet | no 5-minute kernel loop |
| Auto-merge if confident | `of contrast` then human; merge stays GitHub | no `of merge` |

**Stay-on-the-run** is the chosen loop. Pulse `STALE` means the packet is still the work: `of handoff` or `of spawn` on that same packet this turn. Do not unpack by default. Do not pack a sibling. Do not wait forever. `of pulse --watch` exits when idle (prints next; do not sleep); it is not a daemon and not a 5-minute kernel poll. A truly dead child is an explicit `of unpack`. The kernel never kills or auto-merges.

**Pick:** stay-on-the-run + written contrast. Pulse `STALE` → continue the same packet this turn (`of handoff` / `of spawn`); do not unpack by default; do not wait forever; not a daemon. No bot org, no Notion, no cloud-agent manager, no auto-merge command, no process supervisor. `RUNTIME_OWNERSHIP` stays reserved. 0.7.5 shipped the written contrast and the invariant evals that prove silent rewrite and slogan-close die. 0.7.6 adds the threat-model section and pack-exclusivity evals. 0.7.7 adds atomic close, ACTIVE, and done_when lint. 0.7.8 is the published-voice packaging line. 0.7.9 adds abandoned-field honesty and multi-harness residual proof. 0.7.10 adds close/nested honesty guides and doctor skill VERSION skew. 0.7.11 keeps the Codex schema basename visible on a deep skill root. 0.7.12 is durable multi-day resume from disk. 0.7.13 is sibling-field roster UX (ACTIVE marker, packed-age, epic vs patch choose). 0.7.14 is checkpoint handoff stay-on-run (resume says HANDOFF for STALE children; checkpoint captures pulse verdicts). 0.7.15 is `budget.seconds` honesty (packet wall-clock; spawn `--timeout` must match or omit). 0.7.16 is mid-flight amend evals (`of spec --amend` + `of patch`; next packet carries the dated amend). 0.7.17 is the wave-report quality gate (structured residual, not a chat dump). 0.7.18 is packet sizing lint (whole-phase slogans die; length ≥800 stays advisory). 0.7.19 is the threshold stop-spawn loop (field residual forbids pack/spawn until patch+next-wave). 0.7.20 is resume after process death (live wave from disk; no re-init theater). 0.7.21 is stronger generic done_when lint (punctuation/platitude + empty theater close). 0.7.22 is the in-flight packed-age watchdog (status/resume name packs older than 7d; not a daemon). 0.7.23 is the contrast report renderer (one-pager + machine JSON from one document). 0.7.24 is `of wave list` / `of wave show` (live wave marked; not a second ledger). 0.7.25 is `of doctor` one-pass skew (ACTIVE + version + stale packs). 0.7.26 is orphan packed-child cleanup (explicit `of gc` with stamp proof; resume auto-gc skips packets). 0.7.27 is root stub vs nested fields (refuse `--field` / `of migrate` archive). 0.7.28 is `of status --json` (live-wave dashboard document). 0.7.29 is the 3-wave residual-loop eval corpus (mid-flight amend lands on later packets). 0.7.30 is nested field lifecycle (`of new --parent` / close returns ACTIVE). 0.7.31 is the mid-epic handoff packet (`of handoff` without `--packet`; child `--packet` stays). 0.7.32 is closed-field archive (`of gc --archive-field`; drop cannot wipe `CLOSE.json`). 0.7.33 is live in-flight visibility (`running` while residual MISSING; harness chrome is not the field). 0.7.34 is `of pack --explain` (dry-run slice sizing; no write). 0.7.35 is the long-task residual-theater threat-model addendum (slice done ≠ SPEC close; dump/slogan die; close is proof). 0.7.36 is the long-mission operator walk (epic → waves → amend → close is proof; existing verbs). Not a bot-org release.

## History

Shipped lines before 0.9.21: [roadmap-history.md](roadmap-history.md). The full release log is in [CHANGELOG.md](../CHANGELOG.md).
