# Changelog

History is slow. The product is not allowed to invent a past.

This log matches `VERSION`. The first `## X.Y.Z` heading is the current line. `## Unreleased` above it is not a cut. Bullets stay code-backed.

Do not rewrite shipped notes to excuse a new regime.

A cut, a resume, a different model — the line you tagged is still the line. The results do not have to change.

## 0.9.20

This cut is an executable-invariant audit. It lands one proven algorithmic
win and the properties the example suite could not state.

- **Redaction closure (3 real leaks fixed).** `Authorization: Basic <base64>`,
  `AWS_SECRET_ACCESS_KEY=…`, and passwords in connection URLs
  (`mysql://root:hunter2@localhost`) survived `redact_text`/`argv_preview`.
  The rules now cover Basic/Digest/NTLM, provider secret assignments, and URL
  userinfo, and stay idempotent. Pinned in `tests/test_redaction.py` and the
  generated property cases.
- **`_apply_hunks` is O(lines log hunks).** Equal hunk boundaries fold into a
  prefix sum and each surviving line locates its shift with `bisect_left`.
  A differential property (`tests/test_properties.py`) proves the rewritten
  count, added count, and mapped origins identical to the old scan; the local
  90-day `rewrite_rate` drops 0.79 s → 0.54 s.
- **One bounded-message owner, not two.** `of.cli.wave._bounded_message` was a
  byte-identical copy of `of.field.bounded_warning_message`; wave now imports the
  owner and its test calls the same function. The install cap ratchets down by
  the measured 509 bytes.
- **Two timing tests are deterministic.** `QuotaExhaustedHold` used a Python
  stub under a 1 s budget; on a loaded runner the interpreter start raced the
  timeout and the test saw plain `timeout`, not `quota_exhausted`. A shell stub
  plus a 3 s budget passes 10/10 under 10-way parallel load.
  `test_timeout_kills_the_whole_process_group` now uses a 5 s packet budget so
  shell startup cannot race the pidfile write (6/6 under parallel load).
- **`test_review_fixes` isolates the spawn registry.** It now sets
  `OF_SPAWN_REGISTRY` inside the test field. The real `~/.cache` registry is
  shared by parallel test processes; a stale pid for the same `child_id`
  could make `--force-spawn` refuse at random. 10/10 under 10-way parallel
  load.
- **`tests/test_properties.py`** states the laws the example suite cannot:
  redaction closure, argv secret closure, owns-path algebra, the phase machine
  (exhaustive), the close checklist conjunction (exhaustive), child-forge
  refusal over every mutating verb, path containment, WAL chain causality,
  append-only head bytes, and one-bit tamper refusal.
- **`docs/audit/invariants.md`** indexes 20 laws with their proof, test, or
  protocol status, the 3 fixed counterexamples, and 2 open ones (case-folded
  path collisions; the check/write TOCTOU under `.orderfield/`). No 50% code
  deletion is claimed: there are no dead definitions, no duplicate bodies, and
  every script is referenced; the safe inventory is evidence artifacts.
- **Proof:** `python3 -m unittest tests.test_properties tests.test_redaction
  tests.test_repo_metrics -v`; `OF_FUZZ_SEED=7,13,42,99 OF_FUZZ_STEPS=120`
  on `tests.test_field_model.FieldModelFuzz`; the full runner (1,880 tests,
  84 modules, green). The formerly flaky quota timeout now passes 10/10 under
  10-way parallel load; the process-group test passes 6/6 under parallel load.
- Packaging: VERSION `0.9.20`; `SKILL.md` + `of/SKILL.md`; `install.sh`
  (`DEFAULT_VERSION="0.9.20"`); `README.md`; `docs/architecture.md`;
  `docs/features/adapters/README.md`; `docs/features/kernel/README.md`;
  `docs/roadmap.md`; `docs/audit/claims-matrix.md`; `docs/audit/invariants.md`.

## 0.9.19

The last three open findings from the arkgate dogfood (#455 F2/F4/F8), each reproduced with a live probe first.

- **F2 — the mid-flight stale note lied; signal deaths are now named.** Probed: `of patch --notes` mid-flight was allowed (notes live outside `order_bind_digest`, so nothing stales — by design) but still printed "this bumps ORDER.rev and stales 1 packet(s)"; a bind-changing patch (`--done-when`) mid-flight was refused (`patch_rev_stale_flying`) — the refusal works. The note now counts only packets the patch actually stales (`PacketRevStale.would_stale`, identity comparison), so a notes patch prints no stale note. And a child that dies by signal (negative returncode or 128+n, e.g. the reported exit 143) is annotated honestly: `meta.signal` + a speak line saying the kernel never signals children and the launching terminal/session likely killed it, with the re-run continuation. The kernel still has no SIGTERM path to children.
- **F4 — harness skill sync no longer looks like a child write.** ScopeWrite snapshots skip the host/agent skill homes inside the repo (`.agents/skills/`, `.claude/skills/`, `.codex/skills/`, `.cursor/skills/`, `.gemini/skills/`, `.gemini/config/skills/`, `.grok/skills/`, `.qwen/skills/`, `.opencode/skills/`, `.orca/skills/`): the skills CLI rewrites them during a child's window and randomly INVALIDed healthy children. Product paths still gate normally; `--revert-out-of-scope` stays for real noise.
- **F8 — externally pruned worktrees are escapable.** `of worktree list` marks a record whose path is gone `stale (path gone; remove --prune-record)`; `of worktree remove --child-id <id>` names the flag when the path is gone, and `--prune-record` drops only the ledger record (never files).
- **Proof:** probes (`patch --notes` mid-flight allowed + 0-stale note; `--done-when` mid-flight refused); `tests/test_kernel_field.py` (`Dogfood455LoopFixes`: would-stale count, signal annotation via a self-SIGTERM child, harness-sync snapshot filter; `WorktreeHelper.test_externally_pruned_worktree_record_needs_prune_record`); full `scripts/run_tests.py`; `docs/audit/check-claims.py`; `scripts/validate-skill.sh`.

## 0.9.18

Dogfood #455 loop fixes, verified against the live arkgate field home (archived `ord_9786285d`, WAL generation rev 20) and its kernel-verify receipts. Three defects reproduced deterministically, then fixed.

- **F1 — the close checklist now carries the review witness (#455).** Reproduced: `of close --checklist` printed `ok:true`, `next: of close`, while `of close` refused with `review-undecided: ... stale` (exit 3) and the contrast next still said "done belongs to the slice; closed belongs to the SPEC (of close)" — a loop with no legal continuation. Now the checklist's `ok` includes `ReviewWitness.undecided`, the stale children are named in `next` with the legal path (re-run each packet — it continues its session — then collect, then close), and the stale case keeps the `review-undecided` exit contract in the checklist too. Verified on the real field: `ok:false`, next names `adversary_9c506f verifier_286cc5`, exit 3. A stale witness is now refreshed only by a NEW spawn attempt whose launch snapshot proves the bytes moved (`_new_attempt` + `_rec_stale`); bare recollect/stamp still keeps it (anti-laundering, existing gate green).
- **F3 — verify commands compose with the shell (#455).** Reproduced from the receipt: `kernel-verify-4.receipt.json` recorded `exit:1` with output `find: |: unknown primary or operator` — `--verify-cmd` was shlex-split with no shell, so `|` reached `find` as a literal argument. `KernelVerify.wants_shell` now scans unquoted shell grammar (pipes, lists, redirects, substitutions; quoted `-c '…'` code stays data) and composed commands run through `/bin/sh -c` with `argv0=/bin/sh` attested and `shell: true` recorded; plain commands keep the hardened direct-argv path (#424 shim protection intact).
- **F7 — root-stub migrate hint names only real fields (#455).** Reproduced shape from the field: `fields/ord_09f0e43f/` with no `ORDER.json` made the hint name an id `of migrate --field` refuses. `RootStub.migrate_hint` now skips partial homes (no ORDER) and prefers an open field.
- **Proof:** real-field replay (`/tmp` copy of WAL gen 126, rev 20): checklist `ok:false` + next names the stale children + exit 3 matching `of close`; `tests/test_review_witness.py` (checklist next + new-attempt refresh), `tests/test_kernel_verify_argv0.py` (composed command via attested `/bin/sh`, plain stays direct), `tests/test_kernel_fields.py` (partial home skipped), `docs/audit/check-claims.py`, `scripts/validate-skill.sh`, full `scripts/run_tests.py`. F2 remains open (kernel has no SIGTERM path; field artifacts requested) and is now escapable via the 0.9.17 session resume on the stale review packets.

## 0.9.17

Timeout keeps the session. Live probes against the installed CLIs (claude 2.1.332, codex 0.172.0, cursor 2026.11.22, grok 1.0.94, opencode 2.4.2) found every headless stream carrying a session id from its first events, so a `budget.seconds` expiry no longer discards the child's work.

- **Timeout harvest.** On expiry the runner scans the captured stdout for the child's session id (`session_id` claude/cursor, `sessionID` opencode, `sessionId` grok, `thread_id` codex — one probe each, tiny prompt) and stamps `session_id` + `session_adapter` into the spawn record (`waves/<n>/spawns/<child>.json`) when the residual did not land. The kill itself is unchanged (SIGKILL group, honest `outcome=timeout`); what changes is that nothing mints a session the kernel then throws away.
- **Resume wiring.** `AdapterResume.argv_flags` now emits documented resume tokens for codex (`exec resume <id>` spliced after `exec` — subcommand shape per its help), grok/qwen (`--resume`), agy (`--conversation`), opencode (`--session`, probe-verified headless continuation); claude/cursor keep their existing `--resume`. Sources in order: `residual.session_id`, then the prior spawn record of the same child when the SAME adapter minted it (the timeout harvest). Cross-adapter mint refuses; fake ids (`-1`/`0`) refuse; never `--continue`. orca/generic stay omitted.
- **Ceiling stays.** This is continuation, not ceiling removal: a hung child still cannot block the wave forever. `timeout_fail_message` names the continuation path ("re-running the same packet continues that session instead of starting over").
- **Dead-surface deletion (minimization pass).** `SensorTrust.SUPPORTED` and `AdapterResume.require` had zero runtime callers (AST sweep + caller grep; the `eval_setup_recovery_*` "zero-use" shapes are dynamic dispatch and stay). Removed with the three tests that exercised only the dead helper (`test_require_dies_on_cold_residual`, `test_require_error_names_session_id`, `test_require_returns_real_id` — removal logged here); the gate behaviors they guarded (cold residual refuses / never invent) stay proven by the `argv_flags` tests. Install cap ratcheted down (1,723,042 → 1,722,653B measured). Considered and rejected: dropping the `~/.opencode/skills` v1 dest (functional for v1 users — not verified dead), cutting claims-gated docs (claims-matrix/appendix are the honesty gates, not slop), structural splits of `field.py`/`pack.py`/`regime.py` (`NoGodSplitFiles` deferral needs a product decision).
- **Dogfood review (#450, #455).** F6 fixed: `plan_fidelity` no longer treats the post-pin Large-init SourcesList (`docs/plans/<owner>/sources.md`, #391 design) as invented drift — exempt by basename, real plan MDs stay guarded (`test_sources_list_after_pin_is_not_invent`). F5 (worktree model pin → free fall) addressed by 0.9.16 (`-m` passthrough + `OPENCODE_DISABLE_FREE_MODELS=1`; no dotfile copying needed). F7 (root-stub hint names a refused id) was fixed in v0.8.31 (`RootStub.migrate_hint` names a live home) — a 0.9.15 copy reproducing it is a stale install (`of doctor` skew check). F2 (patch mid-flight) is refused since v0.8.20 (`PacketRevStale.refuse_patch`, unconditional in `of patch`) and no kernel path sends SIGTERM to children — open pending the field's spawn metas + exact patch argv. F1/F3/F4/F8 stay open with named next: close-convergence repro from the field home, verify-receipt race in fresh worktrees, harness auto-sync untracked surfaces in ScopeWrite, `worktree remove --prune-record`. #450 (E2E live-roster dependency) was already fixed in v0.9.14 (`a62068b`, `OF_FIELD` pin) — closed with evidence.
- **Proof:** live probes (opencode `run --session <id>` continuation exit 0; stream event shapes captured per adapter); `tests/test_adapter_resume.py` (17 tests: per-adapter shapes, prior-record rules, E2E `test_timeout_session_is_kept_and_respawn_resumes` — 5s budget kill → meta stamped → dry-run re-spawn emits `--resume`); `scripts/check_dead_defs.py` + `scripts/check_unused_imports.py`; `docs/audit/check-claims.py` (182 claims, 97.5); `scripts/validate-skill.sh`; full `scripts/run_tests.py`.

## 0.9.16

OpenCode 2 native support. Live probes against `opencode` 2.4.2 found the headless default silently serving the free endpoint (it trains on request data), a v1-era permission env that v2 ignores, and no model discovery. opencode children now default to the user's subscription models and never silently to free.

- **Children never silently train.** Spawn runs `opencode run --standalone --archived`: a fresh server per child so child env and config apply per spawn (the background service bakes both at start), archived so one-shot children stay out of session lists, plus `OPENCODE_DISABLE_FREE_MODELS=1` by default — a free endpoint cannot serve a child; without a configured model the child fails loudly (billing/config error recorded as `MISSING`), never a quiet training fallback. `OF_SPAWN_FREE_MODELS=1` opts in. Probe evidence: service mode ignores the env; standalone honors it; `run` also ignores env/file `permissions` and `policies`, so sensor packs on opencode now record `unconfined` with a WARN and the dead v1 `OPENCODE_PERMISSION` env injection is deleted.
- **Consented named `--model` passthrough.** `AdapterHints.MODEL_FLAG_ADAPTERS` adds opencode (named only, tier-only no-op, flag before the positional prompt); `of doctor` lists it on pass. `of models --adapter opencode` discovers via `opencode models` (headerless `provider/model` rows, 90 live ids, no invented default marker). The `/of` skill flow proposes **subscription ids (`opencode-go/*`)**, never the free `opencode/*` rows; one field consent pins every child (`of patch --model-hints field --model opencode-go/glm-5.3-flash`).
- **CLI audit across all adapters (latest installed versions: claude 2.1.332, codex 0.172.0, cursor 2026.11.22, grok 1.0.94, agy 1.5.19, qwen 0.27.0, orca 1.4.281, opencode 2.4.2).** Zero broken emitted flags. Seven stale claims fixed: resume-by-id now exists upstream on codex (`exec resume`), grok (`-r`), agy (`--conversation`), qwen (`-r`), opencode (`--session`) — `AdapterResume.OMIT` reasons name them and stay unwired; grok now documents `--allow/--deny/--permission-mode` and `--json-schema` (`SensorTrust.NEXT` / `OutputSchema.OMIT` say so); agy/qwen document `stream-json` (kernel keeps their JSON blobs pending a probe).
- **Proof:** probes against opencode 2.4.2 (free-fall 400 privacy error → disable-free loud error; `-m opencode-go/glm-5.3-flash` accepted headless; standalone honors config model); `python3 scripts/of.py models --adapter opencode --json` (90 ids); `tests/test_adapter_hints.py` + `tests/test_spawn_trust.py` + `tests/test_model_discovery.py`; `docs/audit/check-claims.py` (181 claims, 97.5); `scripts/check_agent_lessons.py`; `scripts/validate-skill.sh`; full `scripts/run_tests.py`.

## 0.9.15

Output diet and a faster loop. `of resume` / `of doctor` print less by default (open-fields-only roster, collapsed all-match installs), doctor/models-only imports leave the eager startup path, and the CI test matrix runs size-balanced shards.

- **Roster/doctor output diet.** `of resume` with an unmatched multi-field home prints open fields only — closed fields stay counted in the header, `of fields` still names every home; with no open field the printed `next` is `of new` (no false `PICK`). `SkillVersionSkew.report` collapses all-match installs to one `N/N ok` line; skewed installs keep per-dest rows. A 12-closed-field `of resume` goes 2.1 KB → 0.3 KB; `of doctor` 5.3 KB → 3.6 KB; `AGENTS.md` docs index 7.5 KB → 5.1 KB. Closed-field historical pack rows keep their per-field contract (eval `doctor-closed-historical`; `of gc`/retain is the designed cure for that roster).
- **Startup: doctor/models-only imports leave the eager path.** `repo_metrics` (asyncio) + `model_catalog` load inside `cmd_doctor`; `model_discovery` + `model_enrich` load in the `models` command handler; `AgentBand` loads in the three commands that print it. Warm `of resume` 160 ms → ~55 ms; the resume import chain no longer touches asyncio. `scripts/run_tests.py` drops `PYTHONDONTWRITEBYTECODE` so the ~269 per-test CLI subprocesses reuse compiled bytecode (CI had none — every subprocess recompiled the kernel).
- **CI: size-balanced shards.** `run_tests.py --shard I/N` greedy-balances the 83 modules by bytes (0.71 MB per shard); the `test` job matrix runs 3 shards per os/py, recovery evals run once per os/py (`matrix.shard == '1/3'`), job timeout 45 → 20 min, and `concurrency` cancels superseded head-of-branch runs. Required checks keep the `BranchProtectionJobs` contract: same job names, ubuntu/macos, Python 3.11/3.13.
- **Proof:** full `scripts/run_tests.py` suite (1,845 tests, wall 546.1 s → 332.2 s on the audit machine); blind A/B main-vs-branch (same battery, shuffled labels: 1-field `resume` byte-identical, roster 440 → 299 B, `resume` warm 66 → 40 ms); `docs/audit/check-claims.py` (180 claims, 97.5); `scripts/check_agent_lessons.py`; `scripts/validate-skill.sh`; install-cap re-measured (1,716,643, ceiling +200).

- **CLI registration is data, not ceremony.** The six `_register_*` functions in `of/cli/__init__.py` (~1,060 lines of `add_argument` wrapping) are one ordered `_COMMANDS` table; nested subparsers (`wave`, `worktree`) keep small dedicated builders. Parser tree verified byte-identical (40 command groups, 185 actions, order/dests/help included); `tests.test_kernel_cli` green. 1,316 → 857 lines.
- **Duplicated patterns collapsed in `spawn`/`pack`/`spec`.** One `speak_warning()` helper replaces ten copies of the speak-line advisory block; one `accept_merged()` closure replaces the two merge-validate-dump blocks in `cmd_spawn`; `_cmd_spec_locked`'s byte-identical `--verified`/`--verified-internal` loops and status-only-differing `--failed`/`--supersede` loops are single loops. Behavior preserved; 340 covering tests green.
- **SCOPE-GODSPLIT continues: redaction and migrations leave `of.field`.** `of/redact.py` (secret/approval regexes, `redact_text`, `ArgvRedact` — zero field dependencies) and `of/migrations.py` (catalog, planning, application — imports field helpers; field never imports it). The two read-path cleaners `load_order`/`load_wave_report` call (`strip_retired_runtime_keys`, `migrate_wave_report_artifact`) stay in `field.py`; migrations imports them. `of.field` re-exports the redaction surface; `ops.py`/`pack.py` import migrations directly. `field.py`: 5,561 → 4,820 lines. Locks and schema extraction rejected: `field_lock` needs `die`/kernel-root checks, so the import cycle outweighs the structure.
- **Latent `ChildForge` NameError fixed (found by an AST undefined-name sweep, not by tests).** `of/cli/wave.py` called `set_field_home()` (nested-grant committed-state read) without ever importing it — unreachable-by-tests path that would NameError at runtime. Imported from `of.field` alongside its call sites' existing imports.
- **Hygiene.** `check_dead_defs.py` wired into the static-hygiene CI job (ran by hand only before); stale root `arquitectura-audit-report.{html,json,md}` deleted (superseded by field `ord_e77867cf`). Install-size measurement re-based after the cuts (`tests/test_packaging.py`, ceiling = measured + 200).
- **Proof:** parser-tree diff (pre/post byte-identical), `scripts/check_dead_defs.py`, `scripts/check_unused_imports.py`, `docs/audit/check-claims.py` (180 claims, 97.5), `scripts/validate-skill.sh`, `scripts/check_agent_lessons.py`, full `scripts/run_tests.py` suite.

## 0.9.14

Wave-memory cite advisory and a stale-roster E2E fix. A learning with no evidence cite is problem-only memory: it now prints an advisory note at save and stays stored. The real-repo E2E no longer assumes a one-closed-field roster.

- **Learning cite advisory.** `LearningLint.cite_note` / `advise_cite` in `save_learning()` print a `learning_no_cite` advisory note (stderr, or the `learning_no_cite` warning event under `--json`) when the text names no path, test, fixture, or sha. Still stored, never a refuse; `learning.lines` stays the only hard dump bound. Cherry: the DeepMind SIM paper — a lesson without evidence is the bug list without what was tried. Design: [docs/design/wave-memory.md](docs/design/wave-memory.md).
- **E2E roster pin (#450).** `FirstPrinciplesUpgradesE2E.test_0_real_repo_closed_field_reconciled_across_all_commands` pins `OF_FIELD=ord_0ba66127` for the real-ROOT target and splits the doctor assertions: the synthetic home keeps the `active` line, the live ROOT asserts `active        -  closed` plus the historical pack rows. The live roster outgrew the one-closed-field assumption; the kernel was already right.
- **Proof:** `tests/test_learn_provenance.py` (`LearningCiteAdvisory`), `tests/test_first_principles_upgrades.py`, `tests/test_packaging.py`, `scripts/validate-skill.sh`, `docs/audit/check-claims.py`.
- Packaging: VERSION `0.9.14`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.14"`); `docs/events.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`; `evals/fixtures/skill-half-life.md`.

## 0.9.13

Re-audit hardening and W7b migration coherence. Pre-0.9.12 fields with landed residuals and integrated wave reports stay readable before `of migrate` and migrate cleanly without hash drift. Five residual WAL/lock/child-forge/retention gaps are closed.

- **W7b migration coherence.** Read-side compatibility accepts authentic pre-W7b `packet_hash` (`H_OLD`) in `validate_residual_for_packet()` and `wave_report_covers_packets()`. `of migrate` propagates `H_OLD -> H_NEW` into matching residuals, `prompts/*.RESIDUAL.template.json`, `report.json`, and `waves/NNN/integrations/<hash>.json`, validates migrated wave reports against `wave-report.schema.json`, remaps retired `state.last_regime` (`scale_up`/`scale_across`) to `hold`, and avoids empty `ORDER.enabled_regimes`.
- **WAL & HMAC hardening.** `LeaderKey._manifest_chain_bytes()` binds `legacy_close_sha256` into the HMAC and `_authenticated_manifest()` enforces `CURRENT.json == MANIFEST.json`. `LeaderKey.verify_candidate()` refuses unsigned `v: 1` downgrades whenever `wal/.leader_key` exists on disk (not only when `OF_LEADER_KEY` is set).
- **Lock, child-forge & worktree hardening.** `ensure_committed_field_view()` opens `field.lock` through `_open_lock()` (`O_NOFOLLOW`) and checks thread-local `holds_field_lock()`. `refuse_child_forge()` now guards `of learn --forget` and runs before `field_lock()` in `_dispatch()`. `ChildForge.refuse()` and `_refuse_child_issue_submit()` enforce `OF_HANDOFF_CHILD`. `of worktree remove --force` refuses live `ORDER.json`/`SPEC.md` tamper and materializes `CURRENT` before opening `FieldWal.generation()`.
- **Retention & cleanups.** `_retention_link_targets()` excludes links to `.orderfield` or ancestors (preventing GC DoS) and catches `OSError` on `resolve()`. Removed duplicate entries in `EVAL_UNITTEST_MODULES`, duplicate `STATUS_REFUSE` branch in `EvaluatorPacket.named()`, and the stale `docs/efficiency-signal.md` link in `docs/roadmap.md`.
- **Proof:** `tests/test_audit_v0913.py` (9/9), `tests/test_wal_chain.py`, `tests/test_wal_head.py`, `tests/test_security_run1.py`, `tests/test_field_lock_race.py`, `tests/test_packaging.py`, `scripts/validate-skill.sh`, `scripts/check_unused_imports.py`, `scripts/check_dead_defs.py`, `docs/audit/check-claims.py`.
- Packaging: VERSION `0.9.13`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.13"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`.

## 0.9.12

W7b deletions. The kernel drops the advisory surfaces and the reserved runtime keys. Same contract, smaller surface. `of migrate` cleans old artifacts.

- **Advisory cuts.** `EfficiencySignal`, `AdapterBalance`, and `UpdateAsk` are removed. `of status` / `resume` / `doctor` no longer propose model tiers, print a balance table, or check GitHub for a newer release.
- **Contest cut.** `of contend` / `of crown`, `scripts/of/contest.py`, and `scripts/of/cli/contend_cmd.py` are removed. `ORDER.contest` leaves the schema.
- **Reserved runtime cut.** `scale_up`, `scale_across`, across caps/counters, `budget.tokens`, `local_budget_pct`, and inherited depth are removed from code and the four affected schemas. `of pack --tokens` is gone; only `budget.seconds` remains enforced.
- **Migration.** `of migrate` strips the retired keys from old ORDER, state, packet, and wave-report files. Readers tolerate pre-W7b ORDER, packet, and wave-report artifacts until the leader migrates. MISSING packets are not rewritten on read.
- **Proof:** `tests/test_kernel_field.py::ArtifactMigrations::test_migrate_strips_retired_runtime_keys`, `tests/test_packaging.py`, `of eval --strict` (61/61), `python3 scripts/run_tests.py` (1832 tests).
- Packaging: VERSION `0.9.12`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.12"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`.

## 0.9.11

- **Verifier receipts.** The kernel removes inherited code-loading settings before it resolves and runs the verifier. The signed receipt identifies the executable, hashes project files named in its arguments, and records project-local entries from the lookup path. Implicit imports and transitive dependencies are outside that evidence. Spawn removes the leader key and token even when the operator requests environment inheritance.
- **Legacy collect.** When an older packet omits its wave and its residual is missing, `of collect` uses the current wave or the explicit `--wave N` to find spawn metadata. It reports the missing child and exits 2.
- **Field recovery.** Signed WAL reads require the field’s matching key. Legacy pre-chain reads check the manifest and requested file. Worktree changes take the field lock. Discarding an unlanded worktree withdraws its affected stamps in the WAL. Retention protects symlink targets and commits deletions in the field that owns them.
- **Review and learning.** Spawn records the review checkout and the SHA-256 of each cited input before launch. A later completed read-only review of the same role can cover a changed path when its starting digest matches the current file. Collect and close retain the original witness and findings. Learning checks preserve verified repairs through recomputation and phase changes. A completed phase request stays clear when the field returns to an earlier phase. A new packet can request the same target again.
- **CLI and metrics.** Both `of models --json` and `of --json models` print the discovery report as JSON. The global flag also enables JSON events on stderr. Repo metric capture bounds output size and run time and releases its process and pipe on timeout or overflow. CI includes a native Windows capture job.

- **Quota hold:** `SpawnRecord.outcome_for` stamps `quota_exhausted` for a cited Claude or agy stop phrase when no schema-valid residual landed. `next` is HOLD with an empty target argv. Codex, Cursor, Grok, OpenCode, Orca, Qwen, and generic stay on the old outcome. Proof: `QuotaExhaustedHold`.
- **One effort channel:** `low|medium|high|xhigh|max`. A model id whose last segment is one of those owns effort, and spawn emits `--model` with no `--effort`. A bare id still emits `--effort` (hint, or `medium`). A hint that disagrees with the suffix dies before pack and before spawn. Pack does not stamp `medium` onto a slug that already names an effort.
- **Catalog:** agy rows are `gemini-4-neon`, `gemini-4-carbon`, `gemini-4-argon`, `gemini-4-hydrogen` from the Antigravity docs (2026-11-25). Public $/MTok on those pages is unknown. The `gemini-2.5-flash`, `gemini-3.8-flash`, and `gemini-3.1-pro` rows are gone.
- **ScopeWrite OS junk (#413):** `.DS_Store` is OS metadata, classified once (`ScopeWrite.OS_JUNK`), whether git reports it ignored or untracked. A Finder rewrite during a child run is not a product write. REPAIR drops that path's prior blob, so a re-spawn does not keep a SHA the work tree no longer has. Other `HEAVY` names stay ignored-only; they are tool caches, not OS metadata. `of pack --role verifier` notes `--verify-cmd` when an active requirement is a ContractSurface pair and the packet has no verify command: `of collect` attaches the kernel-attested `evidence_receipt:` that `OutsideVerifier.accepted` requires. Proof: `tests/test_reaudit_gaps.py` (`ScopeWriteOsJunk`, `VerifierPairHint`).
- **Review residue (#426):** unrecognized review evidence is bucket `open` and is printed on `of close` and `of close --checklist`. `dismissed` stays terminal only when the evidence cites a path, a test, or a SHA; otherwise it is printed as `open`. A review child with no open finding gets a `claims` row with its author. The phrase list is gone. `noted` stays terminal. Open findings do not refuse close. A missing witness or an uncovered change refuses `of close` with exit 3 (`review-undecided`). The witness file stays write-once. No new verb.
- **Proof:** `AgyEffortArgv`; `ModelCatalogHonesty`; `tests/test_reaudit_gaps.py`; `tests/test_review_witness.py`; `tests/test_review_attackers.py`.
- **Proof:** `tests/test_kernel_verify_argv0.py::KernelVerifyArgv0::test_verifier_receipt_binds_selected_executable_and_explicit_inputs`, `tests/test_kernel_verify_argv0.py::KernelVerifyArgv0::test_closed_receipt_keeps_argv0_and_env_delta`, and `tests/test_wave_integrity.py::PartialCollect::test_legacy_packet_without_wave_uses_selected_wave_for_missing_residual`.
- **Proof:** `tests/test_spawn_trust.py::SpawnEnvAllowlist::test_leader_credentials_are_excluded_in_every_mode`, `tests/test_wal_chain.py::SignedSnapshot::test_pre_chain_field_remains_readable_after_adoption`, `tests/test_kernel_field.py::RetentionAcrossHomes::test_gc_preserves_links_and_commits_each_homes_deletions`, `tests/test_verify_worktree.py::VerifyWorktree::test_unlanded_worktree_verify_then_close_refuses`, `tests/test_review_witness.py::ReviewWitnessVocabulary::test_later_witness_covers_only_its_role_wave_and_current_paths`, `tests/test_learn_checks.py::GraduatedCheck::test_current_failure_fix_and_new_packet_with_history_intact`, `tests/test_model_discovery.py::LiveModelDiscovery::test_model_output_flag_does_not_enable_error_events`, and `tests/test_repo_metrics.py::BoundedCapture::test_overflow_and_silent_timeout_close_pipe_and_reap_process`.

## 0.9.10

Close binds each done_when to a real run, init writes a feature map, learn proposes a check when the same residual is in two fields, and `of doctor` prints revert and rewrite counts for this checkout. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.9 notes.

- **Evidence close (#438):** `of close` runs each `done_when` through `KernelVerify` and stores `{command, output}` on `CLOSE.json` `done_when`. A missing or failing command refuses close and names `of patch --done-when` or `--done-when-mission`. No new verb.
- **Plan feature map (#439):** `of init` writes `feature-map.md` on the field (first field: `.orderfield/feature-map.md`) with the Feature | Reach | Proof columns. A backtick command the repo can run becomes `done_when`. `cannot run:` names the missing program or script and close stores no receipt for it. A brief with no product command keeps the contrast criterion. No new verb.
- **Learn checks (#440):** `of learn --checks` proposes when the same residual claim is in two fields. The key is canonical status, wants_to_change, requirements_failed, constraints+, and done_when+; evidence text is not compared. Order is redesign, check, run, then prose. Each line names its own action. Redesign is proposed only when the claim has constraints+ or done_when+. `--checks` writes nothing. `of learn --accept ID` writes that artifact. One field prints `none`. No new verb.
- **Repo rates (#441):** No new verb. `repo_report` adds one read-only `repo` block to `of doctor`. Revert rate is commits reachable from HEAD whose subject starts with `Revert "` or whose body contains `This reverts commit <sha>`, over the last 90 committer-date days, as count/total and a percentage. Rewrite rate is one function, `rewrite_rate`: lines a first-parent commit adds that a later first-parent commit deletes or modifies in the same file within 14 days, divided by lines added. The definition is printed beside the number. When `gh` is installed and authenticated, merged PRs later reverted are counted; otherwise the line says PR data was skipped and doctor still exits as before. Not a quality score. Not a doctor gate. The block writes nothing.
- **Proof:** `tests/test_done_when_evidence.py`; `tests/test_plan_feature_map.py`; `tests/test_learn_checks.py`; `tests/test_repo_metrics.py`; `verify-of evidence-close`, `plan-feature-map`, `learn-checks`, `local-metrics`.
- Packaging: VERSION `0.9.10`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.10"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`. `SKILL.md` core stays under 19,000 B (version digits only; 18,991 B). Install-size budget is 1,724,648 B (measured dest 1,724,648 B, 50 files, cap 80) after merging learn checks.

## 0.9.9

Review findings keep the buckets the judge already writes. Close names the open ones, and a sentence that nothing remains is a claim. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.8 notes.

- **Review residue (#426):** `ReviewWitness` projects `act` / `consider` / `noted` / `dismissed` onto `CLOSE.json` `review`. `act` and `consider` stay `open` and are printed on `of close` and `of close --checklist`. `noted` and `dismissed` are the terminal states. Evidence that says `no open findings` (also `nothing left` / `nothing remained`) is a claim with its author, not a proof flag. Collect of `--role adversary` or `--role verifier` writes `waves/NNN/review/<child>.json` once: git head, tree, and sha256 of the `review_scope` cites. A later change to those paths marks the witness stale. A missing witness is stale. Re-collect does not rewrite it. Unpack drops it. Not a close gate. No new verb.
- **Proof:** `tests/test_review_witness.py` (`ReviewWitnessVocabulary`, `ReviewWitnessClose`).
- Packaging: VERSION `0.9.9`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.9"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`. `SKILL.md` core stays under 19,000 B (version digits only). Install-size budget is 1,672,810 B (measured dest 1,672,669 B): main's 1,662,650 after #424 and #427, plus this cut. `evals/fixtures/skill-half-life.md` `bound_bytes` is 116252, the appendix size.

## 0.9.8

A planted symlink on the leader key is refused, and one forged WAL generation is quarantined instead of published. Adapter refusals share the kernel redaction boundary. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.7 notes.

- **Child-writable verifier (#424):** `KernelVerify.resolve_argv0` resolves `verify_cmd` and records `argv0`, `argv0_realpath`, `argv0_sha256`, and `env_delta` under the receipt HMAC. `env_delta` keeps in-project `PATH` entries plus `PYTHONPATH`, `VIRTUAL_ENV`, `NODE_PATH`, `GOFLAGS`, and the same kind of variable. A resolved file, or any symlink hop, under `work/scratch`, a child worktree, or `owns_paths` is `rule=ChildWritableArgv0` and is not attested, so collect does not stamp `verified_contract`. Exit 127 tells the leader to set `verify_cmd` to a program this host has, for example `python3 -m unittest`, with `of patch`, and not to put scratch on `PATH`. A project `.venv` the child does not own still attests. Close keeps the new fields in the archived receipt. Proof: `tests/test_kernel_verify_argv0.py`.
- **Symlinked leader key (#422):** `create_private_nofollow` is the exclusive secret create. The walk starts at the field home, refuses a symlink, opens with `O_CREAT|O_EXCL|O_NOFOLLOW`, mode `0600`, and never truncates. `LeaderKey.ensure` and `LeaderKey.read` use that walk, so a symlink is not treated as a missing key. `of checkpoint` on a planted `.leader_key` symlink exits non-zero and leaves the canary unchanged. A symlink above the field (macOS `/var`) still creates the key.
- **Single forged generation (#422):** recovery publishes a generation only when its parent is CURRENT, `parent_manifest_sha256` matches, seq is CURRENT+1, files hash to the MANIFEST (`_generation_intact`), and `LeaderKey.verify_candidate` accepts the HMAC. One seq+1 generation with a bad parent, a stripped HMAC, or non-intact bytes is quarantined. The three-sibling forge test stays.
- **Adapter die (#422):** `of_adapters.die` calls `of.field.die`. Plain stderr redacts an `sk-` token. `--json` emits one `error` event with `kind=refused`.
- **Publish assets (#422):** `scripts/check_release_assets.py` fails `validate-skill` when PUBLISH.md drops the three-name assertion (`install.sh`, `orderfield-<ver>.tar.gz`, `SHA256SUMS`).
- **Proof:** `tests/test_wal_chain.py::WalChainCli` (`test_checkpoint_refuses_symlinked_leader_key_and_keeps_canary`, `test_single_bad_parent_is_quarantined_not_published`, `test_single_stripped_hmac_is_quarantined_not_published`, `test_single_nonintact_generation_is_quarantined_not_published`); `tests/test_security_run1.py` (`NoFollowWrites`, `AdapterDieBoundary`); `tests/test_release_archive.py::ReleaseAssetAssertion`.
- Packaging: VERSION `0.9.8`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.8"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`. Install-size budget 1,662,650 B (<= 80 files) after #424 `resolve_argv0`. `SKILL.md` core stays under 19,000 B. Appendix half-life `bound_bytes` stays 115800. Those two caps did not move.

## 0.9.7

Per-requirement proof binding closes `--run` false greens, chat ingress matches source-file requirement extraction, and model discovery carries advisory tier/price provenance. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.6 notes.

- **Spec proof binding (#414):** `of spec --run` refuses exit-0 no-ops, requires `--bind-all` to stamp multiple IDs from one receipt, and enforces `OutsideVerifier.run_covers` per requirement (`SpecRunBinding`).
- **Chat ingress fidelity (#415):** `of spec --revise-file` reuses `extract_requirements_from_spec` to match `init --source-file`; `of spec --add --text-file` stores backticks verbatim while `--text` refuses shell-mangled input when `plan_source` is pinned (`ChatIngressPlanFidelity`).
- **Model enrich (#411):** `scripts/of/model_enrich.py` adds `enrich_models` with seed tiers/prices, inference tiers without invented prices, and opt-in `--refresh-prices` from OpenRouter that never fails `of models` (`ModelEnrichProvenance`, `ModelEnrichCli`).
- **Docs & cleanup (#402, #403, #418, #420):** role inventory audit (`docs/audit/roles-and-tools-402.md`) and model-experience CONTEXT (`docs/context-control.md`); fog vs requirement notes on `docs/long-mission.md`; removed legacy TLTFIA config, workflow, and doc references.
- **Proof:** `python3 -m unittest tests/test_packaging.py tests/test_claims_honesty.py tests/test_spec_run_binding.py tests/test_chat_ingress_415.py tests/test_model_discovery.py` and `python3 -m unittest tests/test_release_archive.py` (run locally on Python 3.11+ before release PR).
- Packaging: VERSION `0.9.7`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.7"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`. Install-size budget 1,647,000 B (<= 80 files).

## 0.9.6

Close needs hard evidence on public surfaces; the outside verifier is the fallback. The human surface leads with `/of` in plain language. The skill appendix carries a half-life gate. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.5 notes.

- #401/#388: close on hard evidence, with the outside verifier only as a fallback
- #405/#389: cheap attackers plus one verifier judge (review_attackers)
- #396/#392: techniques, not personas
- #397/#394: prototype-wave recipe via contend and crown
- #398/#393: skill half-life gate
- #399/#390: measurable outcome in SPEC
- #400/#391: sources.md triage
- #406/#404: single-agent fact-check against a primary source
- #408/#407: README and skill lead with `/of` in natural language
- **Proof:** `tests/test_outside_verifier.py`; `tests/test_review_attackers.py`; `tests/test_kernel_pack.py::PersonaCostumeBan`; `tests/test_contest.py`; `tests/test_skill_half_life.py::SkillHalfLife`; `tests/test_measurable_outcome.py::MeasurableOutcome`; `tests/test_sources_triage.py::SourcesTriagePath`; `tests/test_kernel_spec.py::PrimarySourceGate`; `tests/test_packaging.py::ReadmeProductSurface` / `SkillPrimarySource`. Full suite 1707 tests OK.
- Packaging: VERSION 0.9.6; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,625,000 B (outside-evidence close, review attackers, SourcesList, PrimarySource, half-life fixture, measurable outcome, prototype-wave appendix).

## 0.9.5

The child's checkout is the checkout the kernel judges, and a later wave of the same child keeps the earlier proof. A heading word no longer drops the rest of the brief. A child-reported failure stays failed. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.4 notes.

- **Literal `\n` in `--source` warns (#370):** `of init` notes a one-line brief of backslash-n escapes and names `--chat-capture-file -`. A source with real newlines still extracts as before. The init and ingress rows in SKILL name that flag.
- **A rule heading is its head word (#379):** a heading scopes the requirement lists only when its head word starts a rule key. `## Release`, `## Abandoned ideas`, `## CLI features`, and `## Out of scope` no longer replace the other lists. `## Requirements`, `## Lease`, and `## Idempotency` still scope.
- **The same child continues (#371):** scratch that still matches the packet's `scratch_bind` (sha256 of paths and file bytes at pack) is the prior wave, not a second writer. `of spawn` of that `child_id` does not need `--force-spawn`. Bytes that differ from the bind still refuse.
- **Each wave keeps its receipt (#372):** a later `of collect` in the same scratch does not replace `logs/kernel-verify.receipt.json`. The new run is the next free id (`kernel-verify-2`, …) and re-stamps that packet's `--verify-req` ids. Contrast and `close --checklist` share `CloseProof.proof_problems`, so a cite whose bytes changed since the stamp is blocking and the checklist does not print `next of close`.
- **One checkout (#375, #378):** `proof_checkout` is the linked worktree recorded for the child, else the field. ScopeWrite judges that checkout (a field write in the window is the leader's). `verify_cmd` runs there and the receipt stays on the field. `of worktree remove --force` on an unlanded tree withdraws every `kernel-verify*` stamp for that child, including a later wave's `kernel-verify-2.receipt.json`. A landed tree keeps the stamp.
- **Land does not need a git identity (#380):** when author and committer identity do not resolve, the auto-commit and the cherry-pick pass `-c user.name=orderfield -c user.email=orderfield@localhost` for that invocation only. Nothing is written to git config. A failed land leaves the worktree and names `of worktree land --child-id`.
- **A child-reported failure stays failed (#383):** `requirements_failed` lands on every integrate. There is no flag that drops it. `of spec --verified-contract` refuses while the id is still failed. `--takeover` re-owns it as `leader`, records the reason, and runs `--run` in the field checkout. A stamp that stays the child's runs in `proof_checkout`. Kernel `--verify-req` does not promote an id the same residual lists as failed.
- **Cheap N-adversary plus one judge (#389):** optional `ORDER.review_attackers` (`of patch --review-attackers`) is how many cheap-tier `--role adversary` packets pack beside one `--role verifier` (`ReviewAttackers`, on `EvaluatorPacket` — not a new close gate). Absent defaults to 2 on band `1-4` or unset N≤4, else 3. Ceiling 3. The judge buckets findings `act` / `consider` / `noted` / `dismissed`; only verifier `act` escalates. Attackers spawn with `of spawn --adapter` (claude, codex, cursor, grok, agy) and may be a cheaper harness than the implementer. No new verb. No VERSION bump.
- **Public surface needs outside evidence (#388):** a CLI / HTTP / health / version id an implementer marked done reaches `VERIFIED_CONTRACT` only from a kernel `--run` of that surface (accepted receipt in the proof checkout). `true`, exit-0 no-ops, slogans, and unit cites do not count. A `--role verifier` residual from a different `child_id` is the fallback only when no hard signal is possible (`OutsideVerifier`). Implementer self-judgment never stamps it. Leader-only cites stay. Large missing `evaluator_consent` HOLDs next-wave for the review pack. Small stays unset. No new verb.
- **Proof:** `tests/test_literal_newline_source.py`; `tests/test_requirement_spans.py`; `tests/test_wave_integrity.py` (`HandoffClaim`, `ScopeWriteWorktree`); `tests/test_verify_binding.py::VerifyBinding::test_two_waves_same_child_keeps_receipts_and_closes`; `tests/test_verify_worktree.py` (`test_two_waves_same_child_worktree_verify`); `tests/test_kernel_cli.py::WorktreeLandNoIdentity`; `tests/test_child_failure.py`; `tests/test_outside_verifier.py`; `tests/test_review_attackers.py`. Full suite 1680 tests OK.
- Packaging: VERSION 0.9.5; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget raised to 1,616,000 B (recorded-worktree checkout, per-wave receipts, child-failure stamps, outside-evidence close, review-attacker count).

## 0.9.4

The run-1 security audit's findings on the child→leader boundary are closed at the last trusted decision point. `of` is still a cooperative contract, not an OS jail: a child running as the same OS user that can read `.orderfield/wal/.leader_key` keeps the documented default-mode WAL limit (SECURITY.md, roadmap W9). What changes is that a child can no longer turn an in-scope boundary into leader-side code execution, an out-of-tree write, or a signature the leader did not intend. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.3 notes.

- **Leader git is hardened:** every leader git invocation runs with `core.fsmonitor=false` and `core.hooksPath=/dev/null` (`GIT_HARDEN`), so a child cannot plant a config hook that the leader's next snapshot execs. The native Codex child `--add-dir` grant is narrowed to its own gitdir plus `common/{objects,refs,logs}` and refuses a foreign repo or the main worktree.
- **Leader writes do not follow child symlinks:** writes into child-writable `.orderfield/` go through `write_field_bytes` / `verify_no_symlink_under` (no-follow, atomic replace), and close/gc tree deletes and moves go through `require_physical_under`, so a child-planted symlink cannot redirect a leader write or delete outside the field.
- **Migrate signs nothing it did not migrate:** `of migrate` refuses the refusable `LIVE!=CURRENT` drift — the spawn/execution-bearing set `refused_drift` tracks: ORDER, SPEC, and held packets — that it is not itself rewriting (`_refuse_unmigrated_drift`); a migrated file is expected to differ and is exempt, and a pre-WAL field (no CURRENT) still adopts. Other drift is re-materialized from CURRENT, not signed in. The WAL leader HMAC (v2) binds the generation files map and deletions, and `verify_head` / `verify_candidate` fail closed for a chained (seq-bearing) generation whose signature is stripped.
- **Ids are contained, secrets are not forwarded, grants are committed:** WAL generation ids and ORDER ids are validated as single safe path components; `verify_cmd` runs without `OF_LEADER_KEY` / `OF_LEADER_TOKEN` in its environment; `allow_nested` is read from committed WAL bytes, not the child-writable live packet; CLOSE.json evidence rows, `--revert-out-of-scope` paths and `of worktree` records are contained to the field or a git-registered linked worktree; resume `session_id` is validated to an opaque token so it cannot become a harness option flag after `--resume`, and `gh api` is dropped from the read-only sensor allowlist.
- **Proof:** `tests/test_security_run1.py` (18 attack-reproduction tests, incl. a WAL files-map forge/strip check and a migrate recomputed-hash refusal); regressions hold in `tests/test_wal_chain.py`, `tests/test_kernel_field.py`, `tests/test_wave_integrity.py`, `tests/test_review_fixes.py`, `tests/test_spawn_trust.py`.
- Packaging: VERSION 0.9.4; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget raised to 1,565,000 B (security hardening + the appendix complete-flag-surface section).

## 0.9.3

A receipt stamps only what it was bound to prove, and keeps the files it ran. A plan's list items and acceptance lines are requirements, not prose. The child's residual file is the residual; a CLI's last message is a fallback. ScopeWrite finishes the 0.9.2 review. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.2 notes.

- **A receipt promotes only bound IDs (#356):** `of pack --verify-cmd CMD --verify-req ID` binds the IDs a receipt may stamp. At collect only bound IDs the child also owns become `verified_contract`; every other owned ID prints as unverified, with the receipt named as evidence, not a stamp. Pack refuses an unknown, unowned or PAIR `--verify-req`, and `--verify-req` without `--verify-cmd`. `of spec --run` refuses a PAIR without `--both-sides` before running.
- **A receipt keeps the files it ran (#363):** `of spec --verified-contract ID --run CMD` and packet `verify_cmd` hash each argv file inside the project into `inputs`, under the HMAC. Close copies the ones under scratch into `deliverables/evidence/` before scratch is wiped, and the CLOSE.json receipt row names the copy. `of close --checklist` names a receipt whose scratch input is gone. Unsigned `inputs` are not trusted.
- **List items are requirements (#357):** a numbered or bulleted item owns its wrapped lines and its `a.` / `i.` sub-items, so REQUIREMENTS.json keeps the acceptance rules a step carries. A free plan ID shaped like a requirement ID (`REQ-002`) becomes the requirement ID; other shapes (`W1-R1`) keep a generated ID and are recorded as `source.plan_id`. `SHA-256`, `RFC-…` and the like are not IDs. `of init` / `of doctor` print each list line still in no span as `plan_cover uncovered`.
- **A cited plan is indexed (#362):** `of init --source-file <brief> --cite <plan folder>` runs the same extractor over the cited files, with the plan path and line span. A cite without `--source` / `--source-file` is not indexed and says so. A cite with zero recognised sections warns. A non-blocking fidelity gap reads WARN, never HOLD next to CLOSED.
- **The file is the residual (#361):** Codex `-o` writes its last message to `logs/<child>.last.json`, not over the child's residual. A valid residual file wins. A missing or invalid file is replaced by a valid sidecar, and an invalid file is kept as `logs/<child>.rejected.json`. Both invalid is the new spawn outcome `residual_invalid` (next is REPAIR), not `done_without_residual`. A sidecar from an earlier flight is never promoted.
- **Owned-path warnings name write targets (#364):** `owns_path_incomplete` counts only path-shaped slice tokens. Prose slashes (`and/or`, `a/b/c`) and read-only context (`docs/plans/`, `plan_source`, `pinned_contracts`, `spec_ref`) are not write targets.
- **Quota headroom is opt-in (#365, #366):** `of models --headroom [--json]` adds a smallest-window `headroom` row per harness and one `roster` that ranks harnesses by margin, before fan-out. Plain `of models` never runs a usage probe. The Claude probe runs without MCP servers, settings or a saved session. A missing harness or a parser failure is `sin dato`, which never blocks.
- **ScopeWrite review closure:** reverts use `:(literal)` pathspecs, so a path with `(` or a glob character reverts only itself. A failed checkout is reported, not dropped, and the quarantine patch holds only what was reverted. Every non-benign repo config key is watched (`CONFIG_SCHEME` `repo-v3`); a global or out-of-repo include edit is the operator's, not the child's. `.git/hooks` is watched past the ignored-file cap. An unreadable baseline fails closed and a re-spawn does not launder it. A directory is skipped up front in the revert plan. `of resume` finds a promoted copy in a sibling field and under the residual's child.
- **One field lock per thread:** `field_lock` re-entry belongs to the holding thread, so a second thread in the same process waits instead of entering.
- **Proof:** `tests/test_verify_binding.py::VerifyBinding`; `tests/test_receipt_inputs.py` (`ReceiptInputsE2E`, `ReceiptInputsUnit`); `tests/test_requirement_spans.py` (`ItemBlockSpans`, `PlanItemId`, `UncoveredSpeaks`); `tests/test_plan_cite_extract.py` (`ExtractOnCite`, `ListItemCoverage`, `PartialSpecWithoutCite`); `tests/test_residual_channel.py` (`ResidualChannelUnit`, `ResidualChannelSpawn`); `tests/test_owns_path_coverage.py` (`SlicePaths`, `PackRepro`); `tests/test_model_discovery.py::UsageHeadroom`; `tests/test_reaudit_gaps.py` (`ScopeWriteBlindSpots`, `ScopeWriteBaseline`); `tests/test_campo_picks.py::DeliverableClose`; `tests/test_field_lock_race.py::SpawnLockRace::test_claim_started_second_thread_refuses`; evals `recovery/plan-cite-list-items`, `recovery/residual-channel`.
- Packaging: VERSION 0.9.3; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,560,000 B.

## 0.9.2

Gc says which command deletes and which file survived close. ScopeWrite no longer treats a shared branch-config write, or a path a child only mentioned, as that child's write. The verify timeout is the one clock that already ran the command. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.1 notes.

- **Gc names the deleter and the survivor (#352):** `of gc --audit` stays a plan. Doctor and close name `of gc` as the verb that deletes. A plan prints `planned_dump=` and `dry-run (no deletes)`. After close, `of resume` keeps the residual `result_ref` and prints `promoted` when that scratch file moved into deliverables, or `(scratch wiped)` when it did not.
- **A shared `[branch]` write is not the child's (#355, closes #354):** ScopeWrite fingerprints the security-relevant git-config keys (`core.hooksPath`, `core.fsmonitor`, `core.sshCommand`, `include.*`, `includeIf.*`). A `[branch]` section never enters the changed set. `hooksPath` is still seen as `.git/config`. An unreadable config stays fail-closed. Common `hooks/**` stays a whole-file watch.
- **Citing a sibling path is not a write:** a concurrent sibling that owns the path keeps it. Mentioning the path does not take it. A series sibling with no overlap is still blamed.
- **One revert plan:** `of collect --revert-out-of-scope` and the leader sentence share one plan (`unlink`, `checkout`, or `skip` plus why). Each `.git/` path and each dirty-baseline path is named as a skip. The sentence cannot ask for a revert the plan will not do.
- **One verify clock:** `of spec --verified-contract ID --run --timeout N` and `of pack --verify-cmd --verify-timeout N` use the existing `KernelVerify.execute` bound (default 120). The receipt signs `timeout_s`. Exit 124 leaves the receipt and does not stamp `verified_contract`. A `status=blocked` residual does not run `verify_cmd`. `of spawn --timeout` stays the budget check.
- **Proof:** `tests/test_kernel_field.py::EpisodicRetention` (`test_gc_audit_is_plan_only`, `test_gc_dry_run_does_not_delete`, `test_gc_dumps_old_logs_drops_inapplicable_learning_keeps_useful`, `test_retain_is_read_only_and_keep_current_residual`); `tests/test_campo_picks.py::DeliverableClose::test_resume_names_promoted_result_ref_after_scratch_wipe`; `tests/test_kernel_cli.py::DoctorAuditPressure`; `tests/test_packaging.py::SkillAuditPressure`; `tests/test_reaudit_gaps.py::ScopeWriteBlindSpots` (`test_other_worktree_branch_section_is_not_scopewrite`, `test_git_hook_and_config_writes_are_seen`, `test_child_that_breaks_git_fails_closed`, `test_revert_names_unrevertible_git_and_dirty_baseline`); `tests/test_wave_integrity.py::ScopeWriteGate::test_naming_a_sibling_path_does_not_take_it`; `tests/test_first_principles_upgrades.py::FirstPrinciplesUpgradesE2E` (`test_spec_run_timeout_records_the_bound_and_does_not_stamp`, `test_pack_verify_timeout_records_exit_124_and_the_bound`, `test_pack_verify_timeout_on_success_records_the_bound`, `test_blocked_residual_does_not_run_verify_cmd`).
- Packaging: VERSION 0.9.2; skill/alias previews, release installer pin and current docs in lockstep.

## 0.9.1

First-principles contract upgrades: kernel-attested verification receipts (`--verify-cmd`, `of spec --run`), Just-In-Time (JIT) protocol compiler (`protocol_hint` in `of resume`), semantic interface pinning (`--pin-contract` / `--unpin-contract`), transactional scope quarantine and auto-revert (`of collect --revert-out-of-scope`), W9 per-field leader authority key (`.leader_key` HMAC on WAL and receipts + `OF_HANDOFF_CHILD` refusal), pre-`0.7.7` closed-field reconciliation (`CloseProof.LEGACY`), and kernel modularity surgery (`of.doctor` + `eval_fixtures`). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.0 notes.

- **Pre-`0.7.7` closed-field reconciliation (`CloseProof.LEGACY`):** fields closed before `CLOSE.json` existed (`spec_closed: true` without `CLOSE.json` on a pre-chain WAL or pre-`2026-08-30` timestamp with no post-close open requirements) are adopted as `CloseProof.LEGACY` across `of resume`, `of fields`, and `of doctor`, eliminating split-brain (`auto_continue: no`, `action: closed`, `reason_code: close_verified`) while keeping `test_forged_spec_closed_keeps_auto_continue` and `test_unclosed_field_fails_verify` intact.
- **Kernel-attested verification receipts (`KernelVerify`):** `of pack --verify-cmd "<cmd>"` records a mechanical verification command in `packet.json`; at `of collect`, when the child reports `status=done`, the kernel executes `verify_cmd` directly (`PYTHONDONTWRITEBYTECODE=1`), signs `.orderfield/work/scratch/<child_id>/logs/kernel-verify.receipt.json` with `kernel_attested: true` and an HMAC-SHA256 `attestation_hmac`, refuses the residual if `exit != 0`, and auto-promotes `owns_requirements` to `verified_contract`. `of spec --verified-contract ID --run "<cmd>"` runs and attests the command in one step.
- **Just-In-Time (JIT) protocol compiler (`ProtocolCompiler`):** `NextPlan.compute` compiles the exact state-specific protocol rule into `protocol_hint` in `of resume --json` and the `hint` line in `of resume` text output (`pack`, `spawn`, `collect`, `integrate`, `contrast`, `close`, `restore`, `repair`, `closed`).
- **Semantic interface pinning (`pinned_contracts`):** `of patch --pin-contract <path>` / `--unpin-contract <path>` pins read-only contract files in `ORDER.json`; `of pack` embeds their SHA-256 digests in `packet.json` and renders a read-only boundary section in the child prompt; `ScopeWrite` refuses any modification or deletion of a pinned contract at `of collect` even without a git baseline or inside `owns_paths`.
- **Transactional scope quarantine and auto-revert (`--revert-out-of-scope`):** `of collect --revert-out-of-scope` archives out-of-scope tracked diffs and untracked files to `.orderfield/waves/<wave>/scope/<child_id>.quarantine.patch` (mirrored to `.orderfield/work/scratch/<child_id>/quarantine.patch`), restores those paths to the pre-spawn baseline, and allows collection of valid owned writes to proceed without manual git surgery.
- **W9 cryptographic leader authority (`LeaderKey` + `OF_HANDOFF_CHILD`):** `.orderfield/wal/.leader_key` (`0o600`, or `OF_LEADER_KEY`) signs WAL `MANIFEST.json`, `CURRENT.json`, `CLOSE.json`, and kernel-attested receipts with HMAC-SHA256; both readers (`_reader_guard`) and writers (`recover_field_wal`) refuse forged WAL generations (`failed leader HMAC verification`). `refuse_child_forge` also refuses `OF_HANDOFF_CHILD`.
- **Kernel modularity surgery:** extracted `DoctorSkew` into `scripts/of/doctor.py` and the 60 recovery eval fixture builders into `scripts/eval_fixtures.py` while preserving all public re-exports on `of`, `of.field`, and `of.cli.eval_cmd`, reducing the installed skill surface by ~80 KB.
- **Proof:** `tests/test_first_principles_upgrades.py::FirstPrinciplesUpgradesE2E` (`test_0_real_repo_closed_field_reconciled_across_all_commands`, `test_1_kernel_attested_verify_cmd_at_collect_and_spec_run`, `test_2_jit_protocol_compiler_in_resume_text_and_json`, `test_3_semantic_interface_pinning_enforced_at_pack_and_collect`, `test_4b_quarantine_and_revert_out_of_scope_writes_at_collect`, `test_5a_w9_leader_key_detects_forged_wal_and_handoff_child_refused`, `test_5b_modularity_exports_intact`), `python3 scripts/run_tests.py` (1510 tests in 58 modules), `of eval --strict` (60/60 passed).
- Packaging: VERSION 0.9.1; skill/alias previews, release installer pin and current docs in lockstep.

## 0.9.0

Contract hardening. A field now survives clone/copy, a child cannot move ORDER through a residual, collect checks what a child actually wrote, close binds its evidence by hash, and `next` is a deterministic, packet-targeted function of disk bytes. Closes audit findings D1–D15 of the 0.8.34 audit. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Threat model unchanged in kind: cooperative and now tamper-evident, not authenticated (leader key / HMAC is deferred W9).

- **Causal WAL:** MANIFEST carries `seq` / `parent` / `parent_manifest_sha256` / `order_sha256`; `CURRENT.json` carries `{generation, seq, manifest_sha256, order_sha256}`; generations are `<seq:08d>-<rand12>` (random suffix, not a content hash). Recovery rolls forward only the single child of CURRENT and never orders by mtime (clone / `cp -R` / sync no longer roll ORDER back). Off-chain or corrupt generations and planted live snapshot files are quarantined to `wal/orphans/`, never published or rmtree'd. A broken CURRENT, rewritten head MANIFEST, or missing `wal/` at rev>1 refuses writers (`kind=wal-broken`) until the leader adopts live with `OF_WAL_ADOPT_LIVE=1` (refused under `OF_CHILD`). `wal/MATERIALIZED.json` repairs a crash after the flip; the committing command exits 0. CURRENT is written with `durable_fsync` (`F_FULLFSYNC` on darwin) as the generation barrier; MANIFEST and copied files get plain `fsync`. Spawn/handoff commit their snapshot paths in a generation.
- **Closed child lane:** a nonempty residual `constraints+` / `done_when+` is a field residual (`escalate_up`, spawn blocked) from any role, even with empty `wants_to_change`; nothing is applied — the leader uses `of patch`. Explorer patches are ignored. Child notes, refused closes and refused stamps go to `waves/<n>/integrations/observations.json` (warning `child_lane`), never `ORDER.notes`. `done_when_closed` lands only from a verifier/adversary citing an accepted evidence receipt. `requirements_failed` lands on owned ids (any id from verifier/adversary); verified / contract / `pair_checked` never land from a residual.
- **Collect gate:** `ScopeWrite` (product writes outside `owns_paths` — any product write for read-only roles — are INVALID; git trees; also gitignored files outside heavy build/dependency dirs, plus `.git/config` and `.git/hooks/**`; a re-run keeps the old baseline for paths the last attempt changed, so only a revert clears a violation); a residual for a packet with no spawn record and no claim is INVALID `Unclaimed` in a wave that has writers (leader: `of collect --accept-unclaimed CHILD_ID`); `checks/<id>.json` is written only by an `of spec` status stamp in the same generation as REQUIREMENTS, never by a child; one pin file per spawned child (a spawn record without a pin is INVALID); partial collect commits its generation then exits 2; `of handoff` writes a claim with a lease and `of spawn` refuses a live claim or unwatched scratch without `--force-spawn --reason` (`spawn_claim_override`); `--force-spawn` past `escalate_up` requires `--reason` (`force_spawn`); every `evidence_receipt:` citation is verified and `done` citing exit ≠ 0 is INVALID; pack writes `waves/<n>/prompts/<id>.RESIDUAL.template.json` with identity prefilled; `of validate --packet PACKET FILE` runs the exact collect gate; `of pack` / `unpack` / `spawn` refuse a child (`child-forge`); sensor write globs narrowed to own scratch + residual; whitespace-only change is not an OwnedWrite; `ORDER.harness` outranks `OF_ADAPTER` (`adapter_pin`).
- **Close is proof:** `CLOSE.json` v2 binds git HEAD/tree, every residual and receipt sha (+ exit) and each requirement proof sha; `of spec --verified-contract ID --cite` must name an existing file in the project; RESOLVED close refuses a failing cited receipt; bound evidence is archived content-addressed under `<field>/deliverables/evidence/` instead of wiped; `CloseProof.verify(root)` re-hashes from disk; closed = `spec_closed` **and** verify passes, else `next CLOSE UNPROVEN` and auto-continue stays on. A v1 `CLOSE.json` counts as legacy only when it was adopted from a pre-chain WAL head; a v1 close that first appears in a chained generation fails verify (downgrade).
- **Deterministic next:** one `NextPlan` for resume/status/handoff/pulse — `{action, reason_code, label, detail, targets:[{child_id, packet, argv}], inputs_digest}`; `of resume --json`; HOLD split into reason codes; `REPAIR` (invalid/truncated residual, no COLLECT loop), `RESTORE` (`LIVE!=CURRENT`; `of patch --from-current`), orphaned spawn with a valid residual → COLLECT; `next` and `of next-wave` share `wave_transition_blockers`. Liveness by UTC start epoch + `host_id` (foreign host = UNKNOWN); a PULSE content heartbeat extends a claim; no mtime anywhere in `next`. On a healthy field resume writes nothing; after a crash past the CURRENT flip, any process (resume included) finishes materializing CURRENT onto live and says so (`wal_materialize`; resume prints `repaired live from CURRENT`). ACTIVE is written only by init / new / crown / `of fields --use` / close (return to parent or release) / field archive and gc drops (release); read verbs, `--field`, `OF_FIELD` and children never write it; `OF_FIELD_STRICT=1` requires an explicit field for mutations with 2+ open fields; multi-field mutations print `field=<id>` (`bind` event). Read verbs never die on a torn field file.
- **CLI:** `allow_abbrev=False` on every parser (full flag spelling); 62 dead re-exports and `issue_list_argv` removed; `scripts/check_dead_defs.py` is a gate (0 candidates under `scripts/`).
- **Tests:** `scripts/run_tests.py` parallel runner (one process per module, per-module timeout, slowest-N; ~140 s wall vs ~96 min serial); hermetic `tests/_harness.py`; seeded state-machine fuzzer `tests/test_field_model.py`; recovery evals `orphan-spawn-settled`, `truncated-residual-repair`, `live-tamper-restore`.
- **Docs:** CHILD.md residual contract split by role, with an example that passes `of validate --packet`; AGENTS.md bootstrap trigger is `.orderfield/` (nested `fields/<id>/` included) and names `of resume --json` `targets[].argv`; README / external-brief say exactly what is mechanical vs cooperative; duplicated appendix block removed; claims-matrix C-154..C-180.
- **Proof:** every new claim row C-154..C-180 names its falsifier:
  - `tests/test_wal_chain.py::WalChainCli::test_copy_with_older_manifests_newer_never_rolls_back` (clone/copy rollback), `::test_forged_generations_are_quarantined_not_published`, `::test_rm_wal_with_rev_gt_1_refuses`, `::test_crash_after_current_then_resume_repairs_live`
  - `tests/test_child_lane.py::ChildLane::test_haken02_explorer_smuggle_escalates_and_order_unchanged`, `::test_int05_undeclared_constraints_and_done_when_escalate`, `::test_verifier_with_receipt_closes_done_when`
  - `tests/test_wave_integrity.py::ScopeWriteGate`, `::ResidualPins::test_parallel_spawns_never_lose_a_pin`, `::HandoffClaim`, `::Receipts`, `::ResidualTemplate::test_template_filled_per_child_md_collects`, `::AdapterPin`
  - `tests/test_close_proof.py::CloseProofFlow::test_free_text_cite_is_refused`, `::test_valid_close_binds_and_verifies`, `::test_edited_archived_receipt_fails_verify`
  - `tests/test_resume_next.py::ResumeNext::test_killed_leader_mid_spawn_settles_by_disk`, `::test_truncated_residual_is_repair_not_collect`, `::test_live_order_tamper_is_restore_and_from_current_fixes`, `::test_forged_spec_closed_keeps_auto_continue`, `::test_active_is_not_moved_by_reads_and_writers_need_a_field`, `::test_liveness_survives_tz_and_locale`
  - `tests/test_field_model.py::FieldModelFuzz::test_seeded_walks_hold_every_invariant`; `tests/test_read_path_total.py`; `tests/test_cli_parser.py::NoAbbrev`
  - `python3 scripts/run_tests.py`; `of eval --strict --kernel` (recovery evals incl. `orphan-spawn-settled`, `truncated-residual-repair`, `live-tamper-restore`)

### Breaking / migration

- **v0.8.34 fields are adopted automatically.** A pre-chain WAL becomes the chain head on the first leader command, without rollback; v0.8.34 shared pin docs are still read; v1 `CLOSE.json` closes stay terminal (verify reports them as legacy). No `of migrate` step is needed.
- **Pre-0.9 in-flight spawns without pins collect INVALID** (`ResidualPin missing`). Re-run that child on the same packet (`of spawn --packet …`, adding `--force-spawn --reason TEXT` if spawn refuses), or unpack and re-pack.
- **Fixtures or agents that wrote live state files** (ORDER, state, packets, residual pins) instead of going through `of` now see `LIVE!=CURRENT` / quarantine / `wal-broken`; commit through a generation (any `of` verb) or restore with `of patch --from-current`.
- **Free-text `--cite` is refused**; cite an existing proof file (surface-run log or evidence receipt).
- **Child `constraints+` / `done_when+` no longer land.** Agents or fixtures that relied on `integrate --apply` appending them must read the escalation and run `of patch --constraints-add` / `--done-when` / `--done-when-mission`, then `of next-wave`.
- **Abbreviated flags are refused** (e.g. `of patch --constraints-a`). Spell every flag in full.
- **Writing child scratch before the first spawn** now counts as unwatched work: `of spawn` refuses without `--force-spawn --reason`.
- **`OF_ADAPTER` no longer overrides `ORDER.harness`**; use `--adapter` or `of patch --harness`.
- **`--field` / `OF_FIELD` no longer move `.orderfield/ACTIVE`**; use `of fields --use <id>`.
- Packaging: VERSION 0.9.0; skill/alias previews, release installer pin and current docs in lockstep.

### Known limits (0.9.0)

An independent re-audit of this tree still breaks these. Detail and what W9 (the deferred leader key) would and would not fix: [external-brief Known limits](docs/external-brief.md#known-limits-090).

- **Chain-valid WAL forgery or an in-place CURRENT rewrite** by a same-user process is not detected. Resume shows the forged ORDER, and the next leader `of patch` exits 0 on top of it. A forged v1 close is caught as a downgrade, but a forged v2 `CLOSE.json` whose hashes match the forged bytes is not. W9 addresses this.
- **A handoff child has leader authority.** It is outside the spawn ancestry, so `refuse_child_forge` cannot tell it from the leader.
- **Detached, delayed escape.** A spawned child that double-forks, `setsid`s, clears its env and acts after its spawn has ended can run `of patch --mission`.
- **Self-attested receipts.** A verifier/adversary can fabricate an `exit: 0` receipt for a command that never ran and close `done_when`; `--cite` checks that a file exists, not who wrote it. Not addressed by W9.
- **A raw `.orderfield/ACTIVE` write retargets a plain `of patch`** to another open field unless `OF_FIELD_STRICT=1`. Not addressed by W9.
- **A ScopeWrite REPAIR does not converge by argv alone.** After a ScopeWrite violation, `next` is `REPAIR` with target argv `of spawn --packet …`. The required revert of the out-of-scope paths is named only in `detail`. An agent that runs only `targets[].argv` re-spawns into the same INVALID verdict until someone reverts. The violation is never cleared falsely.
- **Unwatched writes.** `ScopeWrite` does not check: ignored files under heavy dirs (`node_modules`, `build`, `dist`, `.venv`, `target`, caches, …), files over 5 MiB, ignored files past the first 5,000, or a tree that is not a git work tree.
- **Sibling residuals in a writer-less wave.** `Unclaimed` exempts a wave with no spawn record and no claim at all (native subagents writing their own residuals), so there a residual for one packet can be written by another child.

## 0.8.34

CLI parser domain decomposition and root stub migration skew resolution. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.33 notes. Folder, chat, and prompt ingress are unchanged.

- **CLI parser domain decomposition:** Decomposed monolithic 975-line `build_parser` in `scripts/of/cli/__init__.py` into 6 cohesive domain subparsers (`_register_lifecycle_subparsers`, `_register_ops_status_subparsers`, `_register_ops_maintenance_subparsers`, `_register_wave_dispatch_subparsers`, `_register_wave_reduction_subparsers`, `_register_spec_subparsers`), reducing `build_parser` to 21 lines while preserving 100% equivalence across all 35 CLI subcommands and options.
- **Consolidation of collect completion hook:** Consolidated duplicated `_collect_with_unverified` handler in CLI entrypoint into a single canonical definition.
- **Root stub migration skew resolution:** Migrated legacy root stub `.orderfield/ORDER.json` to timestamped archive via `of migrate --field ord_0ba66127`, restoring `of doctor` diagnostic to clean `ok` status without silent deletion.
- **Proof:** `tests/test_kernel_cli.py` (129/129 tests passed), `tests/test_packaging.py` (`test_validate_skill_exits_zero`), `tests/test_host_ram.py`, `tests/test_quickstart.py`, `tests/test_schema_subset.py`, `tests/test_adapter_resume.py`, `tests.test_kernel_spec.CloseEvidenceGate`, `tests.test_kernel_regime.RunbookPathGate`, `of doctor` (`doctor ok`).
- Packaging: VERSION 0.8.34; skill/alias previews, release installer pin and current docs in lockstep.

## 0.8.33

Kernel invariants preservation, worktree lifecycle landing, and natural brief extraction. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.32 notes. Folder, chat, and prompt ingress are unchanged.

- **WAL wave residual and spawn preservation:** WAL manifest snapshots record all relative paths under `.orderfield/` (`residuals/wave-*`, `spawns/`), preventing unlinking of completed wave residuals and child spawn records upon subsequent mutating commands.
- **Evidence receipt regex isolation:** `CloseEvidence` prioritizes explicit top-level `artifact_sha:` and `rollback:` lines before scanning nested evidence receipt strings, avoiding spurious sha extraction from quoted receipt output.
- **Re-spawn baseline preservation:** Preserves the initial wave spawn baseline digest and `started_at` timestamp on child re-spawn, preventing `owned_write_missing` deadlocks caused by re-baselining already-modified files.
- **Worktree landing and safe removal:** Added `of worktree land --child-id <id>` to cherry-pick/merge child worktree commits into the leader HEAD, and guarded `of worktree remove` against unlanded commit deletion without `--force`.
- **Malformed residual isolation and robust replay:** Parsing wave residuals isolates malformed JSON per child; `of unpack --force` safely discards invalid residuals; eliminated brittle shell `&&` chaining in discovery replay.
- **Natural brief requirement extraction:** Natural briefs with bullet points and numbered lists are parsed as requirements without requiring rigid markdown section headers, eliminating `SPEC-EMPTY` friction for cold agents.
- **Batched plan card:** SKILL.md consolidates sequential initialization questions into a single 1-turn plan proposal card.
- **Proof:** `test_manifest_preserves_wave_residuals_across_snapshot` (`tests/test_field_wal.py`), `test_evidence_receipt_matches_deterministic_fixture` (`tests/test_evidence_receipt.py`), `test_extract_requirements_from_natural_brief_bullets` (`tests/test_kernel_spec.py`), `test_worktree_land_merges_child_commits` (`tests/test_kernel_cli.py`), `test_unpack_force_discards_invalid_residuals` (`tests/test_kernel_pack.py`).
- Packaging: VERSION 0.8.33; skill/alias previews, release installer pin and current docs in lockstep.

## 0.8.32

Live harness model discovery before recommendations.

- `of models [--adapter HARNESS] [--json]` queries installed harnesses on each invocation: Codex app-server paginated visible `model/list`, Claude control initialization, and Grok, Cursor and Antigravity model-list commands. No inference prompts or ORDER mutation.
- Reports model IDs, alias resolutions, descriptions, provider defaults/recommendations and reasoning efforts when available, with source and query time. Missing/unsupported/error stays explicit. New prices remain unknown; static prices remain dated references. Harness caches and account entitlement remain provider concerns.
- Bounded reads, output and subprocess cleanup cover success, errors and timeout. The leader must consult live metadata before recommending a model; choices still follow existing consent.
- **Proof:** `LiveModelDiscovery` (`tests/test_model_discovery.py`) / `SkillModelCatalogConsult` / `ModelCatalogHonesty`; real CLI queries against Codex, Claude, Grok, Cursor and Antigravity.
- Packaging: VERSION 0.8.32; skill/alias previews, release installer pin and current docs in lockstep.

## 0.8.31

Haken slaving authority invariants and Plan Contest lifecycle phase inheritance. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.30 notes. Folder, chat, and prompt ingress are unchanged.

- **Authority invariants (Haken Slaving Principle):** A spawned child running under `OF_CHILD` is structurally refused from forging leader authority across all mutating and transition commands: `of phase`, `of next-wave`, `of init`, `of new`, `of contend`, `of crown`, `of checkpoint`, and mutating `of spec` (`--amend`, `--revise`, `--supersede`, `--bind`, `--unbind`, `--drop`, `--sync`). The slave cannot alter the macro order parameter.
- **Plan contest phase inheritance:** `of contend` inherits the parent field's active lifecycle phase (e.g. `cut`, `build`, `verify`) when `--phase` is omitted, preserving mother-context phase continuity across candidate sibling fields instead of unconditionally resetting to `explore`.
- **Proof:** `ChildForgeLeaderVerbs.test_patch_close_integrate_refuse_when_of_child_set` (testing `phase`, `next-wave`, `init`, `new`, `contend`, `crown`, `checkpoint`, `spec --amend` refusal under `OF_CHILD`) / `ContendOpensSiblings.test_contend_inherits_parent_phase_when_omitted` (`tests/test_contest.py`).
- Packaging: VERSION 0.8.31; skill/alias description preview `v0.8.31. Use when…`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.30 notes.

## 0.8.30

Plan contest, mother-context compile, and evidence over claims. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.29 notes. Folder, chat, and prompt ingress are unchanged.

- **Plan contest:** `of contend --candidates N` opens candidate sibling fields sharing one brief; `of crown --contest ID` ranks them by `of contrast` blocking count and crowns a strict, above-floor winner (ties and below-floor fields exit 2 for a human). ACTIVE moves to the winner, its ORDER records the ranking, losers move to `.orderfield/archive/<id>/` with a `CONTEST.json` trail. Selection by the field, not debate.
- **Mother-context compile:** `of init` / `of new` `--chat-capture-file <path|->` + `--cite <rel>` (repeatable) pin conversation exports and linked docs into the contract with kernel-computed shas; the chat hold clears with that evidence. `of contend` inherits the parent pins into every candidate.
- **Evidence over claims:** a `done` residual without `artifact_sha` gets it computed by the kernel at spawn exit / collect (`(kernel)` stamp; a wrong child sha stays INVALID). Collect pins residual bytes (`ResidualPin`) and refuses leader edits with a re-written `.invalid.txt` sidecar. Sensor roles run read-only commands under default trust (`SensorTrust` allowlist on claude/qwen/opencode, sandbox on codex, WARN elsewhere). `of close` promotes `FINAL.md` + `deliverables/` before the scratch wipe and names the ACTIVE fallback. `CloseEvidence` errors name `field=` + `rule=`; read-only roles may omit `rollback:`. Empty explore briefs seed `DONE-NNN` from `--done-when`.
- **Honesty:** dead `protocol_learning_lines` removed; docs match the render omission (`#337`). The Campo election/quorum/roster machinery was reviewed and deliberately not ported.
- **Proof:** `ContendOpensSiblings` / `CrownSelectsByContrast` / `CompileMotherContext` / `SpawnDryRunPath` / `CloseFallbackAndStub` / `DoneWhenSeedTest` / `DoneWhenSeedCli` / `DeliverableClose` / `SensorTrustProfile` / `CloseEvidenceGate`.
- Packaging: VERSION 0.8.30; skill/alias description preview `v0.8.30. Use when…`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.29 notes.

## 0.8.29

One red check is the order parameter. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.28 notes. Folder, chat, and prompt ingress are unchanged.

- **Reuse, not a new verb:** `resume` still prints `next`. Green is `.orderfield/checks/<id>.json` with `"pass": true` and a matching `id`. A cited residual (`artifact_sha`) does not clear the check. While a touched requirement is red, `CONTINUE` stays on that child and id. Two red waves on that id set `escalate_up` (`spawn_blocked`) and do not open a sibling. After `of patch` bumps the rev, the same child is retried. The next unowned id follows specification order, not a surface rank. Every active requirement green prints `STOP`. No requirements: the legal next stands.
- **Child prompt:** a packet with `owns_requirements` carries only those requirement texts. It does not tell the child to read `SPEC.md` in full. The file on disk remains.
- **Honesty:** this is not a coverage win over one context. A seven-module yard tied a single agent at 7/7 external checks; that agent used one run and this walk used seven. It does change the printed next versus 0.8.28.
- **Proof:** `ReplayPolicy.test_red_requirement_stays_with_the_same_child` / `test_second_red_escalates_without_opening` / `test_cited_residual_does_not_clear_the_red` / `test_green_walk_names_every_requirement_then_stops` / `test_owned_prompt_omits_the_other_requirement` / `test_no_requirements_keeps_next_wave_after_a_drop` / `test_one_wave_keeps_next_wave`.
- Packaging: VERSION 0.8.29; skill/alias description preview `v0.8.29. Use when…`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.28 notes.

## 0.8.28

Printed next names the requirement when one exists. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.27 notes. Folder, chat, and prompt ingress are unchanged.

- **Reuse, not a new verb:** `resume` still prints `next`. With binding requirements, a red residual (`done` without `artifact_sha`, or blocked) prints `CONTINUE` for the same child and the same id. A green residual prints `OPEN` with the next unowned id. Two red waves on the same id may open another id, and that red still blocks contrast. Every requirement green prints `STOP` (`of contrast`, do not pack). No requirements: the legal next stands.
- **Honesty:** this does not ingest a plan, a chat, or a prompt. It does not follow plan heading order. Green is a cited residual, not an external check.
- **Proof:** `ReplayPolicy.test_red_requirement_stays_with_the_same_child` / `test_second_red_opens_without_closing` / `test_green_walk_names_every_requirement_then_stops` / `test_no_requirements_keeps_next_wave_after_a_drop` / `test_one_wave_keeps_next_wave`.
- Packaging: VERSION 0.8.28; skill/alias description preview `v0.8.28. Use when…`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.27 notes.

## 0.8.27

Roast cut: abandoned exit, close cite, empty SPEC honesty, learnings scope, shared-worktree refuse, packet bind, ORDER tamper refuse, #328 oracle packaging. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.26 notes.

- **Reuse, not a new verb:** `of close --abandoned --reason TEXT` stamps `CLOSE.json` verdict `ABANDONED` so `of gc --archive-field` can move idle open homes without contrast theater. Doctor OPEN_NOTE names that path.
- **Reuse, not a new verb:** `of spec --verified-contract ID --cite <path-or-command>` stores `proof_cite` / optional `proof_sha`. Honor-system stamp without a cite is refused.
- **Honesty:** empty SPEC + empty requirements is `SPEC-EMPTY` in contrast blocking and close refuse (not invented FAILED/PAIR). Free-prose `NAMED_INVARIANT_CUES` extraction is gone; headed Rules bullets + `python -m` + `of spec --add` remain.
- **Learnings:** resume shows this-repo protocol/field only, capped at 8. Child prompts no longer inject the protocol store.
- **Ownership:** second unsheltered implementer refuses at pack (`SharedWorktree`); `of pack --force` overrides.
- **Packet bind:** packets store `order_bind` (sha256 of constraining ORDER fields). Notes/hints/band bump `rev` but do not stale flying children. Constraining patches still refuse while spawned.
- **WAL:** live `ORDER.json` that disagrees with CURRENT refuses before rematerialize (same class as SPEC tamper).
- **#328:** `scripts/skill_artifact_prove.py` is on the install skill surface; missing oracle WARNs and skips instead of crashing collect/spawn.
- **Printed next:** `of migrate --field <id>` parses; multi-field roster speak names that form. RootStub migrate hint includes `--field`.
- **Proof:** `ClosedFieldArchiveTrail.test_abandoned_close_then_archive` / `SpecEmptyCloseGate` / `SemanticExtract.test_free_prose_deadline_is_not_a_timeout_contract` / `SharedWorktreePack.test_second_implementer_without_worktree_refuses` / `PatchRevStaleFlying.test_patch_notes_while_flying_does_not_refuse` / `OrderLiveTamperRefuse` / `SkillArtifactProve.test_missing_oracle_warns_and_skips` / `InstallScript.test_dest_is_skill_surface_not_repo`. `#328`.
- Packaging: VERSION 0.8.27; skill/alias description preview `v0.8.27. Use when…`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.26 notes.

## 0.8.26

Plan invent baseline. Shared `docs/plans` trees no longer false-positive `plan_fidelity invent` HOLD. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.25 notes.

- **Reuse table (design-first):** `PlanIngress.invented()` in 0.8.25 returned every `docs/plans/**/*.md` not in the pin set. Monorepos with a shared plans tree HOLD invent on every pack (`#326`).
- **Reuse, not a new verb:** On pin/materialize/`apply`, write `.orderfield/plan-baseline.json` (sorted `plan_tree_rels` at pin time). `invented()` = `plan_tree_rels(now) − baseline − allowed`. Pre-existing plans are never invent. New MD after pin is invent. No `of plan`. No new ORDER key.
- **Deep module:** invent stays inside `PlanIngress`. Init / pack / doctor / close keep calling that helper. CLI surface is unchanged.
- **Proof:** `PlanIngressUnit.test_shared_tree_preexisting_not_invent` / `test_after_pin_new_plan_is_invent` / `test_invent_path_hold` (invented file created after baseline) / `PlanIngressGate.test_shared_tree_does_not_invent_hold_pack` / folder mode with shared tree still green. C-111 extended. No new C-ID (honesty cap). `#326`.
- Packaging: VERSION 0.8.26; skill/alias description preview `v0.8.26. Use when…`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.25 notes.

## 0.8.25

Plan ingress fidelity. A detailed prompt/chat/folder plan is the disk contract (verbatim or cited), not a thin SPEC plus an invented `docs/plans` MD. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.24 notes.

- **Reuse table (design-first):** `PlanCoverage` / `PlanDocSync` / `PlanWriteBack` / `discard_disposable_ingest` already cite, pin `keep <rel> coverage honest`, and write back on green collect. Paste / `@folder` is not heading-ingest (#312). The remaining gap is materialize-then-cite (`#324` / epic `#311`).
- **Reuse, not a new verb:** `PlanIngress` classifies `folder|chat|prompt` (heuristic + `plan_ingress` cue), promotes a prompt body **verbatim** to `docs/plans/<owner>/` or `.orderfield/plan-source.md`, pins `plan_source <rel> sha=<hex>`, then discards disposable ingest. Folder cites existing paths only. Chat without a capture speaks next. `plan_fidelity gap|invent` HOLDs pack (default ON once prompt/chat source is pinned). No `of plan`. No `ORDER.plan_source` key. No supervisor / `RUNTIME_OWNERSHIP`.
- **Deep module:** init / pack / doctor / close call `PlanIngress` (mode + materialize + hash + fidelity). Complexity stays in that helper; the CLI surface is unchanged.
- **Skill drives the cut:** classify mode → enough? → gather/ask gaps (pstack) → only then ORDER. Materialize+fidelity before pack. `/of` one paragraph. CHILD: do not invent a parallel plan MD. Core stays under 20KB.
- **Proof:** `PlanIngressUnit` / `PlanIngressGate` / `SkillPlanIngress` / `recovery/plan-ingress-promote` / `recovery/plan-ingress-fidelity` / `recovery/plan-ingress-folder` / `recovery/plan-ingress-chat`. Verbatim promote bytes+sha; invent-path HOLD; fidelity gap HOLD; folder creates no new plan file; chat without capture speaks next; paste-without-promote stays honest. C-111 extended. No new C-ID (honesty cap). `#324`.
- Packaging: VERSION 0.8.25; skill/alias description preview `v0.8.25. Use when…`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.24 notes.

## 0.8.24

Single integration folding remaining open PRs onto main after `#304` (agent-band) and `#315`/`#316` (`CHILD.md`). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.23 notes. One CI covers features + PackagingBump.

- **Proof:** `InstallScript.test_orca_qwen_dirs_get_skill` / `test_dest_is_skill_surface_not_repo` / `SkillSurfaceCore.test_install_skill_surface_list_names_child_not_slave`. Dest allowlist matches adapter matrix (orca/qwen); dest is skill surface only; copy `CHILD.md`. `#291` / PR `#302`.
- **Proof:** `WaveEndBothRolesProof` / `SkillWaveEndBothRoles`. Stored-yes `ORDER.evaluator_consent` packs both review roles after implementer settle before next-wave. Stored no skips. Refuse HOLD. Green DriveAfterIntegrate. `#280` / PR `#303`.
- **Proof:** `PlanIngestGate` / `PlanWriteBackGate` / `SkillPlanFirstOrder` / `SkillPlanWriteBack` / `recovery/plan-ingest-paste`. Cited on-disk plan ingest + green-collect write-back. `#312` / `#313` / PR `#314`.
- **Proof:** `ReadmeProductSurface` / `QuickstartTest`. README **When NOT** + glance install on the front page. `#307` / `#308` / PR `#317`.
- **Proof:** `ObservationPackProof` / `SkillObservationPack` / `recovery/observation-pack`. Oversized residual speak is handle + excerpt; full file stays on disk; receipt markers not stripped. `#283` / PR `#319`.
- **Proof:** `WaveReviewScopeProof` / `SkillWaveReviewScope`. Large N / bands `5-10` / `10-50` scoped to this-wave owns-path / published set. Band `1-4` stays full residual. `#282` / PR `#320`.
- **Proof:** `EvidenceReceiptGate` / `EvidenceReceiptCollect` / `SkillEvidenceReceipt` / `recovery/evidence-receipt`. Deterministic receipt gate; cited tamper is collect INVALID. Wave-end verifier prefers receipts + published artifacts. `#284` / PR `#321`.
- **Subtract:** SKILL / appendix no longer teach “gate or fallback original” as collect-green. Cited receipt must ACCEPT. Emit FALLBACK keeps the original archive only. `SkillEvidenceReceipt`.
- **Proof:** `SkillProductBar`. Teaching-only (#323 design A): design-twice, deep modules, unittest/CI green is not Ready. No new verb. No kernel change.
- Packaging: VERSION 0.8.24; skill/alias description preview `v0.8.24. Use when…`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.23 notes. Folded remaining PRs `#317` `#319` `#323`. `#302` / `#303` / `#304` / `#314` / `#315` / `#316` / `#320` / `#321` already on main. `#323` teaching-only design A on this line.

## 0.8.23

Morning cut folding Ready PRs `#295`–`#301` onto main after `#293` (plan-first ORDER, already merged). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.22 notes. No VERSION bump for `#281` (already on this line).

- **Proof:** `CloseEvidenceGate` / `OwnedWriteGate` / `recovery/close-evidence-product-sha`. Implementer/`--owns-path` hashes owned product, not scratch. Empty owns-path is `owned_write_missing`. Mtime-only is not a write. `#286` / PR `#295`.
- **Proof:** `WriteFloorMatrix` / `WriteFloorCli` / `SkillWriteFloor`. Residual write-floor default for capable adapters; unsupported rows WARN + named next. `#294` / PR `#296`.
- **Proof:** `SkillAliasPointer` / `SkillSurfaceCore`. `/of` is a pointer, not a second contract. Appendix loads by verb. `AGENTS.md` keeps rules 0–10 + docs table. `#287` / PR `#297`.
- **Proof:** `EvaluatorPacketProof` / `ArtifactProveCollectGate`. `ORDER.evaluator_consent` via `of patch --evaluator-consent`. Collect fail-closed on FACTIBLE without product bytes. `#288` / PR `#298`.
- **Proof:** `IssueConfirmLock` / `SkillIssueConfirm`. Create needs TTY yes or human `HITL.md` then `--confirm`. Bare `--confirm` is not HITL. `#290` / PR `#299`.
- **Proof:** `SkillInitAskSkip`. Small 1-2 exclusive-slice bump/obvious skips theater init asks. Large stores `--evaluator-consent`; stored yes → pack+spawn both. `#289` / PR `#300`.
- **Proof:** `ResidualSchemaContracts.test_public_schema_declares_docs_sync`. Public `proposed_patch.docs_sync` is `pending|done`. `#292` / PR `#301`.
- **Reuse, not a new verb:** skill-surface `SLAVE.md` renamed to `CHILD.md`. Hosts still load SKILL only. Field copy stays frozen `.orderfield/SLAVE.md` (`slave_md_path()` reads `CHILD.md`; `ensure_field_slave_md` still writes the protocol path). No stub. No appendix fold. No new verb. No schema rewrite. Compose with `#302` dest list: copy `CHILD.md`, not `SLAVE.md`. `#310` / epic `#306`.
- **Proof:** `validate-skill.sh` requires `CHILD.md`; `SkillSurface` names it; dest install has `CHILD.md` and no skill-root `SLAVE.md`; child/residual teaching tests still read `CHILD.md`. `#310`.
- **Proof:** `HostRamSuggestBand` / `AgentBandUnit` / `AgentBandCli` / `SkillAgentBand`. Init stores agent-band + optional multi-model once; host RAM suggests a band; children default medium. Not a spawn hard-cap. `#281`.
- **Proof:** `EvidenceReceiptGate` / `EvidenceReceiptCollect` / `SkillEvidenceReceipt` / `recovery/evidence-receipt`. Archive exact build/test bytes; deterministic receipt gate accepts or falls back; cited tamper is collect INVALID (not green). Wave-end verifier prefers receipts + published artifacts. No VERSION bump. `#284` / `#278` / `#251` / `#280`.
- **Reuse, not a new verb:** `install.sh` dest allowlist adds orca/qwen (same `.$h/skills/orderfield`; `SkillVersionSkew` scans them). Dest copy is the skill surface only (SKILL + scripts/of + schemas + references + VERSION/`install.sh`/`CHILD.md`/`of/`/`README.md`) — not the git tree. Child contract is `CHILD.md` (not `SLAVE.md`). Skill/alias description is Pedro glance `v0.8.23. Use when…` (metadata.version stays VERSION). Compose with #287 / #297 (alias is a pointer). No VERSION bump. `#291`.
- **Proof:** `InstallScript.test_orca_qwen_dirs_get_skill` / `test_global_orca_qwen_on_path_creates_dests` / `test_dest_is_skill_surface_not_repo` / `SkillSurfaceCore.test_install_skill_surface_list_names_child_not_slave` / `VersionedDescription` / `SkillFrontmatterQuotedGate`. `#291`.
- **Proof:** `WaveEndBothRolesProof` / `SkillWaveEndBothRoles`. After implementer settle, stored-yes `ORDER.evaluator_consent` packs both review roles on that wave residual before next-wave (`EvaluatorPacket.due` / `gate_action`). Stored no skips. Refuse HOLD. Green DriveAfterIntegrate. No VERSION bump. `#280`.
- **Reuse table (design-first):** `EvaluatorPacket` already stores start consent on `ORDER.evaluator_consent`. `#304` writes `ORDER.agent_band`. Large-N reviewers cite a scoped set (`#282`).
- **Reuse, not a new verb:** `ReviewScope` inherits this wave owns-path / published set (`1-4` or N≤4 full; `5-10` / `10-50` or N>4 scoped). Packet `review_scope` is a cite set, not `owns_paths`. Reads `#304` `agent_band.band`. No VERSION bump.
- **Proof:** `WaveReviewScopeProof` / `SkillWaveReviewScope`. C-080 extended. `#282` / compose `#280`. Design: `docs/features/kernel/wave-review-scope.md`.
- Packaging: VERSION 0.8.23; skill/alias description preview `v0.8.23 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.22 notes. Folded PRs `#295`–`#301`. `#293` already on main. `#281` / `#280` / `#284` land on the same line (no bump). `#310` is not PackagingBump.

## 0.8.22

Kernel + skill work that landed on main after the published v0.8.21 tag (`fa507f6`, #266) while still claiming 0.8.21 lockstep: pack size-note claims write only after the packet is on disk (`SliceLint`; `#267`). PAIR `--verified-contract` without `--both-sides` refuses and does not stamp (`PairVerifiedContractRefuse`; `#268`). agy/grok spawn isolate host global MCP by default (`HostMcp`; `#269`); pulse prints `cpu=` on `no writes yet`. Implicit spawn refuses when detect is present:none (`SpawnAdapterMissing`; `#273`). Pulse / resume name **not spawned** when packed children have no spawn record / no live pid — do not print `running` + residual MISSING as if flying (`InFlightSignal`; `#274`). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.21 notes.

- **Reuse table (design-first):** `SliceLint.long_note` already prints the ≥800 advisory. The remaining gap is that note claiming `The packet was still written` before pack can still die (`stale packets` / owns-path overlap) (`#267`).
- **Reuse, not a new verb:** emit the write-success clause only after the packet is on disk. Failed pack keeps the size advisory without the false write. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** appendix / troubleshooting keep the advisory; do not treat the size note as proof the packet exists.
- **Proof:** `SliceLintGate.test_failing_pack_does_not_claim_packet_written`. C-104 extended. No new C-ID (honesty cap). `#267`.
- **Reuse table (design-first):** `_cmd_spec_locked` already gated PAIR + `die()`. The remaining gap is `--verified-contract ID` without `--both-sides` looking like success while `verified_contract` does not move (`#268`).
- **Reuse, not a new verb:** same `die()` path as `--surface` without `--add`. PAIR without `--both-sides` exits nonzero, names `--both-sides`, leaves the seal count unchanged. `--both-sides` still seals. ContractSurface hide names id prefix or text cue. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** contrast / spec rows already teach PAIR `--both-sides`. The refuse is now unmistakable.
- **Proof:** `PairVerifiedContractRefuse`. C-047 extended. No new C-ID (honesty cap). `#268`.
- **Reuse table (design-first):** `spawn_env` / `OperatorAction` already allowlist the child env. `pulse_once` already names `spawned (no writes yet)` + `pid=`. agy has no `--no-mcp`; headless `-p` blocks on host `~/.gemini` / `~/.grok` MCP (`#269`). Pulse cannot tell hung (0% CPU) from starting.
- **Reuse, not a new verb:** `HostMcp` isolates agy/grok host MCP by default (empty overlay HOME under packet scratch). `OF_SPAWN_MCP=inherit` opts in (ask; speak + `mcp_mode`). `proc_pcpu` is one `ps` sample on `no writes yet`. No `--no-mcp` argv. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach isolate default + inherit opt-in + pulse `cpu=`. Core stays under the 20KB cap.
- **Proof:** `HostMcpIsolate` / `PulseActivity.test_pulse_no_writes_yet_names_cpu` / `SkillHostMcp`. C-067 extended. No new C-ID (honesty cap). `#269`.
- **Reuse table (design-first):** `AdapterDetect` already inventories present/missing. `pick_adapter` already falls to generic. `cmd_spawn` already has explicit `--adapter generic` paste-handoff. Resume already names packed-only `SPAWN` (not ALIVE). The remaining gap is present:none silently becoming `mode=handoff` so a multi-child pack looks like a spawned wave (`#273`).
- **Reuse, not a new verb:** `SpawnAdapterMissing` WARNs a second `of pack` and refuses implicit `of spawn` when detect is present:none. Explicit `--adapter generic` / `OF_ADAPTER=generic` stays the paste path. Detect/doctor print HOLD + named next. Resume SPAWN detail no longer equates handoff with spawn. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach present:none → HOLD; do not pack a second child; handoff-to-self ≠ spawned child / dogfood. Cloud without an adapter is single-session only.
- **Proof:** `SpawnAdapterMissingGate` / `SkillSpawnAdapterMissing`. C-009 extended. No new C-ID (honesty cap). `#273`.
- **Reuse table (design-first):** `child_pulse_verdict` already returns `PACKED` without spawn/scratch. `resume_next_lines` already names `next SPAWN`. `SpawnRecord.present` / `live_pid` already exist. The remaining gap is pulse / status / resume printing `running` + residual MISSING for packed-never-spawned children (`#274`).
- **Reuse, not a new verb:** `InFlightSignal.packed_only` / `PACKED_CHROME` / `parked_reason=not_spawned`. Banner key is `packed` when every flying verdict is `PACKED`. Quote-PULSE speak is spawned flying only. Machine `residual` stays MISSING. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `PACKED` / not spawned / next SPAWN — residual MISSING is not a live child. Do not quote-PULSE. Core stays under the 20KB cap.
- **Proof:** `PackedOnlyNotAlive` (packed-without-spawn vs spawned-no-residual) / `SkillPackedOnlyStatus`. C-119 / C-124 / C-142 / C-152 extended. No new C-ID (honesty cap). `#274`.
- **Reuse table (design-first):** `PlanDocSync.cited` already names living `docs/plans/…`. Pack already binds `--owns-requirement` / `--owns-path`. SPEC `requirement_coverage_errors` only sees indexed IDs. The remaining gap is a mega-plan heading the leader never packed (`#279` / epic `#278`).
- **Reuse, not a new verb:** `PlanCoverage` extracts `##` / `###` heading IDs from cited plans + SPEC.md and WARNs `plan_cover orphan` on doctor / close `--checklist` / integrate. Not FAIL. Not a close gate. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach high effort on ORDER only; implementer slices stay medium; pstack cherries as ORDER bias (not essays). Core stays under the 20KB cap.
- **Proof:** `PlanCoverageUnit` / `DoctorPlanCoverage` / `SkillPlanFirstOrder` / `recovery/plan-first-coverage`. C-111 extended. No new C-ID (honesty cap). `#279`.
- **Reuse table (design-first):** `PlanCoverage` already extracts cited `##` / `###` IDs and WARNs orphans. `PlanDocSync.cited` already names `docs/plans/…`. The remaining gap is unused on-disk plans (chat `@folder` / paste never become field-owned) (`#312` / epic `#311` / `#278`).
- **Reuse, not a new verb:** init / first SPEC identity reads cited on-disk plan files or directories, pins `keep <rel> coverage honest` on constraints, and prints `plan_ingest N headings`. SPEC.md / `--source` paste / `@folder` is not ingest. Pack emits leftover IDs (`plan_cover bias` when the slice claims none). Constraint `plan_cover fail-closed` HOLDs `of close`. WARN default. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`. No VERSION bump.
- **Skill drives the cut:** SKILL / appendix teach put the plan on disk, cite the path, high effort on ORDER; `@folder` is optional context only. Core stays under the 20KB cap.
- **Proof:** `PlanCoverageUnit` / `PlanIngestGate` / `SkillPlanFirstOrder` / `recovery/plan-first-coverage` / `recovery/plan-ingest-paste`. C-111 extended. No new C-ID (honesty cap). `#312`.
- **Reuse table (design-first):** ingest already maps `owns-requirement` ↔ heading (`PlanCoverage`). `PlanDocSync` already cites the user plan path. `OwnedWrite` / `CloseEvidence` already refuse false-green. The remaining gap is residual-done while the cited plan MD stays stale (`#313` / epic `#311` / `#278`).
- **Reuse, not a new verb:** `PlanWriteBack` surgically patches checkboxes / `Status:` / trailing `Shipped:` on collect of a green mapped heading. Fail-closed without OwnedWrite / close evidence. HITL if the plan is outside the project root or not cited. `docs_sync=done` only after plan bytes change or explicit skip. User plan path wins. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`. No VERSION bump.
- **Skill drives the cut:** SKILL / appendix / CHILD teach write-back after green collect; do not invent completion; do not rewrite the whole plan. Core stays under the 20KB cap.
- **Proof:** `PlanWriteBackUnit` / `PlanWriteBackGate` / `SkillPlanWriteBack`. C-111 extended. No new C-ID (honesty cap). `#313`.
- **Reuse table (design-first):** `CloseEvidence.errors` already SHA-256s a file and refuses captions. `OwnedWrite.errors` already refuses zero writes under a **set** owns-path (`#251`). The remaining dual-truth hole is hashing scratch `notes.md`, skipping empty implementer owns-path, and greeting a `touch` as a write (`#286`).
- **Reuse, not a new verb:** proof file prefers owns-path / published path over `.orderfield/work/scratch/`. Empty targets + implementer is `owned_write_missing`. Spawn records `owned_sha`; collect compares bytes, not mtime. `COMMAND_RE` drops a bare filename. No `of prove`. No supervisor. `#284` receipts stay a later layer.
- **Skill drives the cut:** SKILL / `/of` / SLAVE / appendix teach product SHA, empty owns-path refuse, mtime-only is not a write. Core stays under the 20KB cap.
- **Proof:** `CloseEvidenceGate` / `OwnedWriteGate` / `recovery/close-evidence-product-sha`. C-033 extended. No new C-ID (honesty cap). `#286`.
- **Reuse table (design-first):** `_TRUST_FLAGS` / `YOLO_FLAGS` / `OperatorAction` / `CodexWorktree` already exist. The remaining gap is conservative default leaving residual-producing children in print-mode (`#294`). Claude `settings.local.json` was the dogfood trigger; the cut is every adapter OF claims to spawn.
- **Reuse, not a new verb:** `WriteFloor` applies `auto-edit` by default for claude/codex/agy/qwen. cursor/grok/opencode/orca/generic speak WARN + named next (no invented flags). `OF_TRUST=conservative` opts out. `yolo` stays OperatorAction. Host allow-lists are read-only advisory. Spawn meta records `trust` + `write_floor`. No ORDER schema. No VERSION bump.
- **Skill drives the cut:** SKILL / `/of` / appendix / adapters.md teach the full matrix. Core stays under the 20KB cap.
- **Proof:** `WriteFloorMatrix` / `WriteFloorCli` / `CodexRecordedWorktree` / `SkillWriteFloor`. C-066 extended. No new C-ID (honesty cap). `#294`.
- **Reuse table (design-first):** `SkillSurface` already capped `SKILL.md` at 20KB. The remaining gap is the `/of` alias as a 22KB second contract, appendix “read the whole file before pack,” and `AGENTS.md` as an always-on changelog (`#287`; compose with `#278`–`#284`; residual speak handles are `#283`).
- **Reuse, not a new verb:** same `SkillSurface` + `validate-skill.sh` gate now caps the alias (20KB, description ≤1024). Core target ≪ 18KB. Appendix stays on disk, loaded by verb. `AGENTS.md` keeps rules 0–10 + docs table. No VERSION bump. No second skill product.
- **Skill drives the cut:** hosts that only load `SKILL.md` keep working; `/of` loads sibling `SKILL.md`. Not a second contract.
- **Proof:** `python3 scripts/skill_surface.py` + `bash scripts/validate-skill.sh` + `SkillAliasPointer` / `SkillSurfaceCore`. C-150 extended. No new C-ID (honesty cap). `#287`.
- **Reuse table (design-first):** `EvaluatorPacket` already printed ask/landed. The remaining gap is “Consent is stored at start” with no ORDER key, so `#280` cannot read consent and packaging greened on docstring substrings (`#288`).
- **Reuse, not a new verb:** `ORDER.evaluator_consent` (`yes`/`no`) via `of patch --evaluator-consent`. Missing key is evaluator `unset` (not ask). `review_errors` documents the fail. Close stays Partial (C-080). `#280` reads this key.
- **Reuse, not `of prove`:** `SkillArtifactProve.errors` is a collect hook. Named residual field `published_artifact: <relpath>` (or a non-scratch `result_ref`). FACTIBLE/CUMPLE without product bytes is INVALID. Occupancy only when `required_window` is present. No hospital solver.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `--evaluator-consent` and `published_artifact:`. Subtract store-on-`--done-when-mission` theater.
- **Proof:** `EvaluatorPacketProof.test_missing_consent_is_unset_not_ask` / `test_consent_no_skips` / `ArtifactProveCollectGate.test_factible_without_product_bytes_fails_closed`. Packaging tests no longer green solely on docstring substrings. No new C-ID (honesty cap). No VERSION bump. `#288`.
- **Reuse table (design-first):** `IssueConfirm` already owns TTY y/N and `--confirm`. `OF_CHILD` already refuses child submit. `--dry-run` already previews argv. Leader scratch already lives at `work/scratch/leader/`. The remaining gap is a confused deputy: cloud/headless can pass `--confirm` without a human utterance (`#290`; cite `#193`).
- **Reuse, not a new verb:** headless/cloud (`CURSOR_AGENT` or non-TTY) needs a human `HITL.md` (first non-empty line `y`/`yes`) then `--confirm`. Interactive TTY confirm stays. Child still refused. Bare `--confirm` is not HITL. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`. No VERSION bump.
- **Skill drives the cut:** SKILL / `/of` / appendix teach TTY or `HITL.md`+`--confirm`. Dry-run is not HITL. Core stays under the 20KB cap.
- **Proof:** `IssueConfirmLock` (bare `--confirm` non-TTY/cloud refuses; TTY or `HITL.md` yes allows; dry-run unchanged). `IssueCli` submit still needs the note; `OF_CHILD` + note still refuses. `SkillIssueConfirm`. No new C-ID (honesty cap). `#290`.
- **Reuse table (design-first):** `SkillLeaderInitiative` / `SkillHarnessAsk` / `SkillModelCatalogConsult` / `EvaluatorPacket` already own the four init asks. Appendix already called a single obvious pack not those beats. The remaining gap is the SKILL hot-path **must-ask** pile on a 1-2 slice bump (`#289`).
- **Reuse, not a new verb:** closed `InitAskSkip` table. Small (1-2 exclusive slices; bump / obvious; owners known) skips catalog + cheap/frontier + mix + evaluator. Stay session. detect present or HOLD (`#273`). contrast → close. No silent mix. No silent reviewers. Large keeps the four; store `--evaluator-consent`; stored yes → pack+spawn both. `#281` agent bands later — that menu is out of scope. No VERSION bump. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach InitAskSkip. Core stays under the 20KB cap.
- **Proof:** `SkillInitAskSkip`. C-137 / C-143 / C-080 extended. No new C-ID (honesty cap). `#289`.
- **Reuse table (design-first):** SLAVE / PlanDocSync / SchemaHomeHint already teach `proposed_patch.docs_sync` (`pending|done`). `proposed_patch` already has `additionalProperties: true`, so collect accepts the key. `#234` already shipped object-form additionalProperties honesty. The remaining gap is that public `properties` omit `docs_sync`, so cold agents reading the schema miss the taught key (`#292`).
- **Reuse, not a new verb:** declare `docs_sync` on `proposed_patch.properties` (`enum: pending|done`). Codex derivative stays lockstep. The object stays open. Not a close gate. No new CLI / residual-key regime / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** no new user-facing surface. SLAVE / appendix already name the home.
- **Proof:** `ResidualSchemaContracts.test_public_schema_declares_docs_sync` / `test_docs_sync_typo_does_not_become_legal_key`. C-139 extended. No new C-ID (honesty cap). `#292`.
- Packaging: VERSION 0.8.22; skill/alias description preview `v0.8.22 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.21 notes. These five cuts merged after the v0.8.21 tag (`#267`–`#274` / PRs `#270`–`#276`). Plan-first (`#279`), CloseEvidence (`#286`), write-floor (`#294`), skill load-tax (`#287`), evaluator consent (`#288`), HITL.md (`#290`), InitAskSkip (`#289`), and docs_sync schema (`#292`) landed on the same heading after that lockstep.

## 0.8.21

Kernel + skill work that landed on main after the published v0.8.20 tag (`522a153e`, #265) while still claiming 0.8.20 lockstep: after wave settle (`in_flight=0` + printed `next`), auto-continue that next — no poke (`SkillWaveSettleAutoContinue`; `#263`). Pack WARNs `owns_path_empty` / `owns_path_incomplete` when `--owns-path` misses `--slice` paths (`OwnsPathCoverage`; `#257`). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.20 notes.

- **Reuse table (design-first):** `DriveAfterIntegrate` / `resume_next_lines` already print idle `next`. EvaluatorPacket is already store-at-start. Wave-end `of learn` already exists. The remaining gap is a leader who waits for ok / `!of pulse` / ¿seguimos? after `in_flight=0` (`#263`).
- **Reuse, not a new verb:** skill/hot-path only. `in_flight=0` + printed `next` → execute that next. HITL only on kernel refuse, stored consent no, or named init-time asks. Learnings after close only. Forbidden: bare ok/dale as keepalive. No `of continue`. No supervisor. No `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach auto-continue after wave; no poke. Core stays under the 20KB cap.
- **Proof:** `SkillWaveSettleAutoContinue` + `SkillSurface` pointers/markers lock the teaching. Packaging skill-size gate. No new C-ID (honesty cap). `#263`.
- **Reuse table (design-first):** `--owns-path` / `owns_paths_overlap` already isolate same-wave writers. `SliceLint` / `SharedWorktree` already WARN without refusing. Collect-time zero owned writes is `#251` / `#252` (`OwnedWrite`) — do not reimplement. The remaining gap is pack-time incomplete `--owns-path` vs `--slice` deliverables (`#257`).
- **Reuse, not a new verb:** `OwnsPathCoverage` extracts slash-containing slice tokens and WARNs `owns_path_incomplete` / implementer `owns_path_empty`. Packet still written. Explorer without `--owns-path` stays silent. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `--owns-path` must cover every path `--slice` names. Parallel ark-check noise is project harness — note only.
- **Proof:** `OwnsPathCoveragePack` / `SkillOwnsPathCoverage`. C-050 extended. No new C-ID (honesty cap). `#257`.
- Packaging: VERSION 0.8.21; skill/alias description preview `v0.8.21 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.20 notes. These two cuts merged after the v0.8.20 tag.

## 0.8.20

Kernel + skill work that landed on main after the published v0.8.19 tag (`4ebb4d5`, #250) while still claiming 0.8.19 lockstep: implementer / `--owns-path` `status=done` with zero owned writes cannot collect (`OwnedWrite`; `#251`). `escalate_up` unblock is one `of patch --<flag>` (`rev` must exceed N) then `of next-wave` (`EscalateUnblock`; `#254`). Mid-flight `of patch` while spawned children fly refuses HOLD (`PacketRevStale.refuse_patch`; `#253`). Never chain pack|spawn|next-wave (`#255`). Live pid + long QUIET + no residual names HITL HOLD (`LiveQuietStuck`; `#256`). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.19 notes.

- **Reuse table (design-first):** `CloseEvidence` already requires artifact SHA + rollback. Collect already validates identity and `result_ref`. The remaining gap is implementer / `--owns-path` `status=done` with zero writes under those paths (`#251`).
- **Reuse, not a new verb:** `OwnedWrite` is collect INVALID `owned_write_missing`. Explorer / adversary / verifier without `--owns-path` skip. Artifact mtime, not status prose. No `of prove`. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach implementer/`--owns-path` needs a write under owns-path/worktree since spawn.
- **Proof:** `OwnedWriteGate` / `SkillOwnedWrite`. No new C-ID (honesty cap). `#251`.
- **Reuse table (design-first):** `escalate_up` already sets `spawn_blocked`. `next-wave` already clears after a legal patch. The remaining gap is resume looping HOLD without naming the unblock (`#254`).
- **Reuse, not a new verb:** `EscalateUnblock` printed next names `of patch --<flag>` (`rev` must exceed `blocked_at_order_rev`) then `of next-wave`. Flying spawned: HOLD / collect then patch. Packed-only leftover may still patch. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `escalate_up` ≠ stop.
- **Proof:** `EscalateUnblockNext` / `SkillEscalateUnblock`. No new C-ID (honesty cap). `#254`.
- **Reuse table (design-first):** `ORDER.rev` already bumps on every successful `of patch`. `PacketRevStale` already names `UNPACK --FORCE` after identity-stale + flying. `of spec --add` / `--amend` already `emit_note` when packed children exist. The remaining gap is `of patch` succeeding mid-flight and staling every launched packet (`#253`).
- **Reuse, not a new verb:** `PacketRevStale.refuse_patch` dies when `SpawnRecord.present` and `flying`. Named next is HOLD. Packed-only leftover still patches and warns. No `--confirm`. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach mid-flight `of patch` refuses (HOLD) and constraints before first pack.
- **Proof:** `PatchRevStaleFlying` / `SkillPatchRevStaleFlying`. No new C-ID (honesty cap). `#253`.
- **Reuse table (design-first):** `of spawn --packet` is already required. Pack already prints the packet path as the first stdout line. Tool-call discipline already requires the `of` verbs. The remaining gap is a leader `of pack && of spawn` (or `next-wave`) in one shell so a failing/partial/multi-line pack drops `--packet` or hits the wrong wave (`#255`).
- **Reuse, not a mega-command:** skill teaching only. Never chain pack|spawn|next-wave; one mutating verb per invocation; parse the first pack stdout line as `--packet`. Argparse already names required `--packet` — no louder kernel line. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix / `SkillSurface` markers teach the same wording. Core stays under the 20KB cap.
- **Proof:** `SkillPackSpawnChain` (core/alias/appendix; no `of pack-and-spawn`). `SpawnPacketRequired` (spawn without `--packet` still names the flag). `SkillSurfaceCore`. No new C-ID (honesty cap). `#255`.
- **Reuse table (design-first):** `pulse_verdict` / `#245` already keep `live_pid` QUIET past stale. `SpawnRecord.over_budget` already names `unbounded` vs `dead-without-metadata` past `budget.seconds`. `DeadStartedOnly` already names HOLD when the pid is gone. `--force-spawn` already refuses a live pid. The remaining gap is live pid + long QUIET + no residual looping HOLD / quote-PULSE (`#256`).
- **Reuse, not a supervisor:** `LiveQuietStuck` is read-path guidance. HOLD detail names HITL: stop the hung process then `of spawn --force-spawn` or switch adapter; do not claim done. `over_budget` also returns `unbounded` when live + activity past pulse-stale, even inside a large budget. Pulse stays QUIET (not STALE). Do not kill. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach live QUIET past stale → ask HITL `--force-spawn` or switch adapter; do not claim done. HOLD follows the printed detail. Core stays under the 20KB cap.
- **Proof:** `SpawnPidLiveness.test_resume_names_live_quiet_stuck` / `test_over_budget_idle_forever_within_budget`. `DoctorOverBudgetSpawn.test_doctor_names_idle_forever_within_budget`. `ResumeHandoffGuidance.test_live_quiet_stuck_hold_names_hitl`. `SkillLiveQuietStuck`. No new C-ID (honesty cap). `#256`.
- Packaging: VERSION 0.8.20; skill/alias description preview `v0.8.20 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.19 notes. These five cuts merged after the v0.8.19 tag.

## 0.8.19

Stall cuts + agy argv honesty on the 0.8.18 line: `pulse --watch` exits when idle (`#243`); pulse does not call STALE while `SpawnRecord.live_pid` is set (`#245`); SKILL pre-pack catalog/cheap-frontier/same-harness ask is once per field (`#244`); agy `--model` emits `--effort` and `--print-timeout` follows `budget.seconds` (`#249`). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.18 notes.

- **Reuse table (design-first):** `pulse_once` already prints idle when `in_flight=0`. `DriveAfterIntegrate` / `resume_next_lines` already own idle `next` + speak. The remaining gap is `cmd_pulse --watch` sleeping forever because idle and ALIVE both returned exit 0 (`#243`).
- **Reuse, not a supervisor:** `pulse_once` returns `(exit_code, idle)`. Watch prints idle + `next` and returns — no sleep. Skill still says do not run `of pulse` by hand. No `of watch`. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix / README teach `--watch` exits when idle (not the product path). Core stays under the 20KB cap.
- **Proof:** `PulseActivity.test_watch_idle_exits_after_one_tick` (`--watch` + no flying children → one idle line, process exits, no second tick). `test_pulse_once_distinguishes_idle_from_alive`. No new C-ID (honesty cap). `#243`.
- **Reuse table (design-first):** `pulse_verdict` / `child_pulse_verdict` already age scratch+spawn mtime into ALIVE/QUIET/STALE. `SpawnRecord.live_pid` already knows a live child. The remaining gap is STALE while the pid is still alive (`#245`).
- **Reuse, not a supervisor:** when `live_pid` is set, verdict stays QUIET (pulse prints `pid=`); dead+old mtime can stay STALE. Do not kill. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** pulse stay-on-run prose keeps STALE as signal-only; live pid is not a handoff theater cue.
- **Proof:** `PulseActivity.test_live_pid_old_mtime_is_quiet_not_stale` / `test_dead_pid_old_mtime_stays_stale`. No new C-ID (honesty cap). `#245`.
- **Reuse table (design-first):** `ORDER.harness` / `of patch --model-hints` already store the answer. Adversary+verifier ask is already once at init (`#235`). The remaining gap is re-asking catalog/cheap-frontier/same-harness on every replan wave (`#244`).
- **Reuse, not a new verb:** docs/skill only. Ask **once per field** (init / first pack). Later waves: only on efficiency propose or an explicit harness change. `SkillHarnessAsk` still finds the ask once. No `of gate`. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix / README teach once/field. Core stays under the 20KB cap.
- **Proof:** `SkillHarnessAsk` (ask once). Packaging skill-size gate. `#244`.
- **Reuse table (design-first):** `AdapterHints.spawn_flags` already emits `--model` for agy. `budget.seconds` already clocks spawn. The remaining gap is agy rejecting `--model` without `--effort`, and the 5m default `--print-timeout` ignoring the packet (`#249`).
- **Reuse, not a new verb:** emit `--effort` (default `medium`, or `adapter_hints.effort`; unknown dies before spawn) with `--model`; derive `--print-timeout` from `budget.seconds`. Surface harness refuse clearly when stdout names the argv refuse. No new CLI / schema / supervisor / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** adapters reference teaches `--model`+`--effort` and packet-clock `--print-timeout`.
- **Proof:** `AgyEffortArgv` (default medium; packet effort; unknown dies; refuse hint). `AdapterHintsArgv.test_grok_agy_named_model_precedes_dash_p`. `#249`.
- Packaging: VERSION 0.8.19; skill/alias description preview `v0.8.19 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.18 notes.

## 0.8.18

`of learn --list` reads the protocol store when no ACTIVE/open field is bound. Two or more closed fields are not a `--field` refuse. Stall cuts that landed on main after the published v0.8.17 tag (`6149f197`, #237) while VERSION was still 0.8.17: spawn prints `next COLLECT` via `DriveAfterIntegrate` (#246; already recorded under ## 0.8.17); dead started-only HOLD names `SPAWN --FORCE` (#247; no heading of its own). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.17 notes.

- **Reuse table (design-first):** `bind_active_field` already returns None for `resume` / `status` / `pulse` / `fields` / `gc` / `retain` when the home is not unique. `cmd_learn --list` already calls `list_learnings(None)` when no ORDER is bound and prints the protocol store. The remaining gap is `learn` dying on 2+ closed homes (`#231`).
- **Reuse, not a new verb:** when `open_homes` is empty, `learn` takes the same allow-None path. `--list` / `--list --all` succeed. `--field` still binds one closed ORDER. Two or more open fields without ACTIVE/explicit still die. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `--list` after close without `--field` when every field is closed.
- **Proof:** `LearnListClosedFields` (2+ closed + 0 open → `--list` / `--list --all` exit 0 and print the protocol text; 2+ open still exit 2). C-056 extended. No new C-ID (honesty cap). `#231`.
- **Reuse table (design-first):** `SpawnRecord.flying` / `live_pid` already distinguish started-only from leftover residual. `PacketRevStale` already names `UNPACK --FORCE` on identity-stale. Resume stayed HOLD / continue-packets when the host died mid-`run_child` and `live_pid` is None (`#242`).
- **Reuse, not a new verb:** `DeadStartedOnly` is read-path guidance. HOLD detail names `of spawn --force-spawn` on the same packet. Do not stamp outcome on the resume read path. Live pid still refuses `--force-spawn`. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix fold dead started-only into the existing force-spawn row. Status prints HOLD — `of spawn --force-spawn`, not a `SPAWN --FORCE` machine next.
- **Proof:** `SpawnPidLiveness.test_resume_names_force_spawn_when_started_only_pid_gone` / `test_live_pid_hold_does_not_name_force_spawn`. `ResumeHandoffGuidance.test_dead_started_only_hold_names_force_spawn`. `SkillDeadStartedOnlyForce`. `#247`. Closes `#242`.
- Packaging: VERSION 0.8.18; skill/alias description preview `v0.8.18 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.17 notes.

## 0.8.17

Kernel + skill work that landed on main after the published v0.8.16 tag (`184d7eba`, #228) while still claiming 0.8.16 lockstep: pstack Mediums 1–5 dual-truth honesty (`CloseChecklist.flying`, object-form `additionalProperties`, wipe-after-stamp docs, `refuse_child_forge` on patch/close/integrate, `constraints+` README honesty) (#234). Invalid stdout residual extract names `$.path`; `CodexNullOmit` for optional nulls (#236; Closes #232). Wave-end / pre-close surplus triage for leftover learnings and reportable errors (#229). Demote `of eval` from SKILL / `/of` hot path (appendix Lab / eval only) (#230). Prove the published artifact before FACTIBLE (`SkillArtifactProve`); adversary+verifier consent is stored at mission START, not XOR at close (#235). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.16 notes.

- **Reuse table (design-first):** `CloseChecklist` already owns close refuse. `SpawnRecord.flying` already names started-only over leftover residual. `validate_schema` already walks `additionalProperties` boolean. `ClosedScratch.wipe` already runs after a successful stamp. `refuse_child_forge` already gates pack/spawn/learn. `MissionRewriteRefused` already ignores residual replace keys. The remaining gap is five Medium dual-truths from the v0.8.16 pstack audit (`#233`): leftover residual + started-only still closed; session `pulse_verdicts` accepted `PACKED`; wipe-vs-stamp prose; `OF_CHILD` on patch/close/integrate; README slogan overstated append.
- **Reuse, not a new verb:** `CloseChecklist.flying` is `SpawnRecord.flying` for packed children. Object-form `additionalProperties` runs on the schema object (`PACKED` fails `pulse_verdicts`); `snapshot_session` stores only `ALIVE|QUIET|STALE`. close-is-proof says wipe after a successful stamp. `refuse_child_forge` on `of patch` / `of close` / `of integrate`. README: cannot replace mission/phase/constraint list; `constraints+` / `done_when+` append only on leader `integrate --apply`. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix / README stay lockstep with the five Mediums. Core stays under the 20KB cap.
- **Proof:** `CloseChecklistFlying` (started-only + leftover residual refuses close). `SchemaSubsetHonesty.test_object_form_additional_properties_rejects_packed_pulse_verdict`. `ClosedScratchWipe` (scratch/spawns/prompts gone after stamp). `ChildForgeLeaderVerbs` (patch/close/integrate refuse `OF_CHILD`). `MissionRewriteRefused` (append only; replace ignored). C-030 / C-084 / C-119 / C-152 / C-025 extended. No new C-ID (honesty cap). `#234`.
- **Reuse table (design-first):** `validate_schema` / `validate_residual` / `SpawnResidual` / `StreamJson.residual` already own residual extract and the public-schema walk. `residual.codex.schema.json` already requires optional fields as `[type,null]` for structured output (`CodexStrictSchema`). The remaining gap is a generic `invalid residual extracted from stdout` one-liner when agy `--json-schema` / Codex `--output-schema` fills those nulls or emits a harness envelope (`#232`).
- **Reuse, not a loosened contract:** `CodexNullOmit` drops only public-schema-optional keys whose value is null (the inverse of `CodexStrictSchema.nullable`). `usage: null` stays legal. Extra keys (`error`, envelope slots) still fail and now name `$.path`. `SpawnResidual.payload` reuses `StreamJson.residual` unwrap (`structured_output` / `result` / `result_json` / `output`). No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach Codex-null omit and `$.path` on invalid extract. Version lockstep only.
- **Proof:** `SpawnResidualExtract` (refuse line names `$.result_ref`; SUCCESS envelope names `$.status` + harness envelope; Codex-null `usage.tokens` / `v` lands). `ResidualSchemaContracts.test_codex_null_optional_fields_are_omit_not_a_new_contract` / `test_required_null_names_json_path`. Extra `error` still unexpected. No new C-ID (honesty cap). `#236`. Closes `#232`.
- **Reuse table (design-first):** `of learn --protocol` / `--promote`, PlanDocSync Mode A/B, and HITL `of issue` already own leftover destinations. DriveAfterIntegrate already says the report is not a stop. The remaining gap is wave-end leftovers dying as chat vapor (`#229`).
- **Reuse, not a new verb:** skill duty only. Ask promote / protocol / owned `docs/plans` / discard for leftover field `of learn`; defects → `of issue` HITL and/or PlanDocSync. Not auto-promote. Not a close gate. No `of triage`. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL table `after wave, before close` plus appendix `Wave-end / pre-close surplus`. SLAVE writes leftovers into residual/scratch so the ask has evidence.
- **Proof:** `SkillWaveEndTriage` (skill-surface unittest; appendix heading + not auto-promote). No new C-ID (honesty cap). `#229`.
- **Reuse table (design-first):** kernel `of eval` / `eval_cmd.py` / `evals/` recovery fixtures / CI `--strict --kernel` already exist. `SkillSurface` already splits core vs appendix. The remaining gap is teaching `of eval` as a field-run next (`#230`).
- **Reuse, not kernel deletion:** demote teaching only. SKILL / `/of` field-run table drop `eval`. Appendix `## Lab / eval` keeps `of eval --strict --kernel` and the demoted fixtures. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** field-run table only; lab proof points at the appendix. C-150 / C-153 stay honest.
- **Proof:** `FieldEvidenceHonesty` / `SkillSurfaceCore` (eval off hot path; still on appendix). `SkillWaveEndTriage` stays green. No new C-ID (honesty cap). `#230`.
- **Reuse table (design-first):** `CloseEvidence` already requires artifact SHA of `result_ref`. `EvaluatorPacket` already prints the review-packet row (not a close gate). `SkillPstackCherries` already teach prove-it ACCEPTANCE. `CloseChecklist` already forbids shipped without disk facts. The remaining gap is FACTIBLE / D CUMPLE from D prose while the published schedule overlaps, and XOR review-role consent at close (`#235`).
- **Reuse, not a new verb:** skill duty + `SkillArtifactProve` oracle (`scripts/skill_artifact_prove.py`). At init / first wave ask once: "At the end, run fresh-context adversary + verifier (both)?" Store `--done-when-mission`. Do not pack/spawn review roles at start. Stored yes → before close pack+spawn both (not XOR). Stored no → contrast → `of close --checklist`. After close: `of learn` / `--promote`, not the review-role ask. `EvaluatorPacket.SPEAK_ASK` names the stored-end run. No `of prove`. No hospital solver. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** before FACTIBLE / `of close` on schedule+invariants, a deterministic check on the **published** artifact (not memory, not D). Fail ⇒ INFACTIBLE or ROMPE. F covers the occupancy window. Core stays under the 20KB cap.
- **Proof:** `SkillArtifactProve` (teaching lock; CUMPLE-with-bed-overlap fixture fails; clean schedule and honest INFACTIBLE/ROMPE pass). `SkillEvaluatorPacket` (store-at-start; pack only if stored yes; XOR / start-Yes pack fail teaching). `EvaluatorPacketProof` stay not-a-close-gate. C-121 / C-151 / C-080 extended. No new C-ID (honesty cap). `#235`.
- **Reuse table (design-first):** `DriveAfterIntegrate` already prints `next` + speak after integrate when `in_flight=0` (#191). `cmd_spawn` still printed only `exit=` / `outcome=` and stopped (`#241`). The remaining gap is the post-child silent wait until a human says ok / `!of pulse`.
- **Reuse, not a new verb:** after spawn finalizes, `_emit_drive_after_spawn` calls `DriveAfterIntegrate.emit_from_disk` (same helper as integrate). Idle + residuals landed → `next COLLECT` + speak. Flying sibling / dry-run / generic handoff / `--json` stay quiet. Does not call collect. Does not hold `field.lock` for the child.
- **Proof:** `DriveAfterIntegrateProof.test_spawn_speak_collect_when_residual_landed` / `test_spawn_no_speak_while_sibling_flying`. `#241`. Relates `#239`.
- Packaging: VERSION 0.8.17; skill/alias description preview `v0.8.17 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.16 notes. These five cuts merged after the v0.8.16 tag.

## 0.8.16

Kernel work that landed on main after the published v0.8.15 tag (`b275c0ab`, #221+#227) while still claiming 0.8.15 lockstep: `validate_schema` now also enforces the `anyOf` / `maxLength` / `patternProperties` keywords the public schemas already use (#223). Successful `of close` wipes `work/scratch` so a CLOSED field does not keep media/`node_modules` bloat (#224). Concurrent `of spawn` of the same child can no longer both pass the started-only check; `architecture.md` `MUTATING_COMMANDS` matches the real lock set (`gc` is inside) (#225). Same capability with less god-file: HITL `of issue` moves out of `scripts/of/cli/ops.py` into `scripts/of/cli/issue_cmd.py` (#226; Relates #219). Status / resume / doctor stay on `ops`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.15 notes.

- **Reuse table (design-first):** `validate_schema` / `validate_public_schema` already own Draft 2020-12 subset checks (`type` / `const` / `enum` / `minLength` / `pattern` / `minimum` / `maximum` / `minItems` / `uniqueItems` / `items` / `required` / `additionalProperties` / `properties`). Packet `adapter_hints` already declares `anyOf` (tier or model). Residual `denied_actions` items already declare `maxLength` 256. State `path_index` already declares `patternProperties`. C-030 already claims runtime/public-schema parity. The remaining gap is those keywords slipping through, so invalid packets/residuals/state collect or the claim overstates.
- **Reuse, not a JSON Schema engine:** add `maxLength` next to `minLength`, `anyOf` as "at least one subschema matches", and `patternProperties` as "matching keys validate". `schema_unknown_keywords` walks public schemas so a future keyword cannot land as dual-truth. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`. Subtracting the keywords would shrink the claimed contract; enforcing the subset in use is the smaller honest fix.
- **Skill drives the cut:** SKILL / `/of` already teach public-schema enforcement. Version lockstep only.
- **Proof:** `SchemaSubsetHonesty` (public schemas use only implemented keywords; empty `adapter_hints` fails `anyOf`; 257-char `denied_actions` item fails `maxLength`; `patternProperties` rejects a matching key; `validate_residual` / `validate_packet` refuse). C-030 extended. No new C-ID (honesty cap). `#223`.
- **Reuse table (design-first):** SAT-002 already dumps closed-field scratch/logs/spawns/prompts on `of gc` (`closed-ephemeral`). `AuditPressure` already WARNs on fat scratch before close (not a gate). `_safe_unlink` already owns the delete. The remaining gap is the stamp leaving `work/scratch` until someone remembers `of gc`.
- **Reuse, not a new verb:** `ClosedScratch.wipe` runs after a successful stamp (and on `already spec_closed`) and unlinks this field's `work/scratch` children plus `waves/*/logs|spawns|prompts`. `--checklist` and refused close do not wipe. Contract files stay. Older ORDER fields stay workable; `of close` again or `of gc` cleans leftover scratch. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach wipe-on-close next to the close-is-proof row. `of gc --audit` before close stays the pre-close WARN.
- **Proof:** `ClosedScratchWipe` (media/`node_modules` + wave logs gone; residual/CLOSE/ORDER stay; `--checklist` does not wipe; already-closed wipes leftover). `PostCloseTerminal` leftover PULSE is gone after close. `SkillClosedScratch`. C-084 extended. No new C-ID (honesty cap). `#224`.
- **Reuse table (design-first):** `field_lock` already serializes cooperating mutations. `cmd_spawn` already refuses a second started-only record and already takes `field.lock` to bump `children_spawned`. `dump_bytes` already writes live JSON without WAL capture. `MUTATING_COMMANDS` in `scripts/of/field.py` already includes `gc` (0.7.3). The remaining gap is a TOCTOU on `waves/<n>/spawns/<id>.json` (check then `dump_json` with no lock) and architecture/README/principles still listing the pre-`gc` set.
- **Reuse, not a supervisor:** `SpawnRecord.claim_started` takes `field.lock` only for the check+write. The write is live `dump_bytes` so WAL inherit does not delete a non-snapshot spawn rel. The child then runs unlocked. Spawn-registry persist stays `write_text` under the existing flock (Popen already started the child; `dump_bytes` fsync races LEARN-002 exec). `MUTATING_COMMANDS_ORDER` / `mutating_commands_prose()` is the lock-set source of truth. No new CLI / schema / process supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** `/of` and the appendix name the concurrent claim. Architecture durability paragraph quotes `mutating_commands_prose()`. Core SKILL stays under the byte cap.
- **Proof:** `SpawnLockRace` (threaded claim: one ok / one refuse; two CLI `of spawn` of the same child: one starts). `MutatingCommandsHonesty` (docs quote `mutating_commands_prose()`; stale "gc is outside" gone). C-031 / C-058 extended. No new C-ID (honesty cap). `#225`.
- **Reuse table (design-first):** `IssueConfirm` / `IssueList` / `_issue_scratch_rel_ok` already own HITL create, open-issue roster, and canonical `--body-file`. `eval_cmd.py` already proved the extract-by-existing-boundary pattern (`#219` first cut / `#222`). `field.py` stays the leftover I/O owner after SCOPE-GODSPLIT — inventing `field_lock.py` is named theater. The remaining gap is `ops.py` (~2975) mixing host ops with the HITL GitHub surface (`#219` second slice).
- **Reuse, not a rewrite:** move the existing issue block only. Public `of issue` argv, events, and `import of` names unchanged. No leftover `cmd_issue` / `IssueConfirm` / `IssueList` on `ops.py`. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` still teach `--confirm` or TTY yes; `--dry-run` is not HITL; leader `ISSUE-*.md`. Appendix names `issue_cmd.py` as the HITL owner. SKILL stays at the 20KB cap.
- **Proof:** `NoDuplicateCliDefs.test_ops_has_no_leftover_issue_defs` (ops has no leftover issue defs; `issue_cmd` owns them). `IssueConfirmLock` / `IssueSearchList` / `IssueCli` / `SkillIssueConfirm` stay green on the moved module. C-055 extended. No new C-ID (honesty cap). Relates to `#219` — not the whole god-module review. `#226`.
- Packaging: VERSION 0.8.16; skill/alias description preview `v0.8.16 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.15 notes. These four cuts merged after the v0.8.15 tag.

## 0.8.15

`of collect` names the legal home when a residual puts `docs_sync` (or `notes`, `tokens`) on the wrong object. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.14 notes.

- **Reuse table (design-first):** `validate_schema` already refuses extra keys with `unexpected properties: […]`. `proposed_patch` is already the only residual object with `additionalProperties: true`. SLAVE already names `proposed_patch.docs_sync`. The remaining gap is an opaque refuse when a child puts `docs_sync` on `residual` (`#215`).
- **Reuse, not a new verb:** `SchemaHomeHint` walks the same public schema: a declared property elsewhere wins (`notes` → `proposed_patch.notes`, `tokens` → `usage.tokens`); otherwise a descendant `additionalProperties: true` object is the home (`docs_sync` → `proposed_patch.docs_sync`). Same `INVALID` line; no auto-normalize; no new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SLAVE / appendix / troubleshooting name the home. Do not hand-edit; append a note and re-spawn the same packet.
- **Proof:** `ResidualSchemaContracts.test_misplaced_docs_sync_names_proposed_patch_home` (and notes / tokens / unhinted metrics / collect INVALID). `SkillResidualHomeHint`. C-139 extended. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.15; skill/alias description preview `v0.8.15 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.14 notes.

## 0.8.14

`--owns-path` does not isolate git HEAD or the index. A second implementer in the same wave without a recorded worktree is no longer silent. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.13 notes.

- **Reuse table (design-first):** `cmd_pack` already refuses overlapping `--owns-path` and requires `--owns-path` for a second implementer. `load_worktrees` / `of worktree add --child-id` already record isolation. `emit_wave_warning` already prints pack notes (`owns_path_prior`). The remaining gap is two implementers with disjoint files sharing one HEAD/index (`#214`).
- **Reuse, not a supervisor:** `SharedWorktree` warns `shared_worktree` when a second `--role implementer` is packed and any named implementer lacks a recorded worktree. Packet is still written (series stays legal). Recorded trees for every named implementer stay quiet. No new CLI / schema / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`. Spawn branch recording stayed optional and was not added.
- **Skill drives the cut:** SKILL / `/of` / appendix teach two worktrees or series next to the multi-implementer example. Disjoint `--owns-path` is not enough.
- **Proof:** `SharedWorktreePack` (second implementer warns; recorded trees skip; first implementer silent; packet still written). `SkillSharedWorktree`. C-050 extended. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.14; skill/alias description preview `v0.8.14 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.13 notes.

## 0.8.13

`--force-spawn` can no longer clone a LIVE child. The spawn record stores pid, and the flag refuses while that process is running. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.12 notes.

- **Reuse table (design-first):** `SpawnRecord` already owns `waves/<n>/spawns/<id>.json`, `started_at`, and `unsettled` / `flying`. `cmd_spawn` already refuses a second start unless `--force-spawn`. `_proc_starttime` / the LEARN-002 spawn registry already exist for pid reuse. `DoctorSkew` already composes advisory WARN (worktrees, audit). The remaining gap is no pid on the spawn record, so the leader cannot test "dead" before overriding (`#213`).
- **Reuse, not a supervisor:** `SpawnRecord.stamp_pid` writes `pid` + `starttime` at Popen. `SpawnRecord.live_pid` is signal-0 plus starttime (registry fallback only when pid is missing). `--force-spawn` refuses a live pid; dead or missing-and-not-found-live may override. `DoctorSkew.over_budget` / status `over_budget=` name an open spawn past `started_at + budget.seconds` as `unbounded` vs `dead-without-metadata`. No kill, no watchdog, no new CLI / schema / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach the guarded force-spawn path and the over-budget signal. The in-flight refuse no longer invites `--force-spawn` as the remedy for an unverifiable dead child.
- **Proof:** `SpawnPidLiveness` (record stores pid; force-spawn refuses live / allows dead / allows missing-and-gone; status names over_budget). `DoctorOverBudgetSpawn` (WARN `dead-without-metadata` / `unbounded`; settled is silent; no SIGKILL). `SkillForceSpawnPid`. C-152 extended. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.13; skill/alias description preview `v0.8.13 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.12 notes.

## 0.8.12

A requirement's surface can be corrected after `--add`. `--supersede` is not the reclassify path. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.11 notes.

- **Reuse table (design-first):** `requirement_surface` / `ContractSurface` already own the close-surface oracle. `--surface {contract,internal}` already exists on `of spec` (applied only on `--add`). `ContrastReport.NEXT_BLOCKED` / `ContrastDiff.FLAG_LINE` already name the public-contract path. WAL already records REQUIREMENTS.json. The remaining gap is a default-`contract` ID that was never public: `--surface` later is silently ignored, and `--supersede` shrinks coverage (`#211`).
- **Reuse, not a new verb:** `RequirementSurface.apply` reclassifies an existing ID via `of spec --surface internal ID` (and `contract`). `--surface` without `--add` or ID refuses. `ContractSurface` still cannot hide. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `of spec --surface internal ID` when the requirement was never public. Contrast `next` and `--diff` name that path. Not `--supersede`.
- **Proof:** `RequirementSurfaceReclassify` (reclassify keeps coverage and closes; silent-ignore gone; ContractSurface hide refused). Contrast `next` / `--diff` teach `--surface internal`. `SkillRequirementSurface`. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.12; skill/alias description preview `v0.8.12 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.11 notes.

## 0.8.11

After collect or abandon, opt-in of-worktrees and Orca Host panes must be torn down. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.10 notes.

- **Reuse table (design-first):** `of worktree remove --child-id` already exists. `DoctorSkew.worktrees` already warns on leftover records. `SkillOrcaWorkerTeardown` already teaches `worker-stop` then `worker-release`. `SpawnRecord.flying` already names settled vs in-flight. The remaining gap is Host project panes (`#210`): `worker-stop` closes only the coordinator-owned agent terminal; current `orca` CLI tears down Host rows with `orca worktree rm` and leftover tabs with `orca terminal close --tab`.
- **Reuse, not a supervisor:** `DoctorSkew.orphaned_worktrees` warns only when a recorded tree's child is settled or gone. Successful `of collect` / `of unpack` / `of close` print `next of worktree remove --child-id` when a record remains. No new CLI / schema / process supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`. Kernel does not call `orca` or auto-kill panes.
- **Skill drives the cut:** SKILL / `/of` / appendix / adapters / SLAVE teach collect/abandon teardown: stop+release, then `of worktree remove` if add was used, then `orca worktree rm` / `terminal close --tab` for Host. Prefer `--worktree current`.
- **Proof:** `DoctorWorktreeLeftover` (flying recorded tree is not WARN; settled/unpacked is orphaned + collect/unpack `next`). `SkillOrcaWorkerTeardown` names `orca worktree rm` and `terminal close --tab`. C-045 extended. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.11; skill/alias description preview `v0.8.11 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.10 notes.

## 0.8.10

`of gc` and `of retain` no longer die with `NameError: name 'PHASES' is not defined` when a stored learning carries `phase`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.9 notes.

- **Reuse table (design-first):** `PHASES` already lives on `of.field`. `learning_applicable` already owns the phase-applicability guard. `of learn --field` already stamps `phase` when ORDER.phase is in that list. `_plan_home_learnings` already calls the guard. The remaining gap is the import (`#205`). Empty-field gc stays green because the guard only fires when `phase` is present — that is why the bug survived.
- **Reuse, not a helper pile:** add `PHASES` to the existing `from of.field import (...)` list in `retain.py`. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix already teach `of gc --audit` before close. No new verb. Version lockstep only.
- **Proof:** `LearningApplicablePhase` (import + current/closed/unknown phase). `EpisodicRetention.test_gc_and_retain_survive_field_learning_with_phase` (`of learn --field` stamps `phase`; `of retain` / `of gc` / `of gc --audit` stay 0). No new C-ID (honesty cap).
- Packaging: VERSION 0.8.10; skill/alias description preview `v0.8.10 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.9 notes.

## 0.8.9

After a successful `of collect` (`ok=N invalid=0 missing=0`), printed `next` is INTEGRATE. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.8 notes.

- **Reuse table (design-first):** `next_legal_action` already owns status/resume `next`. Collect already writes `session.last_cmd=collect` and validates residuals (`validate_residual_for_packet`). `integrated` is already `report.json`. The remaining gap is idle packets after a clean collect still selecting COLLECT (`#204`), so auto-continue re-runs the command it just finished.
- **Reuse, not a receipt file:** `CollectReady` treats `last_cmd=collect` plus every packet residual present and valid as the INTEGRATE gate. Failed collect still stamps last_cmd, so residual completeness is required. Before collect and after integrate stay COLLECT / NEXT-WAVE. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach resume `next=INTEGRATE` after a successful collect — run `of integrate --wave N`; do not collect again.
- **Proof:** `ResumeAfterIntegrate.test_next_is_integrate_after_successful_collect` (before=COLLECT; after collect=INTEGRATE on resume/status; after integrate=NEXT-WAVE). `test_next_stays_collect_when_collect_is_invalid`. `test_next_legal_action_handoff` collected flag. `SkillCollectNextIntegrate`. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.9; skill/alias description preview `v0.8.9 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.8 notes.

## 0.8.8

`of issue --body-file` accepts documented leader HITL drafts under `.orderfield/work/scratch/leader/` (`ISSUE.md` or `ISSUE-*.md`). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.7 notes.

- **Reuse table (design-first):** `_issue_scratch_rel_ok` / `_load_issue_body_file` already own the canonical non-symlink scratch gate. Child paths stay `ISSUE.md` or `issues/<slug>.md`. The remaining gap is a leader draft named `ISSUE-of-issue-search.md` dying while skill docs point at the `leader/` tree (`#201`).
- **Reuse, not a whitelist lie:** widen the existing depth-4 check for `child_id=leader` so any `.md` whose stem passes `_issue_id_ok` (same class as `issues/<slug>.md`) is accepted. External / scratch-root / symlink / child `ISSUE-*.md` stay refused. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix / `--help` teach leader `ISSUE.md` or `ISSUE-*.md` and child `ISSUE.md` / `issues/<slug>.md`.
- **Proof:** `IssueCli` accepts `.orderfield/work/scratch/leader/ISSUE-of-issue-search.md`; child `ISSUE-*.md` still refused; existing `ISSUE.md` / `issues/<slug>.md` stay valid. `SkillIssueBodyFileLeader`. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.8; skill/alias description preview `v0.8.8 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.7 notes.

## 0.8.7

Ended spawn without a schema-valid residual is not a healthy `ok` / ALIVE flight. Host Write denials are not `escalate_up`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.6 notes.

- **Reuse table (design-first):** `SpawnRecord` already owns spawn meta / `unsettled` / `flying`. `cmd_spawn` `finalize` already writes `outcome` + `ended_at` + `residual_present` + `ok`. `child_pulse_verdict` / `InFlightSignal` already own ALIVE/QUIET/STALE/PACKED. `_select_regime` already hard-fails on `metrics.tool_failures`. `residual.denied_actions` already exists. The remaining gap is harness `result success` with no valid residual looking `ok` + ALIVE from leftover PULSE mtime, then `escalate_up` on host Write denials (`#200`).
- **Reuse, not a supervisor:** `SpawnRecord.outcome_for` classifies exit 0 without a schema-valid residual as `done_without_residual` (`ok=false`). `child_pulse_verdict` returns that label when the spawn has `ended_at`/`outcome` and the residual is missing — leftover PULSE mtime is not ALIVE. Open spawn (no `ended_at`) may still be ALIVE. `HostWriteDenial` skips the tool_failures hard-fail when `denied_actions` name Write; field residuals and real tool_failures still escalate. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `done_without_residual`, salvage-then-collect or `--force-spawn`, and that host Write denials are not PATCH THEN NEXT-WAVE.
- **Proof:** `SpawnEndedWithoutResidual` (pulse/status not ALIVE; open spawn still ALIVE; salvage collect). `SpawnFinalization` exit-0 without residual. `DecideRegimeShipped` Write denials vs real tool_failures. `SkillSpawnEndedSignal`. `recovery/spawn-ended-without-residual`. No new C-ID (honesty cap; C-028 / C-152).
- Packaging: VERSION 0.8.7; skill/alias description preview `v0.8.7 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.6 notes.

## 0.8.6

Cursor `--model-tier` without `--model` refuses pack/spawn. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.5 notes.

- **Reuse table (design-first):** `AdapterHints.spawn_model` / `spawn_flags` already own consented `--model` argv. Claude already maps cheap→haiku / frontier→opus. Grok/agy/codex stay documented no-op. The catalog has no Cursor frontier row. The remaining gap is a consented Cursor tier that omitted `--model` and spawned QUIET with no log (#199).
- **Reuse, not a router:** `AdapterHints.TIER_NEED_MODEL` / `require_named_model` refuse cursor tier-only at spawn (and at pack when `ORDER.harness` is cursor). Named `--model` still passes. Do not invent a Cursor frontier alias. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach Cursor has no cheap/frontier alias; pass `--model NAME`; do not wait QUIET with no log.
- **Proof:** `AdapterHintsCli` / `AdapterHintsArgv` / `AdapterHintsUnit` (cursor refuse; named model passes; claude still maps; grok/codex no-op). `SkillCursorTierRefuse`. `recovery/cursor-tier-model`. No new C-ID (honesty cap; C-131).
- Packaging: VERSION 0.8.6; skill/alias description preview `v0.8.6 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.5 notes.

## 0.8.5

`of issue --search` lists open issues (empty/omitted = all; query filters). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.4 notes.

- **Reuse table (design-first):** `cmd_issue` / `issue_list_argv` / `_spawn_gh` already list `pedroknigge/orderfield`. `--search` stayed a read. The remaining gap is forwarding the query to `gh issue list --search` (Search API), which returns empty + exit 0 while `gh issue list --state open` (Issues list API) shows the same rows (`#198`).
- **Reuse, not a supervisor:** `IssueList` always lists via `--state open --limit` and filters TSV in-process (case-insensitive). Empty query prints all open. No match prints `no matching open issues`. Query is never sent to gh `--search`. No new CLI verb / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix / SLAVE teach `--search [QUERY]` lists open issues; empty or omitted = all; a query filters that list.
- **Proof:** `IssueSearchList` (query prints matches; empty lists all; no-match line; argv is list API not `--search`; dry-run shows `filter:`). `SkillIssueSearch`. `IssueCli` search still redacts. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.5; skill/alias description preview `v0.8.5 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.4 notes.

## 0.8.4

`OF_TRUST=yolo` and `OF_SPAWN_ENV=inherit` are audited operator actions. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.3 notes.

- **Reuse table (design-first):** `resolve_trust_profile` / `spawn_env_mode` already classify. Spawn meta already records `trust` + `env_mode`. `emit_wave_warning` already speaks + events. Doctor already has a trust section. `IssueConfirm` / `phase --force --reason` are different shapes (HITL / transition break-glass) — do not clone a TTY lock onto env-selected opts. The remaining gap is a silent agent export that looks like a default or an undocumented escape.
- **Reuse, not a supervisor:** `OperatorAction` speaks on spawn when yolo or inherit is set, records `operator_actions` on spawn metadata and `--json` spawn/warning events, and names the pair on `of doctor`. Conservative + allowlist stay quiet. Inherit still forwards the whole parent env. No new CLI verb / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach **must ask**, `operator action`, not silent defaults, never invent. auto-edit stays the working headless profile; yolo is never implied.
- **Proof:** `OperatorActionAudit` (unit classify/speak; yolo/inherit/escalated spawn speak+meta+event; collect names inherit; doctor names the pair). `SkillOperatorAction`. Existing trust matrix stays. No new C-ID (honesty cap; C-066 / C-067).
- Packaging: VERSION 0.8.4; skill/alias description preview `v0.8.4 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.3 notes.

## 0.8.3

`of issue` create is a real HITL lock. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.2 notes.

- **Reuse table (design-first):** `--dry-run` already previews `gh` argv and does not post. `OF_CHILD` already refuses child submit. `UpdateAsk.maybe_prompt` already owns TTY y/N (stdin+stdout isatty, y/yes, EOF = no). The remaining gap is a confused deputy that treats omit-dry-run as HITL and publishes with the operator `gh` (`#193`).
- **Reuse, not a supervisor:** `IssueConfirm` requires `--confirm` after human yes, or a TTY yes, before any create spawn. `--search` stays a read. Dry-run never mutates and is not HITL. No new CLI verb / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `--confirm` or TTY yes, and that dry-run is not HITL. Children still draft or `--dry-run` only.
- **Proof:** `IssueConfirmLock` (flag unlocks; non-TTY refuses; TTY yes/no/EOF; create without `--confirm` dies before `gh`; dry-run never mutates). `IssueCli` submit still requires `--confirm`. `SkillIssueConfirm`. No new C-ID (honesty cap).
- Packaging: VERSION 0.8.3; skill/alias description preview `v0.8.3 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.2 notes.

## 0.8.2

After collect+integrate, idle + actionable `next` is not a stop. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.8.1 notes.

- **Reuse table (design-first):** `next_legal_action` already names NEXT-WAVE / PACK / COLLECT after residuals land. `InFlightSignal.speak_line` already owns flying. `resume_auto_continue_lines` already says execute `next` this turn. The remaining gap is a leader who dumps `report.json` (or a chat status) and waits for ok/pulse while `in_flight=0` and `next` is work (`#191`).
- **Reuse, not a supervisor:** `DriveAfterIntegrate` prints `speak` (`report is not a stop; execute printed next this turn`) on resume / idle status / integrate stderr when the field is open, idle, and `next` is actionable. HOLD stays continue-packets. Consent asks (adversary before close, harness mix, model tier) stay asks. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix / AGENTS teach after-integrate same-turn `next`, report-is-not-a-stop, HOLD vs invent-consent, and that ordinary next-wave/pack is not a consent ask.
- **Proof:** `DriveAfterIntegrateProof` (resume/status/integrate speak after integrate; flying stays quote-PULSE; HOLD/closed omit). `SkillDriveAfterIntegrate`. `recovery/drive-after-integrate`. No new C-ID (honesty cap; C-025).
- Packaging: VERSION 0.8.2; skill/alias description preview `v0.8.2 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.8.1 notes.

## 0.8.1

Cited plan docs stay living surfaces: patch them or dump + ask. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.101 notes.

- **Reuse table (design-first):** `RunbookPath.PATH_RE` / `corpus` already extract repo-relative paths from ORDER + SPEC. `AuditPressure` already prints doctor WARN + close `--checklist` note without being a close gate. Residual `proposed_patch` already allows extra keys (`docs_sync: pending|done` needs no schema change). Leader scratch already lives at `work/scratch/leader/`. `of learn` stays OF-runtime lessons, not product plan sync. The remaining gap is silent drift of `docs/plans/…` while the field “succeeds” (`#188`).
- **Reuse, not a CMS:** `PlanDocSync` WARNs on `of doctor` / `of close --checklist` / integrate / `of spec --amend` when cited plan paths are mtime-stale vs last integrate (or a residual names an open project finding with no dump). Mode A = patch the named docs. Mode B = write `work/scratch/leader/DOCS_SYNC.md` and ask to promote. Not FAIL. Not a close refuse. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix / SLAVE teach Mode A vs Mode B, when to dump vs patch, and that project findings are not chat vapor.
- **Proof:** `DoctorPlanDocSync` (stale WARN; dump → pending ask; fresh mtime quiet; findings without a path; close `--checklist` not a gate). `PlanDocSyncUnit`. `SkillPlanDocSync`. `recovery/plan-doc-sync`. No new C-ID (honesty cap; C-111).
- Packaging: VERSION 0.8.1; skill/alias description preview `v0.8.1 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.101 notes. Unpadded X.Y.Z; do not ship 0.7.102.

## 0.7.101

`of doctor` loudly names leftover root `ORDER.json` SKEW (`migrate required`) and sibling fields open without CLOSE. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.100 notes.

- **Reuse table (design-first):** `DoctorSkew` already names leftover stub SKEW (`of migrate`) and closed-field historical packs. `list_field_homes` / `field_is_open` / `CLOSE.json` already own sibling homes. `AuditPressure` already WARNs on audit OVER / fat scratch (0.7.100). The remaining gap is a single stub line that was easy to miss, and open siblings without CLOSE that required a hand-scan of folders (`#182`).
- **Reuse, not a new verb:** leftover root ORDER prints `migrate required` (still FAIL). Two or more open homes with no CLOSE.json print `open N fields no CLOSE` as hygiene WARN (not FAIL). One open field stays quiet. Audit OVER / fat scratch stays WARN. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`. Residual `v` dual-truth stays `#115`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach leftover root SKEW → `of migrate` (FAIL) and sibling fields without CLOSE as hygiene (WARN; `of fields` / `of close`).
- **Proof:** `DoctorOnePassSkew.test_leftover_stub_fails_doctor` / `test_open_siblings_without_close_are_advisory` / `test_single_open_field_is_not_sibling_hygiene`. `SkillDoctorOpenHygiene`. `recovery/doctor-one-pass-skew` names `migrate required` + `no CLOSE`. Existing `DoctorAuditPressure` stays. No new C-ID (honesty cap; C-111).
- Packaging: VERSION 0.7.101; skill/alias description preview `v0.7.101 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.100 notes.

## 0.7.100

Doctor / pre-close warn when tree audit is OVER or scratch is fat. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.99 notes.

- **Reuse table (design-first):** `tree_usage` / `print_audit_block` / `field_keep_silences` already own OVER and fat-child scratch budgets (`TREE_BUDGET_BYTES` / `SCRATCH_CHILD_BUDGET_BYTES` / `OF_GC_BUDGET`). Status / resume / gc already print the audit block after the fact. The remaining gap is doctor and close staying silent while 1.4GB media scratch sits under an open field.
- **Reuse, not a close gate:** `AuditPressure` prints the same OVER / fat-scratch facts on `of doctor` (WARN / exit 0) and on `of close` / `--checklist` (advisory note). `--keep-field` still silences. No MIME scanner. No FAIL. No refuse. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `of gc --audit` then shrink before close when audit is OVER.
- **Proof:** `DoctorAuditPressure` (doctor WARN + close `--checklist` note; not FAIL; not a close refuse). `SkillAuditPressure`. Existing `test_audit_over_budget_does_not_drop_open_field` stays. No new C-ID (honesty cap; C-084 / C-111).
- Packaging: VERSION 0.7.100; skill/alias description preview `v0.7.100 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.99 notes.

## 0.7.99

Successful close is terminal: the finished field is not a live spawn surface. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.98 notes.

- **Reuse table (design-first):** `CloseProof.stamp` already writes `spec_closed` + `CLOSE.json`; `NestedField.return_active` already returns ACTIVE to a live parent; `in_flight_children` / `pulse_once` / `StatusReport` / `DoctorSkew.active` / `next_legal_action` already own the live lenses. The remaining gap is a solo `RESOLVED` close that leaves `.orderfield/ACTIVE`, `spawn_blocked`, and leftover scratch looking `ALIVE`.
- **Reuse, not a new lens:** stamp clears `spawn_blocked` in the same WAL generation. Close without a parent releases ACTIVE (or retargets the unique remaining open sibling). Pulse/status/resume treat `spec_closed` as idle/`next=closed`. Doctor names a closed pointer `closed` (not live `ok`, not FAIL). No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach post-close terminal (not ACTIVE / pulse not ALIVE / `spawn_blocked` cleared). Nested return-to-parent stays.
- **Proof:** `PostCloseTerminal` / `recovery/post-close-terminal` (ACTIVE gone; pulse `in_flight 0 — closed` not ALIVE; `spawn_blocked` false; status/resume/doctor terminal). Existing `recovery/nested-field-lifecycle` stays. No new C-ID (honesty cap; C-091 / close-is-proof).
- Packaging: VERSION 0.7.99; skill/alias description preview `v0.7.99 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.98 notes.

## 0.7.98

After an `ORDER.rev` bump, a dead child (no residual) is no longer told to `of spawn`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.97 notes.

- **Reuse table (design-first):** `next_legal_action` already owns status/resume `next`; `packets_all_stale` / `require_registered_packet` already refuse identity-stale spawn/handoff; `cmd_unpack --force` already releases a child with scratch. `resume_next_lines` already prints `INTEGRATE --RECOMPUTE` as the working flag. The remaining gap is all-identity-stale + flying still looking like pulse-STALE `HANDOFF` (names `of spawn`) on older lines, or `NEXT-WAVE` without naming the cheap release.
- **Reuse, not a new verb:** `PacketRevStale` turns `stale` + `flying` into `UNPACK --FORCE`. `of spec --add` / `--amend` (any identity bump) prints an advisory note that the rev bump stales N packet(s). Pulse STALE without a rev bump stays `HANDOFF`. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`. Continuation-spawn of a stale packet is not in this cut.
- **Skill drives the cut:** SKILL / `/of` / appendix teach resume `UNPACK --FORCE` (do not spawn) and the spec rev-stale note.
- **Proof:** `RevStaleDeadChild` (spec `--add` warn + status/resume `UNPACK --FORCE`; spawn still refuses; unpack `--force` works). `SkillRevStaleUnpack`. Existing pulse-STALE `HANDOFF` stays. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.98; skill/alias description preview `v0.7.98 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.97 notes.

## 0.7.97

One VERSION and one GitHub release tag per proven invariant. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.96 notes.

- **Reuse table (design-first):** `PackagingBump` already fails packaging-only CHANGELOG sections; VersionSync / `validate-skill.sh` already lockstep VERSION, skill, alias, README, docs, heading, and `install.sh` DEFAULT_VERSION. The remaining gap is a docs-only or caption-only current heading that still tags, and a burst of packaging tags (anti-pattern: 10-tags/day).
- **Reuse, not a new gate:** current heading must name `**Proof:**`. Docs-only / cosmetic bullets are not a cut. Historical headings without the Proof marker stay. No tag-date scanner. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach one proven invariant per VERSION and GitHub tag; packaging-only / docs-only / 10-tags/day die. `python3 scripts/check_packaging_bump.py` stays inside `validate-skill.sh`.
- **Proof:** `PackagingBumpDiscipline` (docs-only / unproven current heading fail; historical without Proof stays). Policy docs name proven invariant + 10-tags/day. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.97; skill/alias description preview `v0.7.97 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.96 notes.

## 0.7.96

Beat planning-with-files on sell clarity and install tax without becoming markdown+hooks. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.95 notes.

- **Reuse table (design-first):** README already owns the product surface (C-135/C-136), Compared-to (C-063), Install, and the 30-second first-close loop. SKILL already points at that surface. PWF sells persistence (`task_plan.md` + hooks). The remaining gap is authority-axis punch + a short honest path to first close + an explicit same-category / different-product table.
- **Reuse, not a second product:** Sharpen the hero to "Anyone can persist a plan. Only the leader may change it." Lead Install with `./install.sh` + `of doctor`, then first close via the existing loop. Compared-to names planning-with-files. No jail / token budget / process supervisor / bot org / `RUNTIME_OWNERSHIP` / `of merge`. No new CLI / schema.
- **Skill drives the cut:** SKILL / `/of` / appendix teach the authority hero, planning-with-files contrast, and `./install.sh` → first close in the same cut. Not a second contract.
- **Proof:** `ReadmeProductSurface` (authority hero + PWF table + first-close install path). `validate-skill.sh` / `check-claims.py`. No new C-ID (honesty cap; C-135 / C-063).
- Packaging: VERSION 0.7.96; skill/alias description preview `v0.7.96 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.95 notes.

## 0.7.95

Resume names `integrate --recompute` when the wave report digest drifted, and spawn-owned residual keys no longer permanent-deadlock next-wave. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.94 notes.

- **Reuse table (design-first):** `integration_input_digest` + `wave_report_covers_packets` already own coverage; `next_legal_action` already owns resume `next`; `AdapterResume.KEY` / `AgyDeniedActions.KEY` already name the spawn residual writes. The remaining gap is resume printing `NEXT-WAVE` after a covering hash mismatch, and hashing spawn metadata that lands after integrate.
- **Reuse, not a new digest:** `IntegrationDigest` omits `session_id` / `denied_actions` from the existing hash. Real residual edits still require `--recompute`. Resume / status `next` becomes `INTEGRATE --RECOMPUTE` when a report exists but does not cover. `next-wave` names the same recovery. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach resume `INTEGRATE --RECOMPUTE` (do not next-wave) and that spawn `session_id` / `denied_actions` after integrate are not drift.
- **Proof:** `StateMachineGuards.test_next_wave_rejects_residual_changed_after_integration` (resume names recompute). `test_spawn_owned_residual_after_integrate_stays_eligible`. `SkillResumeRecompute`. No new C-ID (honesty cap; C-034 / C-035).
- Packaging: VERSION 0.7.95; skill/alias description preview `v0.7.95 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.94 notes.

## 0.7.94

Empty-wave `of phase` does not require integrate or `--force`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.93 notes.

- **Reuse table (design-first):** `packed_children` already distinguishes empty vs packed waves; `wave_transition_errors` already consults that list. `phase_transition_errors` treated a missing report as "not integrated" without asking whether packets exist.
- **Reuse, not a new guard:** skip the integrate requirement when `packed_children` is empty and there is no report. `done_when_closed` and `in_flight_children` stay. Packed unintegrated waves still refuse. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach empty-wave `of phase <next>` without `--force` (skip-cut path). `--force` is not that path.
- **Proof:** `StateMachineGuards.test_phase_empty_wave_succeeds_without_force` / `test_phase_rejects_unintegrated_wave`. `SkillEmptyWavePhase`. No new C-ID (honesty cap; C-034).
- Packaging: VERSION 0.7.94; skill/alias description preview `v0.7.94 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.93 notes.

## 0.7.93

Generic `OF_AGENT` keeps quoted paths with spaces as one argv token. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.92 notes.

- **Reuse table (design-first):** `build_spawn_argv` already owns generic/`OF_AGENT` spawn. `detect_adapters` already reads the first token. `argv_preview` / `ArgvRedact` already render dry-run. The remaining gap is `str.split` breaking `--add-dir "/path/with spaces/.git"` while space-join hid the split.
- **Reuse, not a new format:** `GenericAgent` parses with stdlib `shlex.split`. Dry-run prints `shlex.join` of the real list so a space path cannot look valid when execution would fail. Detect uses `binary` and stays silent on unquoted garbage. No new CLI / schema / supervisor / token ceiling / `RUNTIME_OWNERSHIP` / `of merge` / pip.
- **Skill drives the cut:** SKILL / `/of` / appendix / adapters teach shell-quoted `OF_AGENT` and dry-run `shlex.join` in the same cut.
- **Proof:** `GenericAgentArgv` / `GenericAgentDryRun` / `GenericAgentSpawn` (quoted space path is one argv token; dry-run quotes it). `SkillGenericAgentArgv`. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.93; skill/alias description preview `v0.7.93 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.92 notes.

## 0.7.92

Successful `of phase` leaves the just-integrated wave eligible for `of next-wave`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.91 notes.

- **Reuse table (design-first):** `cmd_phase` already owns the phase ORDER mutation; `integration_input_digest` + `wave_report_covers_packets` already own coverage; `advance_wave` already owns next-wave. The remaining gap is `of phase` flipping `done_when_closed` / `closed_phases` (and `ORDER.rev`) so the covering digest goes stale and next-wave dies.
- **Reuse, not a new digest:** `PhaseDigest.refreshed_report` recomputes the existing hash over the same packets/residuals with the new ORDER and writes report + integration record in the same WAL generation. Does not `decide_regime`. Does not auto-advance the wave. `#49` `done_when_closed` stays in the digest. No new CLI / schema / supervisor / `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `of phase` then `of next-wave` without `--recompute` of the prior wave. `--recompute` remains for real input changes.
- **Proof:** `StateMachineGuards.test_phase_then_next_wave_without_recompute`. `SkillPhaseNextWave`. Existing `#49` `test_recompute_after_done_when_closed_selects_phase` stays. No new C-ID (honesty cap; C-083).
- Packaging: VERSION 0.7.92; skill/alias description preview `v0.7.92 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.91 notes.

## 0.7.91

Started-only re-spawn dominates a leftover residual so status cannot hide a live child. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.90 notes.

- **Reuse table (design-first):** `in_flight_children` already means flying. `SpawnRecord` already owns `waves/<n>/spawns/<id>.json` and distinguishes started-only from `outcome`. `InFlightSignal` / `PulseProgress` / `StatusReport` already print `running` + PULSE + speak. The remaining gap is a leftover residual from a refused collect winning over a live continuation spawn.
- **Reuse, not a supervisor:** `SpawnRecord.unsettled` / `flying` — started-only (no `outcome`, not `dry_run`) dominates the leftover file. `in_flight_children` / `completed_children` / `of pulse` / `PackRoster` / `integrate --partial` share that read. No archive path, no new schema, no process poll, no `of merge` / token ceiling / `RUNTIME_OWNERSHIP`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach leftover residual + started-only re-spawn in the same cut. Quote PULSE; do not claim done while that spawn is unsettled.
- **Proof:** `InFlightVisibility.test_started_only_respawn_dominates_prior_residual` (status/resume/pulse stay `running` + speak; settle returns idle). `test_dry_run_spawn_does_not_dominate_residual`. `SkillRespawnInFlight`. Existing `InFlightVisibility` / `recovery/in-flight-visibility` stay. No new C-ID (honesty cap; C-119 / C-152).
- Packaging: VERSION 0.7.91; skill/alias description preview `v0.7.91 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.90 notes.

## 0.7.90

Native Codex spawn honors the packet child's recorded `of worktree` instead of advertising an unwritable workspace. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.89 notes.

- **Reuse table (design-first):** `load_worktrees` already binds child id → isolated path; `cmd_spawn` already knows the packet child and physical field home; `build_spawn_argv` already owns Codex flags. `CodexWorktree` adds only validation and exact argv roots. No new registry, schema, command, supervisor, bot org, token budget, `RUNTIME_OWNERSHIP`, or `of merge`.
- **Complete linked-worktree root set:** recorded Codex children launch with `-C <worktree>`, `--add-dir <field-home>` for residual/PULSE, and `--add-dir <git-common-dir>` for `FETCH_HEAD` / lock updates. The common directory comes from `git rev-parse --git-common-dir`. Invalid records refuse before launch with remove/re-add guidance. No record keeps prior argv.
- **Skill drives the cut:** SKILL / `/of` / appendix and adapter docs teach the Codex worktree roots and pre-spawn refusal in the same cut.
- **Proof:** `CodexRecordedWorktree` creates a real linked worktree and checks dry-run `-C` plus both `--add-dir` roots; a stale record fails before argv. Full unittest discovery and `validate-skill.sh` stay the release gates.
- Packaging: VERSION 0.7.90; skill/alias description preview `v0.7.90 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.89 notes.

## 0.7.89

Prod§15 day-90 ops: `done_when` must name a concrete repo-relative runbook path before `of close` can stamp. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.88 notes.

- **Reuse table (design-first):** `DoneWhenLint` already refuses theater/empty `done_when` at init/patch/close. `CloseProof.stamp` already calls `refuse_close`. Production-mode Living map already binds Prod§7/11. `CloseEvidence` / `ContractSurface` / `CloseChecklist` stay. The remaining gap is day-90 runbook enforceability — a path in `done_when`, not a new schema or `of gate`.
- **Reuse, not a new gate:** `RunbookPath` extends `DoneWhenLint.refuse_close`. Applies only when SPEC / ORDER already name day-90 / Prod§15 / runbook. Toy fields keep the contrast-bound default. Theater placeholders stay `DoneWhenLint`. No on-call bot / PagerDuty / process supervisor / `of gate` / `RUNTIME_OWNERSHIP` / `of merge` / token ceiling.
- **Skill drives the cut:** SKILL / `/of` / appendix Production-mode Living map add a Prod§15 row (`done_when` path + close refuse). Captions-only teaching fails `SkillRunbookPath` / `SkillProductionMode`.
- **Proof:** `RunbookPathGate` (toy close ok; production close fails without a path and passes with `docs/ops/runbook.md`). `SkillProductionMode` / `LivingMapGate` refuse captions-only Prod§15. Existing `DoneWhenLintRefuse` stays. No new C-ID (honesty cap; C-093 / C-150).
- Packaging: VERSION 0.7.89; skill/alias description preview `v0.7.89 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.88 notes.

## 0.7.88

`/version` or a release header is a public-surface VERIFIED_CONTRACT close gate. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.87 notes.

- **Reuse table (design-first):** `ContractSurface` already names timeout / idempotency / health. `CloseEvidence` already requires SHA + rollback (left alone). Living map already binds Prod§11 residual to `CloseEvidence`. CloseChecklist speak already ships. The remaining gap is `/version` OR a release header as a contrast-plane shape — not a second SHA+rollback doctrine.
- **Reuse, not a new gate:** `ContractSurface` adds `VERSION-` extract + cues (`/version`, `release header`, `x-release`, `x-version`). `--verified-contract` stays. `--surface internal` cannot hide them. Bare "version" / VERSION bump / `--from-release` do not match. No `of gate`. No version server. No new CLI / schema / event / supervisor / token ceiling / `of merge`.
- **Skill drives the cut:** SKILL / `/of` / appendix living-map row + SLAVE teach `/version` or a release header as VERIFIED_CONTRACT in the same cut. Prod§11 SHA + rollback stays residual `CloseEvidence`.
- **Proof:** `ContractSurfaceGate` (extract VERSION; VERIFIED_INTERNAL cannot close; `--surface internal` cannot hide; captions-only VERSION bump does not match). `SkillContractSurface` refuses skill pages that omit `/version` / `release header`. Existing `CloseEvidenceGate` / `WebhookPairGate` / `contrast-close-contract` stay. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.88; skill/alias description preview `v0.7.88 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.87 notes.

## 0.7.87

Refuse a shipped / closed / done claim unless the leader quotes the `of close --checklist` `speak` line. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.86 notes.

- **Reuse, not a new CLI:** `CloseChecklist.speak_line()` already prints `speak  do not claim shipped unless contrast RESOLVED and residual empty`. This cut makes quoting that line mandatory, in addition to `contrast RESOLVED` + `residual empty`. No new CLI / schema / event / Stop hook / supervisor / token ceiling / `of merge`.
- **Mechanical, not an LLM judge:** run `of contrast` + `of close --checklist` in the same turn; quote the two proof rows **and** the printed `speak` line. If either proof row fails or that `speak` line is not quoted, do not claim shipped. The evaluator `speak` row is a different line — quote `CloseChecklist.SPEAK`. Pair with 0.7.58 quote-PULSE.
- **Skill drives the cut:** SKILL table + Anti-done-theater + `/of` + appendix (contrast + Forbidden + Prod§21 ship row) teach the same wording. Hosts still load the short core. Protocol, not a kernel chat parser.
- **Proof:** `SkillAntiDoneTheater` refuses pages that only say checklist prints `speak`. Existing `CloseChecklistProof` / `recovery/multi-wave-close-checklist` stay. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.87; skill/alias description preview `v0.7.87 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.86 notes.

## 0.7.86

Orca interactive `worker-start` must pair `worker-stop` then `worker-release` after collect or abandon. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.85 notes.

- **Reuse, not a supervisor:** teaching drives the start↔stop/release pair. `of spawn --adapter orca` stays one-shot `task-create`. No `RUNTIME_OWNERSHIP`, no auto-kill of Orca processes, no spawn-hooked worktrees.
- **Close what you opened:** after residual + `of collect` (and on abandon), the leader **must** `worker-stop` then `worker-release` for dispatches started for that slice. Default is release. `worker-retain` only when the user asked to debug. `worker-list` is accounting. `worker-stop` does not delete worktrees — `of worktree remove` if add was used.
- **Thin doctor warn:** leftover recorded `of worktree` entries print advisory WARN (not FAIL). No Orca process poll.
- **Skill drives the cut:** SKILL table + `/of` + appendix interactive steps + adapters Orca section + SLAVE isolate the leader vs child duty. Hosts still load the short core.
- **Proof:** `SkillOrcaWorkerTeardown`. `DoctorWorktreeLeftover`. C-045 extended. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.86; skill/alias description preview `v0.7.86 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.85 notes.

## 0.7.85

SKILL / `/of` / appendix teach a fresh-context review packet (adversary / verifier; council shape) after a wave and before `of close`. Ask consent; never silent. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.84 notes.

- **Reuse, not a new role or gate:** `EvaluatorPacket` reads `WaveRoster` for existing `adversary` / `verifier` children. `of close --checklist` prints the `evaluator` row + speak. `CloseChecklist.ok` stays contrast RESOLVED + residual empty. Missing a review packet does not refuse `of close`. No new CLI / supervisor / token ceiling / `of merge`.
- **Ask first:** after a wave the leader **must ask** consent to pack `--role adversary` and/or `--role verifier` that did not write the slice. On yes → pack + spawn. On no → contrast / checklist / close. Self-praise is not review.
- **Honesty:** ties the independent-reviewer theme of C-080 Partial. Does **not** flip REVIEW-001 (GitHub merge-history adoption stays unproven). Not `of merge`.
- **Skill drives the cut:** SKILL table + `/of` + appendix teach the same wording. Hosts still load the short core.
- **Proof:** `EvaluatorPacketProof` (ask is not a close gate; in-flight then landed). `SkillEvaluatorPacket`. Existing `CloseChecklistProof` stays. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.85; skill/alias description preview `v0.7.85 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.84 notes.

## 0.7.84

Long-task efficiency mix: the leader proposes cheap/frontier rebalance AND harness mix from honest signals only (session remaining, published balance payload, residual quality / EfficiencySignal). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.83 notes.

- **Reuse, not a new CLI:** teaching drives `of doctor` / `of detect` / `of status` / `of patch --model-hints` / `--model-tier` / `--harness`. `AdapterBalance` is a read-only hook. No supervisor / `RUNTIME_OWNERSHIP` / `--tokens` / `of merge`.
- **Honesty gate:** if a harness exposes no real balance/session signal → say **unknown**; never invent. Claude/codex `/usage` is interactive-only. Claude statusLine `rate_limits` parses only when already in hand. `budget.tokens` stays reserved. Ask before any uptier/downtier or harness switch.
- **Skill drives the cut:** SKILL / `/of` / appendix **Long-task efficiency mix** teach the same wording in the same cut. Hosts still load the short core.
- **Proof:** `AdapterBalanceUnit`. `SkillEfficiencyMixPlaybook`. `SkillEfficiencyMix` refuses pages that invent a balance. Existing `EfficiencySignalProof` / `SkillHarnessMixPlaybook` stay. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.84; skill/alias description preview `v0.7.84 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.83 notes.

## 0.7.83

SKILL / `/of` / appendix teach when to mix harnesses vs roles on one harness, with Pedro's typical set (claude / codex / cursor / grok / agy) and doctor detect + consent. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.82 notes.

- **Reuse, not a new CLI:** playbook sits on `SkillHarnessAsk` / `AdapterDetect` / `of detect` / `of doctor` / `of patch --harness`. Cheap vs frontier stays `--model-tier`. No supervisor / `RUNTIME_OWNERSHIP` / `--tokens` / `of merge`.
- **When vs mix:** default is roles on one harness. Mix is opt-in after **must ask**, then `of doctor` + `of detect` (present / missing / PATH≠auth). Then `of pack` / `of spawn` / `of collect` / `of contrast` / `of close`.
- **Skill drives the cut:** SKILL table + `/of` + appendix **Multi-harness mix** teach the same wording. Hosts still load the short core.
- **Proof:** `SkillHarnessMixPlaybook`. `LivingMap` / `SkillHarnessMix` refuse captions-only mix pages. Existing `SkillHarnessAsk` / `AdapterDetectHonesty` stay. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.83; skill/alias description preview `v0.7.83 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.82 notes.

## 0.7.82

Living product/docs map binds production checklist language to the existing verbs: `of contrast`, `of close` / residual evidence. Not a second checklist doctrine. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.81 notes.

- **Reuse, not a second doctrine:** Prod§7 timeout / idempotency / health stays `of contrast` VERIFIED_CONTRACT (`ContractSurface`). Prod§11 SHA + rollback stays residual `CloseEvidence`. Ship stays `of close --checklist` then `of close`. No `of gate`. No new CLI / supervisor / token ceiling.
- **Living map names the verbs:** README / architecture / AGENTS / agent-discovery / SKILL / `/of` / appendix use the binding `checklist → of contrast` plus `of close` / residual. Captions-only pages fail `LivingMap`.
- **Skill drives the cut:** SKILL / `/of` / appendix teach the same wording in the same cut. Hosts still load the short core.
- **Proof:** `LivingMapGate` (binding + captions-only refuse). `SkillLivingMap`. Existing `CloseChecklistProof` / `SkillAntiDoneTheater` / `SkillContractSurface` / `SkillCloseEvidence` stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.82; skill/alias description preview `v0.7.82 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.81 notes.

## 0.7.81

Done residual close evidence requires an artifact SHA (sha256 of `result_ref`) and a rollback command — not captions. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.80 notes.

- **Reuse, not a second doctrine:** `CloseEvidence` extends `validate_residual_for_packet` next to `ResidualQuality` / `verifier_done_errors`. `residual.evidence` stays a string. `result_ref` stays the proof file. No new schema key. No `of gate`. No new CLI / supervisor / token ceiling.
- **Hash the artifact, not a caption:** collect hashes `result_ref` bytes (`hashlib.sha256`, same primitive as SPEC/WAL). Evidence must name `artifact_sha:` / `sha256=` that hex. A slogan or a hash that does not match the file dies. Threshold/blocked skip the gate.
- **Rollback is a command:** `rollback:` plus a path or `git`/`rm`/`of`/… Captions (`revert the change`, `n/a`) die.
- **Skill drives the cut:** SKILL / `/of` / appendix / SLAVE teach the same wording in the same cut. Slice `done` is still not SPEC closed.
- **Proof:** `CloseEvidenceGate` (caption / wrong SHA / slogan rollback refuse; matching SHA + command collects; threshold skips; schema-only `validate_residual` unchanged). `SkillCloseEvidence`. Existing `recovery/slogan-evidence-refused` / `VerifierEvidence` stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.81; skill/alias description preview `v0.7.81 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.80 notes.

## 0.7.80

Timeout, idempotency, and health SPEC IDs are public-surface VERIFIED_CONTRACT. Unit tests cannot close them. `--surface internal` cannot hide them. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.79 notes.

- **Reuse, not a new gate:** `ContractSurface` extends extract prefixes and `requirement_surface`. `--verified-contract` / `--both-sides` stay. Idempotency stays PAIR. No `of gate`. No health monitor. No timeout supervisor. No new CLI / token ceiling.
- **Extract names the IDs:** `TIMEOUT-` / `HEALTH-` join `IDEMP-` / `HTTP-` / `CLI-`. Contrast stays blocked on VERIFIED_INTERNAL.
- **Skill drives the cut:** SKILL / `/of` / appendix / close-honesty templates teach timeout / idempotency / health as VERIFIED_CONTRACT in the same cut.
- **Proof:** `ContractSurfaceGate` (extract; VERIFIED_INTERNAL cannot close; `--surface internal` cannot hide). `SkillContractSurface`. Existing `WebhookPairGate` / `contrast-close-contract` stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.80; skill/alias description preview `v0.7.80 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.79 notes.

## 0.7.79

Skill appendix teaches production-mode invariants and Gate A before features. Agents use the full verb table for production missions instead of inventing a supervisor, bot org, `RUNTIME_OWNERSHIP`, fake token budgets, or `of merge`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.78 notes.

- **Reuse, not a second doctrine:** appendix **Production mode** points at the existing verb table, `of pack --owns-requirement`, `--tokens` refuse, reserved `RUNTIME_OWNERSHIP`, and [docs/long-mission.md](docs/long-mission.md). Consumer §20 / Apéndice A rows, if present, are copied verbatim — never invent a **Sí**. No `of gate`. No new CLI / supervisor / token ceiling.
- **Gate A before features:** do not pack `--role implementer` (or a net-new feature slice) until Gate A is clear. Signing a consumer production Go is captain (HITL), not `of close`. `of close --checklist` stays the field close proof (different plane).
- **Skill drives the cut:** SKILL / `/of` / appendix / `SkillSurface` markers teach the same wording. Hosts still load the short core.
- **Proof:** `SkillProductionMode`. `SkillSurface.errors`. Existing `StayOnRunSkill` / `LongMissionGuide` refuse lists stay. No new C-ID (honesty cap).
- Packaging: VERSION 0.7.79; skill/alias description preview `v0.7.79 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.78 notes.

## 0.7.78

Webhook HMAC signature + replay is a contrast PAIR gate. Accept a valid signature and reject replay or a bad signature, then `--both-sides`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.77 notes.

- **Reuse, not a webhook server:** `WebhookPair` extends `requirement_is_pair` and `--both-sides`. No new CLI / HTTP listener / supervisor / token ceiling. Integration replay stays a different word.
- **Oracle, not docs-only:** stdlib HMAC-SHA256 + delivery-id replay + timestamp skew. Tests fail on accept-without-reject or a broken signature check.
- **Skill drives the cut:** SKILL / `/of` / appendix teach webhook/HMAC/replay as PAIR. Stamp `--both-sides` only after both sides at the public surface.
- **Proof:** `WebhookPairContract` (valid accept; replay / bad signature / stale reject). `WebhookPairGate` (HTTP- extract; VERIFIED_INTERNAL and one-sided contract cannot close). `SkillWebhookReplayPair`. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.78; skill/alias description preview `v0.7.78 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.77 notes.

## 0.7.77

`of learn` length is advisory like `pack --slice`. Over 400 chars still stores and prints a note. `LEARNING_MAX_LINES` stays the hard dump bound. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.76 notes.

- **Reuse, not a second lint stack:** `LearningLint` mirrors `SliceLint` — length stays advisory (`learning_long`); chat-dump lines die (`learning.lines`). Schema `maxLength` is gone so a stored item is not schema-refused after the write. No new CLI / supervisor / token ceiling.
- **Write + advise, not silent nothing:** a 401-char learning is stored and listed. The stderr note names `work/scratch/leader/<file>.md` plus a short pointer. Lines over 4 still `die` on stderr (`of: error: learning.lines:`). Redirected stdout is not a silent keep-nothing.
- **Skill drives the cut:** SKILL / `/of` / appendix teach the same sizing language as oversized `--slice` (advisory; do not refuse). Lines stay the wall.
- **Proof:** `LearningLengthAdvisory` (401 chars stores + note; 400 quiet; lines hard refuse). `SkillLearnLengthAdvisory`. Existing provenance / dump tests stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.77; skill/alias description preview `v0.7.77 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.76 notes.

## 0.7.76

`of integrate --partial` keeps `hold` when landed residuals are complete and siblings remain in flight. The reason names `skipped_in_flight` instead of saying the wave closed. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.75 notes.

- **Reuse, not a second ledger:** `decide_regime` still runs on the landed subset. `hold_if_partial_in_flight` overlays that verdict with the existing `skipped_in_flight` list. No new CLI / schema / supervisor / token ceiling.
- **Honesty, not a close-guard bypass:** field stays open. `wave closed` is reserved for a complete-wave integrate. Landed-complete + flying siblings print `landed residuals complete; N sibling(s) still in flight: …`.
- **Skill drives the cut:** appendix teaches `--partial` hold + named in-flight siblings. Complete-wave integrate still says `wave closed; done_when still open`.
- **Proof:** `PartialIntegrateInFlightReason`. `recovery/partial-integrate-in-flight`. Existing `CollectSurvivesMissingResiduals` / complete-wave hold stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.76; skill/alias description preview `v0.7.76 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.75 notes.

## 0.7.75

`of collect` no longer turns conservative trust into an unsupported cannot-write claim when a residual is missing. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.74 notes.

- **Facts, not capability inference:** `CollectDiagnostic.spawn_note` reports known adapter / trust / outcome and actual nonempty `denied_actions`. A missing residual remains `pending/unavailable`. Conservative print-mode adapters may have permission involvement; the message ties that possibility to the named adapter and never asserts all conservative children cannot write.
- **Successful delivery stays supported:** conservative scratch and packet-bound residual files still collect normally. No trust-profile, spawn, residual validation, or integration behavior changed.
- **Skill drives the cut:** SKILL / `/of` / appendix teach the exact pending/unavailable, known-facts, and adapter-tied possibility wording in the same cut.
- **Proof:** `CollectSurvivesMissingResiduals` covers an in-flight conservative Grok spawn without the false claim. `AgyDeniedActionsSpawn` covers actual denials on a missing residual and preserves successful conservative residual collection. `SkillCollectConservativeDiagnostic` locks core / alias / appendix alignment. No new CLI / schema / supervisor / token ceiling.
- Packaging: VERSION 0.7.75; skill/alias description preview `v0.7.75 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.74 notes.

## 0.7.74

`of doctor` no longer FAILs the active-field diagnosis for historical stale packets on closed sibling fields. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.73 notes.

- **Reuse, not a second ledger:** `DoctorSkew.packs` still walks `list_field_homes`. Closed uses `field_is_open` (same as `of fields`) plus retained `CLOSE.json`. Open-field `order_rev` / `packed_age` still FAIL. No new CLI / schema / supervisor / token ceiling.
- **Historical, not rewrite:** closed-field stale packets print `historical` with field id + wave and a note. They do not set FAIL. Do not rewrite `CLOSE.json` or retained packets to green the current field.
- **Skill drives the cut:** SKILL / `/of` / appendix teach closed-field historical packs are informational (not FAIL). Open-field stale/aged packs still FAIL.
- **Proof:** `DoctorOnePassSkew` closed-sibling vs healthy active; open-field `order_rev` still FAIL. `recovery/doctor-closed-historical`. `SkillDoctorClosedHistorical`. Existing `recovery/doctor-one-pass-skew` still FAILs leftover stub + aged open pack. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.74; skill/alias description preview `v0.7.74 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.73 notes.

## 0.7.73

Codex `--output-schema` is a legal JSON Schema again: `usage.type` is `["object","null"]` once. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.72 notes.

- **Reuse, not a Codex bypass:** public `residual.schema.json` already has `usage` as `["object","null"]`. The Codex strict oracle was appending a second `"null"` because the key is optional. `CodexStrictSchema.nullable` keeps unique type unions. Spawn still passes `--output-schema` to `residual.codex.schema.json`. No dropped flag. No adapter-only skip.
- **Honesty, not a new verb:** SKILL / `/of` / appendix teach that the Codex residual schema type unions are unique (`usage` is `[object,null]`). OpenAI rejects duplicate null.
- **Proof:** `ResidualSchemaContracts` asserts `usage.type == ["object","null"]` and rejects duplicate members in residual `type` arrays. Spawn dry-run still names the same file (`OutputSchemaArgv` / `test_codex_output_schema_closes_every_object_branch`). No live Codex network call. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.73; skill/alias description preview `v0.7.73 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.72 notes.

## 0.7.72

`of issue --body-file` stays the existing per-child scratch draft gate and names that tree when it refuses. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.71 notes.

- **Reuse, not a second draft root:** `_issue_scratch_rel_ok` already is `canonical_scratch_rel` + `ISSUE.md` / `issues/<slug>.md` (including `leader`). Field scratch root, `.orderfield/scratch/`, and `/tmp` stay refused. No new CLI / schema / supervisor / token ceiling.
- **Error names the location:** refuse prints `.orderfield/work/scratch/<child_id>/` and `got:`. The old one-liner never said where a draft lives.
- **Skill drives the cut:** SKILL / `/of` / appendix teach the leader HITL draft (`.orderfield/work/scratch/leader/ISSUE.md` or the child's existing path) in the same cut. The misleading `--body-file scratch/ISSUE.md` example is gone.
- **Proof:** `IssueCli` accepts `.orderfield/work/scratch/leader/ISSUE.md`; reporter paths refuse and name the canonical tree. `SkillIssueBodyFileLeader`. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.72; skill/alias description preview `v0.7.72 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.71 notes.

## 0.7.71

Grok spawn delivers residual the same way claude/cursor do, and spawn metadata is finalized even when a timeout grandchild keeps stdout open. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.70 notes.

- **Reuse, not a grok-only stack:** `StreamJson.ARGV["grok"]` is the documented `--output-format streaming-json` (not invented `stream-json`). `build_spawn_argv` places it before `-p`. Residual extract reuses `StreamJson` + stdout (`SpawnResidual`), including on timeout. `--json-schema` stays omitted (no documented file-path residual schema). Not a qwen-style residual no-op.
- **Finalize, not started-only:** timeout uses daemon reader threads and a bound join (`ChildIO`) so a leaked grandchild cannot hang finalize. `spawns/<id>.json` always gets `outcome` + `exit` + `ended_at` on exit, timeout, and missing binary. Same `finalize()` as every adapter.
- **Skill drives the cut:** SKILL / `/of` / appendix teach grok `streaming-json` and finalized spawn metadata in the same cut.
- **Proof:** `GrokAdapterSpawn` (stdout extract; missing binary / timeout finalize + timeout extract). `SpawnFinalization.test_timeout_finalizes_when_grandchild_keeps_stdout_open`. Existing `StreamJsonParse` / `SpawnFinalization` stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.71; skill/alias description preview `v0.7.71 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.70 notes.

## 0.7.70

Packed-only children are not spawned and not ALIVE. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.69 notes.

- **Reuse, not a second pulse:** `SpawnRecord` reads `waves/<n>/spawns/<id>.json`. `child_pulse_verdict` and `of pulse` share it. No spawn record and no scratch activity → `PACKED`. Spawn metadata (or scratch, for a handoff child) still yields ALIVE/QUIET/STALE. `of status` `spawned` is that count — not the `children_spawned` pack budget.
- **next SPAWN, not HOLD-as-if-running:** packed-only in-flight prints `next SPAWN` (`of spawn` / `of handoff`). HOLD stays for spawned or scratch-active children. HANDOFF stays for all-STALE spawned children. Pulse stays the activity lens.
- **Skill drives the cut:** SKILL / `/of` / appendix teach `PACKED` and `SPAWN` in the same cut. Do not wait on a packet that was never launched.
- **Proof:** `PackedOnlyNotAlive` (pack without spawn → `spawned 0`, not ALIVE, `next SPAWN`; spawn record restores ALIVE/HOLD). Existing pulse STALE/HANDOFF stays. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.70; skill/alias description preview `v0.7.70 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.69 notes.

## 0.7.69

Claude spawn argv adds `--verbose` so `-p` + stream-json is accepted. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.68 notes.

- **Reuse, not a new flag table:** `StreamJson.ARGV["claude"]` already feeds `build_spawn_argv`. Claude Code rejects `-p`/`--print` + `--output-format stream-json` unless `--verbose` is also set (exit 1, no residual). Cursor/codex keep their existing stream flags. No new CLI / schema / event / supervisor / token ceiling.
- **Honesty, not a capability:** This is adapter argv so the documented stream-json PULSE path actually starts. Not a new pulse channel. Not a supervisor. SKILL / `/of` already teach stream-json → same scratch PULSE; they do not grow a fake `--verbose` verb.
- **Proof:** `StreamJsonParse` asserts claude dry-run argv has `-p` + `stream-json` + `--verbose`, and that cursor/codex/agy/qwen do not get `--verbose`. Existing `StreamJsonSpawn` stays. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.69; skill/alias description preview `v0.7.69 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.68 notes.

## 0.7.68

Mechanical anti-done-theater: claim shipped only after contrast RESOLVED + residual empty. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.67 notes.

- **Reuse, not a Stop hook:** `CloseChecklist` already is contrast RESOLVED + residual empty. `of close` already refuses the same gaps. `InFlightSignal.speak_line` already forbids claiming done while residual is MISSING. This cut adds one reused directive — `CloseChecklist.speak_line()` — printed by `of close --checklist`. No new CLI / schema / event / supervisor / token ceiling.
- **Mechanical, not an LLM judge:** `speak  do not claim shipped unless contrast RESOLVED and residual empty`. Quote the printed `contrast` + `residual` rows. If contrast is not RESOLVED or residual is MISSING, you may not claim shipped. Pair with 0.7.58 quote-PULSE.
- **Skill drives the cut:** Always-loaded `SKILL.md` core + `/of` + appendix teach the duty in the same cut (`of contrast` then `of close --checklist` before claiming shipped). Not a process supervisor. Not a bot org. Not `of merge`.
- **Proof:** `CloseChecklistProof` prints speak; `SkillAntiDoneTheater` (core / alias / appendix). Existing `recovery/multi-wave-close-checklist` stays. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.68; skill/alias description preview `v0.7.68 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.67 notes.

## 0.7.67

SKILL.md is a short always-loaded core. The rest of the leader procedure is `references/skill-appendix.md`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.66 notes.

- **Reuse, not a second skill:** Hosts still load `SKILL.md`. `install.sh` already copies the tree, so the appendix lands next to the core. `/of` still points at the sibling. Class `SkillSurface` names core / appendix / combined leader. No new CLI / supervisor / token ceiling.
- **Subtract first:** 0.7.65 `SKILL.md` was 62477 bytes of always-injected procedure. The core is the capability table + HITL contract + auto-continue. Steps 0–7, Forbidden, Roles, and stay-on-the-run live in the appendix. Agents must read the appendix before pack / spawn / contrast / close. The 0.7.66 adapter-resume gate stays in the core table.
- **Skill drives the cut:** `SKILL.md` / `/of` teach the split in the same cut. The core table still names every kernel verb, including `AdapterResume`. Claims honesty scans the appendix too. `validate-skill.sh` runs `SkillSurface`.
- **Proof:** `SkillSurfaceCore` (core under cap, appendix markers, install copies the file; `--kernel`). Existing `SkillLeaderInitiative` / `SkillHarnessAsk` / stay-on-run / HITL / `AdapterResumeSkill` / claims tests stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.67; skill/alias description preview `v0.7.67 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.66 notes.

## 0.7.66

Adapter resume/continue only when residual already has a session id. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.65 notes.

- **Reuse, not a parallel session stack:** `AdapterResume` reads optional `residual.session_id` (same optional-provenance pattern as `usage` / `denied_actions`). `build_spawn_argv` is the only argv translator. Not `ORDER.origin.session_id`. Not `session.json`. No new CLI / supervisor / token ceiling.
- **Gate:** claude/cursor emit documented `--resume ID` only when that key is already nonempty. Missing residual, blank id, or `-1`/`0` is a fresh spawn. `require()` dies with a clear error. Never invent an id. Never emit `--continue` / `-c`.
- **Honesty omit:** Codex `exec`, agy, grok, qwen, opencode, orca, generic have no documented exec-resume-by-id — no-op even when the residual carries an id. Codex `--output-schema` omits the key (residual provenance, not a Codex output field).
- **Skill drives the cut:** `SKILL.md` / `/of` teach the gate. Spawn may copy a harness-reported stream `session_id` onto a landed residual (`AdapterResume.merge`); never invent a residual just to hold it.
- **Proof:** `AdapterResumeGate` / `AdapterResumeSpawn` / `AdapterResumeSkill` / `ResidualSessionIdSchema`. Existing spawn argv tests stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.66; skill/alias description preview `v0.7.66 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.65 notes.

## 0.7.65

`OF_TRUST=plan` maps documented native plan flags. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.64 notes.

- **Reuse, not a parallel stack:** `_TRUST_FLAGS` / `trust_flags` stay the only translator. `YOLO_FLAGS` unchanged. No new CLI / supervisor / token ceiling.
- **Native plan flags only:** cursor `--mode plan`, agy `--mode plan`, grok `--sandbox read-only`. Claude / Codex / Qwen plan rows stay. Do not invent harness flags.
- **Honesty fallthrough:** Cursor / OpenCode / Grok `auto-edit`/`auto` stay conservative (no accept-edits; `--force` / `--auto` / `--always-approve` are yolo only). Claude `auto` stays `acceptEdits` (classifier `--permission-mode auto` is account/model gated). Codex `--ask-for-approval` is not a reliable `exec` flag. Orca / generic stay untranslated.
- **Skill drives the cut:** `SKILL.md` / `/of` teach the new plan mappings and the honesty omit. Table in `references/adapters.md` stays lockstep with `_TRUST_FLAGS`.
- **Proof:** `TrustNativeFlags` in `tests/test_spawn_trust.py`. Existing trust matrix stays. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.65; skill/alias description preview `v0.7.65 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.64 notes.

## 0.7.64

agy residual `--json-schema` reuses the Codex file. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.63 notes.

- **Reuse, not a parallel schema:** `OutputSchema` maps Codex `--output-schema` and agy `--json-schema` onto the same `residual.codex.schema.json`. Codex `-o` residual file stays. agy flags still precede `-p`. `StreamJson.residual` also reads `structured_output` on the existing json envelope. `ArgvRedact` keeps the `--json-schema` basename.
- **Honest omit:** Claude `--json-schema` is an inline JSON string and pairs with `--output-format json`, which would drop stream-json PULSE. Do not pass a file path. Do not inline a second schema stack. Qwen `--json-schema` stays a structured_output tool, not residual delivery. Codex path intact.
- **Skill drives the cut:** `SKILL.md` / `/of` teach agy `--json-schema` residual.codex and Claude omit. No new CLI / supervisor / token ceiling / invented schema file.
- **Proof:** `OutputSchemaArgv` / `OutputSchemaExtract` / `OutputSchemaRedact` / `OutputSchemaSkill`. Existing Codex `--output-schema` and multi-harness residual tests stay. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.64; skill/alias description preview `v0.7.64 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.63 notes.

## 0.7.63

Agy `denied_actions` land on the residual under conservative trust. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.62 notes.

- **Reuse, not a trust change:** `AgyDeniedActions` reads the existing agy `--output-format json` envelope via `StreamJson.parse_line`. Conservative argv still emits no bypass. `yolo` is still the only skip-permissions path.
- **Honesty:** copy nonempty harness `denied_actions` into optional `residual.denied_actions` plus spawn meta and a `denied_actions=` line. Missing or empty is omit — not approval. `yolo` does not copy (bypass is not a clean conservative run). Never invent a residual just to hold the list. Codex `--output-schema` omits the key (agy residual provenance, not a Codex output field; do not require or null-force).
- **Skill drives the cut:** After conservative agy spawn, read `residual.denied_actions` (or the spawn line). Those tools were refused. Do not invent `[]`. Do not flip `OF_TRUST=yolo` to hide them.
- **Proof:** `AgyDeniedActionsParse` / `AgyDeniedActionsSpawn` / `AgyDeniedActionsSkill` / `ResidualDeniedActionsSchema`. Existing trust matrix stays. No new CLI / supervisor / token ceiling.
- Packaging: VERSION 0.7.63; skill/alias description preview `v0.7.63 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.62 notes.

## 0.7.62

stream-json / JSON event streams from supported harnesses feed the same PULSE. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.61 notes.

- **Reuse, not a second pulse:** `PulseProgress` still reads `scratch/<id>/PULSE`. `extract_json_object` still lands a residual from stdout when the child did not write the file. `StreamJson` parses one NDJSON/JSON object into a ≤10-word milestone and an optional residual. `of status` / `resume` / `pulse` unchanged.
- **Documented streams only:** claude and cursor spawn `--output-format stream-json`; codex spawn adds `--json`. agy / qwen keep `--output-format json`; opencode keeps `--format json`. No invented stream-json. PATH is still not auth.
- **Live feed without a supervisor:** `run_child` sees stdout lines as they arrive and appends to the same PULSE (`PulseProgress.append`). Child heartbeat still writes that file. Not a process supervisor. Not a fake token budget.
- **Skill drives the cut:** `SKILL.md` / `/of` teach that spawn stream-json feeds the same scratch PULSE the leader already quotes. SLAVE heartbeat stays. No new CLI / schema / event / daemon.
- **Proof:** `StreamJsonParse` / `PulseProgressAppend` / `StreamJsonSpawn` / `StreamJsonPulseSkill`. Existing `InFlightVisibility` still quotes the file.
- Packaging: VERSION 0.7.62; skill/alias description preview `v0.7.62 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.61 notes.

## 0.7.61

Living model catalog (intelligence × cost) per harness, advisory for the skill/leader. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.60 notes.

- **Reuse, not a router:** `AdapterHints` still writes only after consent. `EfficiencySignal` still proposes after residuals. The new sheet is `docs/model-catalog.md` + `docs/model-catalog.json`. No `of catalog`. No spawn routing. No `budget.tokens` ceiling.
- **Honesty:** rows cite public price sheets (Anthropic / OpenAI / xAI / Cursor) or say `unknown`. Gemini list dollars this cut come from Cursor's published Google rates and name the unfetched Gemini sheet. Smarter is not always costlier (Opus 5 < Fable 5; Grok 4.6 < Opus 5). No invented IQ ranks.
- **Skill drives the cut:** `SKILL.md` / `/of` **consult** the catalog before proposing cheap vs frontier or asking a multi-harness mix. README hero names the consult. `of doctor` prints one `catalog` pointer. Class `ModelCatalog`.
- **Proof:** `ModelCatalogHonesty` (JSON/MD lockstep + sourced-or-unknown) and `SkillModelCatalogConsult` (skill/alias/README consult-before-propose). Existing `SkillLeaderInitiative` / `SkillHarnessAsk` stay. No new CLI.
- Packaging: VERSION 0.7.61; skill/alias description preview `v0.7.61 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.60 notes.

## 0.7.60

Quick detect which listed harnesses are present vs missing, without lying about auth. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.59 notes.

- **Reuse, not a new verb:** `AdapterDetect` wraps `detect_adapters` / `pick_adapter`. `of detect` and the doctor adapters section share present / missing / `auth=not-verified`. Detect stays PATH-only (no version probe, no login probe). Doctor still adds version. No `of ask`. No `of probe`.
- **Honesty on the quick surface:** `of detect` prints `present:` / `missing:` / `honesty: PATH≠auth (Partial)` and never `auth=ok`. A path is not a session. C-015 stays Partial.
- **Skill drives the cut:** After the 0.7.59 mix ask, the leader runs `of detect`, quotes present / missing / PATH≠auth, and mixes only **present**. Never claim login from PATH.
- **Proof:** `AdapterDetectHonesty` (skill/alias/README) and `AdapterDetectCli` (inventory + CLI). Existing agy/qwen detect tests and doctor PATH≠auth assertions stay. No new schema / CLI verb / supervisor.
- Packaging: VERSION 0.7.60; skill/alias description preview `v0.7.60 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.59 notes.

## 0.7.59

Leader skill asks same-harness categories vs multi-harness mix before pack. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.58 notes.

- **Reuse, not a catalog:** The ask lives in `SKILL.md` / `/of` next to the cheap vs frontier propose. Same-harness still pins with `of patch --harness`. Mix still inventories with `of detect` (PATH ≠ auth). No second harness list. No `of ask`. No new CLI / schema / router / supervisor.
- **Active consent:** The old text was a passive default (do not mix unless the user asks). The leader now **must ask** once before the first multi-role pack (or when re-planning): same-harness categories vs a claude/codex/cursor/grok/agy mix. A single obvious pack on the current harness is not this beat. Never silent mix.
- **C-014 stays Partial:** the kernel still does not prompt on stdin. The skill ask is C-143. Optional `of ask` remains deferred.
- **Proof:** `SkillHarnessAsk` requires ask-in-chat before pack in the skill table; alias mirrors; README hero names the consent ask. Claims honesty stays green. No new CLI.
- Packaging: VERSION 0.7.59; skill/alias description preview `v0.7.59 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.58 notes.

## 0.7.58

In-flight liveness is now a turn-end leader duty, not a manual `of pulse`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. No daemon, no supervisor, no new schema/CLI. Do not rewrite v0.7.57 notes.

- **Reuse the one pulse channel:** `of status` / `of resume` already quote `PulseProgress` lines under the `running` banner (0.7.40). This cut adds one reused directive — `InFlightSignal.speak_line()` (`speak  quote a PULSE line above to the user; do not claim done while running`) — printed by both `cmd_status` and `cmd_resume` while any residual is MISSING.
- **Subtract the anti-pattern:** the old `activity    of pulse (…)` line told the human to run `of pulse` by hand even though the PULSE was already on screen — the exact thing the outcome forbids. It is replaced by the `speak` directive. No second pulse channel.
- **Skill drives the cut:** `SKILL.md` / alias generalize the quote-PULSE rule from `next=HOLD` to **every in-flight turn** — before ending a turn or claiming the mission/field done, run `of status` / `of resume` and quote the live PULSE; a "done" while children fly is a broken run.
- **Proof:** `InFlightVisibility.test_status_and_resume_tell_leader_to_quote_pulse`; updated `test_missing_residual_is_in_flight` / `test_status_surfaces_in_flight`. No new schema, event, verb, or daemon.
- Packaging: VERSION 0.7.58; skill/alias description preview `v0.7.58 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.57 notes.

## 0.7.57

Grok and agy honor consented `--model` passthrough. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.56 notes.

- **Reuse, not a router:** `AdapterHints.MODEL_FLAG_ADAPTERS` now includes `grok` and `agy`. Same `spawn_model` / `spawn_flags` / consent gate as claude/codex/cursor. Named `--model NAME` only. No invented cheap/frontier aliases (those CLIs have no haiku/opus-style ids). Tier-only stays no-op argv, like Codex/Cursor.
- **Flags before `-p`:** Grok and agy insert `--model` with the existing trust flags, before `-p`. Agy still cannot take flags after `-p` (that token is the prompt). No consent → argv unchanged.
- **Skill drives the cut:** `SKILL.md` / alias / `references/adapters.md` / adapters feature teach grok/agy as pass adapters. `of doctor` lists them on `pass`. Orca / qwen / opencode / generic stay no-op.
- **Proof:** `AdapterHintsCli` / `AdapterHintsArgv` cover named-model argv, no-consent unchanged, and tier-only no-op for grok + agy. Existing claude/codex/cursor assertions stay. No new CLI.
- Packaging: VERSION 0.7.57; skill/alias description preview `v0.7.57 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.56 notes.

## 0.7.56

`ResidualQuality` byte cap no longer refuses honest structured evidence. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.55 notes.

- **Shape first:** `TURN_RE` and the 40-line cap stay the dump detectors. The 4000-char cap fires only when shape is ambiguous (no transcript markers, and no counts/paths/shas). Honest structured residuals like the #116 field (4248 / 5590 chars) collect. An unstructured blob over 4000 chars still dies.
- **Recovery named:** A size or line refuse names `scratch/<child>/notes.md` + re-spawn the same packet. Do not hand-edit the residual JSON.
- **Skill drives the cut:** `SKILL.md` / alias teach structured-over-4000 is not a dump, and the notes.md recovery. No new CLI. No new schema.
- **Proof:** `WaveReportQualityGate.test_structured_evidence_over_old_char_cap_is_accepted` / `_collects`; transcript dumps still refuse (`test_transcript_dump_still_refused_with_structured_markers`; `recovery/wave-report-quality-gate`).
- Packaging: VERSION 0.7.56; skill/alias description preview `v0.7.56 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.55 notes.

## 0.7.55

Residual schema accepts optional top-level `v`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.54 notes.

- **Silent compatibility:** `schemas/residual.schema.json` lists optional top-level `v` (integer). Kernel `--json` reports already emit `"v": 1`; children that mirror that document are no longer `INVALID … unexpected properties: ['v']`. The kernel does not read residual `v`. Residuals without `v` stay valid. Other unexpected keys still fail. Codex `residual.codex.schema.json` stays the strict derivative.
- **Child contract:** `SLAVE.md` names optional `v` as ignored. No new collect procedure. Reports still emit `v`.
- **Proof:** `ResidualSchemaContracts.test_optional_document_v_is_ignored` and `test_collect_accepts_residual_with_document_v`. No new CLI.
- Packaging: VERSION 0.7.55; skill/alias description preview `v0.7.55 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.54 notes.

## 0.7.54

Quoted skill YAML so agy / npx skills discover orderfield. Shared Gemini dest. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.53 notes.

- **Quoted YAML:** `SKILL.md` / `of/SKILL.md` `description:` (and `compatibility:` on orderfield) are double-quoted. Unquoted em dash `—` plus many `:` made strict parsers skip the skill while Finder still showed the folder. Product text meaning is unchanged.
- **Shared dest:** `install.sh` `agy_dests` adds `~/.gemini/skills/<name>` (Pedro-confirmed Shared). Global remains `~/.gemini/antigravity-cli/skills/<name>`. `~/.gemini/config/skills/<name>` stays optional legacy when that parent exists. Alias `/of` follows the same dests. `SkillVersionSkew` / `of doctor` scan Shared.
- **Proof:** `SkillFrontmatterQuotedGate` strict-loads the quoted frontmatter and refuses the unquoted colon/em-dash form. `install.sh` lists Shared `.gemini/skills`. `validate-skill` + `check-claims` + `check_packaging_bump` green. No new CLI.
- Packaging: VERSION 0.7.54; skill/alias description preview `v0.7.54 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.53 notes.

## 0.7.53

Skill-first cheap vs frontier propose. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.52 notes.

- **Leader initiative:** When the leader understands a real multi-role wave (init → first pack, or re-planning roles), `SKILL.md` **must propose** a cheap vs frontier distribution in chat before packing. On yes → `of patch --model-hints field` (or `wave`) and pack `--model-tier` / `--model`. Reuses 0.7.47 `AdapterHints` + 0.7.48 `EfficiencySignal`. Never a silent switch. Not a router. Not a new CLI.
- **README surface:** The opening problem → feature table names that the plan can propose cheap vs frontier workers with consent. Not buried only in Accounting.
- **Post-hoc stays ask-only:** If `of status` / `of resume` prints `efficiency propose …`, the skill asks again and on yes runs the printed patch. Never `of pack --tokens`.
- **Proof:** `SkillLeaderInitiative` requires propose-in-chat before pack `--model-tier` in the skill table; alias mirrors; README hero names the consent propose. Claims honesty stays green. No new CLI.
- Packaging: VERSION 0.7.53; skill/alias description preview `v0.7.53 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.52 notes.

## 0.7.52

README Mid-flight H2 sits before Install. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.51 notes.

- **Mid-flight early:** The section **Mid-flight, the plan can change without dying** moves above `## Install`. Own H2. Three kinds of change plus sibling fields stay intact. Not folded into the problem table. Kernel abstractions, Haken analogy, and install recipes stay below.
- **Skill drives the cut:** `SKILL.md` / alias point at that README order. Description preview names the Mid-flight H2 before Install.
- **Proof:** `ReadmeProductSurface` requires the Mid-flight H2 before Install. Claims honesty stays green (`python3 docs/audit/check-claims.py`). No new CLI.
- Packaging: VERSION 0.7.52; skill/alias description preview `v0.7.52 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.51 notes.

## 0.7.51

README product surface leads with typical problems → what Orderfield does. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.50 notes.

- **Use cases first:** The README opening is problem → feature (brief/SPEC on disk, mid-run amend, `of resume` / handoff, exclusive owners, close is proof, contract under `.orderfield/`). Kernel abstractions, install checksum recipes, compared-to, and the threat-model depth stay below. Haken “slow field constrains the fast” remains an analogy, not a science claim, with a link to [references/principles.md](references/principles.md).
- **Skill drives the cut:** `SKILL.md` / alias point at that README positioning. Description preview names a plan that survives chat, a token cut, and a model switch. No new CLI.
- **Proof:** `ReadmeProductSurface` requires the use-case table before kernel abstractions and the Haken analogy + principles link below. Claims honesty stays green (`python3 docs/audit/check-claims.py`). No theater slogans.
- **Eval stream:** recovery `stdout_not_contains` / `stderr_not_contains` strip filesystem paths so a macOS mkdtemp (`…/wsm_g8s980000gn/T/…`) cannot look like reserved `80000` token theater. `eval_run_of` already sets `OF_NO_UPDATE_CHECK=1`. `EvalStream`.
- Packaging: VERSION 0.7.51; skill/alias description preview `v0.7.51 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.50 notes.

## 0.7.50

Claims honesty gate on the skill / product surface. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.49 notes.

- **Reuse, not a verb:** `docs/audit/check-claims.py` already uniquely numbered C-IDs and counted verdicts. `ClaimsHonesty` adds: advertised truth score must match the table and stay ≤98%; critical Contradicted fails; marketing theater on `SKILL.md` / `of/SKILL.md` / `README.md` fails. Wired into `validate-skill.sh`. No `of claims`. No new schema. Not a supervisor.
- **Skill drives the cut:** `SKILL.md` / alias teach `python3 docs/audit/check-claims.py` after kernel or published skill/docs claims change. Agents must not invent finished-product slogans or a 100% honesty number.
- **Proof:** `ClaimsHonestyGate` injects theater and an inflated score and requires the checker to die. On `of eval --strict --kernel`. Live tree must stay green.
- Packaging: VERSION 0.7.50; skill/alias description preview `v0.7.50 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.49 notes.

## 0.7.49

`of contrast --diff` human-readable narrative. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.48 notes.

- **Gaps as prose:** `of contrast --diff` prints one `ContrastDiff` narrative from the same `ContrastReport` rows plus `SpecDiff` flags (`of spec-diff`). DELIVERED means owned, not close-ok. VERIFIED_INTERNAL is not the public contract. RESOLVED is not CLOSED. An ORDER omission can remain after the close gate is RESOLVED — the narrative names that split. No theater (`mission complete` / `all delivered` / `CLOSED`). Default `of contrast` one-pager + machine JSON stay. No new verb. No `CONTRAST.json`.
- **Skill drives the cut:** `SKILL.md` / alias teach `of contrast --diff` when reviewing binding gaps. Same-harness, stdlib kernel.
- **Proof:** `recovery/contrast-diff-narrative` reuses the contract-close fixture. `ContrastDiffNarrative` on `of eval --strict --kernel`. Existing `recovery/contrast-close-contract` / `ContrastReportRenderer` stay.
- Packaging: VERSION 0.7.49; skill/alias description preview `v0.7.49 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.48 notes.

## 0.7.48

Efficiency signal + propose model uptier/downtier. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.47 notes.

- **Design first:** [docs/efficiency-signal.md](docs/efficiency-signal.md). Reuses residual quality, `owned_path_presence`, and 0.7.47 `AdapterHints`. Optional `residual.usage` `{tokens?, model?}` is harness-reported provenance (like `origin.session_id`). Missing stays valid. Not a second money ledger. `session.json` is unchanged.
- **Ask, never switch:** `EfficiencySignal` scores landed live-wave residuals: quality (`ok` / `escalate` / `rework`) × optional `usage.tokens`. ≥2 cheap failures → propose uptier. Frontier boilerplate with reported tokens → propose downtier. `of status` / `of resume` print one line; `of doctor` always has the section; `--json` carries `{propose, reason, consent, scored}`. Acting is still `of patch --model-hints` / `--model-tier` after the human says yes. No silent `adapter_hints` write.
- **Accounting stays honest:** `budget.tokens` remains reserved (`tokens=0`; `--tokens N>0` dies). Usage is never compared to that field. No invented spend. No token ceiling.
- **Skill drives the cut:** If status/resume prints `efficiency propose …`, ask; on yes run the printed patch. Children may copy harness tokens into `residual.usage`. Do not invent. Do not `--tokens`.
- **Proof:** `recovery/efficiency-signal` + `EfficiencySignalProof` / `EfficiencySignalUnit` on `of eval --strict --kernel`.
- Packaging: VERSION 0.7.48; skill/alias description preview `v0.7.48 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.47 notes.

## 0.7.47

Optional per-task model hints via adapters. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.46 notes.

- **Consent, then a disk hint:** The leader asks once. `of patch --model-hints field|wave` writes `ORDER.adapter_hints`. `off` clears. `--model-tier cheap|frontier` and `--model NAME` on patch need that consent. `of pack --model-tier` / `--model` is per-packet consent and does not need a field write. No consent and no pack flags → packet has no hint; spawn argv is unchanged. Role never auto-picks a model. Not a router. Not a supervisor. Not `of merge`.
- **Spawn passthrough, not a catalog:** Claude/Codex/Cursor get `--model` when the packet names one. Claude also maps `cheap→haiku` / `frontier→opus` (harness aliases). Codex/Cursor with only a tier stay no-op argv. Orca `task-create` has no `--model` (hint on disk only). Qwen/OpenCode/Grok/agy/generic stay no-op. `of doctor` prints pass vs no-op.
- **Skill drives the cut:** Ask whether cheaper workers should run grunt packs. Then write the hint. Wave consent dies on `next-wave`. Sibling efficiency-signal / propose uptier stays later — this cut is consent + hints only.
- **Proof:** `AdapterHintsCli` / `AdapterHintsUnit` / `AdapterHintsArgv` on `of eval --strict --kernel`. Consent gate, hint write/read, spawn argv for supported adapters, no-op for the rest, no silent auto-switch.
- Packaging: VERSION 0.7.47; skill/alias description preview `v0.7.47 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.46 notes.

## 0.7.46

Daily ask-to-update when `of` is behind. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.45 notes.

- **Consent, not silent:** Once per day, if a newer GitHub `VERSION` exists than the installed kernel, `of status` / `of resume` / `of pulse` print one stderr ask and `of doctor` prints an `update` section. A TTY doctor prompts `[y/N]`. On yes, `install.sh --global --from-release` fetches the release tag archive and verifies SHA256SUMS. Default is no. `OF_NO_UPDATE_CHECK=1` still disables. Silent offline. Not a daemon, not a cron, not a process supervisor.
- **`--from-release`:** `install.sh` ignores a checkout next to the script so a mortal/HOME dest cannot reinstall itself. Pin stays `ORDERFIELD_VERSION` / `ORDERFIELD_REF` + release assets.
- **Skill drives the cut:** `SKILL.md` / alias teach: ask the user; do not upgrade mid-ORDER without consent; on yes run the printed `--from-release` command. Cache `asked_at` at `~/.cache/orderfield/update-check.json` (`OF_UPDATE_CACHE`).
- **Proof:** `UpdateAskDaily` (no ask when current; ask when behind once; no second ask same day; consent argv/env uses `--from-release` + `ORDERFIELD_VERSION`/`REF`) on `of eval --strict --kernel`. `InstallPin.test_from_release_ignores_local_checkout` keeps the SHA-256 remote path.
- Packaging: VERSION 0.7.46; skill/alias description preview `v0.7.46 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.45 notes.

## 0.7.45

Close-is-proof RFC invariants. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.44 notes.

- **RFC, not a second tree:** [docs/close-is-proof.md](docs/close-is-proof.md) enumerates the durable close contract: contrast RESOLVED + residual empty + one stamp (`CLOSE.json`). Residual empty is the end of flying, not the close. Templates stay on [close-honesty.md](docs/close-honesty.md). The operator walk stays on [long-mission.md](docs/long-mission.md). Theater stays on the 0.7.35 addendum. No new CLI. No new schema. No new eval.
- **Skill drives the cut:** `SKILL.md` / alias teach the RFC when an agent asks what closed means. A turn that claims closed without `CLOSE.json` is still dual-truth.
- **Proof:** existing fixtures only — `recovery/multi-wave-close-checklist`, `recovery/contrast-close-contract`, `recovery/atomic-close-flag-lag`, `recovery/adversarial-dual-truth`. `CloseIsProofRfc` is the file-surface lock. No invented coverage.
- Packaging: VERSION 0.7.45; skill/alias description preview `v0.7.45 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.44 notes.

## 0.7.44

Harness matrix residual on deep-install dests. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.43 notes.

- **Claude / Codex / Cursor share one residual on deep dests:** `recovery/multi-harness-residual` now includes Cursor `--dry-run` on the same packet residual path. Grok stays. `MultiHarnessResidual` stages the skill at `~/.claude|~/.agents|~/.cursor/skills/orderfield` under a long HOME (not a padded fake root, not a pip path) and re-runs spawn dry-run from each dest. Codex `--output-schema` still names `residual.codex.schema.json` (`ArgvRedact`). Collect still accepts that residual. No new adapter. No PATH mock. No second eval engine.
- **Leader path:** spawn preview lost the schema basename, or multi-harness residual must be proven → `of eval recovery/multi-harness-residual`. SKILL “What to type next” names that eval.
- **Proof:** `MultiHarnessResidual.test_matrix_stays_green_on_deep_install_dests` plus dest-relpaths from `SkillVersionSkew`. On `of eval --strict --kernel`. Existing Codex basename coverage stays inside that dest loop.
- Packaging: VERSION 0.7.44; skill/alias description preview `v0.7.44 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.43 notes.

## 0.7.43

Mortal-install one-sitting demo. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.42 notes.

- **One sitting:** `docs/demo/mortal-install.sh` reuses `install.sh` then the installed `of doctor`. `--global` lands under `$HOME`. `--root PATH` is hermetic. Exit 0 only when doctor prints `ok` (kernel + skills). Then names the disk contract (`.orderfield/`, `of resume`, no supervisor / `of merge`). Not a second installer. Not pip. Not a daemon.
- **Skill drives the cut:** `SKILL.md` / alias teach the script + `of doctor` when a human asks install or verify. Page: [docs/demo/mortal-install.md](docs/demo/mortal-install.md). Pin recipe stays README / PUBLISH.
- **Proof:** `MortalInstallDemo` in `tests/test_packaging.py` runs `--root` and requires `doctor        ok` plus the disk-contract lines. Existing `InstallScript` / `InstallPin` stay.
- Packaging: VERSION 0.7.43; skill/alias description preview `v0.7.43 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.42 notes.

## 0.7.42

Multi-wave close proof checklist. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.41 notes.

- **Close checklist:** `of close --checklist` prints one `CloseChecklist` document (human one-pager + machine JSON): contrast gate + residual empty. Dry-run — does not stamp `CLOSE.json`. Exit 2 while contrast is OPEN or an in-flight residual is MISSING. Reuses `ContrastReport` + `WaveRoster`. No new verb. No supervisor. No `CHECKLIST.json`.
- **Flying is not closed:** `of close` still refuses while contrast is OPEN. It now also refuses while any packed child across waves has a MISSING residual. A stack of `status=done` residuals is still not SPEC closed. Empty residual is the end of flying, then contrast RESOLVED, then one stamp.
- **Skill drives the cut:** `SKILL.md` teaches `of close --checklist` before `of close` on the public-surface and multi-wave rows. Alias version locksteps.
- **Proof:** `recovery/multi-wave-close-checklist` / `CloseChecklistProof` on `of eval --strict --kernel`. Contrast RESOLVED + residual MISSING cannot stamp; `--checklist` writes nothing; after the live residual lands, dry-run stays unstamped and `of close` writes `CLOSE.json`.
- Packaging: VERSION 0.7.42; skill/alias description preview `v0.7.42 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.41 notes.

## 0.7.41

Cross-field open-pack roster for epic dashboards. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.40 notes.

- **Open packs across sibling fields:** `of fields` prints a `packs` section of in-flight children (residual MISSING) from every open home. `of fields --json` is the dashboard path: one JSON object from `PackRoster` (`field`, `child_id`, `wave`, `role`, `residual`, `age_s`, `packet`). Reuses `FieldRoster` / `DoctorSkew.wave_packet_files` / `residual_missing` / `PackedAge`. Closed-field leftovers stay orphans (`of retain` / `of gc`). `of status --json` stays one bound field. No new verb. No new schema. No daemon. Not Notion. Not `of merge`.
- **Leader path:** several open fields + flying work → `of fields` / `of fields --json`, then `--field` / `of handoff` on the named packet. Do not invent a second roster or a process supervisor.
- **Proof:** `recovery/cross-field-pack-roster` fails if two sibling packs hide, if `--json` is not one object, or if `status --json` grows the other field's child. `PackRosterCrossField` covers empty JSON, both packs, and closed/done omission. On `of eval --strict --kernel`. Existing `recovery/field-roster-ux` stays.
- Packaging: VERSION 0.7.41; skill/alias description preview `v0.7.41 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.40 notes.

## 0.7.40

Live child progress on disk. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.39 notes.

- **PULSE lines under `running`:** Children already append milestone lines to `scratch/<id>/PULSE`. The kernel now reads the last 1–3 (`PulseProgress`) and prints them on `of status` / `of resume` / `of pulse` under the `running` banner. A missing or empty `PULSE` stays `running` — no crash, no invented diary. `of status --json` `in_flight_detail[]` carries the same `progress` list. Reuses `InFlightSignal` / `StatusReport`. No new file. No new schema. No daemon. No process supervisor.
- **Leader must speak:** `SKILL.md` teaches that `next=HOLD` + in-flight is a one-liner to the user each turn from the last `PULSE` line. Silence is a broken run for the human. `SLAVE.md` names the write path.
- **Proof:** `recovery/in-flight-visibility` now requires the fixture `PULSE` text on status/resume/pulse and `--json` `progress`. `InFlightVisibility` covers present lines, missing file, and last-3 tail. On `of eval --strict --kernel`.
- Packaging: VERSION 0.7.40; skill/alias description preview `v0.7.40 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.39 notes.

## 0.7.39

Dogfood UX: doctor skill SKEW is advisory; residual dest is awaiting; first-home roster label. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.38 notes.

- **Doctor skill SKEW is advisory (#88):** `of doctor` still prints `SKEW` when an existing HOME skill dest disagrees with this checkout. That alone is `doctor WARN` / exit 0 plus `bash install.sh --global`. Exit 2 / `doctor FAIL` is field, schema, lock, symlink, or kernel. `of --json` / `OF_JSON=1` `doctor` event carries `ok_field` and `ok_skills`. Leftover stub / dangling ACTIVE / stale packs still FAIL.
- **Residual dest is awaiting:** `of pack` and `of handoff --packet` print `residual (awaiting)=<path>` so the dest is named before the file exists. Field `of handoff` prints `residual    MISSING` like resume, and `--json` keeps `residual_path` for the expected dest. Status already said MISSING.
- **First-home roster label:** `of fields` labels the top-level `.orderfield/ORDER.json` home `first`, not `legacy`. Internal layout kind stays. First `of new` still promotes under `fields/<id>/`.
- **Proof:** `DoctorSkillVersionSkew` / `DoctorOnePassSkew` / `MidEpicHandoffPacket` plus `recovery/doctor-advisory-ux` are on `of eval --strict --kernel`. Existing `recovery/doctor-one-pass-skew` still FAILs leftover stub + aged pack.
- Packaging: VERSION 0.7.39; skill/alias description preview `v0.7.39 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.38 notes.

## 0.7.38

Pack `--out` accepts the physical nested path. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.37 notes.

- **Nested `--out` (#94):** `of pack --out` compares after `physical_field_rel`, so the path `of pack` prints (`.orderfield/fields/<id>/waves/…`) is accepted as well as the logical `.orderfield/waves/…` contract path. A refuse names both expected forms. No new verb. No new schema. Not a token budget.
- **Proof:** `PackOutPhysicalNested` is on `of eval --strict --kernel`. Unittest covers nested field + physical `--out`.
- Packaging: VERSION 0.7.38; skill/alias description preview `v0.7.38 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.37 notes.

## 0.7.37

Adversarial dual-truth corpus. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.36 notes.

- **Corpus, not a runtime:** `recovery/adversarial-dual-truth` reuses the contract-close fixture and walks three adversary moves already on disk: child-forged close without `CLOSE.json` (contrast stays CLOSE BLOCKED; `of close` refused), `of pack --tokens 80000` dies as reserved accounting, and `of unpack` of a reporter is refused (packet stays). Spawn dry-run still prints that paid usage is not a budget. `EvalFileAssert.absent` / `file_missing` lets a step fail if a proof file appears. `AdversarialDualTruthCorpus` is on `of eval --strict --kernel`. Existing `recovery/contrast-close-contract` / `recovery/budget-seconds-honesty` / `recovery/atomic-close-flag-lag` stay.
- **Skill drives the proof:** `SKILL.md` “What to type next” and the pack/close paragraphs name `of eval recovery/adversarial-dual-truth` so a leader does not invent a token ceiling or unpack-as-close. No new CLI. No new schema. Not a fake budget. Not a process supervisor.
- Packaging: VERSION 0.7.37; skill/alias description preview `v0.7.37 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.36 notes.

## 0.7.36

Long-mission operator walk. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.35 notes.

- **Epic → waves → amend → close is proof:** [docs/long-mission.md](docs/long-mission.md) walks the existing verbs (`of init` / `of new --parent`, `of wave`, `of pack`, `of handoff`, `of resume`, `of spec --amend`, `of contrast`, `of close`). Slice `done` is not SPEC closed. Close is contrast RESOLVED + `CLOSE.json`. Theater stays on the 0.7.35 addendum — this page does not copy it. No new CLI. No new schema. Not a process supervisor. Not `of merge`.
- **Skill points at the walk:** `SKILL.md` “What to type next” and the sibling-field resume paragraph name the guide so a leader does not invent a parallel loop.
- Packaging: VERSION 0.7.36; skill/alias description preview `v0.7.36 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.35 notes.

## 0.7.35

Long-task residual-theater threat-model addendum. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.34 notes.

- **Residual theater is named, not invented:** [docs/external-brief.md](docs/external-brief.md#long-task-residual-theater) adds the long-task addendum under the existing threat model. A stack of `status=done` residuals, a chat dump, or a slogan is not SPEC closed. Disk contract: structured residual + `escalate_up` on field rewrite + contrast RESOLVED then `of close` (`CLOSE.json`). Chat-dump row joins the child-cannot table (`recovery/wave-report-quality-gate`). No new schema. No new CLI. Not a token budget. Not a process supervisor.
- **Pointers stay one page:** close-honesty and glossary residual cite the addendum. No second threat-model silo.
- Packaging: VERSION 0.7.35; skill/alias description preview `v0.7.35 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.34 notes.

## 0.7.34

Pack `--explain`. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.33 notes.

- **Dry-run slice sizing:** `of pack --explain` prints why a `--slice` is oversized (`SliceLint.document` / `human`) and does not write a packet, scratch, or `children_spawned` charge. Whole-phase slogans still die (`slice.phase`). Length ≥800 is `advisory` (same lint as the write path) and names the split/constraints fix — not `of unpack`, because nothing was written. Human stdout first. No `pack --json` stdout; `of --json` / `OF_JSON=1` extends the existing `pack` event with `explain=true`, `written=false`. No new schema. Not a token budget.
- **Eval:** `recovery/packet-sizing-explain` reuses the packet-sizing fixture and fails if explain writes, if a slogan is silent, or if a later real pack of the same `--child-id` is refused as already registered. `SliceLintExplain` is on `of eval --strict --kernel`. Existing `recovery/packet-sizing-lint` stays.
- Packaging: VERSION 0.7.34; skill/alias description preview `v0.7.34 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.33 notes.

## 0.7.33

Live in-flight visibility. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.32 notes.

- **Running while residual MISSING:** `of status` / `of resume` / `of pulse` print `running` plus residual MISSING so harness chrome (Churned / done) cannot look like the field finished. Human status adds per-child `pulse=` + `next` (HOLD/HANDOFF). `of status --json` carries `in_flight_detail[]` (pulse, residual MISSING, parked_reason) and `next` from the same `StatusReport` document (`InFlightSignal`). Reuses ALIVE/QUIET/STALE and packed-age. No new schema. No daemon. No process supervisor.
- **Eval:** `recovery/in-flight-visibility` reuses the process-death fixture and fails if status/resume/pulse hide `running` / residual MISSING or print idle. `InFlightVisibility` is on `of eval --strict --kernel`. Existing `recovery/status-json` now requires `in_flight_detail` residual MISSING.
- Packaging: VERSION 0.7.33; skill/alias description preview `v0.7.33 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.32 notes.

## 0.7.32

Closed-field archive. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.31 notes.

- **Archive keeps the contrast trail:** `of gc --archive-field <id>` moves a closed sibling from `.orderfield/fields/<id>/` to `.orderfield/archive/<id>/`. `CLOSE.json`, `SPEC.md`, `REQUIREMENTS.json`, and `ORDER.json` stay. `of fields` prints `archived N`. `--field` of an archived id dies (`archived-field`). Open fields refuse archive. Legacy top-level ORDER refuses archive. Not a new verb. Not `of merge`.
- **Drop cannot wipe CLOSE.json:** `of gc --drop-field` on a home with `CLOSE.json` dies and names `--archive-field` (or `--force --reason` to unlink). `of retain` / `of gc` keep archived trail files (`closed-field-archive`); apply will not unlink `.orderfield/archive/`.
- **Eval:** `recovery/closed-field-archive` fails if drop silently unlinks `CLOSE.json`, if archive drops the proof, or if a later `of gc` wipes `.orderfield/archive/<id>/CLOSE.json`. `ClosedFieldArchiveTrail` is on `of eval --strict --kernel`. Existing `recovery/atomic-close-flag-lag` / `recovery/orphan-packed-cleanup` stay.
- Packaging: VERSION 0.7.32; skill/alias description preview `v0.7.32 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.31 notes.

## 0.7.31

Mid-epic handoff packet. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.30 notes.

- **Field packet without unpack:** `of handoff` without `--packet` prints a mid-epic packet for a human or next harness (`HandoffReport`): next legal action, in-flight packet paths, pulse, checkpoint summary. `--json` is one machine object. Child prompt stays `of handoff --packet`. Does not unpack. No `HANDOFF.json`. No second ledger.
- **Eval:** `recovery/mid-epic-handoff` reuses the STALE-child fixture and fails if the field packet hides wave 1, omits in-flight `longchild` / its packet path, or unpacks. `MidEpicHandoffPacket` is on `of eval --strict --kernel`. Existing `recovery/checkpoint-handoff-stay-on-run` stays.
- Packaging: VERSION 0.7.31; skill/alias description preview `v0.7.31 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.30 notes.

## 0.7.30

Nested field lifecycle for epic phases. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.29 notes.

- **Phase of an epic, then return:** `of new --parent` (ACTIVE when the id is omitted) stamps optional `ORDER.parent` on a new sibling home. Homes stay flat under `.orderfield/fields/<id>/`. Plain `of new` is still an unrelated epic. `of close` writes ACTIVE back to the live parent. Status / resume / fields print `parent`. Not `of merge`. Not a bot org.
- **Eval:** `recovery/nested-field-lifecycle` fails if `--parent` does not nest, if close leaves ACTIVE on the child, or if resume after close hides the parent epic. `NestedFieldLifecycle` is on `of eval --strict --kernel`. Existing `recovery/field-roster-ux` / `recovery/active-field-pointer` stay.
- Packaging: VERSION 0.7.30; skill/alias description preview `v0.7.30 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.29 notes.

## 0.7.29

Multi-wave residual-loop eval corpus. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.28 notes.

- **Three waves are a loop, not a pair:** a residual-loop fixture walks pack → structured residual → collect → integrate → next-wave across three waves. Mid-flight `of spec --amend` + `of patch` after wave 1 lands on the wave-2 and wave-3 packets (`spec_hash` / `spec_ref` + dated `## Amendment 1 —`). Wave-1 packet is not rewritten. Wave 3 stays in-flight: collect is `MISSING`, `next-wave` dies on children still in flight. No new CLI verb. No new ORDER field. Not a process supervisor.
- **Eval:** `recovery/multi-wave-residual` fails if wave list hides wave 3, if wave 1/2 lack structured reports, if the dated amend or patched constraint miss later packets, or if the prior packet is silently rewritten. `MultiWaveResidualLoop` is on `of eval --strict --kernel`. Existing `recovery/midflight-amend` stays the two-wave packed-child amend proof.
- Packaging: VERSION 0.7.29; skill/alias description preview `v0.7.29 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.28 notes.

## 0.7.28

`of status --json` machine path. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.27 notes.

- **Dashboard snapshot from the live screen:** `of status --json` prints one JSON object on stdout from the same `StatusReport` document the human status screen already reads (`FieldSignal`, `PackedAge`, `RootStub`, requirement counts). Schema-stable keys for long missions: id / rev / phase / wave / field / in_flight / spawn_blocked / signal / packed_age / spec_hash / requirements. No `STATUS.json`. No second ledger. No token field. Human `of status` is unchanged. Global `--json` / `OF_JSON=1` emits the same facts on the `status` event.
- **Eval:** `recovery/status-json` reuses the multi-day two-wave fixture and fails if the JSON hides wave 2, omits in-flight `w2`, or prints the human roster. `StatusReportJson` is on `of eval --strict --kernel`.
- Packaging: VERSION 0.7.28; skill/alias description preview `v0.7.28 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.27 notes.

## 0.7.27

Root stub vs nested fields: refuse or migrate. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.26 notes.

- **Ambiguous roots have a path:** A leftover `.orderfield/ORDER.json` next to `fields/<id>/` is not a live field (`RootStub`). `list_field_homes` omits it. `--field` of a different-id stub dies (`of: error: root-stub:`). `of new` does not promote it into a fake sibling. `of migrate` archives to `ORDER.json.stub` (never a silent delete). Status / resume / fields print `root_stub`. Doctor still fails `stub SKEW` and now names `of migrate`. `find_root` refuses a closer leftover inside a parent field tree.
- **Eval:** `recovery/root-stub-ambiguous` fails if fields lists the stub, `--field` writes it, or migrate deletes the nested ORDER. `RootStubAmbiguous` is on `of eval --strict --kernel`. Existing `recovery/active-field-pointer` / `recovery/doctor-one-pass-skew` stay.
- Packaging: VERSION 0.7.27; skill/alias description preview `v0.7.27 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.26 notes.

## 0.7.26

Orphan packed-child cleanup. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.25 notes.

- **Orphan packs leave proof:** `of retain` / `of gc` classify leftover packed children (`OrphanPacked`: closed field, leftover top-level home, inapplicable `order_id`, or stale prior wave) and unlink them only on explicit `of gc`. The plan prints `orphan packed  <id>  wave=N  <reason>`. `gc-stamp.json` accumulates an `orphans[]` receipt. Resume opportunistic gc never unlinks packets. Open current-wave in-flight stays `PackedAge` — not this. No new CLI verb. No new ORDER field. Not a daemon.
- **Eval:** `recovery/orphan-packed-cleanup` fails if retain hides the closed leftover, if `of gc` is silent, or if `gc-stamp.json` omits the child. `OrphanPackedCleanup` is on `of eval --strict --kernel`.
- Packaging: VERSION 0.7.26; skill/alias description preview `v0.7.26 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.25 notes.

## 0.7.25

`of doctor` one-pass skew. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.24 notes.

- **One pass names the three lies:** `of doctor` already failed skill VERSION skew (`SkillVersionSkew`, 0.7.10). It now also prints ACTIVE pointer/stub skew and stale packs (`packed_age` / `order_rev`) from the same invocation. Reuses `ActiveField`, `list_field_homes`, `PackedAge`, and `packet_is_stale`. Read-path only: doctor is not in `FIELD_BIND_COMMANDS` and `--field` does not write `.orderfield/ACTIVE`. No new schema. No new CLI flag. Not a daemon.
- **Eval:** `recovery/doctor-one-pass-skew` fails if one `of doctor` hides the leftover root stub or the aged in-flight pack. `DoctorOnePassSkew` is on `of eval --strict --kernel`. Existing `DoctorSkillVersionSkew` / `recovery/packed-age-watchdog` / `recovery/active-field-pointer` stay.
- Packaging: VERSION 0.7.25; skill/alias description preview `v0.7.25 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.24 notes.

## 0.7.24

`of wave list` / `of wave show` for multi-wave missions. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.23 notes.

- **Live wave is marked:** `of wave list` walks existing `waves/NNN` plus `state.wave` and prints `*` on the live wave. `of wave show [N]` names packets, residuals, and whether that wave is live (default: live). Read-path only. No new schema. No new ORDER field. Not a second ledger. `of status` / `of resume` stay one-screen on the live wave.
- **Eval:** `recovery/wave-list-show` reuses the multi-day two-wave fixture and fails if list hides wave 2, omits the live marker, or `show` cannot tell live from the prior integrated wave. `WaveRosterListShow` is on `of eval --strict --kernel`.
- Packaging: VERSION 0.7.24; skill/alias description preview `v0.7.24 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.23 notes.

## 0.7.23

Contrast report renderer. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.22 notes.

- **Dual-audience close gate:** `of contrast` prints a human one-pager (gate, blocking IDs, Intent vs Delivered rows) and one machine JSON object from the same `ContrastReport` document. `--json` / `OF_JSON=1` `contrast` event carries the same rows / gate / blocking. No new verb. No `CONTRAST.json`. Not a second ledger.
- **Eval:** `recovery/contrast-close-contract` and `recovery/contrast-close-internal` fail if the human report or machine JSON omits a blocking row. `ContrastReportRenderer` fails if the one-pager drops a blocker or the JSON drifts from the human facts. On `of eval --strict --kernel`.
- Packaging: VERSION 0.7.23; skill/alias description preview `v0.7.23 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.22 notes.

## 0.7.22

In-flight packed-age watchdog. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.21 notes.

- **Status names old packs:** `of status` / `of resume` print `packed_age` when an in-flight child's `packed_at` is older than the 7-day SLA (same window as `FieldSignal` / SAT-002). Pulse STALE stays activity evidence. Read-path only: nothing is unpacked, spawned, or watched. No new schema. No new CLI verb. Not a daemon.
- **Eval:** `recovery/packed-age-watchdog` fails if an aged in-flight child is omitted, if the field is closed or abandoned, or if a fresh pack is flagged. `PackedAgeWatchdog` is on `of eval --strict --kernel`.
- Packaging: VERSION 0.7.22; skill/alias description preview `v0.7.22 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.21 notes.

## 0.7.21

Generic done_when lint stronger. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.20 notes.

- **Empty theater closes die:** `DoneWhenLint` still refuses generic placeholders at `of init`, `of patch`, and `integrate --apply` `done_when+`. Body matching now strips trailing `.!?;:` (so `done.` dies). The platitude set covers empty-close slogans (`all done`, `looks good`, `ready to close`). `DoneWhenLint.refuse_close` refuses an empty or generic active set (`done_when_for`) at `of patch --done-when-closed`, `integrate --apply` `done_when_closed`, and `of close`. Contrast-bound default still closes. No new schema. No new CLI verb.
- **Eval:** `recovery/done-when-lint` fails if punctuation/platitude lands, if a contrast-bound criterion cannot close, or if a foreign-phase-only list stamps `done_when_closed`. `DoneWhenLintRefuse` covers the same holes.
- Packaging: VERSION 0.7.21; skill/alias description preview `v0.7.21 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.20 notes.

## 0.7.20

Resume after process death. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.19 notes.

- **Live wave survives host death:** `of resume` reconstructs from `state.wave` plus packets/residuals via the WAL CURRENT view after the spawn host is gone. Started-only spawn metadata, a dead pid leftover, and an incomplete WAL generation do not hide the packed child and do not invent `PACK` or `no ORDER`. No new schema. No new CLI verb. No process supervisor.
- **Re-init theater dies:** `of init` without `--force` still refuses while the field exists. `recovery/process-death-resume` plus `ResumeAfterProcessDeath` fail if resume hides wave 1, prints `PACK`/`abandoned`/`no ORDER`, or `of init` succeeds. Existing `recovery/multi-day-resume` stays.
- Packaging: VERSION 0.7.20; skill/alias description preview `v0.7.20 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.19 notes.

## 0.7.19

Threshold stop-spawn loop proven end-to-end. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.18 notes.

- **Long-task threshold is a stop, not a swarm:** a field residual (`mission` / `phase` / `constraints` / `done_when` / `workspace`) still selects `escalate_up` and sets `spawn_blocked`. Pack and spawn stay refused in that wave until the leader `of patch` bumps `ORDER.rev` past `blocked_at_order_rev` and guarded `of next-wave` runs. No new schema. No new CLI verb. No new ORDER field.
- **Eval:** `recovery/threshold-stop-spawn` fails if pack or spawn continues after the threshold without patch+next-wave, if `next-wave` skips the patch, or if the wave-2 packet lacks the patched constraint / the wave-1 packet is rewritten. `ThresholdStopSpawn` is on `of eval --strict --kernel`.
- Packaging: VERSION 0.7.19; skill/alias description preview `v0.7.19 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.18 notes.

## 0.7.18

Packet sizing lint. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.17 notes.

- **One pack is not a whole phase:** `SliceLint` refuses exact whole-phase slogans (`do the whole explore phase`) at `of pack` (`kind=slice.phase`). The refusal names the fix: split into multiple `of pack --slice` with exclusive `--owns-requirement` / `--owns-path`; shared procedure goes in `of patch --constraints-add`. No new schema. Not a token budget.
- **Length ≥800 stays advisory:** oversized `--slice` still packs and still charges (DOCTRINE-001). The note now names the same split/constraints/`of unpack` fix path. Leaders who `rm` packets by hand still burn `children_spawned`.
- **Eval:** `recovery/packet-sizing-lint` fails if a whole-phase slogan packs, if the SKILL example is refused, or if an 800-char slice is refused instead of noted. `SliceLintGate` covers the slogan set.
- Packaging: VERSION 0.7.18; skill/alias description preview `v0.7.18 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.17 notes.

## 0.7.17

Wave-report quality gate. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.16 notes.

- **Structured residual, not a chat dump:** `ResidualQuality` refuses `residual.evidence` / `proposed_patch.notes` that are oversized or look like a multi-turn transcript. `validate_residual` (collect, integrate, spawn extract, `of validate`) is the only hook — no new schema, no new CLI verb, no parallel report stack. The wave report stays the structured reduction (`status` / `wants` / `uncertainty`).
- **Eval:** `recovery/wave-report-quality-gate` fails if a Human/Assistant dump collects. `WaveReportQualityGate` fails if that dump writes `report.json`, or if a structured residual's wave report contains evidence or transcript text.
- Packaging: VERSION 0.7.17; skill/alias description preview `v0.7.17 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.16 notes.

## 0.7.16

Mid-flight amend evals. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.15 notes.

- **Long-task steer is proven:** mid-flight `of spec --amend` dates the new ask into SPEC.md (original stays). `of patch` rewrites constraints. Wave-1 packets go stale on the rev bump; `of next-wave` advances; the wave-2 packet carries the live `spec_hash` / `spec_ref` and the patched constraint. The wave-1 packet is not rewritten.
- **Eval:** `recovery/midflight-amend` fails if the next packet lacks the dated amendment or the patched constraint, or if the previous packet is silently rewritten. `MidFlightAmend` checks `packet.spec_hash` equals SPEC.md bytes and the `## Amendment 1 —` UTC heading. `file_contains` reads JSON or text (`not_contains` on the same item). Not a new CLI verb. Not a new ORDER field.
- Packaging: VERSION 0.7.16; skill/alias description preview `v0.7.16 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.15 notes.

## 0.7.15

`budget.seconds` honesty for long packs. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.14 notes.

- **Packet wall-clock is the only clock:** `of pack --seconds` writes `budget.seconds` (default 600). `of spawn` kills the child process group at that wall-clock. `of spawn --timeout` must match the packet or be omitted — the old default 900 is gone so a long `--seconds 7200` pack is not silently capped, and `spawn --timeout 7200` on a 600s packet is refused instead of ignored.
- **Fix path on refuse and timeout:** mismatch and live timeout name `of unpack --child-id` then `of pack --seconds N`. Not a token ceiling. `budget.tokens` stays reserved (`tokens=0`; `--tokens N>0` dies).
- **Eval:** `recovery/budget-seconds-honesty` fails if a 7200s pack is capped, if `--timeout 900` is silently ignored, or if matching/omitted timeout does not honor the packet.
- Packaging: VERSION 0.7.15; skill/alias description preview `v0.7.15 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.14 notes.

## 0.7.14

Checkpoint handoff stay-on-run. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.13 notes.

- **Stay-on-run resume:** `of resume` computes pulse verdicts for in-flight children. When all in-flight children are STALE, `next` prints `HANDOFF` (re-handoff / re-spawn on the same packet) instead of `HOLD`. Guidance: "do not unpack by default." Not a daemon. Not a process supervisor. `RUNTIME_OWNERSHIP` untouched.
- **Pulse in resume:** each in-flight child in the resume output carries a `pulse ALIVE|QUIET|STALE` line, connecting pulse evidence to the resume path without running `of pulse` separately.
- **Checkpoint pulse verdicts:** `of checkpoint --summary` captures pulse verdicts for in-flight children in `session.json` (`pulse_verdicts`). The next session's `of resume` sees the stale/alive state as stored at checkpoint time.
- **Eval:** `recovery/checkpoint-handoff-stay-on-run` fails if a multi-hour wave with STALE children says HOLD instead of HANDOFF, or if checkpoint does not capture pulse verdicts. Existing `recovery/multi-day-resume` stays.
- Packaging: VERSION 0.7.14; skill/alias description preview `v0.7.14 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.13 notes.

## 0.7.13

Sibling-field roster UX. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.12 notes.

- **Epic vs patch on the roster:** `of new` is an unrelated epic (sibling ORDER). Same product is `of patch` / `of spec --amend`. `of fields` and the resume/status/pulse PICK roster print `choose` with that split. `of new` prints the same note. No new ORDER kind.
- **ACTIVE + many-field roster:** `FieldRoster` marks the ACTIVE row with `*`, prints `open`/`closed` counts, phase, wave, packed-age (newest `packed_at`, else `state.updated_at`), and `abandoned` when `FieldSignal` says so. ACTIVE sorts first, then open, then closed. Default list is capped (`LIST_DEFAULT_LIMIT`); `--all` / `--cursor` continue. `--open` hides closed homes. Header stays tree totals.
- **Eval:** `recovery/field-roster-ux` fails if three siblings lose the ACTIVE marker, open/closed counts, or the choose line. Existing `recovery/active-field-pointer` stays.
- Packaging: VERSION 0.7.13; skill/alias description preview `v0.7.13 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.12 notes.

## 0.7.12

Durable multi-day resume. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.11 notes.

- **Live wave from disk:** `of resume` still reconstructs from `state.wave` plus packets/residuals. Stale `session.json` (wrong wave, completed children listed in-flight) does not win. Age plus in-flight packets is not `abandoned`.
- **Later session is not foreign:** `ORDER.origin.session_id` vs `OF_SESSION_ID` sets `auto_continue no` only when several open fields exist. A unique open field auto-continues — origin is provenance, not resume authority. Sibling mismatch still prints foreign.
- **Re-init theater dies:** `of init` without `--force` still refuses while a field exists. `recovery/multi-day-resume` plus `DurableMultiDayResume` fail if resume hides wave 2, prints `PACK`/`abandoned`/`foreign`, or `of init` succeeds.
- Packaging: VERSION 0.7.12; skill/alias description preview `v0.7.12 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.11 notes.

## 0.7.11

Deep-install argv honesty. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.10 notes.

- **Codex schema path survives redaction:** `redact_argv` treated any argv token longer than 80 characters as `<prompt>`. A mortal classic install with a deep skill root makes `--output-schema` to `residual.codex.schema.json` exceed that, so `recovery/multi-harness-residual` and `MultiHarnessResidual` failed even though the schema file existed. `ArgvRedact` keeps the last path segment for `--output-schema` / `-o` and for filesystem tokens ending in `.json` (and kin). Long prompt bodies are still `<prompt>`. Secret flags stay `<redacted>`. `MultiHarnessResidual` re-runs Codex `--dry-run` from a skill root whose schema path is longer than 80 characters.
- Packaging: VERSION 0.7.11; skill/alias description preview `v0.7.11 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.10 notes.

## 0.7.10

Close honesty and nested-field guides. Doctor names skill VERSION skew. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.9 notes.

- **Close honesty:** [docs/close-honesty.md](docs/close-honesty.md) names the dual-truth failure (CLOSED narrative vs `done_when_closed` / missing `CLOSE.json`), and gives BLOCKED / RESOLVED / soft+reason templates. Disk is the stamp: atomic close + `CLOSE.json` (0.7.7). Existing recovery evals stay.
- **Nested fields:** [docs/nested-fields.md](docs/nested-fields.md) says when to `of new` vs patch the bound field, how ACTIVE + status/resume resolve, and the root-stub trap. `recovery/active-field-pointer` stays.
- **`of doctor` skill VERSION skew:** `SkillVersionSkew` scans known HOME dests that already exist (`.agents`, `.claude`, `.codex`, `.cursor`, `.opencode`, `.grok`, `.gemini/…`) and compares each readable `VERSION` / `SKILL.md` metadata to this checkout. Missing dests are silent. A mismatch prints `SKEW` and fails. `DoctorSkillVersionSkew` is on `of eval --strict --kernel`.
- Packaging: VERSION 0.7.10; skill/alias description preview `v0.7.10 — …`. `install.sh` `DEFAULT_VERSION` in lockstep. Never rewrite v0.7.9 notes.

## 0.7.9

Corpus-inspired recovery honesty. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.8 notes.

- **Stale-field signal:** An open field with no packets on the current wave and `state.updated_at` older than seven days prints `signal abandoned` on `of status` / `of resume`. Nothing is deleted or closed. `recovery/stale-field-abandoned` fails if status fakes a deliver or omits the signal.
- **Skip-explore theater:** `of phase build` from explore still dies (`legal next phase … is cut`). A `--force --reason skip explore` override is printed on status. Generic done_when stays `recovery/done-when-lint`. `recovery/skip-explore-theater` fails if the skip is silent.
- **Verify↔build escalate:** An adversary residual that proposes `phase=build` while the field is in verify selects `escalate_up` and blocks spawn. Leader phase stays verify. `recovery/escalate-verify-build`.
- **Multi-harness residual:** Claude / Grok / Codex `--dry-run` share one packet `residual_path`. Codex argv names `schemas/residual.codex.schema.json`. `collect` accepts that residual. `recovery/multi-harness-residual` plus `MultiHarnessResidual`.
- Existing close honesty stays: RESOLVED deliver + flags/`CLOSE.json` is `recovery/atomic-close-flag-lag`; CLOSE BLOCKED until `verified_contract` is `recovery/contrast-close-contract`. Do not weaken those evals.
- Packaging: VERSION 0.7.9; skill/alias description preview `v0.7.9 — …`. Never rewrite v0.7.8 notes.

## 0.7.8

Docs voice from #63 now on the published line. Same 0.6 / 0.7.7 protocol. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.7 notes.

- **Packaging honesty:** annotated tag `v0.7.7` pointed at the pre-#63 commit. Main tip still said VERSION 0.7.7 after the public voice rewrite landed, so published release assets lacked the new README / SKILL / brief voice. 0.7.8 is identity only — that voice is now the published line. Kernel behavior is unchanged.
- Packaging: VERSION 0.7.8; skill/alias description preview `v0.7.8 — …`. Never rewrite v0.7.7 notes.

## 0.7.7

Close is one fact. Status names the live field. Done-when has to be checkable. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.6 notes.

- **Atomic close:** `of close` still refuses until contrast is RESOLVED. There is no `--soft`. A successful close writes `spec_closed`, `done_when_closed`, and `.orderfield/CLOSE.json` together in one WAL generation — so a session cannot claim CLOSED+RESOLVED while done-when is still open. `recovery/atomic-close-flag-lag` fails if those diverge. Existing contrast-close and slogan evals stay, and now also check the proof file.
- **ACTIVE pointer:** When the real work lives under `.orderfield/fields/<id>/`, `of status` / `of resume` / `of pulse` say so. `.orderfield/ACTIVE` is the pointer (`of new`, `of init`, and `--field` / `OF_FIELD` update it). A leftover root ORDER stub does not steal the screen. `recovery/active-field-pointer` fails if status or resume show the stub.
- **done_when lint:** “current phase criteria closed with evidence” is theater. `of init`, `of patch`, and `integrate --apply` `done_when+` refuse that class of placeholder. The default is `of contrast RESOLVED then of close`. `recovery/done-when-lint` fails if the generic lands or a contrast-bound criterion is refused.
- Packaging: VERSION 0.7.7; skill/alias description preview `v0.7.7 — …`. Never rewrite v0.7.6 notes.

## 0.7.6

Threat-model honesty + pack exclusivity evals. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.5 notes.

- **Threat model:** [docs/external-brief.md](docs/external-brief.md) names what a disobedient child cannot do through `of` (mission rewrite, slogan close, forged contract stamp, exclusive owners, child-forge learn/issue) and what the kernel does not stop (disobedient leader, writes outside CLI, same-user cooperative protocol, reserved cost / `of merge`). Points at [docs/audit/out-of-scope.md](docs/audit/out-of-scope.md). Reviewer re-run is unittest + `of eval --strict --kernel` + claims + validate-skill + unused-imports.
- **Ownership evals:** `recovery/pack-exclusivity-refused` — two children cannot own the same binding ID; a new child that owns nothing is refused while IDs stay unowned; same-wave `--owns-path` overlap dies; a disjoint second owner still packs; foreign-owner refuse stays hard after that pack. Existing #54 unittests stay. `of eval --strict --kernel` fails if exclusivity regresses.
- Packaging: VERSION 0.7.6; skill/alias description preview `v0.7.6 — …`. Never rewrite v0.7.5 notes.

## 0.7.5

Invariant evals + external brief. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.4 notes.

- **Invariant evals:** `recovery/mission-rewrite-refused` — a residual that proposes to redefine mission, phase, constraints, or done-when cannot land those keys; `integrate --apply` keeps the leader ORDER; regime is `escalate_up`; spawn stays blocked. `recovery/contrast-close-contract` — public CLI-001 cannot close on a child-forged stamp or VERIFIED_INTERNAL; VERIFIED_CONTRACT then RESOLVED then CLOSED. `recovery/slogan-evidence-refused` — verifier slogan evidence cannot collect. Existing `contrast-close-internal` stays. `of eval --strict --kernel` fails if these regress. Eval runner also checks `stderr_contains`.
- **Docs:** [docs/external-brief.md](docs/external-brief.md) for a serious external reader. Grok Bot contrast pick is stay-on-the-run + that written table — not a bot org. [docs/next-path.md](docs/next-path.md) points at REVIEW-001 still unproven.
- Packaging: VERSION 0.7.5; skill/alias description preview `v0.7.5 — …`. Never rewrite v0.7.4 notes.

## 0.7.4

GitHub issues #54–#57. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.3 notes.

- **#54 pack continuation:** a child that already owns a binding requirement may `of pack --child-id` again without a new `--owns-requirement` while other IDs stay unowned. A new child that owns nothing still dies. Exclusive owner across different children still dies. Re-passing IDs this same child already owns is not a foreign-owner refusal.
- **#57 integrate stdout:** successful `of integrate` (including `--apply` and identical-input replay) writes one JSON object to stdout with a nonempty `regime`. Human notes (mission-not-auto-applied, owned-but-unverified) go to stderr. `--json` emits `warning.kind=mission_not_applied`.
- **#55 spec id:** `PREFIX-001` is unchanged. Hyphenated prefixes (`DL-LOSS-001`) still die; the refusal now names that PREFIX must not contain `-`.
- **#56 skipped-learnings warning:** unprovenanced/schema-invalid items still never enter a prompt. The `skipped N learning(s)…` warning prints once per unchanged skipped-set fingerprint; a later `of` process against the same set stays quiet. A changed set may warn again.
- Packaging: VERSION 0.7.4; skill/alias description preview `v0.7.4 — …`. Never rewrite v0.7.3 notes.

## 0.7.3

Saturation control. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.7.2 notes.

- **SAT-001:** `of retain` / `of gc` walk every field home (`fields/<id>/` and leftover top-level). Closed siblings are visible.
- **SAT-002 / SAT-003:** non-risky ephemeral TTL is 7 days; `spec_closed` dumps logs/spawns/prompts/scratch/archives/ingest immediately. In-flight current-wave scratch and contract files stay. Protocol learnings are never unlinked.
- **SAT-004:** tree budget 64 MiB (override `OF_GC_BUDGET`) and per-child scratch 8 MiB. Over budget prints `audit` of open fields; does not auto-drop them.
- **SAT-005:** `of gc --audit` / `--keep-field` / `--drop-field`. Open drop needs `--force --reason`. Kernel never prompts stdin. Legacy top-level ORDER is not removed by drop-field.
- **SAT-006:** `gc` is in `MUTATING_COMMANDS`. Resume opportunistic safe dump uses the lock or skips (`OF_NO_GC_AUTO=1` disables). Not a daemon.
- Packaging: VERSION 0.7.3; skill/alias description preview `v0.7.3 — …`. Next path remains Grok Bot contrast (docs, not a bot org).

## 0.7.2

Vibe-Proof v0.9.5 Deep P1. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not republish as v0.7.1.

- **WAL-002 writer:** after `wal/CURRENT` flips, mutating commands rematerialize the selected generation onto stale live files before inherit. Immediate `checkpoint` (no view first) and `status` then `checkpoint` both keep `children_spawned=2` and packets e1/e2. Silent SPEC.md rewrite is still refused. `migrate` still reads live bytes.
- **SIBLING-001:** `packet_residual_file()` is the sole residual presence/read/refusal/recovery resolver. `unpack` refuses a leftover canonical residual and does not refund. `complete_stale_wave_recoverable` uses the same resolver.
- **ISSUE-003:** `--title` and `--search` are normalized and bounded before argv construction. Dry-run and real `gh` receive the same value. Secret/PII-shaped whole fields refuse; mixed tokens are redacted. HITL and argv-list spawn stay.
- **LINT-002:** unused-import checker defaults to the full shipped `scripts/` runtime. CI job scans that default. Not an `of merge` command.
- **CLAIMS / RETAIN:** C-071 matches writer tests; C-082 leftover unpack/stale is closed. `of gc` is permanent unlink; operator-owned backup; WAL is not a restorable dump.
- Packaging: VERSION 0.7.2; skill/alias description preview `v0.7.2 — …`. Never rewrite v0.7.1 notes.

## 0.7.1

Post-0.7.0 Vibe-Proof Deep P1/P2. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved.

- **LEARN-002:** spawn pid/starttime/session registry survives exec. `of learn --protocol` / `--promote` refuse after unset, replace, exec, or reparent. Missing `OF_CHILD` stamps `unauthenticated`, never `source=leader`. JSON-quoted untrusted render kept.
- **ISSUE-002:** `of issue` uses `spawned_child_id()` (same as learn). Authority is checked before reading `--body-file`. Body files are a canonical non-symlink scratch draft; external/symlink/oversize rejected; secrets redacted. Child/exec/unset cannot create.
- **GH-001:** `gh` auth/list/create share a 10s timeout. Non-idempotent create is not retried. Hang and nonzero fail closed.
- **WAL-002:** after `wal/CURRENT` flips, generation files are the sole read for status/resume/render/pulse/contrast/spec-diff/handoff/spawn/validate. Live disk is cache/tamper. Tests cover `after-current`, per-file, and tombstone.
- **JSON-002:** under `--json` / `OF_JSON`, every nonempty stderr line is exactly one JSON event. Tests reject prose.
- **SWALLOW-001:** bounded non-secret warnings on process-kill, cleanup, and WAL enumeration `OSError`.
- **REDACT-002:** phone, IP, bare `hf_…`, and `glpat-…` are masked.
- **LIST-001:** `of learn --list` and `of worktree list` default-cap with `--all` and `--cursor`.
- **LINT-001:** stdlib unused-import checker (`scripts/check_unused_imports.py`) plus CI job. No pip runtime dep.
- **SCOPE-001:** [docs/audit/out-of-scope.md](docs/audit/out-of-scope.md) names auditor items that are not this product. Claims uniqueness gate: `python3 docs/audit/check-claims.py`. Duplicate C-065 retired (shim is C-081).
- **REVIEW-001:** protection config stays; independent review in merge history remains unproven.
- **#48:** sibling-field prompt JSON shows physical `residual_path` / `spec_ref` / `scratch_dir`; collect still finds a leftover canonical write.
- **#49:** `done_when_closed` is part of the integration digest; `of patch --done-when-closed` then `integrate --recompute` selects `phase` instead of replaying hold.
- Packaging: VERSION 0.7.1; skill/alias description preview `v0.7.1 — …`.

## 0.7.0

Vibe-Proof v0.9.4 Deep P1 hardening. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved.

- **LEARN-001:** `spawned_child_id` walks ancestor exec-env. `of learn --protocol` / `--promote` refuse after `env -u OF_CHILD` or a fake id. Protocol lines stay JSON-quoted untrusted.
- **WAL-001:** `wal/CURRENT.json` is the only reader-visible generation. SPEC, phase Markdown, and unpack tombstones are captured. Crash before CURRENT stays previous; after CURRENT is coherent.
- **COST-001:** `of spawn` prints `of: cost: harness paid usage is not measured; this is not a budget`. JSON `kind=cost_unmeasured`. `--tokens N>0` still dies. No fake budget.
- **INSTALL-001:** remote `install.sh` is tag-pinned and SHA-256 verified. Mutable `main`/`master`/`HEAD` exit 2. Release uploads `install.sh`, `orderfield-<ver>.tar.gz`, `SHA256SUMS`. `UPDATE_CMD` no longer pipes unsigned main.
- **REVIEW-001:** branch protection `required_approving_review_count >= 1` plus five checks remains. 0.7.0 PRs landed after a human-authorized review-requirement window; independent review in merge history is still unproven.
- Packaging: VERSION 0.7.0; skill/alias description preview `v0.7.0 — …`.

## 0.6.9

HITL GitHub feedback as a public CLI, sibling-field recovery, stay-on-the-run. Same 0.6 line. Not a new regime.

- **`of issue` (ISSUE-006..010):** public CLI, no ORDER required. Always `--repo pedroknigge/orderfield` (not consumer `origin`). `--dry-run` prints `gh` argv and does not post; omit `--dry-run` submits with the logged-in `gh` account after HITL. `OF_CHILD` cannot submit. `gh` missing/unauth → `of: error: issue:`. Not `MUTATING_COMMANDS`. Doctrine in SKILL.md / SLAVE.md / AGENTS.md.
- **Sibling leftover (#38):** `of new` skips promote when a stale top-level `ORDER.json` id already lives under `fields/<id>/` (`stale-legacy`); does not clobber the live field.
- **Canonical `--packet` (#39):** `require_registered_packet` resolves `.orderfield/waves/…` through `physical_field_rel` on sibling fields. SKILL's canonical path works.
- **Stay-on-the-run (REQ-002):** pulse `STALE` → continue the same packet this turn. Not a daemon. `RUNTIME_OWNERSHIP` untouched.
- **Grok Bot contrast:** docs/roadmap.md maps Grok Bot org patterns to Orderfield surfaces vs reserved kernel. Pick is stay-on-run + contrast; no bot org.
- Packaging: VERSION 0.6.9; skill/alias description preview `v0.6.9 — …`.

## 0.6.8

Post-0.6.7 P1s plus kernel theater cut from real fields. Same 0.6 line. Not a new regime.

- **Child-forge closed (LEARN-001/002):** `of spawn` always sets `OF_CHILD=<child_id>`. `of learn --protocol` and `--promote` refuse while `OF_CHILD` is set (`of: error: child-forge:`). `source=leader` is never written for a child; field notes from a child may exist (`source=child`) but cannot promote themselves. `render_prompt` wraps each protocol line as untrusted JSON-quoted data. Provenance is still not OS-user authentication.
- **Field WAL (WAL-001):** multi-file mutations under `field.lock` stage one generation, write `wal/<id>/MANIFEST.json` (paths+hashes), then publish live paths and `wal/CURRENT.json`. Per-file fsync+replace stays. Crash mid-write leaves the previous published generation readable; recovery is idempotent.
- **Accounting stays honest (BUDGET-001):** `of pack` writes `budget.tokens=0` and does not default 80000; `--tokens N` for N>0 dies (`kind=reserved`). Schema minimum for tokens is 0. Only `budget.seconds` is enforced. No token telemetry.
- **Main requires a human (REVIEW-001):** branch protection `required_approving_review_count >= 1` plus the five CI checks. CONTRIBUTING.md matches. Not a fake human CI job.
- **Residual→requirement loop (LOOP-001):** `of collect` and `of integrate` print `owned-but-unverified` binding IDs. A done residual does not stamp `verified_*`; never auto-stamp `verified_contract`. Leader still runs `of spec --verified-contract`.
- **Constraint dedupe (DEDUPE-001):** `constraints+` and `of patch --constraints-add` skip after whitespace-normalize (`" ".join(split())`). No fuzzy merge.
- **PHASE.md (PHASE-001):** prints `done_when_mission` and `done_when_phase` as separate lists. Both empty: one line `no phase criteria; of patch --done-when`.
- **Backlog undo (BACKLOG-001):** `of patch --backlog-undone N` reopens that row. No ghost rows.
- **Compact render (RENDER-001):** prompt ORDER view is `id` / `rev` / `mission` / `phase` / `spec_ref` plus a line to read ORDER.json. Canonical packet JSON on disk stays full.
- **SPEC is truth (SPEC-001):** `of spec --add ID` leaves the ID visible in SPEC.md (appends a dated binding line if missing; original brief stays; refreshes `spec_hash`).
- **Doctrine (DOCTRINE-001):** SLAVE.md — product comments are short and factual, not the field diary. SKILL.md — do not pack a whole phase as one slice; oversized-slice note stays advisory.
- Packaging: VERSION 0.6.8; skill/alias description preview `v0.6.8 — …`.

## 0.6.7

Vibe-Proof v0.9.0 P0/P1 hardening. Same 0.6 line. Not a new regime.

- **Trust is authoritative for every adapter:** `OF_TRUST` in `conservative` (default), `plan`, `auto-edit`, `auto`, `yolo`. Conservative emits no escalation flag for any harness; `plan`/`auto-edit`/`auto` map to the closest non-bypass mode or fall back to conservative; only `yolo` (alias `escalated`) emits the bypass flags that were previously hardcoded. Unknown profiles die.
- **Spawn environment allowlist:** children no longer inherit the parent environment (proxy / CA / SSH-agent / Windows base vars kept; kernel knobs are not forwarded except `OF_FIELD` (always set to the ORDER id), `OF_JSON`, `OF_NO_UPDATE_CHECK`). `OF_SPAWN_ENV=NAME1,NAME2` extends the allowlist; `OF_SPAWN_ENV=inherit` opts out. Children get no stdin and run in their own process group (timeout kills the tree). A packet with a spawn already in flight refuses a second `of spawn` (`--force-spawn` overrides). `of spawn` warns when a conservative print-mode child owns paths, and `collect` shows the recorded trust for a MISSING child. Spawn metadata is finalized on every outcome (exit, timeout, missing binary, interrupt, OS error); the post-run `children_spawned` bump re-reads state under the field lock.
- **Sibling-field pack path:** packets written under a `fields/<id>/` home keep canonical `.orderfield/waves/…` paths and resolve physically through the active field.
- **Learning provenance:** bare `of learn TEXT` is now a **field** learning; `--protocol` is explicit; `--promote <id>` copies field → protocol. Items carry `{source, repo, origin, of_version}`; unprovenanced or schema-invalid items are skipped on load with one stderr warning (malicious-learning regression added). Provenance is an audit trail, not authentication. `--forget` still removes legacy items without provenance.
- **Spec lock:** `spec` and `checkpoint` join `MUTATING_COMMANDS`; ORDER/REQUIREMENTS updates no longer race the field lock. `--amend`/`--revise` refuse to combine with `--from-file`/`--extract`/`--add`/`--supersede`. `of pack` writes requirement ownership only after the cap check passes. The machine-wide learnings store has its own lock (`learnings.json.lock`).
- **Redaction:** GitHub, Slack, OpenAI project, Anthropic, xAI, Google, Stripe, AWS, JWT tokens and e-mail addresses are masked in logs, argv previews and error lines; SSH remotes and short `sk-` identifiers stay readable; the e-mail scan is linear on large child output.
- **Error boundary:** CLI dispatch is wrapped. Failures print `of: error: <kind>: <message>` (exit 1); `--json` emits `{"event":"error","ok":false,…}` and no prose (stderr stays JSONL); tracebacks only under `OF_DEBUG=1`; Ctrl-C exits 130. Non-UTF-8 input no longer leaks a traceback.
- **Quickstart:** the README 30-second loop is self-contained (creates `CLI-001` via `of spec --add`, simulates the child residual, verifies before contrast). `tests/test_quickstart.py` extracts the fenced block and runs it from a fresh temp dir in CI.
- **Supply chain:** Python floor 3.11 on every surface (`scripts/of.py` refuses older interpreters with one line; `tests/test_python_floor.py` asserts the surfaces agree). CI matrix 3.11 + 3.13. Actions pinned to full commit SHAs with `# vX.Y.Z` comments, `permissions: contents: read`, weekly Dependabot for `github-actions`.
- **Accounting stays honest:** README, SKILL.md, and `schemas/packet.schema.json` state that `budget.tokens` / `local_budget_pct` are reserved and unenforced; only `budget.seconds` is enforced.
- Packaging: VERSION 0.6.7; skill/alias description preview `v0.6.7 — …`.

## 0.6.6

Sibling fields in one working tree. Same 0.6 line. Not a new regime.

- **Sibling fields:** several ORDERs under `.orderfield/fields/<id>/`. Same physics: one slow field each. Not a file locker.
- **`of new --mission`:** open a sibling without archiving the others. First `of init` still writes legacy `.orderfield/ORDER.json`. The first `of new` promotes it into `fields/<id>/`.
- **`of fields`:** roster (id, origin, mission). `--field <id>` / `OF_FIELD` select. No shared `CURRENT` pointer.
- **`of resume` with several unmatched open fields:** roster, `auto_continue no`, exit 2 (`PICK --field | of new`). Origin `session_id` match auto-selects. Unique open field unchanged. `pulse` / `status` use the same roster.
- **Foreign origin gate:** `ORDER.origin.session_id` set and `OF_SESSION_ID` different → `auto_continue no`. Missing `OF_SESSION_ID` keeps back-compat auto-continue.
- **Cross-field `--owns-path`:** pack dies if an in-flight packet in another *open* sibling owns an overlapping path.
- **CLI:** `new` is in `MUTATING_COMMANDS`. Kernel does not prompt on stdin.
- Packet contract paths stay `.orderfield/waves/…`; `physical_field_rel` maps them onto the field home.
- Packaging: VERSION 0.6.6; skill/alias description preview `v0.6.6 — …`.

## 0.6.5

Optional origin provenance pointer. Not a new regime.

- **`ORDER.origin`:** optional stamp `{harness, session_id?, recorded_at}` on the contract. Provenance, not authority. Missing key stays valid. Not `session.json`, not `ORDER.harness`, not a transcript store.
- **`of init --origin <adapter> [--session-id <id>]`:** stamps at field creation. `OF_ORIGIN` / `OF_SESSION_ID` when flags are omitted; flag wins. `--session-id` without origin (flag or env) dies. Unknown adapter dies. Origin omitted: do not write the key.
- **`of patch --origin <adapter> [--session-id <id>]`:** set or replace after init. `--origin -` clears. `--session-id` alone without an existing origin or `--origin` dies. Summary then `rev=N` last.
- **`of resume` / `of status`:** one line `origin        <harness> [<session_id>]` when present; omit when absent. No transcript dump.
- **Spawn isolation:** `of spawn` / `pick_adapter` ignore origin. Pin remains `--adapter` > `OF_ADAPTER` > `ORDER.harness` > detect.
- **Kernel:** does not fetch, store, or dump harness transcripts. No `of fetch`.
- Packaging: VERSION 0.6.5; skill/alias description preview `v0.6.5 — …`.

## 0.6.4

Mass-scale structural optimizations for the Orderfield kernel.

- **OPT-001:** Schema Validation caching in field.py.
- **OPT-002:** Stop using os.walk in pulse_once / newest_mtime.
- **OPT-003:** O(1) path checking index in pack.py and state.json.
- **OPT-004:** Granularize lock in field.py (isolate packet/residual writes from ORDER/state).
- **OPT-005:** Bypass directory fsyncs for ephemeral artifacts in dump_json.

## 0.6.3

Protocol learnings: durable Orderfield lessons that do not depend on the product repo.

- **`of learn`:** default `--protocol` writes a capped lesson to the user cache (`~/.cache/orderfield/learnings.json`, `OF_LEARNINGS` override) and pins a copy under `.orderfield/learnings/`. `--field` binds to this ORDER only. `--list` / `--forget ID`. Not SPEC. Not a new regime.
- **Retention:** `of gc` keeps protocol lessons (no 30-day dump, no drop on `order_id`). Field lessons still drop when the mission or closed phase no longer applies. Transcripts still never copy into the field.
- **Resume / pack:** `of resume` lists both buckets. Child prompts get at most 8 protocol lines (`render` / `handoff`); field/product notes stay out of the packet.
- Packaging: VERSION 0.6.3; skill/alias description preview `v0.6.3 — …`.

## 0.6.2

Form split of the CLI command god-class. Protocol unchanged — not a new regime.

- **Form:** `scripts/of/cli.py` becomes package `scripts/of/cli/` — `__init__.py` (parser + dispatch + re-export), `init_cmd.py`, `ops.py` (status/resume/pulse/doctor/retain/gc/migrate/worktree), `wave.py` (pack/unpack/render/handoff/spawn/collect), `field_cmd.py` (integrate/phase/patch/next-wave), `spec_cmd.py` (spec/contrast/close/eval). Public entry `scripts/of.py` / `import of` unchanged. New symbols do not enter the `of/__init__.py` barrel unless the public CLI or tests need them.
- **Tests:** still end-to-end against the `of` namespace (no protocol change). Eval fixture spawn path uses `kernel_repo_root()/scripts/of.py`.
- Packaging: VERSION 0.6.2; skill/alias description preview `v0.6.2 — …`.

## 0.6.1

Deictic go-ahead ingest: a `dale` / `do it` is steer, not a brief.

- **Leader:** the brief is the work the user asked for, not necessarily the current message. Same-session go-ahead → expand the prior request into `--source`; open field → execute `next` (do not `--amend "dale"`); compacted / new session with no ORDER → ask or refuse, do not invent SPEC. Skill beats child if the same agent already holds the context.
- **Kernel:** `of init --source` / `of spec --amend` / `--revise` print an advisory `of: note — … go-ahead, not a brief` when the text matches; SPEC is still written (same shape as oversized `--slice`).
- **Docs:** SKILL ingest table, context-control rows, invariant 17 sentence, troubleshooting recovery.
- Packaging: VERSION 0.6.1; skill/alias description preview `v0.6.1 — …`.

## 0.6.0

0.6 form split of the kernel CLI. Protocol unchanged — not a new regime.

- **Form:** `scripts/of.py` remains the public entry (`of` / `python3 scripts/of.py`); bounded contexts live in `scripts/of/{field,spec,pack,regime,cli}.py`. Public commands, JSON schemas, field lock, residual binding, closed regime menu, and reserved runtime (`scale_up` / `scale_across` / `budget.tokens` / `local_budget_pct` / inherited depth) behave as 0.5.7. Tests `import of` still bind the public kernel namespace.
- **Tests:** `tests/test_kernel.py` split by invariant class (`test_kernel_{field,spec,pack,regime,cli}.py`).
- **Packaging:** `install.sh` no longer uses `/dev/fd` process-substitution; packaging tests pass.
- **Positioning:** README Compared-to first screen (no Haken); glossary; C4/mermaid; 90s demo of amnesia + threshold residual at [docs/demo/README.md](docs/demo/README.md).
- **Audit:** claims-matrix re-audited after the split (C-053); no new contradictions. Test C remains optional harness QA, not kernel CI.
- Packaging: VERSION 0.6.0; skill/alias description preview `v0.6.0 — …`.

## 0.5.7

Eval CI gate and contrast/close recovery fixture.

- **CI**: `of eval --strict --kernel` runs after unittest on every matrix job (`.github/workflows/test.yml`).
- **Eval**: `recovery/contrast-close-internal` — contrast OPEN → `--verified-internal` → RESOLVED → `close` CLOSED.
- **Audit**: [recovery-test-c-harness-kill.md](docs/audit/recovery-test-c-harness-kill.md) documents optional Test C (real harness process kill; not kernel CI).
- Packaging: VERSION 0.5.7; skill/alias description preview `v0.5.7 — …`.

## 0.5.6

Eve cherry-picks: recovery evals, parked agents, context docs, expanded events.

- **`of eval`**: run `evals/recovery/*.eval.json` (Quarry dirty-wave + Beacon amnesia fixtures); `--list`, `--strict`, optional `--kernel` for unittest eval modules.
- **`of resume`**: `parked` section, per-child `parked_reason` (`scratch_active` | `awaiting_residual`), `agents_note` summary (Eve `[Agents]` analog).
- **Docs**: [context-control.md](docs/context-control.md), [events.md](docs/events.md), [agent-discovery.md](docs/agent-discovery.md); SKILL steer policy + context table link.
- **`OF_JSON` / `--json`**: events for `resume`, `handoff`, `unpack`, `wave.advanced`, `contrast`, `close`, `checkpoint`, `eval.completed`.
- Packaging: VERSION 0.5.6; skill/alias description preview `v0.5.6 — …`.

## 0.5.5

Open fields auto-revive after interleaved chats or compaction.

- `of resume` prints `field` (`open`|`closed`) and `auto_continue` (`yes` → execute printed `next` this turn; interleaved chats/compaction are not pause).
- Skill + AGENTS rule 0: open field (`spec_closed` false) auto-continues every leader turn; resume-only turns are broken; explicit user pause/stop/cancel or `spec_closed` only.
- Principle 13: leader must not wait for "continue" after context loss.
- Packaging: VERSION 0.5.5; skill/alias description preview `v0.5.5 — …`.

## 0.5.4

Recovery brief: `of resume` becomes a one-screen operational reconstruction after interruption.

- `of resume` prints `completed` and `in_flight` sections: residual state, `owns_requirements`, `owns_paths` with product `present`/`missing`, scratch, slice, packed age; explicit `next` action with guidance (`HOLD` → continue existing packets; do not repack).
- Skill doctrine: same-wave implementers need disjoint write sets **and** no unresolved hard dependency on another in-flight packet (`path independence ≠ dependency independence`).
- Recovery validation: Test A (Quarry, 0.5.3) **RECOVERY WITH MINOR FRICTION**; Test B (Beacon, 0.5.4) **RECOVERY CLEAN**. Reports: [docs/audit/recovery-test-a-quarry.md](docs/audit/recovery-test-a-quarry.md), [docs/audit/recovery-test-b-beacon.md](docs/audit/recovery-test-b-beacon.md).
- Packaging: VERSION 0.5.4; skill/alias description preview `v0.5.4 — …`.

## 0.5.3

Efficiency bind without new regimes: exclusive paths, host-owned verify, REQUIREMENTS as an index.

- `of pack --owns-path` (repeatable). Same-wave overlapping paths die. A second implementer in the wave must pass `--owns-path`. Cross-wave reuse prints a note (`consider continuing`), not a lock. The packet unions scratch + owned paths into `workspace.writable_by_slaves`; ORDER default stays scratch. Not a file locker.
- Verifier `done` requires nonempty evidence that identifies what was checked and a nonempty `result_ref`. Platitudes (`all tests passed`) are invalid.
- `phase --force` to `deliver` still runs SPEC close gates (`spec_closed`, coverage, hash).
- Extract is a conservative index over SPEC: prefixes `LEASE` / `AUDIT` / `IDEMP` / `HTTP` / `CLI`, with `origin` + `source.spec_line_*`. Contrast cites `SPEC.md:N`. SPEC remains truth.
- Skill: tool-call discipline; post-compact `of resume`; pack disjoint owners in one wave (`max_children` is the parallel cap; `max_across_per_wave` does not serialize). Invariant-dense slice early, not necessarily first.
- Packaging: VERSION 0.5.3; skill/alias description preview `v0.5.3 — …`.

## 0.5.2

Public-surface contrast: internal correctness is not contract correctness.

- `of contrast` verdicts are MISSING / DELIVERED / VERIFIED_INTERNAL / VERIFIED_CONTRACT / PAIR / FAILED. A requirement with a public surface (CLI, HTTP, file format, exit code, stdout) cannot close on VERIFIED_INTERNAL.
- `of spec --verified` stamps VERIFIED_INTERNAL only. `of spec --verified-contract ID` is the close-level mark, after exercising that surface. Pair-shaped requirements (same/different, success/fail, idempotency) need `--both-sides`.
- Child residuals `requirements_verified` stay internal. The LedgerLab blind (store idempotent, CLI mints a new tx_id) no longer closes.
- Extract joins backslash-continued CLI lines (`account create \\` is not a requirement). `of pack` without `--owns-requirement` is refused while binding IDs are unowned. `of phase --force` warns that skip does not assign owners or close SPEC.
- Packaging: VERSION 0.5.2; skill/alias description preview `v0.5.2 — …`.

## 0.5.1

Spec-fidelity patch: ingest hygiene, amendments, and a real hash check.

- Ingest: `--source` / `--source-file` copies the brief to `.orderfield/SPEC.md`. Do not write `PROMPT.md` at the project root. Leftover `prompt.md` and `.orderfield/ingest.md` are discarded after copy.
- Amend: `of spec --amend` / `--amend-file` appends a dated amendment; the original stays; requirement IDs continue. `of spec --supersede ID` drops a requirement that no longer applies.
- Hash: `ORDER.spec_hash` is checked against SPEC.md bytes on pack/render/spawn/contrast/close/integrate. Silent rewrite is a field error. `--revise-file` replaces the brief and archives the previous bytes to `.orderfield/spec-log/` (dumped after 30 days).
- Packaging: VERSION 0.5.1; skill/alias description preview `v0.5.1 — …`. README, architecture, claims matrix, kernel/adapters feature docs, and roadmap follow code.

## 0.5.0

Operational contract. Qwen-any adapter, trust profiles, doctor, migrations, opt-in worktree, argv/log redaction, 30-day episodic retention, stale-wave recovery, reserved runtime, frozen terminology.

- Adapter: native `qwen` for any Qwen Code CLI (DashScope, OpenAI-compat, or the user's existing provider). Qwen-owned positional headless argv; no hardcoded model, baseUrl, host, API key, or provider. Local/Ollama is a supported path, not a kernel default.
- Trust: conservative `--approval-mode default` (not yolo) with a visible `OF_TRUST` override. Kernel verifies PATH, argv, and residual file/schema; the harness promises approval, auth, and readiness.
- Feature: `of doctor` reports local prereqs, adapter PATH/version, writable field, schemas, and lock. PATH presence is distinct from authentication or readiness.
- Feature: `of migrate` versioned rewrites for pre-0.4.2 packets/state and protocol writable aliases (`--list` / `--dry-run`). Does not invent integration hashes or rename `SLAVE.md`.
- Feature: opt-in `of worktree` helper (`add` / `remove` / `list`); not a process manager and not hooked from spawn.
- Safety: spawn argv previews and logs redact secrets and escalated approval material.
- Feature: `of retain` (read-only plan) / `of gc` apply 30-day episodic memory: keep still-useful residuals and applicable learnings; drop inapplicable learnings; dump garbage, logs, and wave history older than 30 days; never copy private transcripts.
- Fix: a complete stale wave after a leader patch is recoverable with `of next-wave` without hand-editing ORDER; complete stale waves may also collect/integrate.
- Terminology: protocol keys `workspace.writable_by_slaves` and `.orderfield/SLAVE.md` stay frozen. `of migrate` maps writable aliases onto the protocol key.
- Runtime ownership: `scale_up`, `scale_across`, token accounting, `local_budget_pct`, and inherited depth are reserved (no telemetry). `decide_regime` remaps reserved regimes to `hold`.
- Spec fidelity: `of init --source-file` stores the verbatim user brief as immutable `.orderfield/SPEC.md` + `spec_hash`. Rewrite only via `of spec --revise-file`. Packets carry stable `owns_requirements` IDs, not copied prose. `of contrast` prints PASS/FAIL/MISS/UNVERIFIED and `CLOSE BLOCKED` while binding gaps remain. `of close` stamps `spec_closed` (slice `done` ≠ SPEC closed) and is refused until contrast is RESOLVED. `of phase deliver` requires `of close`.
- Packaging: VERSION 0.5.0; skill/alias description preview `v0.5.0 — …`. README, architecture, claims matrix, kernel/adapters feature docs, and roadmap follow code.

## 0.4.2

State Machine Integrity patch. This release is prepared but not published by the build mission.

- Contract parity: generated ORDER, state, packet, session, residual, and wave-report JSON aligns with public schemas; runtime validation uses the same schema contract and rejects unexpected properties, bad types/ranges, and non-finite values. A public `state.schema.json` covers durable kernel state.
- Durability/concurrency: every mutating CLI command holds a cross-process `.orderfield/field.lock`; JSON writes fsync and atomically replace their targets. Concurrent pack accounting is reconciled from canonical packets so cooperating processes cannot overrun the child cap.
- Packet/residual integrity: new packets carry a generated identity and canonical content hash bound to exact ORDER revision, wave, child, role, and registered artifact paths. Render/handoff/spawn reject stale, copied, tampered, absolute, traversing, or noncanonical packets; all kernel artifact path components reject symlinks. Residuals must echo live packet identity, workspace field requests escalate, and `done.result_ref` must exist under the project. Pre-0.4.2 packet recovery remains supported.
- State-machine guards: `next-wave` and `phase` require no in-flight children and a complete report whose integration digest still covers canonical packets/residuals. Post-escalation advancement requires a later ORDER revision. Phase movement is sequential, closed, and backed by a `phase` regime; `phase --force --reason` records audited break-glass.
- Idempotent integration: reports include a digest over canonical packet/residual inputs and reduction options plus content-addressed integration records. Identical replay returns the same report and repairs interrupted report-derived state; changed inputs require `--recompute` and retain history.
- Pulse honesty: child `ALIVE` / `QUIET` / `STALE` verdicts use only packet time and child scratch. Shared-repo product writes remain visible as wave context but cannot make a child look alive.
- Installer: literal `./install.sh --project` now canonicalizes the project root and stages a stable external source snapshot when installing inside its own checkout. This prevents recursive `.agents` copies and produces a valid absolute `of` symlink; a direct packaging regression covers the flow.
- Contract boundaries: `budget.seconds` remains the spawn timeout. `budget.tokens`, `local_budget_pct`, and inherited depth are not runtime-accounted; `max_depth` only gates nested permission. `scale_across` and `scale_up` are reserved compatibility enums not selected by current decision logic; novelty remains validated data but does not select a regime.
- Docs/release: version surfaces are `0.4.2`; README, skill/alias, principles, architecture, troubleshooting, kernel feature docs, and claims matrix follow code. [`docs/roadmap.md`](docs/roadmap.md) is the canonical 0.5.0 plan. Kernel already contains `of migrate`, opt-in `of worktree`, reserved `RUNTIME_OWNERSHIP`, and `ORDER.harness=qwen`; VERSION stays `0.4.2` until the dedicated bump.

## 0.4.1

Contract-boundary and release-hardening patch.

- Fix: Codex receives a strict-compatible residual output schema; every object branch is closed and nullable patch fields preserve the existing residual contract. Regression coverage checks the complete strict shape.
- Fix: handwritten residual validation rejects malformed metric types, non-finite/out-of-range uncertainty or divergence, negative/non-integer tool failures, and non-boolean novelty before regime selection.
- Packaging: the repository now owns an `of/SKILL.md`, so the preferred `npx skills` discovery path exposes `/of` as well as `/orderfield`; the classic installer copies that same alias source.
- Docs: position Orderfield as a portable, disk-backed contract kernel; distinguish kernel enforcement from role/workspace/metric protocol; describe pulse as an mtime activity heuristic; narrow triggers; and make when-it-pays versus theater explicit.
- Release: version validation now covers README, the static alias, and current-version docs. Publication notes require scoped-diff review, package discovery/install checks, an annotated tag, a GitHub release, and remote verification.
- Packaging: VERSION 0.4.1; skill description preview `v0.4.1 — …`.

## 0.4.0

Liveness release. Field request (2026-08-30): two long-running ORDERs *looked* hung while their implementers were mid-wave — the leader is silent by design between spawn and collect, so the user had nothing to look at. The answer is not a chattier leader (that invariant stays); it is a read-only lens over state that already lives on disk.

- Feature: `of pulse` — one-screen liveness of in-flight children, derived from mtime evidence, never self-reported: per child, when it was packed, the newest write in its scratch, and the newest product write in the repo (`.orderfield/` excluded so kernel snapshots cannot fake a live child). Verdicts: `ALIVE` (< 5 min), `QUIET` (< 30 min — normal during long installs/test runs), `STALE` (threshold via `--stale-min`). Exit 2 when anything is STALE, so scripts can alert. `--watch --interval N` refreshes until Ctrl+C. STALE is a **signal, not an action**: the kernel never kills or unpacks on it; the output names `of unpack` and leaves the decision to the leader/human. Pulse does not mutate ORDER, state, session, or wave artifacts (tested); update-notice throttling may write its user cache.
- Feature: packets record `packed_at` (UTC), so pulse and resume can say "in flight for 14m" instead of guessing from file mtimes. `of resume` prints `packed <ts> (<age> ago)` per in-flight child and points at `of pulse`.
- Feature: `session.json` gains `in_flight_detail` — `{child_id, role, packed_at, slice}` (slice truncated to 80 chars) per in-flight child, so `cat .orderfield/session.json` answers "waiting on whom, since when, for what" without archaeology. The `in_flight` id list stays as-is.
- Doctrine: SLAVE.md **Heartbeat** — the slave appends one line (`<UTC ts> <≤10 words>`) to `scratch/<child_id>/PULSE` on start and on every sub-task switch or long command. Metadata for pulse, not a diary; the leader never judges its content. Keeps a long read-only stretch (a child reading for 10 minutes writes nothing) from reading as dead.
- Feature: update notice. `of status` / `of resume` / `of pulse` print one stderr line when a newer release exists — `of: update available X -> Y — upgrade: curl … | bash` — checked against the repo's `VERSION` at most **once per day** (cache at `~/.cache/orderfield/update-check.json`, `OF_UPDATE_CACHE` overrides). Silent on every network failure (offline leaders never notice it exists), never runs on the pack/spawn hot path, `OF_NO_UPDATE_CHECK=1` disables. The test suite is hermetic: `run_of` sets the opt-out; the notice itself is unit-tested with an injected fetch.
- Packaging: VERSION 0.4.0; skill description preview `v0.4.0 — …`.

## 0.3.2

Packaging: first-class uninstall path documented and usable without a local checkout.

- Docs: README **Uninstall** section mirrors Install — `npx skills remove orderfield -g -y` and `curl … | bash -s -- --uninstall`. Notes that project `.orderfield/` state is left alone.
- Fix: `install.sh` parses flags before any clone and skips the temp clone on `--uninstall`, so the curl one-liner does not fetch the repo just to delete skill copies.
- Packaging: VERSION 0.3.2; skill description preview `v0.3.2 — …`.

## 0.3.1

Hardening release from the vibe-proof audit Prioritized Remediation. Theme: stranger can change and release the package without chat archaeology.

- Process: `main` branch protection requires PR + CI status checks (`test` matrix jobs + `gitleaks`). Documented in `CONTRIBUTING.md`.
- Docs: `docs/performance.md` (pack→collect wall-clock at N=4/16 + soft warns); `docs/troubleshooting.md` (stale / MISSING / spawn_blocked / unpack / reopen / corrupt session); `CONTRIBUTING.md` (how to change/release, coverage waiver, debt/ownership, package success metrics); `DEPENDENCIES.md` (stdlib-only inventory); `.env.example` (no secrets required; optional `OF_*`).
- Docs: `docs/architecture.md` + feature READMEs bumped to 0.3.1; reversible field, harness/backlog, adapter module, `--json` events listed.
- Fix: corrupt `.orderfield/session.json` prints an English stderr warning instead of failing silently.
- Fix: `.gitignore` covers `.env` / `.env.*` (keeps `.env.example`), plus coverage artifacts.
- Feature: `of --json` (or `OF_JSON=1`) emits machine-readable stderr events for pack / spawn / collect / integrate.
- Refactor: harness tables + `build_spawn_argv` live in `scripts/of_adapters.py` (stdlib-only; `of` re-exports). First seam of the former god-file split.
- Tests: invalid ORDER JSON dies; spawn timeout dies; corrupt session warns; `--json` pack event; English surface covers both modules.
- Packaging: VERSION 0.3.1; skill description preview `v0.3.1 — …`.

## 0.3.0

Field-test release: every item traces to the arkgate 4.8.4 leader session (`4b62fb8e`), where each correction forced the one thing the kernel forbids — hand-editing `ORDER.json`. Theme: the ORDER is no longer append-only and the state is no longer irreversible.

- Feature: `of unpack --child-id <id>` releases a packed child that never reported — deletes packet/prompt/spawn meta and **refunds `children_spawned`**. Refuses a child with a residual; refuses nonempty scratch without `--force` (scratch is kept — it is evidence). The oversized-slice message is now an explicit advisory (`of: note — …`) that names `of unpack`; in the field it read as a rejection, the leader `rm`ed the packets by hand, and the wave silently burned its whole child budget.
- Feature: `of collect` no longer dies on the first missing residual. It prints `MISSING <child_id>` per absent child, keeps walking, reports `ok/invalid/missing/total`, and exits 2. `of integrate --partial` reduces the residuals that landed and lists stragglers as `skipped_in_flight` (they stay in flight); without `--partial` an incomplete wave is still refused. One dead child no longer freezes a wave with good residuals on disk.
- Feature: closure is reversible. `of patch --reopen` clears `done_when_closed` **and** drops the current phase from `done_when_closed_phases` (the by-hand fix in the field session missed the list). `of patch --mission` / `--done-when-mission` reopen automatically — a new mission never inherits the old one's closure, so integrate can no longer propose `phase` on a mission that has not started. `--done-when` reopens the current phase it rewrites.
- Feature: `of resume` next action understands finished waves — `next-wave` when the wave's `report.json` exists (already integrated) or when every packet is stale, instead of suggesting `collect` on a wave closed days ago, or `hold` on children of a dead field.
- Feature: `of patch --constraints-rm <exact | unique substring | 1-based index>` (repeatable). Constraints stopped being append-only: re-pointing a mission can now prune the old mission's constraints instead of shipping them as binding context in every future packet.
- Feature: first-class fields for what used to be prose constraints — `of patch --harness <adapter>` pins the spawn adapter in `ORDER.harness` (`spawn` prefers it over detection; `--adapter`/`OF_ADAPTER` still win; `--harness -` clears); `of patch --backlog-add` / `--backlog-done N` keep the user's binding step order in `ORDER.backlog`, projected into each packet's `order.backlog` (open items only). Role contracts are built in: every rendered prompt carries a `Role contract — <role>` section, so "explorers report facts only, no edits" no longer needs a hand-written constraint.
- Feature: portable slave doctrine. `of init`/`pack`/`handoff`/`render`/`spawn` keep a field copy at `.orderfield/SLAVE.md` (synced from the skill) and prompts reference it **repo-relative** — a child in a container, sandbox, or another host can read it. The skill's absolute path is only the fallback.
- Fix: `of init --force` archives leftover wave dirs to `.orderfield/waves-archived-<old id>/` so `state.wave=1` is true again (no silent wave 1→5 jump, no desynced counter/status).
- Fix: `of patch` prints the JSON summary first and `rev=N` as the **last** line, so `… | tail -N` shows the revision instead of closing braces; `--quiet` prints only `rev=N`. Summary now includes `done_when_closed`, `harness`, and `backlog`.
- Packaging: `/of` installs as an alias skill next to `orderfield` in every skills dir (same triggers, points at the sibling); the skill `description` is prefixed with the version (`v0.3.0 — …`) so the preview shows which release is loaded. VERSION 0.3.0.
- CI: GitHub Actions workflow (`.github/workflows/test.yml`) runs the unittest suite + `validate-skill.sh` on ubuntu/macos × Python 3.9/3.13, plus a gitleaks secret scan — closes the only Fail from the vibe-proof audit (ci-missing).

## 0.2.9

- Feature: Session-cut resume. `of resume` reconstructs **in-flight** from disk (packed child, missing residual) and prints a **one-screen** continuation brief (id, rev, phase, last_regime, spawn_blocked, in-flight child_id/role/truncated slice, scratch nonempty?, next legal action: collect | patch then next-wave | pack | hold). It does **not** auto-spawn, dump logs, or add a regime. No ORDER is empty/safe.
- Feature: `of checkpoint --summary` stores an optional one-screen leader narrative for the next session; refuse huge dumps.
- Feature: Auto snapshot `.orderfield/session.json` facts only (`wave`, `last_cmd`, `in_flight`, `updated_at`) on pack/spawn/collect/integrate/patch/phase/next-wave. Forbidden to slaves like `state.json`.
- Feature: `of status` surfaces in-flight. `of render` / `of handoff` add a continuation note when scratch is nonempty (continue; do not restart).
- Fix: `of init --force` drops leftover `session.json` so a rewritten mission does not keep the previous checkpoint summary. `of resume` prints `wave` and `last_cmd`.
- Docs: SKILL.md leader step 0 = `of resume` when ORDER exists (do not re-init). In-flight `hold` means re-handoff the existing packet. SLAVE.md: nonempty scratch + missing residual = continue. VERSION 0.2.9.

## 0.2.8

- Feature: Mission vs phase `done_when`. `of patch --done-when` replaces only the **current phase** criteria (auto-prefixes the phase tag) and leaves the untagged mission list alone. `of patch --done-when-mission` replaces only the stable untagged mission checklist. `of status` prints `done_when_mission` / `done_when_phase`. Option B prefixes + legacy `done_when_closed` bool remain.
- Doctrine: **cut is optional** when exclusive owners are already obvious (record them in constraints). Orderfield **pays** when false-scope / marketing risk or an adversary can catch a lie; it is **theater** for “VERSION bump + one obvious feature.” Cite: documentation-manager adversary run feedback + prior grok-build critique.
- Docs: **same-harness default** (multi only on explicit user ask); `of detect` = PATH presence, not auth. VERSION 0.2.8.

## 0.2.7

- Feature: Phase-scoped `done_when`. Prefix criteria with a phase name (e.g., `"build: ..."`) to scope them. Regime `phase` behaves per-phase without clearing criteria.
- Feature: `of render` / `of handoff` use reference-load for `SLAVE.md` instead of pasting the full document into every prompt. Native adapters get an absolute path directive; fallback or generic adapters may inline.
- Feature: `--requires-tool` on `of pack`. Allows spawn to gracefully refuse explore phase requests if the adapter lacks the required tools.
- Feature: `install.sh` now sets up an `of` PATH symlink (`~/.local/bin/of`) pointing to the installed skill copy, including removal on uninstall.
- Fix: Grok headless argv now correctly uses `-p` and `--always-approve`.
- Fix: Codex headless argv updated to use current `--dangerously-bypass-approvals-and-sandbox` instead of the unexpected `--full-auto`.
- Docs: claims audit vs code (`docs/audit/claims-matrix.md`); hub `AGENTS.md` index; same-harness default (multi only if user asks); `of detect` = PATH presence, not auth.

## 0.2.6

- Doctrine: slaving-by-contract (field is designed; circular causality valved). Haken critical slowing down named as an intentional inversion. `scale_out` / `scale_across` are copies of a fast mode, not a louder or competing order parameter. SLAVE.md: "slaved mode" is contract, not moral slavery; `uncertainty` defined.
- `decide_regime` reads `metrics.uncertainty`. It never selects `escalate_up` by itself. On an open wave, uncertainty ≥ 0.5 blocks `scale_out` (`hold`). Wave report residuals include `uncertainty`.

## 0.2.5

- Pack, collect, and integrate refuse leftover packets whose embedded `order.id` / `order.phase` / `order.mission` disagree with the live field (same-id rewritten mission is stale; `rev` is not the signal). `of next-wave` skips occupied stale wave dirs.
- After `integrate --apply` sets `done_when_closed`, the wave report reason no longer claims `done_when` is still open. Regime stays `hold`; `of phase` remains explicit.

## 0.2.4

- `decide_regime` no longer returns `human` for a full child cap when the wave is `all_done`; that path is `hold` (done_when open) or `phase` (done_when_closed). Cap-exhausted `human` remains when the wave is not closed.
- `of handoff --packet` writes `prompts/<child_id>.md` and prints a short envelope: that file is the entire message to the child. Interactive Claude Code primitive is `Agent`.
- `of pack` warns on stderr when `--slice` is ≥ 800 characters (shared procedure belongs in constraints via `of patch`).
- `integrate --apply` dedups `proposed_patch.notes` by exact string (after strip).
- Doctrine: same-repo slaves use their own worktree and install there; do not symlink the leader's toolchain. A missing object (e.g. already-merged PR) is `status=threshold`, not `done`.
- After `human`, leader close-protocol is stop then `of next-wave` before the next pack; the kernel does not set `spawn_blocked` on `human`. `done_when_closed` still needs an explicit `of phase`.

## 0.2.3

- Native adapter `agy` (Antigravity binary `agy`). `of detect` lists it when `agy` is on PATH. `of spawn --adapter agy` is valid.
- Headless argv puts flags before `-p` (`--dangerously-skip-permissions --mode accept-edits --output-format json -p PROMPT`). Claude-style `-p` then flags is wrong: `-p` consumes the next token as the prompt.
- `install.sh` copies to `~/.gemini/config/skills/orderfield` and `~/.gemini/antigravity-cli/skills/orderfield` when `agy` is present or those dirs exist. Does not invent `~/.agy/skills`. Workspace generic remains `.agents/skills`.

## 0.2.2

- `of pack` and `of collect` bind `spawn_blocked` and `max_children`. Pack increments `children_spawned`. After `escalate_up`, pack is rejected until `next-wave` (or `--force-spawn`).
- `integrate --apply` applies `proposed_patch.done_when_closed` from a `done` residual without changing `decide_regime`. `status=done` still does not auto-phase.
- `of patch` rewrites `PHASE.md`.
- Collect/integrate join packets via each packet `residual_path`; a missing path fails; stray residuals are not children.
- `SLAVE.md` documents safe `proposed_patch` keys; mission is never auto-applied.
- Workspace paths are documentation, not a kernel lock. Interactive Task still counts after `pack`.

## 0.2.1

- Generic mode for unknown agents: `of spawn --adapter generic` handoff (writes the prompt) or `OF_AGENT` headless.
- Install always lands in `.agents/skills/orderfield` plus every known harness that is present. `--generic` installs only the portable path.
- Codex pointer block in `~/.codex/AGENTS.md` on global install.
- Marketing README and public GitHub package.

## 0.2.0

- Kernel enforces Haken slaving: a field residual (`mission` / `phase` / `constraints` / `done_when`) selects `escalate_up` and blocks spawn until `next-wave` (or `--force-spawn`).
- A `status=done` residual does not choose `phase` unless `ORDER.done_when_closed` is true. Phase remains an explicit `of phase`.
- `--apply` still writes safe `constraints+` / `done_when+` patches and bumps `rev`. Mission patches stay leader-only (`of patch --mission`).
- Cooldown after `scale_across` is measured in waves (`last_across_wave`), not integrate calls.
- User-facing CLI, `PHASE.md`, skill, and slave copy are English.
- Stdlib tests in `tests/` drive `scripts/of.py`. Eval manifests live in `evals/expected/`.
- `install.sh` copies into existing harness skill dirs; if none exist, `.agents/skills/orderfield`.

## 0.1.0

- First kernel + doctrine package (ORDER, packet, residual, adapters).
