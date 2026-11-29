# Roadmap

The current line is 0.9.20. This cut turns the audit into executable law: 20 property tests for redaction, paths, phases, close, WAL, and integration, three real redaction leaks fixed, and an `O(lines log hunks)` rewrite counter. Deferred work is still deferred.

This page indexes what shipped and what must not be invented. Not a second regime.

`RUNTIME_OWNERSHIP` lives in `scripts/of/regime.py`. Test C is harness QA, not kernel CI.

A cut, a resume, a different model — the deferred work is still deferred. The results do not have to change.

> Hub: [AGENTS.md](../AGENTS.md) · Current architecture: [architecture.md](architecture.md) · Release history: [CHANGELOG.md](../CHANGELOG.md)

**Status:** Shipped · **Current release line:** `0.9.20`

Orderfield remains a portable contract kernel: the harness owns processes, while ORDER, packets, residuals, validation, and regime decisions remain disk-backed and harness-neutral. The 0.5.0 operational contract preserves that boundary; runtime accounting stays reserved.

## Deferred work (canonical)

Not shipped. Each item needs a product decision before code. Do not claim any of it in SKILL / README.

- **W9 — leader authority (external key / epoch takeover).** `.orderfield/wal/.leader_key` (`0600`) and `OF_LEADER_KEY` HMAC-SHA256 signing over WAL `MANIFEST.json`, `CURRENT.json`, `CLOSE.json`, and kernel-attested receipts shipped in `0.9.1` along with `OF_HANDOFF_CHILD` refusal; moving the default key outside the repo (`~/.config/orderfield/keys/<order_id>`), `.orderfield/LEADER.json {holder_harness, session, epoch}`, `of patch --takeover`, and `--if-rev` compare-and-swap stay deferred. Honest limit even after external keys: a child running as the same OS user can read the key unless the host sandbox hides it.
- **W7b — deletions.** DONE in 0.9.12: `AdapterBalance`, `EfficiencySignal`, `UpdateAsk`; `contest.py` / `contend_cmd.py`; `scale_across` / `scale_up`, the across caps and counters, `budget.tokens`, `local_budget_pct`, and inherited depth, with an `of migrate` step. Deferred (moves, not deletions): `Plan*` extraction from `regime.py`; `host_ram.py` / `model_catalog.py` / `model_discovery.py` behind `doctor --advice`. Decision: `learn` and `issue` stay in the runtime.
- **`OF_FIELD_STRICT` default-on.** Today strict field binding is opt-in (`OF_FIELD_STRICT=1`); default-on would make every mutation in a multi-field tree name its field.
- **`eval_cmd` out of the runtime.** The 60 recovery eval fixture builders (~80 KB) moved out of `scripts/of/` into `scripts/eval_fixtures.py` in `0.9.1` so they do not bloat the installed skill surface; moving the remaining CLI runner to `tests/` or `tools/` stays optional.

## 0.9.20 — executable invariants

- Redaction closure: `Authorization: Basic/Digest/NTLM`, provider secret assignments (`AWS_SECRET_ACCESS_KEY`, `client_secret`, `secret_access_key`), and connection-URL userinfo passwords no longer survive `redact_text` / `argv_preview`; all rules stay idempotent. Three real leaks were found first.
- `tests/test_properties.py`: 20 laws over ~11k generated cases plus exhaustive phase (2,400) and close-gate (32 + 128) models; WAL one-bit tamper refusal; integration-digest omission and order; child-forge refusal over every mutating verb.
- `_apply_hunks` is now `O(lines log hunks)` (boundary prefix sum + `bisect_left`); a differential property proves identical `(rewritten, added, mapped)` results. Local 90-day `rewrite_rate`: 0.79 s → 0.54 s.
- `of.cli.wave._bounded_message` was a byte-identical copy of `of.field.bounded_warning_message`; wave imports the owner. Install cap re-measured at 1,733,063 bytes.
- The quota-timeout test is deterministic (shell stub + 3 s budget; 10/10 under 10-way parallel load).
- `docs/audit/invariants.md`: 20-law ledger, 10 proven, 8 tested, 2 protocol; 3 fixed and 2 open counterexamples (#459 case-folded paths, #460 check/write TOCTOU).

## 0.9.19 — dogfood #455 F2/F4/F8

- Patch stale note counts only actually-staled packets (`PacketRevStale.would_stale`); a child killed by a signal gets `meta.signal` + a speak line naming the external kill and the session-continuing re-run (the kernel still has no SIGTERM path).
- ScopeWrite snapshots skip host/agent skill homes inside the repo (`.agents/skills/` and the install dests): auto-sync no longer INVALIDs healthy children.
- `of worktree list` marks `stale (path gone)`; `of worktree remove --prune-record` drops an externally pruned record (never files).
- Next candidates: F4 ignore-list for other tool-managed surfaces (product decision), agy/qwen stream-json probe, budget channels (`claude --max-budget-usd`, `qwen --max-wall-time`).

## 0.9.18 — dogfood #455 loop fixes

- Close checklist carries the review witness: `ok` includes `ReviewWitness.undecided`, stale ids land in `next` with the legal re-run path, and the checklist keeps the `review-undecided` exit contract. A stale witness refreshes only on a NEW spawn attempt (`_new_attempt` + `_rec_stale`); bare stamp/recollect still keeps it. Verified on the archived arkgate field (WAL gen rev 20).
- `--verify-cmd` composes with the shell: unquoted pipes/lists/redirects run via `/bin/sh -c` with `argv0=/bin/sh` attested and `shell: true`; quoted `-c '…'` code keeps the direct-argv path (#424 shim protection). Fixes the deterministic `find: |: unknown primary` failure from `kernel-verify-4.receipt.json`.
- `RootStub.migrate_hint` skips partial homes without `ORDER.json` (the hint `of migrate --field` used to refuse). Next candidates stay: #455 F2 (SIGTERM source needs field artifacts; re-runs now continue sessions), F4 (auto-sync ignore list = product decision), F8 (`worktree remove --prune-record`).

## 0.9.17 — timeout keeps the session

- A `budget.seconds` expiry kills the child and **keeps its session**: the runner harvests the first session id from the child's own stdout (claude/cursor `session_id`, opencode `sessionID`, grok `sessionId`, codex `thread_id` — probe-verified event shapes) and stamps `session_id` + `session_adapter` into the spawn record when the residual did not land. Re-running the same packet splices documented resume tokens and continues that session under the minting adapter: codex `exec resume <id>`, grok/qwen `--resume`, agy `--conversation`, opencode `--session` (probe-verified headless continuation). agy/qwen timeouts stay fresh (their JSON blob lands only at completion). Residual `session_id` still takes precedence; cross-adapter mint refuses; never `--continue`.
- The ceiling stays. The cure for "kills and that's it" is continuation, not ceiling removal — a hung child must not block the wave forever. `timeout_fail_message` names the continuation path.
- Deferred next cut: SIGTERM grace window before the group kill; claude `--max-budget-usd` / qwen `--max-wall-time` as budget channels; grok allowlist (`--allow`/`--deny`, rule syntax undocumented) and grok `--json-schema` wiring; agy/qwen `stream-json` event-shape probe.

## 0.9.16 — opencode v2 native

- Children run on the user's subscription models, never silently on the free endpoint: `--standalone --archived` per child (fresh server; the background service bakes env/config at start), `OPENCODE_DISABLE_FREE_MODELS=1` default (`OF_SPAWN_FREE_MODELS=1` opts in), and consented named `--model` passthrough (`MODEL_FLAG_ADAPTERS` adds opencode; tier-only no-op; flag before the positional prompt). `of models --adapter opencode` discovers via `opencode models`. Sensor packs on opencode record `unconfined` + WARN (v2 headless run ignores env/file permissions and policies); the v1 `OPENCODE_PERMISSION` injection is deleted as dead. CLI audit (0.9.16): zero broken emitted flags across all adapters; 7 stale claims fixed. Next cut candidates, each with its own probes/tests: wire resume-by-id (codex `exec resume`, grok `-r`, agy `--conversation`, qwen `-r`, opencode `--session`); wire grok sensor allowlist (`--allow`/`--deny` — rule syntax undocumented) and grok `--json-schema`; probe agy/qwen `stream-json` event shapes; claude `--max-budget-usd` / qwen `--max-wall-time` as budget channels.

## 0.9.14 — wave-memory cite advisory

- A learning that names no path, test, fixture, or sha prints a `learning_no_cite` advisory at save (`LearningLint.cite_note` in `save_learning`; still stored; `learning.lines` stays the hard refuse). Debrief shape (root cause, predicted, observed, evidence cite) and read-before-pack live in [design/wave-memory.md](design/wave-memory.md) as leader conventions.
- The real-repo E2E pins `OF_FIELD=ord_0ba66127` for the ROOT target and asserts the current doctor roster shape (`#450`).

## 0.9.13 — W7b migration coherence & security hardening

- `of migrate` and read-side compatibility now preserve packet-hash and wave-report integrity for pre-0.9.12 fields (propagating `H_OLD -> H_NEW` into residuals, prompt templates, `report.json`, and `integrations/<hash>.json`, and remapping retired `state.last_regime` / `ORDER.enabled_regimes` to `hold`).
- WAL/HMAC, lock, child-forge, and retention hardening: `legacy_close_sha256` signed into `MANIFEST.json` HMAC and verified against `CURRENT.json`; unsigned `v: 1` downgrade refused whenever `wal/.leader_key` exists on disk; `ensure_committed_field_view` uses `_open_lock()` and thread-local `holds_field_lock()`; `of learn --forget`, `OF_HANDOFF_CHILD` on `ChildForge`/`issue submit`, pre-lock `_dispatch` refusal, and `worktree remove --force` live tamper checks; retention symlink DoS and `OSError` fixes. Proof: `tests/test_audit_v0913.py`.

## 0.9.12 — W7b deletions

- `EfficiencySignal`, `AdapterBalance`, `UpdateAsk`, and the plan contest (`of contend` / `of crown`) are removed. `scale_up`, `scale_across`, across caps/counters, `budget.tokens`, `local_budget_pct`, and inherited depth are removed from code and schemas. New and migrated artifacts carry only `budget.seconds`.
- `of migrate` strips the retired keys from old ORDER, state, packet, and wave-report files. Readers tolerate pre-W7b artifacts until the leader migrates. `tests/test_kernel_field.py` (`ArtifactMigrations`) and `of eval --strict` (61/61) prove the path.
- Deferred: `Plan*` extraction from `regime.py`; `host_ram.py` / `model_catalog.py` / `model_discovery.py` behind `doctor --advice`. `learn` and `issue` stay.

## 0.9.11 — verifier receipts and field recovery

Verification binds the selected executable and explicit project file arguments. Collect can report missing residuals for older packets in the selected wave. The [changelog](../CHANGELOG.md) lists the release tests.

## 0.9.10 — local revert and rewrite counts on of doctor

- `of doctor` prints a read-only `repo` block. Revert rate is commits reachable from HEAD whose subject starts with `Revert "` or whose body contains `This reverts commit <sha>`, over the last 90 committer-date days, as count/total and a percentage. Rewrite rate is one function, `rewrite_rate`: lines a first-parent commit adds that a later first-parent commit deletes or modifies in the same file within 14 days, divided by lines added. The definition is printed beside the number. When `gh` is installed and authenticated, merged PRs later reverted are counted; otherwise the line says PR data was skipped. Not a quality score. Not a doctor gate. No new verb.
- Proof: `tests/test_repo_metrics.py`; `verify-of local-metrics`.

## 0.9.9 — review buckets on CLOSE.json

- `ReviewWitness` projects the existing `act` / `consider` / `noted` / `dismissed` buckets onto `CLOSE.json` `review` (#426). `act`, `consider`, and unrecognized evidence are `open` and printed. `noted` is terminal. `dismissed` is terminal only when evidence cites a path, a test, or a SHA; otherwise it is printed as `open`. A review child with no open finding is a claim with its author, not proof. Collect writes `waves/NNN/review/<child>.json` once (git head, tree, sha256 of the `review_scope` cites). A later change to those paths marks the witness stale. Open findings are not a close gate. A missing or stale witness refuses `of close` with exit 3 (`review-undecided`). No new verb. The witness file stays write-once. An append-only finding journal stays deferred.
- Proof: `tests/test_review_witness.py`.

## 0.9.8 — symlinked leader key refused, one forged generation quarantined

- `create_private_nofollow` (`scripts/of/field.py`, #422) is the exclusive secret create. The walk starts at the field home, refuses a symlink, opens with `O_CREAT|O_EXCL|O_NOFOLLOW`, mode `0600`, and never truncates. `LeaderKey.ensure` / `LeaderKey.read` use that walk, so a planted `.orderfield/wal/.leader_key` symlink is not a missing key and is not truncated. A symlink above the field (macOS `/var`) still creates the key. One seq+1 generation with a bad parent, a stripped HMAC, or non-intact bytes is quarantined, not published. `of_adapters.die` calls `of.field.die` (redaction and one `error` event, `kind=refused`). `scripts/check_release_assets.py` keeps the PUBLISH.md three-name assertion on `validate-skill`.
- Proof: `tests/test_wal_chain.py::WalChainCli` (`test_checkpoint_refuses_symlinked_leader_key_and_keeps_canary`, `test_single_bad_parent_is_quarantined_not_published`, `test_single_stripped_hmac_is_quarantined_not_published`, `test_single_nonintact_generation_is_quarantined_not_published`); `tests/test_security_run1.py` (`NoFollowWrites`, `AdapterDieBoundary`).

## 0.9.7 — per-requirement proof binding, chat ingress fidelity, model enrich

- Per-requirement proof binding on `of spec --run` (`SpecRunBinding`, #414): refuses exit-0 no-ops, requires `--bind-all` to stamp multiple IDs from one receipt, and ties each stamp via `OutsideVerifier.run_covers`. Chat ingress plan fidelity (`ChatIngressPlanFidelity`, #415): `of spec --revise-file` reuses `extract_requirements_from_spec`, and `of spec --add --text-file` stores backticks verbatim while `--text` refuses shell-mangled input when `plan_source` is pinned. Advisory model enrichment (`ModelEnrichProvenance`, `ModelEnrichCli`, `scripts/of/model_enrich.py`, #411). Role audit (#402) and model-experience CONTEXT (#403); long-mission fog vs requirement notes (`docs/long-mission.md`, #418); legacy governance config/workflow/doc removal (#420).
- Proof: `tests/test_spec_run_binding.py` (`SpecRunBinding`) / `tests/test_chat_ingress_415.py` (`ChatIngressPlanFidelity`) / `tests/test_model_discovery.py` (`ModelEnrichProvenance`, `ModelEnrichCli`).

## 0.9.6 — hard evidence close, human `/of`, skill half-life

- Close needs hard surface evidence; a verifier residual is only the fallback when no hard signal is possible (`OutsideVerifier`, #401/#388). Cheap adversaries plus one verifier judge (`ReviewAttackers`, #405/#389). Techniques, not persona costumes (#396/#392). Prototype-wave recipe via `of contend` / `of crown` (#397/#394). Skill appendix half-life gate (#398/#393). Large measurable outcome ask (#399/#390). `sources.md` triage (`SourcesList`, #400/#391). One cite against a named primary source (`PrimarySource`, #406/#404). README and skill lead with `/of` in natural language (#408/#407).
- Proof: `tests/test_outside_verifier.py` / `tests/test_review_attackers.py` / `PersonaCostumeBan` / `tests/test_contest.py` / `tests/test_skill_half_life.py` / `MeasurableOutcome` / `SourcesTriagePath` / `PrimarySourceGate` / `ReadmeProductSurface`.

## 0.9.5 — the child's checkout, and a later wave keeps the earlier proof

- `of init` warns when `--source` is literal `\n` escapes and names `--chat-capture-file` (#370). A rule heading is the head word, so `## Release` / `## CLI features` / `## Out of scope` no longer drop the other lists (#379).
- The same `child_id` in the next wave spawns when scratch still matches `scratch_bind` (#371). A later collect keeps `kernel-verify.receipt.json` and writes `kernel-verify-2` (#372). Contrast and `close --checklist` share the stale-cite sentence.
- `proof_checkout` is the one resolver. ScopeWrite judges that worktree (#375) and `verify_cmd` runs there (#378). Force-remove of an unlanded worktree withdraws every `kernel-verify*` stamp. Land passes a one-shot identity when git has none (#380).
- `requirements_failed` lands on every integrate. `--takeover` is the leader override and runs in the field checkout (#383).
- Proof: `tests/test_literal_newline_source.py`, `tests/test_requirement_spans.py`, `tests/test_wave_integrity.py`, `tests/test_verify_binding.py`, `tests/test_verify_worktree.py`, `tests/test_kernel_cli.py::WorktreeLandNoIdentity`, `tests/test_child_failure.py`.

## 0.9.4 — harden the child→leader trust boundary (run-1 security audit)

- Leader git calls neutralize child-planted `core.fsmonitor` / hooks (`GIT_HARDEN`); the Codex child `--add-dir` grant is narrowed to its own gitdir + objects/refs/logs and refuses a foreign or main worktree.
- Leader writes into child-writable `.orderfield/` are no-follow (`write_field_bytes` / `verify_no_symlink_under`); close/gc tree deletes and moves refuse child-planted ancestor symlinks (`require_physical_under`).
- `of migrate` refuses the refusable `LIVE!=CURRENT` drift (ORDER, SPEC, held packets — the set `refused_drift` tracks) it is not itself rewriting (`_refuse_unmigrated_drift`); the WAL leader HMAC (v2) binds the generation files map + deletions and fails closed for a chained unsigned head.
- WAL generation ids and ORDER ids are validated as contained path components; `verify_cmd` no longer sees `OF_LEADER_KEY` / `OF_LEADER_TOKEN`; `allow_nested` is read from committed WAL bytes, not live; CLOSE.json evidence rows, scope-revert paths and worktree records are contained; resume `session_id` is validated to an opaque token and `gh api` is dropped from the read-only sensor allowlist.
- Proof: `tests/test_security_run1.py`; plus the touched-module kernel suites (`test_kernel_field`, `test_wal_chain`, `test_wave_integrity`, `test_review_fixes`).

## 0.9.3 — bound receipts keep their inputs; list items are requirements; the file is the residual; opt-in quota headroom

- `of pack --verify-cmd CMD --verify-req ID` binds what a receipt may stamp; collect promotes only bound, owned IDs (#356). Receipts hash the project files their command ran and close preserves scratch inputs in `deliverables/evidence/` (#363).
- List items own their wrapped lines and `a.` / `i.` sub-items; a free plan ID shaped `PREFIX-NNN` becomes the requirement ID; `plan_cover uncovered` names the rest (#357). `of init --source-file <brief> --cite <plan folder>` indexes the cited plan (#362).
- Codex `-o` writes `logs/<child>.last.json`; the child's valid file wins, a valid sidecar replaces a missing or invalid one, and both invalid is `residual_invalid` → REPAIR (#361).
- `owns_path_incomplete` counts path-shaped write targets only (#364). `of models --headroom` reads quota headroom and a roster on request (#365, #366).
- Proof: `tests/test_verify_binding.py`, `tests/test_receipt_inputs.py`, `tests/test_requirement_spans.py`, `tests/test_plan_cite_extract.py`, `tests/test_residual_channel.py`, `tests/test_owns_path_coverage.py`, `tests/test_model_discovery.py::UsageHeadroom`, `tests/test_reaudit_gaps.py::ScopeWriteBaseline`.

## 0.9.2 — gc names the deleter and the survivor; ScopeWrite stops a false blame; one verify clock

- `of gc --audit` stays a plan. Doctor and close name `of gc` as the verb that deletes. After close, `of resume` keeps the residual `result_ref` and says `promoted` when that file moved into deliverables, or `(scratch wiped)` when it did not.
- ScopeWrite fingerprints `core.hooksPath`, `core.fsmonitor`, `core.sshCommand`, `include.*`, and `includeIf.*`. A shared `[branch]` write is not blamed on a child. Citing a sibling path is not a write.
- `of collect --revert-out-of-scope` and the leader sentence share one revert plan (`unlink`, `checkout`, or `skip`) that names each skip.
- `of spec --verified-contract ID --run --timeout N` and `of pack --verify-cmd --verify-timeout N` use the existing verify clock (default 120). Exit 124 does not stamp `verified_contract`.
- Proof: `tests/test_kernel_field.py::EpisodicRetention`, `tests/test_campo_picks.py::DeliverableClose`, `tests/test_kernel_cli.py::DoctorAuditPressure`, `tests/test_packaging.py::SkillAuditPressure`, `tests/test_reaudit_gaps.py::ScopeWriteBlindSpots`, `tests/test_wave_integrity.py::ScopeWriteGate`, `tests/test_first_principles_upgrades.py::FirstPrinciplesUpgradesE2E`.

## 0.9.1 — first-principles upgrades: kernel-attested verification, JIT protocol compiler, semantic interface pinning, scope quarantine, W9 leader key, pre-0.7.7 close reconciliation, modularity split

- Pre-`0.7.7` closed-field reconciliation (`CloseProof.LEGACY`): legacy closed fields without `CLOSE.json` reconcile across `of resume`, `of fields`, and `of doctor` (`auto_continue: no`, `action: closed`, `reason_code: close_verified`).
- Kernel-attested verification receipts (`KernelVerify`): `of pack --verify-cmd "<cmd>"` runs at `of collect` on `status=done`, signs `kernel-verify.receipt.json` with `kernel_attested: true` and `attestation_hmac`, refuses non-zero exits, and promotes only the owned non-PAIR IDs bound with `of pack --verify-req ID` (#356; unbound IDs stay unverified); `of spec --verified-contract ID --run "<cmd>"` attests directly. Receipts hash the project files their argv names (`inputs`); close preserves the scratch-resident ones in `deliverables/evidence/` and `close --checklist` names a lost one (#363).
- Just-In-Time (JIT) protocol compiler (`ProtocolCompiler`): `NextPlan.compute` emits `protocol_hint` in `of resume --json` and `hint` in `of resume`.
- Semantic interface pinning (`pinned_contracts`): `of patch --pin-contract` / `--unpin-contract` records SHA-256 contract pins in packets, renders a read-only boundary in prompts, and refuses mutations at `of collect`.
- Transactional scope quarantine (`--revert-out-of-scope`): `of collect --revert-out-of-scope` archives out-of-scope diffs to `quarantine.patch` and restores the pre-spawn baseline.
- W9 leader authority (`LeaderKey` + `OF_HANDOFF_CHILD`) and modularity split (`scripts/of/doctor.py` + `scripts/eval_fixtures.py`).
- Proof: `tests/test_first_principles_upgrades.py` (7/7 E2E tests), `python3 scripts/run_tests.py` (1510 tests in 58 modules), `of eval --strict` (60/60 passed).

## 0.9.0 — contract hardening: causal WAL, closed child lane, collect gate, close is proof, deterministic next

- Causal WAL: generations chained by `seq` / parent / hashes; no mtime ordering; off-chain generations quarantined to `wal/orphans/`; `wal-broken` refuses until the leader adopts live (`OF_WAL_ADOPT_LIVE=1`); `MATERIALIZED.json` repairs a crash after the flip.
- Closed child lane: residual `constraints+` / `done_when+` always escalate; notes become child observations; only verifier/adversary with an evidence receipt close `done_when`.
- Collect gate: ScopeWrite, per-child pins, handoff claims + `--force-spawn --reason`, every receipt citation verified, `RESIDUAL.template.json`, `of validate --packet`; `ORDER.harness` outranks `OF_ADAPTER`.
- Close is proof: `CLOSE.json` v2 binds hashes; `--cite` must be a file; evidence archived under `deliverables/evidence/`; `CloseProof.verify`.
- Deterministic `next` (`of resume --json`): REPAIR / RESTORE / CLOSE UNPROVEN; `of patch --from-current`; ACTIVE moved only by init/new/crown/`of fields --use`; liveness by start epoch + `host_id`; total read path; `allow_abbrev=False`.
- Proof: claims-matrix C-154..C-180 (each row names its falsifying test); `python3 scripts/run_tests.py`; `tests/test_field_model.py` seeded fuzzer.

## 0.8.34 — CLI parser domain decomposition and root stub migration skew resolution

- CLI parser domain decomposition: monolithic 975-line `build_parser` in `scripts/of/cli/__init__.py` decomposed into 6 cohesive domain subparsers, reducing `build_parser` to 21 lines while preserving 100% equivalence across all 35 CLI subcommands and options.
- Root stub migration skew resolution: migrated legacy root stub `.orderfield/ORDER.json` to timestamped archive via `of migrate --field ord_0ba66127`, restoring `of doctor` diagnostic to clean `ok` status without silent deletion.
- Proof: `tests/test_kernel_cli.py` (129/129 tests passed), `tests/test_packaging.py` (`test_validate_skill_exits_zero`), `tests/test_host_ram.py`, `tests/test_quickstart.py`, `tests/test_schema_subset.py`, `tests/test_adapter_resume.py`, `tests.test_kernel_spec.CloseEvidenceGate`, `tests.test_kernel_regime.RunbookPathGate`, `of doctor` (`doctor ok`).

## 0.8.33 — kernel invariants preservation, worktree landing, and natural brief extraction

- Kernel invariants: WAL manifest snapshots record all relative paths under `.orderfield/` (`residuals/wave-*`, `spawns/`), preventing unlinking across mutations. `CloseEvidence` prioritizes top-level `artifact_sha:` and `rollback:` lines over nested evidence receipts. Re-spawn preserves initial baseline digest and `started_at`.
- Worktree landing and safe removal: `of worktree land --child-id <id>` merges child worktree commits into the leader HEAD; `of worktree remove` protects unlanded commits from deletion without `--force`.
- Natural briefs and robust parsing: bullet points and numbered lists extract requirements without rigid markdown section headers; wave residual collection isolates malformed JSON per child; `of unpack --force` safely discards invalid residuals.
- Proof: `test_manifest_preserves_wave_residuals_across_snapshot` (`tests/test_field_wal.py`), `test_evidence_receipt_matches_deterministic_fixture` (`tests/test_evidence_receipt.py`), `test_extract_requirements_from_natural_brief_bullets` (`tests/test_kernel_spec.py`), `test_worktree_land_merges_child_commits` (`tests/test_kernel_cli.py`), `test_unpack_force_discards_invalid_residuals` (`tests/test_kernel_pack.py`).

## 0.8.32 — live harness model discovery

- `of models` queries Codex, Claude, Grok, Cursor and Antigravity without inference prompts; output includes source, checked time, IDs, alias resolutions and available provider metadata. Missing/unsupported/error stays explicit; new prices remain unknown. The leader consults live models before recommending. Proof: `LiveModelDiscovery` / `SkillModelCatalogConsult`.

## 0.8.31 — Haken slaving authority invariants + plan contest phase inheritance

- Authority invariants: spawned child processes under `OF_CHILD` are structurally refused from forging leader authority across mutating commands (`of phase`, `of next-wave`, `of init`, `of new`, `of contend`, `of crown`, `of checkpoint`, and mutating `of spec`). Proof: `ChildForgeLeaderVerbs`.
- Plan contest phase inheritance: `of contend` inherits the parent field's active lifecycle phase when `--phase` is omitted, ensuring mother-context continuity across candidate fields. Proof: `ContendOpensSiblings.test_contend_inherits_parent_phase_when_omitted`.

## 0.8.30 — plan contest + evidence over claims

- `of contend` opens N candidate sibling fields sharing one brief; `of crown` ranks them by `of contrast` and crowns a strict, above-floor winner (ties/below-floor exit 2 for a human); losers archived with `CONTEST.json`. Selection by the field, not debate. Proof: `ContendOpensSiblings` / `CrownSelectsByContrast`.
- Mother-context compile: `of init`/`new` `--chat-capture-file` + `--cite` pin conversation and linked docs into the contract; contenders inherit the pins. Proof: `CompileMotherContext`.
- Dogfood hardening without the arena: kernel-computed `artifact_sha`, `ResidualPin` refuses leader-edited residuals, `SensorTrust` read-only sensors, `Deliverable` survives the close wipe, field-labeled `CloseEvidence` errors, close fallback note, `DoneWhenSeed`. Proof: `test_campo_picks` / `CloseEvidenceGate` / `SensorTrustProfile`.
- Dead `protocol_learning_lines` removed; docs match the render omission (`#337`).

## 0.8.29 — one red check is the order parameter

- Green is `.orderfield/checks/<id>.json`, not `artifact_sha`. Two reds escalate instead of opening a sibling. The next id is specification order. An owned packet omits other requirement texts. No requirements: the legal next stands. Not a coverage win over one context. Not a new verb. Proof: `ReplayPolicy`.

## 0.8.28 — printed next names the requirement

- With binding requirements, `resume` prints `CONTINUE` (red check, same child), `OPEN` (next unowned id, only after the current one is green), or `STOP` (all green → contrast). A field with no requirements keeps the legal next. Folder / chat / prompt ingress is unchanged. Not a new verb. Proof: `ReplayPolicy`.

## 0.8.27 — roast cut: abandoned exit, cite, SPEC-EMPTY, learnings, bind, #328

- `of close --abandoned --reason`; `--verified-contract --cite`; SPEC-EMPTY; resume learnings capped/repo-scoped; child prompts omit protocol store; SharedWorktree refuse; `order_bind`; ORDER live vs WAL refuse; skill_artifact_prove on install surface + defensive import (`#328`). Proof: `ClosedFieldArchiveTrail` / `SpecEmptyCloseGate` / `SharedWorktreePack` / `PatchRevStaleFlying` / `OrderLiveTamperRefuse` / `SkillArtifactProve`.

## 0.8.26 — plan invent baseline (shared docs/plans is not invent)

- Invent is a plan MD created after pin baseline, not an unpinned pre-existing file (`PlanIngress`; `#326`). `.orderfield/plan-baseline.json` on apply/pin. Shared monorepo trees no longer HOLD invent. Proof: `PlanIngressUnit` / `PlanIngressGate`.

## 0.8.25 — plan ingress fidelity (folder / chat / prompt → disk contract)

- Incoming plan is the disk contract: folder cites existing paths only; chat requires a durable capture; prompt promote is verbatim + `plan_source` sha pin (`PlanIngress`; `#324`). `plan_fidelity gap|invent` HOLDs pack. Paste without promote stays honest. No new verb. Proof: `PlanIngressUnit` / `PlanIngressGate` / `recovery/plan-ingress-promote`.

## 0.8.24 — all-in: dest honesty; wave-end both roles; plan ingest; README When NOT; residual handles; scoped review; evidence receipts; product bar

Single integration folding `#303` `#314` `#317` `#319` `#320` `#323` onto main after `#304`. `#302` / `#321` already on main. Same 0.6 line.

- Install dests match adapter matrix; dest is skill surface only (`CHILD.md`). Proof: `InstallScript` / `SkillSurfaceCore`. `#291`.
- Stored-yes wave-end packs both review roles before next-wave. Proof: `WaveEndBothRolesProof`. `#280`.
- Cited on-disk plan ingest + green-collect write-back. Proof: `PlanIngestGate` / `PlanWriteBackGate`. `#312` / `#313`.
- README When NOT + glance install. Proof: `ReadmeProductSurface`. `#307` / `#308`.
- Oversized residual speak is a handle. Proof: `ObservationPackProof`. `#283`.
- Large-band wave-end review is scoped to this wave. Proof: `WaveReviewScopeProof`. `#282`.
- Evidence receipt + deterministic gate; tamper ≠ green. Proof: `EvidenceReceiptGate`. `#284`.
- Teaching-only product bar: design-twice, deep modules, unittest/CI green is not Ready. Proof: `SkillProductBar`. `#323`.

## 0.8.23 — morning cut: CloseEvidence SHA; WriteFloor; skill load-tax; evaluator_consent; HITL.md; InitAskSkip; docs_sync; agent-band

Folded Ready PRs `#295`–`#301` onto main after `#293`. Same 0.6 line. `#281` lands on this line (no VERSION bump).

- CloseEvidence hashes owned product, not scratch. Empty owns-path is `owned_write_missing`. Mtime-only is not a write. Proof: `CloseEvidenceGate` / `OwnedWriteGate`. `#286`.
- Residual write-floor default. Unsupported adapters WARN + named next. Proof: `WriteFloorMatrix`. `#294`.
- `/of` is a pointer. Appendix loads by verb. Proof: `SkillAliasPointer`. `#287`.
- `ORDER.evaluator_consent` + collect published-artifact fail-closed. Proof: `EvaluatorPacketProof` / `ArtifactProveCollectGate`. `#288`.
- `of issue` create needs TTY or `HITL.md`+`--confirm`. Proof: `IssueConfirmLock`. `#290`.
- Small fields skip theater init asks. Large stores `--evaluator-consent`. Proof: `SkillInitAskSkip`. `#289`.
- Public `proposed_patch.docs_sync` is `pending|done`. Proof: `ResidualSchemaContracts`. `#292`.
- Init stores agent-band `1-4` / `5-10` / `10-50` + optional multi-model once (`ORDER.agent_band`; `of patch --agent-band`). Host RAM suggests a band (`HostRam`; doctor/init `ram_total_gb`). Children default medium. Not a spawn hard-cap. Proof: `HostRamSuggestBand` / `AgentBandCli` / `SkillAgentBand`. `#281`.
- Evidence receipt + deterministic gate for build/test residuals. Archive exact bytes; accept or fall back; tamper ≠ green. Wave-end verifier prefers receipts + published artifacts. Proof: `EvidenceReceiptGate` / `recovery/evidence-receipt`. `#284`.
- After implementer wave settle, stored-yes consent packs both review roles on that wave residual before next-wave. Stored no skips. Refuse HOLD. Green auto-continues. Proof: `WaveEndBothRolesProof` / `SkillWaveEndBothRoles`. `#280`.

## 0.8.22 — pack size-note honesty; PAIR verified-contract refuse; HostMcp isolate; present:none HOLD; packed-not-spawned pulse

Landed on main after the published v0.8.21 tag (`fa507f6`, #266) while still claiming 0.8.21 lockstep.

- Pack size-note claims write only after the packet is on disk. Proof: `SliceLintGate.test_failing_pack_does_not_claim_packet_written`. `#267`.
- PAIR `--verified-contract` without `--both-sides` refuses and does not stamp. Proof: `PairVerifiedContractRefuse`. `#268`.
- agy/grok spawn isolate host global MCP by default (`HostMcp`; empty overlay HOME). `OF_SPAWN_MCP=inherit` opts in (ask). Pulse prints `cpu=` on `no writes yet`. Proof: `HostMcpIsolate` / `SkillHostMcp`. `#269`.
- Implicit spawn refuses when detect is present:none. Second pack WARNs. Handoff-to-self ≠ spawned child wave. Proof: `SpawnAdapterMissingGate` / `SkillSpawnAdapterMissing`. `#273`.
- Pulse / resume name `not spawned` / `next SPAWN` when packed children have no spawn record / no live pid — not `running` + residual MISSING as if flying. Proof: `PackedOnlyNotAlive` / `SkillPackedOnlyStatus`. `#274`.
- Init ask skip: small 1-2 exclusive-slice bump/obvious skips catalog + cheap/frontier + mix + evaluator theater. Large keeps store-at-start evaluator. No silent mix. `#281` bands later. Proof: `SkillInitAskSkip`. `#289`.
- Public residual `proposed_patch.properties` names taught `docs_sync` (`pending|done`). Codex lockstep. Typo `doc_sync` does not become the legal key. Not a close gate. Proof: `ResidualSchemaContracts`. `#292`.

## 0.8.21 — wave-settle auto-continue; OwnsPathCoverage pack WARN

Landed on main after the published v0.8.20 tag (`522a153e`, #265) while still claiming 0.8.20 lockstep.

- After wave settle (`in_flight=0` + printed `next`), execute that next; no poke; HITL only on kernel refuse / stored consent no / named init-time asks. Proof: `SkillWaveSettleAutoContinue` / `SkillSurface`. `#263`.
- Pack WARNs `owns_path_empty` / `owns_path_incomplete` when an implementer omits `--owns-path` or `--slice` names a path outside the write set. Packet still written. Complements collect-time `OwnedWrite`. Proof: `OwnsPathCoveragePack` / `SkillOwnsPathCoverage`. `#257`.

## 0.8.20 — OwnedWrite; EscalateUnblock; mid-flight patch refuse; never-chain; LiveQuietStuck

Landed on main after the published v0.8.19 tag (`4ebb4d5`, #250) while still claiming 0.8.19 lockstep.

- Implementer / `--owns-path` `status=done` with zero writes under owns-path or the recorded worktree since spawn cannot collect (`OwnedWrite`). Explorer / adversary / verifier without `--owns-path` skip. Proof: `OwnedWriteGate` / `SkillOwnedWrite`. `#251`.
- After `escalate_up`, printed `next` names one `of patch --<flag>` (`rev` must exceed N) then `of next-wave` (`EscalateUnblock`). Flying spawned: HOLD / collect then patch. Proof: `EscalateUnblockNext` / `SkillEscalateUnblock`. `#254`.
- Mid-flight `of patch` while a spawned child flies refuses (`PacketRevStale.refuse_patch`; named next HOLD). Packed-only leftover still warns. Proof: `PatchRevStaleFlying` / `SkillPatchRevStaleFlying`. `#253`.
- Never chain pack|spawn|next-wave; one mutating verb per invocation; first pack stdout line is `--packet`. Proof: `SkillPackSpawnChain` / `SpawnPacketRequired`. `#255`.
- Live pid + long QUIET + no residual names HITL HOLD (`LiveQuietStuck`). Pulse stays QUIET. Do not kill. Proof: `SpawnPidLiveness.test_resume_names_live_quiet_stuck` / `SkillLiveQuietStuck`. `#256`.

## 0.8.18 — learn --list without an open field

`of learn --list` reads the protocol store when no ACTIVE/open field is bound. Two or more closed fields are not a `--field` refuse. Two or more open fields still die. Reuses `bind_active_field` allow-None + `list_learnings(None)`. Proof: `LearnListClosedFields`. Closes `#231`.

## 0.8.17 — pstack Mediums; $.path extract; wave-end triage; eval off hot path; published-artifact prove

Landed on main after the published v0.8.16 tag (`184d7eba`, #228) while still claiming 0.8.16 lockstep.

- pstack Mediums 1–5 dual-truth: `CloseChecklist.flying` is `SpawnRecord.flying`; object-form `additionalProperties` (`PACKED` fails `pulse_verdicts`); wipe after a successful stamp; `refuse_child_forge` on patch/close/integrate; README `constraints+` append only on leader `integrate --apply`. Proof: `CloseChecklistFlying` / `SchemaSubsetHonesty` / `ClosedScratchWipe` / `ChildForgeLeaderVerbs` / `MissionRewriteRefused`. No new CLI verb / schema / supervisor. Not a new regime. `#234`.
- Invalid stdout residual extract names `$.path` + constraint (`SpawnResidual.refuse_line`). `CodexNullOmit` drops public-schema-optional nulls (not a loosened contract). Extra keys still fail. Proof: `SpawnResidualExtract` / `ResidualSchemaContracts`. C-147. No new CLI verb / schema / supervisor. Not a new regime. `#236`. Closes `#232`.
- Wave-end / pre-close surplus: leftover field `of learn` + reportable errors — ask `--protocol` / `--promote` OR owned `docs/plans` OR keep/discard; defects → `of issue` HITL. Not auto-promote. Not a close gate. Proof: `SkillWaveEndTriage`. No new CLI verb. Not a new regime. `#229`.
- Demote `of eval` from SKILL / `/of` hot path. Kernel `of eval` + tests + CI stay. Appendix `## Lab / eval` keeps the lab command. Proof: `FieldEvidenceHonesty` / `SkillSurfaceCore`. C-150 / C-153. No new CLI verb. Not a new regime. `#230`.
- Before FACTIBLE / `of close` on schedule+invariants, check the **published** artifact (not D prose). Residual `published_artifact:` is a collect fail-closed hook when product bytes are missing. At init store `ORDER.evaluator_consent` (`of patch --evaluator-consent yes|no`); pack only if stored yes; missing key is unset. Proof: `SkillArtifactProve` / `SkillEvaluatorPacket` / `EvaluatorPacketProof`. C-121 / C-151 / C-080. No `of prove`. Not a new close gate. Not a new regime. `#235` / `#288`.

## 0.8.16 — schema subset; close wipes work/scratch; spawn claim lock + MUTATING_COMMANDS honesty; HITL issue_cmd

Landed on main after the published v0.8.15 tag (`b275c0ab`, #221+#227) while still claiming 0.8.15 lockstep.

- `validate_schema` implements the Draft 2020-12 keywords the public schemas already use (`packet.adapter_hints` `anyOf`; residual `denied_actions` `maxLength` 256; state `path_index` `patternProperties`). `schema_unknown_keywords` fails a future unimplemented keyword. Not a JSON Schema engine. Proof: `SchemaSubsetHonesty`. C-030. No new CLI verb / schema / supervisor. Not a new regime. `#223`.
- Successful `of close` wipes this field's `work/scratch` and wave logs/spawns/prompts (`ClosedScratch`). Same `closed-ephemeral` dump `of gc` already plans. `--checklist` does not wipe. Contract files stay. Proof: `ClosedScratchWipe` / `SkillClosedScratch`. C-084. No new CLI verb / schema / supervisor. Not a new regime. `#224`.
- Concurrent `of spawn` of the same child serializes the started-only claim under `field.lock` (`SpawnRecord.claim_started`; live `dump_bytes`, not WAL). Architecture / README / principles quote `mutating_commands_prose()` so `gc` is inside the lock set. Proof: `SpawnLockRace` / `MutatingCommandsHonesty`. No new CLI verb / schema / supervisor. Not a new regime. `#225`.
- Second `#219` lean cut after `eval_cmd`. `IssueConfirm` / `IssueList` / `cmd_issue` move out of `ops.py` into `cli/issue_cmd.py`. Same verbs. Status/resume/doctor stay on `ops`. Proof: `NoDuplicateCliDefs.test_ops_has_no_leftover_issue_defs` / `IssueConfirmLock` / `SkillIssueConfirm`. C-055. No new CLI verb / schema / supervisor. Not a new regime. `#226`. Relates `#219`.

## 0.8.15 — collect unexpected keys name the legal home

- Collect unexpected residual keys name the legal home (`SchemaHomeHint`; `#215`). `docs_sync` on `residual` prints `did you mean …proposed_patch.docs_sync?`. Declared siblings (`notes`, `tokens`) use the same walk. No auto-normalize. Proof: `ResidualSchemaContracts` / `SkillResidualHomeHint`. C-139. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.14 — shared worktree warn for a second implementer

- Two implementers with disjoint `--owns-path` still share one git HEAD and one index. 0.8.14 `SharedWorktree` warned `shared_worktree` and still wrote the packet. 0.8.27 refuses that pack unless `of pack --force`, or each implementer has `of worktree add`, or they run in series. Proof: `SharedWorktreePack` / `SkillSharedWorktree`. C-050. No new CLI verb / schema / supervisor. Not a new regime. `#214`.

## 0.8.13 — force-spawn refuses a live recorded pid

- Spawn metadata stores `pid` + `starttime` at launch. `--force-spawn` refuses while that process is running; dead or missing-and-not-found-live may override. `of doctor` / `of status` name an open spawn past `started_at + budget.seconds` (or live + idle past pulse-stale) as `over_budget` (`unbounded` vs `dead-without-metadata`). Live pid + QUIET past stale + no residual keeps pulse QUIET and HOLD names HITL `--force-spawn` or switch adapter (`LiveQuietStuck`). Signal, not a supervisor. Proof: `SpawnPidLiveness` / `DoctorOverBudgetSpawn` / `SkillForceSpawnPid` / `SkillLiveQuietStuck`. No new CLI verb / schema / supervisor. Not a new regime. `#213` / `#256`.

## 0.8.12 — spec --surface reclassifies an existing ID

- `--surface {contract,internal}` after `--add` is no longer a silent no-op. `of spec --surface internal ID` reclassifies; WAL records REQUIREMENTS.json. `--surface` without `--add` or ID refuses. `--supersede` still drops the ID (coverage shrinks). `ContractSurface` still cannot hide. Contrast `next` / `--diff` teach the path. Proof: `RequirementSurfaceReclassify` / `SkillRequirementSurface`. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.11 — Host/worktree teardown after collect

- After collect or abandon, tear down opt-in of-worktrees (`of worktree remove --child-id`) and Orca Host panes (`orca worktree rm` / `terminal close --tab`). `of doctor` / close WARN when a recorded tree is orphaned vs a settled child. Prefer `--worktree current`. C-045. Proof: `DoctorWorktreeLeftover` / `SkillOrcaWorkerTeardown`. Not a process supervisor. Not a new regime.

## 0.8.10 — gc / retain survive a learning with phase

- `learning_applicable` used `PHASES` without importing it (`#205`). Empty-field gc stayed green because the guard only fires when a stored learning has `phase`. Import `PHASES` from `of.field`. Proof: `LearningApplicablePhase` / `EpisodicRetention.test_gc_and_retain_survive_field_learning_with_phase`. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.9 — next is INTEGRATE after a successful collect

- `next_legal_action` stayed on COLLECT after `of collect` returned `ok=N invalid=0 missing=0` because `integrated` is only `report.json` (`#204`). `CollectReady` reuses `session.last_cmd=collect` plus residual completeness. Before collect and after integrate stay COLLECT / NEXT-WAVE. Proof: `ResumeAfterIntegrate.test_next_is_integrate_after_successful_collect` / `SkillCollectNextIntegrate`. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.8 — issue --body-file accepts leader ISSUE-*.md

- `_issue_scratch_rel_ok` already gates canonical non-symlink scratch drafts. Leader HITL drafts live under `.orderfield/work/scratch/leader/`. A named draft (`ISSUE-of-issue-search.md`) was refused because depth-4 required exact `ISSUE.md` (`#201`). Leader now accepts any `.md` whose stem passes `_issue_id_ok` (same class as `issues/<slug>.md`). Child paths stay `ISSUE.md` / `issues/<slug>.md`. Proof: `IssueCli` / `SkillIssueBodyFileLeader`. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.7 — ended spawn without residual is not ok/ALIVE

- Harness `result success` with no schema-valid residual is `done_without_residual`, not a healthy `ok`. Pulse ALIVE requires an open spawn (`ended_at` absent). Leftover PULSE mtime after process exit is not ALIVE. Host `denied_actions` Write do not `escalate_up` via `tool_failures` (`HostWriteDenial`). Field residuals and real tool_failures still escalate. Reuses `SpawnRecord` / `child_pulse_verdict` / `_select_regime`. Proof: `SpawnEndedWithoutResidual` / `SkillSpawnEndedSignal` / `recovery/spawn-ended-without-residual`. No new CLI verb / schema / supervisor. Not a new regime. `#200`.

## 0.8.6 — Cursor tier-only model refuse

- Cursor has no cheap/frontier `AdapterHints` alias (catalog: no frontier row). A consented `--model-tier` without `--model` refuses spawn, and pack when `ORDER.harness` is cursor. Named `--model` still passes. Claude still maps cheap→haiku / frontier→opus. Grok/agy/codex stay no-op. Do not invent a Cursor alias. Reuses `AdapterHints.spawn_model` / `spawn_flags`. Proof: `AdapterHintsCli` / `SkillCursorTierRefuse` / `recovery/cursor-tier-model`. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.5 — of issue --search lists open issues

- `of issue --search [QUERY]` lists open issues on `pedroknigge/orderfield` via the Issues list API and a local filter. Empty or omitted lists all open. `gh --search` (Search API) is not used — that path returned empty + exit 0 while `gh issue list --state open` showed rows (`#198`). Proof: `IssueSearchList` / `SkillIssueSearch`. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.4 — yolo + inherit are audited operator actions

- `OF_TRUST=yolo` and `OF_SPAWN_ENV=inherit` are explicit audited operator actions (`OperatorAction`). Spawn speaks and records `operator_actions`. Conservative + allowlist stay quiet defaults. Reuses `resolve_trust_profile` / `spawn_env_mode` / spawn meta `trust`+`env_mode`. Proof: `OperatorActionAudit` / `SkillOperatorAction`. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.3 — of issue HITL lock (`--confirm` or TTY yes)

- Mutating `of issue` create requires `--confirm` after human yes, or a TTY yes. `--dry-run` previews argv and is not HITL. `--search` stays a read. Reuses `UpdateAsk` TTY y/N and existing dry-run / `OF_CHILD`. Proof: `IssueConfirmLock` / `SkillIssueConfirm`. No new CLI verb / schema / supervisor. Not a new regime.

## 0.8.2 — drive after integrate (report is not a stop)

- After collect+integrate, idle + actionable `next` (NEXT-WAVE / PACK / COLLECT / …) prints `DriveAfterIntegrate.speak`. Resume/status/integrate stderr name the duty. Ordinary next-wave/pack is not a consent ask. HOLD stays continue-packets. Reuses `InFlightSignal.speak_line` / `next_legal_action`. Proof: `DriveAfterIntegrateProof` / `SkillDriveAfterIntegrate` / `recovery/drive-after-integrate`. No new CLI / schema / supervisor. Not a new regime.

## 0.8.1 — plan-doc sync (cited docs stay living, or dump + ask)

- When SPEC / constraints cite plan docs (`docs/plans/…`), `of doctor` / close / integrate / amend print `docs_sync stale|pending|findings` if those files are older than last integrate (`PlanDocSync`). Mode A patch the named docs; Mode B write `work/scratch/leader/DOCS_SYNC.md` and ask to promote. Project findings are not chat. WARN, not FAIL, not a close gate. Reuses `RunbookPath.PATH_RE` / `AuditPressure`. Proof: `DoctorPlanDocSync` / `SkillPlanDocSync` / `recovery/plan-doc-sync`. No new CLI / schema / supervisor. Not a new regime. Cited on-disk plan `##` heading IDs without a packet print `plan_cover orphan` (`PlanCoverage`; #279 / #312). Init reads cited files/directories (`plan_ingest N`). SPEC / chat paste / `@folder` is not ingest. Constraint `plan_cover fail-closed` HOLDs close. Same advisory default. Proof: `recovery/plan-first-coverage` / `recovery/plan-ingest-paste`. Green collect on a mapped heading surgically writes the cited plan MD (`PlanWriteBack`; #313): checkbox / `Status:` / `Shipped:`. Fail-closed without OwnedWrite / close evidence. `docs_sync=done` only after plan bytes change or skip. Proof: `PlanWriteBackUnit` / `PlanWriteBackGate`.

## 0.7.101 — doctor leftover-root migrate + open-sibling CLOSE

- `of doctor` prints `migrate required` on leftover root `ORDER.json` SKEW (FAIL; `of migrate`). Two or more sibling homes open without CLOSE.json print `open N fields no CLOSE` as hygiene WARN (not FAIL). One open field stays quiet. Audit OVER / fat scratch stays WARN (0.7.100). Reuses `DoctorSkew` / `list_field_homes`. Proof: `DoctorOnePassSkew` / `SkillDoctorOpenHygiene` / `recovery/doctor-one-pass-skew`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.100 — doctor / close warn on audit OVER

- `of doctor` prints `audit OVER` (and fat scratch) as WARN / exit 0. `of close` / `--checklist` print the same note. `--keep-field` still silences. Not FAIL. Not a close gate. No MIME scanner. Reuses `tree_usage` / `print_audit_block`. Proof: `DoctorAuditPressure` / `SkillAuditPressure`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.99 — successful close is terminal

- After `RESOLVED` / `CLOSE.json`, the field is not the live ACTIVE surface. Pulse is not ALIVE. `spawn_blocked` clears. Status/doctor treat the home as closed. Proof: `recovery/post-close-terminal`. Nested return-to-parent stays. No new CLI / schema / supervisor. Not a new regime.

## 0.7.98 — rev-stale dead child prints UNPACK --FORCE

- Identity-stale + flying (no residual) prints `UNPACK --FORCE` instead of naming `of spawn`. `of spec --add` / `--amend` warns that the rev bump stales N packet(s). Pulse STALE without a rev bump stays `HANDOFF`. `of next-wave` remains a valid abandon path. Proof: `RevStaleDeadChild` / `SkillRevStaleUnpack`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.97 — one VERSION / tag per proven invariant

- Current CHANGELOG heading must name `**Proof:**`. Packaging-only, docs-only, and cosmetic lockstep fail `scripts/check_packaging_bump.py`. One GitHub release tag per that VERSION. Anti-pattern: 10-tags/day. Not a tag-date scanner. Proof: `PackagingBumpDiscipline`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.96 — authority-axis sell; planning-with-files contrast

- README hero is authority (`Anyone can persist a plan. Only the leader may change it.`), not three markdown files. Install leads with `./install.sh` + `of doctor`; first close reuses the 30-second loop. Compared-to names planning-with-files (same disk-plan category, different product). SKILL / `/of` / appendix teach that framing. Proof: `ReadmeProductSurface`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.95 — resume names recompute; spawn metadata is not digest drift

- `of resume` / `of status` print `INTEGRATE --RECOMPUTE` when `report.json` exists but `wave_report_covers_packets` is false. `of next-wave` names the same recovery. `IntegrationDigest` omits spawn-owned `session_id` / `denied_actions` from the covering hash so spawn finalization after integrate does not deadlock the wave. Real residual edits still require `--recompute`. Proof: `test_next_wave_rejects_residual_changed_after_integration` / `test_spawn_owned_residual_after_integrate_stays_eligible` / `SkillResumeRecompute`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.94 — empty-wave phase without force

- `of phase <next>` succeeds on a wave with zero packets (nothing to integrate) after `done_when` is closed. `phase_transition_errors` reuses `packed_children`. In-flight and `done_when_closed` stay. Packed unintegrated waves still refuse. `--force` is not the skip-cut path. Proof: `test_phase_empty_wave_succeeds_without_force` / `SkillEmptyWavePhase`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.93 — generic OF_AGENT keeps quoted paths with spaces

- `of spawn --adapter generic` parses `OF_AGENT` with `shlex.split` (`GenericAgent`). A quoted path such as `--add-dir "/path/with spaces/.git"` is one argv token. Dry-run prints `shlex.join` of the real list so a space path cannot look valid when execution would fail. Proof: `GenericAgentArgv` / `SkillGenericAgentArgv`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.92 — phase then next-wave without recompute

- A successful `of phase` refreshes the just-integrated wave's covering digest (`PhaseDigest`) in the same WAL generation so `of next-wave` does not require `integrate --recompute`. `#49` `done_when_closed` stays in the digest. No new CLI / schema / supervisor. Not a new regime. Proof: `test_phase_then_next_wave_without_recompute` / `SkillPhaseNextWave`.

## 0.7.91 — started-only re-spawn dominates a leftover residual

- `of status` / `of resume` / `of pulse` stay `running` (PULSE + speak) when a started-only spawn (`SpawnRecord.unsettled`) is live, even if a prior residual still sits on disk. A leftover collect-refuse file does not win. After `outcome` lands, residual presence is idle again. `PackRoster` / `integrate --partial` share the read. Proof: `InFlightVisibility.test_started_only_respawn_dominates_prior_residual`. No new CLI / schema / supervisor. Not a new regime.

## 0.7.90 — Codex recorded-worktree spawn

- Native Codex spawn resolves the packet child's existing `of worktree` record and emits `-C <worktree>`, `--add-dir <field-home>`, and `--add-dir <git-common-dir>`. The exact Git common directory keeps linked-worktree fetch/merge metadata writable. Invalid records refuse before launch; no record keeps prior argv. Proof: `CodexRecordedWorktree` / `SkillCodexWorktreeSpawn`. No new worktree lifecycle, command, schema, process supervisor, or `of merge`.

## 0.7.89 — Prod§15 day-90 runbook path in `done_when` before close

- Before `of close` / `--done-when-closed`, production-mode / day-90 fields must name a repo-relative runbook path in `done_when` (`RunbookPath` on `DoneWhenLint.refuse_close`). Applies when SPEC / ORDER already name day-90 / Prod§15 / runbook. Toy fields stay. Theater placeholders stay `DoneWhenLint`. Not an on-call bot. No `of gate`. Proof: `RunbookPathGate` / `SkillProductionMode`. Not a new CLI. Not a new regime.

## 0.7.88 — `/version` or release header as VERIFIED_CONTRACT

- `/version` or a release header SPEC IDs are public-surface VERIFIED_CONTRACT (`ContractSurface`). Extract names `VERSION-`. `--surface internal` cannot hide them. Same close gate as `/health`. Not CloseEvidence SHA+rollback. Not a version server. No `of gate`. Proof: `ContractSurfaceGate` / `SkillContractSurface`. Not a new CLI. Not a new regime.

## 0.7.87 — quote checklist speak before claiming shipped

- Claiming shipped / closed / done requires quoting the `of close --checklist` `speak` line (`do not claim shipped unless contrast RESOLVED and residual empty`) in addition to the two proof rows. Reuses `CloseChecklist.speak_line`. Protocol, not a kernel chat parser. The evaluator `speak` row is a different line. Proof: `SkillAntiDoneTheater`. Not a new CLI. Not a new regime.

## 0.7.86 — Orca worker stop/release duty

- Interactive `worker-start` must pair `worker-stop` then `worker-release` after collect or abandon. Default is release. Retain only when debugging. `of worktree remove` if add was used. `of doctor` warns on leftover recorded of-worktrees (advisory; no Orca poll). C-045. Proof: `SkillOrcaWorkerTeardown` / `DoctorWorktreeLeftover`. Not a process supervisor. Not a new regime.

## 0.7.85 — fresh-context evaluator packet before close

- After a wave, the leader **must ask** consent to spawn a fresh-context review packet (`adversary` / `verifier`) before `of close`. Never silent. `EvaluatorPacket` reuses `WaveRoster` + existing roles. `of close --checklist` prints the row. Missing a review packet does not refuse close. C-080 stays Partial. No new CLI. Not `of merge`. Not a new regime.

## 0.7.84 — long-task efficiency mix (honest signals only)

- Mid-mission the leader proposes cheap/frontier rebalance AND harness mix from honest signals only (`EfficiencySignal`, residual quality, `of detect`, `AdapterBalance`). No published balance/session probe → **unknown**; never invent. `budget.tokens` stays reserved. Ask before any switch. Proof: `AdapterBalanceUnit` / `SkillEfficiencyMixPlaybook`. No new CLI. Not a new regime.

## 0.7.83 — multi-harness mix playbook

- SKILL / `/of` / appendix teach when to mix harnesses vs roles on one harness, with claude / codex / cursor / grok / agy examples. Mix asks consent, then `of doctor` + `of detect` (PATH≠auth), then `of pack` / `of spawn` / `of collect` / `of contrast` / `of close`. Reuses `SkillHarnessAsk` / `AdapterDetect`. Captions-only mix pages fail `SkillHarnessMix`. No new CLI. Not a new regime.

## 0.7.82 — living map checklist → of contrast / close / residual

- Production checklist language maps to the existing verbs: Prod§7 → `of contrast` VERIFIED_CONTRACT; Prod§11 → residual `CloseEvidence`; ship → `of close --checklist`. Not a second checklist. Proof: `LivingMapGate` / `SkillLivingMap`. Not a new CLI. Not a new regime.

## 0.7.81 — close evidence requires artifact SHA + rollback

- `status=done` residual close evidence must name `artifact_sha` (sha256 of `result_ref` bytes) and `rollback:` a command (`CloseEvidence`). Captions and mismatched hashes cannot collect. Threshold/blocked skip. No new schema key. Not a second close doctrine. Proof: `CloseEvidenceGate` / `SkillCloseEvidence`. Not a new CLI. Not a new regime.
- Implementer / `--owns-path` `status=done` with zero writes under owns-path or the recorded worktree since spawn cannot collect (`OwnedWrite`). Explorer / adversary / verifier without `--owns-path` skip. Artifact mtime, not status prose. No `of prove`. Proof: `OwnedWriteGate` / `SkillOwnedWrite`. `#251`. Not a new CLI. Not a new regime.

## 0.7.80 — timeout / idempotency / health as VERIFIED_CONTRACT

- Timeout, idempotency, and health SPEC IDs are public-surface VERIFIED_CONTRACT (`ContractSurface`). Extract names `TIMEOUT-` / `HEALTH-`. `--surface internal` cannot hide them. Idempotency stays PAIR. Not a health monitor. Not a timeout supervisor. No `of gate`. Proof: `ContractSurfaceGate` / `SkillContractSurface`. Not a new CLI. Not a new regime.

## 0.7.79 — skill production mode + Gate A before features

- Appendix **Production mode** teaches production-mode invariants and Gate A before `--role implementer`. Reuses the core verb table, `of pack --owns-requirement`, `--tokens` refuse, reserved `RUNTIME_OWNERSHIP`, and [long-mission.md](long-mission.md). Consumer §20 / Apéndice A criteria, if present, are copied verbatim — never invent a **Sí**. No `of gate`. Proof: `SkillProductionMode`. Not a new CLI. Not a new regime.

## 0.7.78 — webhook replay + signature PAIR gate

- Webhook/HMAC/replay requirements are pair-shaped. `WebhookPair` verifies HMAC-SHA256 and rejects replay/stale/bad signatures. Contrast stays blocked until `of spec --verified-contract ID --both-sides`. Not a webhook server. Not integration replay. Proof: `WebhookPairContract` / `WebhookPairGate`. Not a new CLI. Not a new regime.

## 0.7.77 — learn length is advisory

- `of learn` over 400 chars still stores and prints an advisory note (`LearningLint`, same rule as `pack --slice`). Over 4 lines still refuse dumps (`learning.lines`). Note names `work/scratch/leader/<file>.md` plus a short pointer. Proof: `LearningLengthAdvisory`. Not a new CLI. Not a new regime.

## 0.7.76 — integrate --partial names in-flight siblings

- `of integrate --partial` keeps `hold` when landed residuals are complete and `skipped_in_flight` is nonempty. The reason names those siblings. `wave closed` is reserved for a complete-wave integrate. Reuses `decide_regime` + `skipped_in_flight`. Proof: `recovery/partial-integrate-in-flight` / `PartialIntegrateInFlightReason`. Not a new CLI. Not a new regime.

## 0.7.75 — factual conservative collect diagnostic

- `of collect` reports missing residuals as pending/unavailable with known adapter / trust / outcome and actual `denied_actions`. Conservative headless permissions are an adapter-tied possibility, not proof of universal inability; successful conservative scratch/residual delivery remains supported. Reuses spawn metadata through `CollectDiagnostic`. Proof: `CollectSurvivesMissingResiduals` / `AgyDeniedActionsSpawn` / `SkillCollectConservativeDiagnostic`. Not a new CLI. Not a new regime.

## 0.7.74 — doctor closed-field historical packs

- `of doctor` prints closed-sibling historical `order_rev` / `packed_age` with field id + wave as informational (not FAIL). Open-field stale/aged packs still FAIL. Do not rewrite a closed audit trail. Reuses `DoctorSkew` / `field_is_open`. Proof: `recovery/doctor-closed-historical` / `DoctorOnePassSkew`. Not a new CLI. Not a new regime.

## 0.7.73 — Codex residual schema usage.type

- Codex `--output-schema` points at `residual.codex.schema.json` with `usage.type` `["object","null"]` once. The strict oracle no longer appends a second null onto already-nullable optional fields (`CodexStrictSchema`). Proof: `ResidualSchemaContracts`. Not a dropped `--output-schema`. Not a new regime.

## 0.7.72 — issue --body-file names the scratch draft

- `of issue --body-file` keeps `_issue_scratch_rel_ok` (`.orderfield/work/scratch/<child_id>/ISSUE.md` or `issues/<slug>.md`, including `leader`). Refuse names that tree and `got:`. SKILL / `/of` / appendix teach the leader HITL draft. Proof: `IssueCli` / `SkillIssueBodyFileLeader`. Not a second draft root. Not a new CLI. Not a new regime.

## 0.7.71 — grok streaming-json + spawn finalize

- Grok spawn argv adds documented `--output-format streaming-json` (`StreamJson.ARGV`). Residual extract reuses the claude/cursor stdout path, including on timeout. Timeout uses daemon reader threads and a bound join so a leaked grandchild cannot leave started-only spawn metadata. `outcome` + `exit` + `ended_at` land on exit, timeout, and missing binary. `--json-schema` stays omitted. Proof: `GrokAdapterSpawn`. Not a new CLI. Not a new regime.

## 0.7.70 — packed-only is not ALIVE

- `of status` / `of resume` derive `spawned` and ALIVE/QUIET/STALE from spawn metadata (or the same scratch evidence `of pulse` uses). A packed child with no spawn record reads `PACKED` / `spawned 0`, and `next` is `SPAWN` (`of spawn` / `of handoff`) — not HOLD-as-if-running. `SpawnRecord` + `child_pulse_verdict`. Proof: `PackedOnlyNotAlive`. Not a new CLI. Not a new regime.

## 0.7.69 — Claude stream-json spawn --verbose

- Claude spawn argv adds `--verbose` whenever `-p` + `--output-format stream-json` (`StreamJson.ARGV`). Claude Code rejects that pair without it (exit 1, no residual). Cursor/codex unchanged. Not a new CLI. Not a new regime.

## 0.7.68 — mechanical anti-done-theater

- `of close --checklist` prints a reused `CloseChecklist.speak_line()` (`speak  do not claim shipped unless contrast RESOLVED and residual empty`). SKILL / `/of` / appendix teach: run `of contrast` + `--checklist` before claiming shipped; quote the two rows. Pair with 0.7.58 quote-PULSE. Not a Stop hook. Not a new CLI. Not a new regime.

## 0.7.67 — SKILL.md short core + appendix

- Hosts load `SKILL.md` only. The rest of the leader procedure is [references/skill-appendix.md](../references/skill-appendix.md). The core table still names every kernel verb, including the 0.7.66 adapter-resume gate. Agents load the appendix by verb. `/of` is a pointer + trigger (same 20KB cap), not a second contract. `AGENTS.md` is rules 0–10 + docs table. `SkillSurface` is the gate. Not a second skill. Not a new CLI. Not a new regime. #287.

## 0.7.66 — adapter resume only with residual session id

- `AdapterResume` emits documented `--resume ID` (claude/cursor) only when `residual.session_id` is already set. Cold residual is a fresh spawn. Never invent. Never `--continue`. Codex/agy/grok omit. Not `ORDER.origin.session_id`. Not a new CLI. Not a new regime.

## 0.7.65 — OF_TRUST plan maps native flags

- `OF_TRUST=plan` emits cursor `--mode plan`, agy `--mode plan`, grok `--sandbox read-only` via existing `_TRUST_FLAGS`. Cursor/OpenCode/Grok `auto-edit`/`auto` stay conservative. Claude `auto` stays `acceptEdits` (classifier auto is account/model gated). No invented flags. Not a new CLI. Not a new regime.

## 0.7.64 — agy --json-schema residual (Claude omit)

- agy spawn passes `--json-schema` to the same `residual.codex.schema.json` Codex already uses (`OutputSchema`). `StreamJson.residual` also reads `structured_output`. Claude omit: `--json-schema` is inline-only and would drop stream-json PULSE. Qwen omit: structured_output tool, not residual delivery. Codex `--output-schema` + `-o` intact. Not a supervisor. Not a new CLI. Not a new regime.

## 0.7.63 — agy denied_actions on conservative residual

- Conservative `agy` spawn copies nonempty harness `denied_actions` from the existing `--output-format json` envelope into optional `residual.denied_actions` (`AgyDeniedActions`). Missing/empty is omit — not approval. `yolo` does not copy. No bypass flags added. Not a supervisor. Not a new CLI. Not a new regime.

## 0.7.62 — stream-json / JSON streams feed PULSE

- Documented live streams only: claude/cursor `--output-format stream-json`, codex `--json`. `StreamJson` parses NDJSON into a ≤10-word milestone on the same `scratch/<id>/PULSE` (`PulseProgress.append`) and reuses stdout residual extract. agy/qwen/opencode keep their JSON blob. Not a supervisor. Not a new CLI. Not a new regime.

## 0.7.61 — living model catalog (intelligence × cost)

- In-repo advisory sheet: [docs/model-catalog.md](model-catalog.md) + [docs/model-catalog.json](model-catalog.json). Cite public price sheets or mark unknown. Smarter is not always costlier. The `/of` skill consults it before proposing cheap vs frontier or asking a mix. Consent still writes 0.7.47 `AdapterHints`. Not a router. Not `budget.tokens`. `ModelCatalogHonesty`. No new CLI. Not a new regime.

## 0.7.60 — quick detect present / missing / PATH≠auth

- After the 0.7.59 mix ask, `of detect` labels listed harnesses present vs missing and prints `honesty: PATH≠auth (Partial)`. Never `auth=ok`. `AdapterDetect` reuses `detect_adapters` / `pick_adapter`; doctor shares the labels. No new CLI. Not a login probe. Not a new regime.

## 0.7.59 — skill-first same-harness vs multi-harness ask

- The `/of` skill **must ask** same-harness categories vs multi-harness mix in chat before a multi-role pack. Human confirms. Then `of patch --harness` or `of detect`. Reuses existing detect / `--harness`. Never a silent mix. `SkillHarnessAsk`. No new CLI. Not a new regime.

## 0.7.58 — turn-end quote-PULSE leader duty

- While any residual is MISSING, `of status` / `of resume` print a reused `InFlightSignal.speak_line()` (`speak  quote a PULSE line above to the user; do not claim done while running`) after the existing `running` banner + `PulseProgress` lines, replacing the old manual `activity  of pulse` pointer. SKILL / alias teach the leader to quote live PULSE before ending a turn or claiming done — every in-flight turn, not only `next=HOLD`. Reuses 0.7.40 pulse machinery. `InFlightVisibility`. No new CLI / schema / event / daemon. Not a new regime.

## 0.7.57 — grok + agy consented --model passthrough

- `AdapterHints` pass set adds grok and agy. Named `--model NAME` before `-p`. No invented cheap/frontier aliases. Tier-only stays no-op. No consent → argv unchanged. `AdapterHintsCli`. No new CLI. Not a new regime.

## 0.7.56 — ResidualQuality structured evidence over 4000 chars

- Byte cap fires only when shape is ambiguous (no `TURN_RE`, and no counts/paths/shas). Line cap and transcript heuristic stay. Size-refuse names `scratch/<child>/notes.md` + re-spawn. `WaveReportQualityGate`. No new CLI. Not a new regime.

## 0.7.55 — residual optional document `v`

- Residual schema accepts optional top-level `v` (integer). Kernel `--json` reports already emit it; collect no longer INVALID those residuals. Kernel does not read residual `v`. Residuals without `v` stay valid. Codex derivative stays lockstep. `ResidualSchemaContracts`. No new CLI. Not a new regime.

## 0.7.54 — quoted skill YAML + Shared Gemini dest

- Skill `description` / `compatibility` are double-quoted so agy / npx skills discover the skill. `install.sh` adds Shared `~/.gemini/skills`. Global stays `~/.gemini/antigravity-cli/skills`. config is optional legacy. `SkillFrontmatterQuotedGate`. No new CLI. Not a new regime.

## 0.7.53 — skill-first cheap vs frontier propose

- The `/of` skill **must propose** a cheap vs frontier worker split in chat before a multi-role pack. Human confirms. Then `of patch --model-hints` / pack `--model-tier`. Reuses 0.7.47 `AdapterHints` + 0.7.48 `EfficiencySignal`. Never a silent switch. `SkillLeaderInitiative`. No new CLI. Not a new regime.

## 0.7.52 — README Mid-flight H2 before Install

- The Mid-flight plan-change section (three kinds of change + sibling fields) sits after the opening product block and before `## Install`. Own H2. Haken analogy stays below. `ReadmeProductSurface`. No new CLI. Not a new regime.

## 0.7.51 — README use-case opening

- README leads with typical problems → what Orderfield does. Haken analogy stays below (`references/principles.md`). `ReadmeProductSurface`. No new CLI. Not a new regime.

## 0.7.50 — claims honesty gate

- Published SKILL / `/of` / README cannot use marketing theater. Advertised claims-matrix truth score must match the table and stay ≤98%. `python3 docs/audit/check-claims.py` (`ClaimsHonesty`) is wired into `validate-skill.sh`. `ClaimsHonestyGate`. No new verb. Not a new regime.

## 0.7.49 — contrast --diff narrative

- `of contrast --diff` prints a human narrative from `ContrastReport` + `SpecDiff` (`of spec-diff`). RESOLVED is not CLOSED. ORDER omission can remain after the close gate. No theater. `recovery/contrast-diff-narrative`. No new verb. Not a new regime.

## 0.7.48 — efficiency signal + propose uptier/downtier

- Post-hoc score of landed residuals: quality × optional `residual.usage`. `of status` / `of resume` / `of doctor` may propose a model-tier ask. Never auto-switch. `budget.tokens` stays reserved. `EfficiencySignal` (removed in 0.9.12). Not a finops platform. Not a new regime.

## 0.7.47 — optional per-task model hints

- Consent writes `ORDER.adapter_hints` / `packet.adapter_hints`. Spawn passes `--model` for claude/codex/cursor when the packet names one. Claude cheap→haiku / frontier→opus. Orca task-create and the rest no-op. No silent switch. `AdapterHints`. Not a router. Not a new regime.

## 0.7.46 — daily ask-to-update when of is behind

- `UpdateAsk` on doctor/status/resume/pulse. Once per day. Consent, not silent. Yes runs `install.sh --global --from-release` (tag + SHA256SUMS). `UpdateAskDaily`. Not a daemon. Not a new regime.

## 0.7.45 — close-is-proof RFC invariants

- [docs/close-is-proof.md](close-is-proof.md) enumerates close-is-proof + residual empty. Residual empty is not the close. Cites existing evals. No new CLI. Not a supervisor. Not a new regime.

## 0.7.44 — harness matrix residual on deep-install dests

- Claude / Codex / Cursor `--dry-run` share one packet residual from skill dests under `~/.claude` / `~/.agents` / `~/.cursor`. Codex `--output-schema` still names `residual.codex.schema.json`. Grok stays on the checkout-relative loop. `recovery/multi-harness-residual` / `MultiHarnessResidual`. No new adapter. Not a new regime.

## 0.7.43 — mortal-install one-sitting demo

- `docs/demo/mortal-install.sh` reuses `install.sh` then `of doctor`. `--global` lands; `--root` is hermetic. Exit 0 only on `doctor        ok`. Names the disk contract. [docs/demo/mortal-install.md](demo/mortal-install.md). No new CLI. Not a supervisor. Not a new regime.

## 0.7.42 — multi-wave close checklist

- `of close --checklist` prints contrast + residual empty (`CloseChecklist`) and does not stamp. `of close` refuses while residual is MISSING as well as while contrast is OPEN. Reuses `ContrastReport` / `WaveRoster`. `recovery/multi-wave-close-checklist`. Not a supervisor. Not a new regime.

## 0.7.41 — cross-field open-pack roster

- `of fields` lists in-flight packs (residual MISSING) across open sibling homes. `of fields --json` is the dashboard object (`PackRoster`). Reuses `FieldRoster` / `DoctorSkew`. `of status --json` stays one field. `recovery/cross-field-pack-roster`. No new verb. Not a new regime.

## 0.7.40 — live PULSE progress under running

- Children append milestone lines to `scratch/<id>/PULSE`. `of status` / `of resume` / `of pulse` print the last 1–3 under `running` (`PulseProgress`). Missing file stays `running`. `--json` `in_flight_detail[].progress`. Leader quotes one line each HOLD+in-flight turn. `recovery/in-flight-visibility`. No daemon. Not a new regime.

## 0.7.39 — doctor skill SKEW advisory + residual awaiting + first-home

- `of doctor` FAIL / exit 2 is field/kernel. Skill VERSION SKEW alone is WARN / exit 0 (`bash install.sh --global`). Pack/handoff name residual dest as awaiting/MISSING. `of fields` labels the first-home row `first`. `recovery/doctor-advisory-ux`. No new CLI. Not a new regime.

## 0.7.38 — pack --out physical nested path

- `of pack --out` accepts the physical `.orderfield/fields/<id>/waves/…` path the kernel prints, as well as the logical `.orderfield/waves/…` contract path. Compare after `physical_field_rel`. `PackOutPhysicalNested`. No new CLI. Not a new regime.

## 0.7.37 — adversarial dual-truth corpus

- `recovery/adversarial-dual-truth` reuses the contract-close fixture: child-forged close cannot write `CLOSE.json`; `--tokens` dies; unpack of a reporter is refused. `AdversarialDualTruthCorpus`. No new CLI. Not a new regime.

## 0.7.36 — long-mission operator walk

- [docs/long-mission.md](long-mission.md) walks epic → waves → mid-flight amend → close is proof using existing verbs. Theater stays on the 0.7.35 addendum. No new CLI. Not a supervisor. Not a new regime.

## 0.7.35 — long-task residual-theater addendum

- Threat model names residual theater on multi-wave missions: slice `done` is not SPEC closed; dump/slogan cannot collect; field residual is `escalate_up`; mid-flight amend lands on later packets; close is contrast RESOLVED + `CLOSE.json`. Extends [external-brief.md](external-brief.md#long-task-residual-theater). No new schema. Not a supervisor. Not a new regime.

## 0.7.34 — pack --explain

- `of pack --explain` dry-runs `SliceLint` and prints why a slice is oversized without writing. Whole-phase still dies. Length ≥800 stays advisory. `recovery/packet-sizing-explain` / `SliceLintExplain`. No new schema. Not a new regime.

## 0.7.33 — live in-flight visibility

- `of status` / `of resume` / `of pulse` print `running` while residual is MISSING (`InFlightSignal`). Human status adds per-child pulse + `next`. `--json` carries `in_flight_detail` + `next`. `recovery/in-flight-visibility`. Not a daemon. Not a new regime.

## 0.7.32 — closed-field archive

- `of gc --archive-field <id>` moves a closed sibling to `.orderfield/archive/<id>/` and keeps `CLOSE.json` / SPEC / REQUIREMENTS. `--drop-field` dies while `CLOSE.json` exists unless `--force --reason`. `recovery/closed-field-archive` / `ClosedFieldArchive`. Not a new verb. Not a new regime.

## 0.7.31 — mid-epic handoff packet

- `of handoff` without `--packet` is the mid-epic field packet (`HandoffReport`): next, in-flight packet paths, pulse. `--json` is the machine object. Does not unpack. Child `--packet` stays. `recovery/mid-epic-handoff`. Not a new regime.

## 0.7.30 — nested field lifecycle

- `of new --parent` stamps optional `ORDER.parent` on a new sibling home (phase of the bound epic). `of close` returns `.orderfield/ACTIVE` to that parent. Status / resume / fields print `parent`. Homes stay flat. Not `of merge`. `recovery/nested-field-lifecycle` / `NestedField`. Not a new regime.

## 0.7.29 — multi-wave residual-loop evals

- Residual loop across three waves: pack → structured residual → collect → integrate → next-wave. Mid-flight `of spec --amend` + `of patch` after wave 1 lands on later packets; the wave-1 packet is not rewritten. Wave 3 stays in-flight. `recovery/multi-wave-residual`. Not a new regime.

## 0.7.28 — status JSON dashboard path

- `of status --json` prints one live-wave JSON object from the same `StatusReport` document the human screen reads. `--json` `status` event carries the same facts. `recovery/status-json` / `StatusReportJson`. No `STATUS.json`. Not a new regime.

## 0.7.27 — root stub refuse/migrate

- Leftover `.orderfield/ORDER.json` next to `fields/<id>/` is not a live field. `--field` of a different-id stub dies. `of migrate` archives to `ORDER.json.stub`. `recovery/root-stub-ambiguous`. Not a new ORDER kind. Not a new regime.

## 0.7.26 — orphan packed cleanup

- `of retain` / `of gc` classify leftover packed children (`OrphanPacked`) and unlink them only on explicit `of gc`, with `gc-stamp.json` `orphans[]` plus the `orphan packed` needle. Resume auto-gc skips packets. `recovery/orphan-packed-cleanup`. Not a daemon. Not a new regime.

## 0.7.25 — doctor one-pass skew

- `of doctor` names skill VERSION skew, ACTIVE pointer/stub skew, and stale packs in one pass. Reuses `SkillVersionSkew` / `ActiveField` / `PackedAge`. `recovery/doctor-one-pass-skew`. No new schema. Not a new regime.

## 0.7.24 — wave list/show

- `of wave list` / `of wave show [N]` mark the live `state.wave` on a multi-wave mission. Read-path over existing wave dirs. `recovery/wave-list-show`. No second ledger. Not a new regime.

## 0.7.23 — contrast report renderer

- `of contrast` prints a human one-pager and one machine JSON object from the same `ContrastReport` document. `--json` `contrast` event carries the same rows / gate / blocking. `recovery/contrast-close-contract` / `ContrastReportRenderer`. No new verb. Not a new regime.

## 0.7.22 — in-flight packed-age watchdog

- `of status` / `of resume` print `packed_age` when an in-flight child's `packed_at` is older than seven days (same window as abandoned). Read-path only. `recovery/packed-age-watchdog`. Not a daemon. Not a new regime.

## 0.7.21 — generic done_when lint stronger

- Punctuation and empty-close platitudes die at init/patch/`done_when+`. Empty or theater active sets cannot stamp `done_when_closed`. Contrast-bound default still closes. `recovery/done-when-lint`. Not a new schema. Not a new regime.

## 0.7.20 — resume after process death

- `of resume` reconstructs the live wave from `state.wave` + packets/residuals after the spawn host is gone. Started-only spawn metadata, a dead pid leftover, and an incomplete WAL generation do not hide the packed child. `of init` without `--force` dies. `recovery/process-death-resume`. Not a daemon. Not a new regime.

## 0.7.19 — threshold stop-spawn loop

- Field threshold residual (`mission` / `phase` / `constraints` / `done_when` / `workspace`) forbids pack/spawn until leader `of patch` + guarded `of next-wave`. Next packet carries the patched field; previous-wave packets are not rewritten. `recovery/threshold-stop-spawn`. Not a new schema. Not a new regime.

## 0.7.18 — packet sizing lint

- Whole-phase pack slogans die (`SliceLint` / `slice.phase`) with a split/constraints fix path. Length ≥800 stays advisory and names `of unpack`. `recovery/packet-sizing-lint`. Not a new schema. Not a new regime.

## 0.7.17 — wave-report quality gate

- Collect/integrate refuse chat-dump residuals (`ResidualQuality` on `validate_residual`). Wave report stays the structured reduction. `recovery/wave-report-quality-gate`. Not a new schema. Not a new regime.

## 0.7.16 — mid-flight amend evals

- Mid-flight `of spec --amend` + `of patch` across waves. The next packet carries the dated amendment (`spec_hash` / `spec_ref`) and the patched constraint. Wave-1 packet is not rewritten. `recovery/midflight-amend`. Not a new regime.

## 0.7.15 — budget.seconds honesty

- Packet `budget.seconds` is the spawn wall-clock. `of spawn --timeout` must match or be omitted. A long pack is not silently capped at 900. Timeout and mismatch name `of unpack` then `of pack --seconds N`. Not a token ceiling. `recovery/budget-seconds-honesty`. Not a new regime.

## 0.7.14 — checkpoint handoff stay-on-run

- `of resume` computes pulse verdicts for in-flight children. When all are STALE, `next` says HANDOFF instead of HOLD. Checkpoint captures pulse verdicts. `recovery/checkpoint-handoff-stay-on-run`. Not a daemon. Not a new regime.

## 0.7.13 — sibling-field roster UX

- `of fields` / PICK roster mark ACTIVE, count open/closed, and print epic vs patch `choose`. Packed-age and `--open` / `--all` / `--cursor` for many homes. No new ORDER kind. Not a new regime.

## 0.7.12 — durable multi-day resume

- `of resume` reconstructs the live wave from `state.wave` + packets/residuals. Stale `session.json` does not win. A unique open field auto-continues when `OF_SESSION_ID` differs from origin. `of init` without `--force` dies. `recovery/multi-day-resume`. Not a daemon. Not a new regime.

## 0.7.11 — deep-install Codex schema argv

- `ArgvRedact` keeps `--output-schema` / path basenames so a deep skill root still names `residual.codex.schema.json`. Secrets stay redacted. Not a new regime.

## 0.7.10 — close/nested honesty + doctor skill VERSION skew

- Guides for dual-truth close and nested fields. `of doctor` reports skill VERSION skew on existing HOME dests; missing dests are silent. Not a new regime.

## 0.7.9 — corpus recovery / stale-field / multi-harness residual

- Empty waves + age print `abandoned` on status/resume. Skip-explore without `--force` dies; a forced skip is visible. Verify→build adversary residual is `escalate_up`. Claude/Grok/Codex share one residual contract. Close honesty evals from 0.7.7 stay. Not a new regime.

## 0.7.8 — docs voice on the published line

- Packaging identity only. The #63 public voice is now the published line. Same 0.6 / 0.7.7 protocol. Not a new regime.

## 0.7.7 — atomic close / ACTIVE / done_when lint

- Close is one fact on disk. Status names the live field. Done-when has to be checkable. Not a new regime.

## 0.7.6 — threat-model honesty + pack exclusivity evals

- External brief names child-cannot vs kernel-does-not-stop. `recovery/pack-exclusivity-refused` fails if exclusive owners regress. Not a new regime.

## 0.7.5 — invariant evals + external brief (Grok Bot contrast written)

- Recovery fixtures prove silent mission rewrite dies and a public-surface slogan/internal/child stamp cannot close. Not a new regime.
- Written Grok Bot contrast (below) plus [external-brief.md](external-brief.md). Stay-on-the-run + that contrast. Not a bot org.

## 0.7.4 — GitHub issues #54–#57 (pack continuation / integrate JSON stdout / spec hyphen message / skip-warn throttle)

- Continue an existing child without a new `--owns-requirement` while other IDs stay unowned. Successful `integrate` stdout is JSON. `PREFIX-001` refusal names the no-hyphen prefix rule. Skipped-learnings warning once per unchanged skipped set. Not a new regime.

## 0.7.3 — Saturation control (walk every home / 7-day safe TTL / HITL audit)

- `of gc` walks sibling field homes. Non-risky ephemeral is 7 days; closed fields dump it immediately. Tree budget prints `audit`; `--keep-field` / `--drop-field` are HITL (no stdin prompt, no auto-drop of open ORDERs). `gc` is locked. Resume opportunistic safe dump is not a daemon. Next path: Grok Bot contrast (below) remains later. Not a new regime.

## 0.7.2 — Vibe-Proof v0.9.5 P1 (WAL writer / sibling residual / 0.7.2 identity)

- Writer rematerialize of CURRENT before inherit. `packet_residual_file` sole residual resolver including unpack/stale. Issue title/search bound. Full-runtime unused-import checker. Not a new regime.

## 0.7.1 — Vibe-Proof Deep P1/P2 (LEARN-002 / ISSUE / WAL-002 / JSON / SCOPE)

- Spawn pid/starttime registry plus unauthenticated provenance. `of issue` uses the same child detection and a bounded scratch body. CURRENT generation is the sole read after flip. JSON stderr is all events. Out-of-scope auditor items are recorded so they are not re-scored. Not a new regime.

## 0.7.0 — Vibe-Proof Deep P1 (LEARN / WAL / COST / INSTALL)

- Ancestor exec-env refuse for `of learn --protocol`/`--promote`. CURRENT-only WAL read view. Spawn cost disclaimer. Tag-pinned SHA-256 installer. Review-requirement config stays; independent review in merge history still unproven. Not a new regime.

## 0.6.9 — HITL `of issue` + sibling recovery + stay-on-run

- Public `of issue` always targets `pedroknigge/orderfield`; HITL then submit; children cannot submit. Sibling leftover `ORDER.json` no longer blocks `of new`. Canonical `--packet` resolves on sibling fields. Pulse `STALE` continues the same packet. Grok Bot contrast is docs, not a bot org. Not a new regime.

## 0.6.8 — P1 close + theater cut

- `OF_CHILD` closes the protocol-learning forge; field WAL (stage+MANIFEST+publish); pack tokens are 0 / `--tokens N>0` dies. `main` requires one approving review plus the five checks.
- Collect/integrate print owned-but-unverified (never auto-stamp). Constraint whitespace dedupe. PHASE.md splits mission vs phase. `--backlog-undone`. Compact render ORDER view. `of spec --add` writes the ID into SPEC.md. SLAVE comments are not the field diary. Not a new regime.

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

## 0.6.7 — vibe-proof hardening

- `OF_TRUST` is authoritative for every adapter (`conservative` default; only `yolo` emits bypass flags). Spawn env is an allowlist (`OF_SPAWN_ENV`); children get no stdin and their own process group.
- `spec` and `checkpoint` join `MUTATING_COMMANDS`. Learnings carry provenance; bare `of learn` is field-local; `--protocol` is explicit.
- Error boundary: one-line `of: error: <kind>: <message>` (exit 1); `--json` `error` event; `OF_DEBUG=1` for tracebacks; Ctrl-C 130.
- Python 3.11 floor on every surface. CI pins Actions SHAs. README quickstart is a CI fixture. Not a new regime.

## 0.6.6 — sibling fields

- Several fields in one working tree: `of new`, `of fields`, `--field` / `OF_FIELD`.
- Resume roster (exit 2) when several open fields do not match this session. Foreign origin gate on `auto_continue`. `pulse` / `status` use the same roster.
- Cross-field in-flight `--owns-path` overlap dies at pack. Not a product-file locker. Not a TTY prompt. Not a new regime.
- First `of init` stays legacy `.orderfield/ORDER.json`. First `of new` promotes it under `fields/<id>/`.

## 0.6.5 — origin provenance

- Optional `ORDER.origin` `{harness, session_id?, recorded_at}` on the contract. Pointer, not transcript, not spawn pin, not `session.json`.
- `of init --origin` / `--session-id`, `OF_ORIGIN` / `OF_SESSION_ID`, `of patch --origin` (`-` clears). `of resume` / `of status` print one line when present.
- `pick_adapter` ignores origin. Kernel does not fetch harness sessions. Not a new regime.

## 0.6.4 — protocol learnings

- `of learn` (default `--protocol`) writes durable Orderfield lessons to the user cache; `--field` binds to this ORDER. `--list` / `--forget`.
- `of gc` keeps protocol; drops inapplicable field lessons. Child prompts get at most 8 protocol lines; not SPEC. Not a new regime.

## 0.6.2 — CLI command groups (form)

- `scripts/of/cli.py` → package `scripts/of/cli/` (`init_cmd`, `ops`, `wave`, `field_cmd`, `spec_cmd`). Parser + dispatch stay in `cli/__init__.py`.
- Public `of` / `scripts/of.py` / `import of` unchanged. Not a new regime.

## 0.6.1 — deictic go-ahead ingest (patch)

- Leader protocol: a `dale` / `do it` / `as discussed` is not SPEC. Expand the prior request into `--source`, or `of resume` → `next` on an open field.
- Kernel advisory on `init --source` / `spec --amend` / `--revise` when the text looks like a go-ahead; SPEC is still written.
- Not a new regime.

## 0.6.0 — form split (not a new regime)

- Kernel internals: `scripts/of/{field,spec,pack,regime,cli}.py`; public `of` / `scripts/of.py` unchanged vs 0.5.7.
- Positioning: README Compared-to, glossary, C4/mermaid, 90s demo (`docs/demo/README.md`).
- `install.sh` without `/dev/fd` process-substitution; `test_kernel.py` split by invariant class.
- Protocol unchanged. `scale_up` / `scale_across` / `budget.tokens` / `local_budget_pct` / inherited depth stay reserved. Test C is not kernel CI.

## 0.5.7 — eval CI + contrast recovery + Test C doc

- CI: `of eval --strict --kernel` after unittest (all matrix jobs).
- Recovery eval: `recovery/contrast-close-internal` (contrast → close gate).
- Optional harness QA: [recovery-test-c-harness-kill.md](audit/recovery-test-c-harness-kill.md) (real process kill; not kernel CI).

## 0.5.6 — Eve-inspired ops (evals, parked agents, discovery)

- `of eval` recovery fixtures (Quarry + Beacon) runnable in CI with `--strict`.
- `of resume` parked-agent listing (`parked_reason`, `agents_note`).
- Agent discovery index: [docs/agent-discovery.md](agent-discovery.md).
- Context control + events vocabulary docs.

## 0.5.0 — operational contract

### Harness and trust

- Qwen Code adapter: detect any Qwen CLI, use Qwen-owned headless argv, deliver a schema-valid residual, and default to safe non-escalated trust. Local/Ollama is a supported path, not a hardcoded default. Qwen support does not inherit another adapter's flags or approval model.
- Explicit trust profiles for adapter execution, with conservative defaults and a visible `OF_TRUST` override. Kernel verifies PATH/argv/residual; the harness promises approval, auth, and readiness.
- `of doctor` for local prerequisites, adapter command availability/version, writable field paths, schema availability, lock capability, and skill VERSION skew on existing HOME dests. PATH presence remains distinct from authentication/readiness. Missing dests are silent.

### Compatibility and recovery

- `of migrate` versioned rewrites for pre-0.4.2 packet/report/state artifacts. Recovery compatibility is explicit, versioned, and removable only with a documented migration path (`of migrate --list`).
- Optional `of worktree` helper for same-repo child isolation. It is opt-in and is not a process manager.
- Audit and log safety: redact secrets and approval material from argv previews/logs. `of retain` / `of gc` keep useful residuals and applicable learnings, drop inapplicable learnings, and dump garbage/logs/history older than 30 days, without copying private transcripts into the field.
- Terminology: protocol keys `workspace.writable_by_slaves` and `.orderfield/SLAVE.md` stay frozen. `of migrate` maps writable aliases onto the protocol key. Haken "slaved mode" remains contract language.
- Stale-wave recovery: a fully stale wave after a leader patch is recoverable with `of next-wave` without hand-editing ORDER; a complete stale wave may also collect/integrate.

### Runtime ownership decision

**Decision: reserve, do not implement.** Encoded as `RUNTIME_OWNERSHIP` / `RESERVED_REGIMES` in `scripts/of/regime.py`. `scale_up`, `scale_across`, `budget.tokens`, `local_budget_pct`, and inherited depth stay in schema for compatibility and are never used as accounting. `decide_regime` remaps a reserved regime to `hold`. Do not infer accounting from child-authored claims.

- Managed parallel lifecycle, process IDs, cancellation, and child supervision remain out of scope; adopting them would expand Orderfield beyond a contract kernel.

## Not in 0.5.4

No process supervisor, real token/depth accounting, or automatic `scale_up` ships in 0.5.4. Those surfaces stay reserved.

### Recovery validation (0.5.4 line — complete)

| Test | Kernel | Verdict | Report |
|------|--------|---------|--------|
| A — dirty wave (Quarry) | 0.5.3 | RECOVERY WITH MINOR FRICTION | [recovery-test-a-quarry.md](audit/recovery-test-a-quarry.md) |
| B — leader amnesia sim (Beacon) | 0.5.4 | RECOVERY CLEAN | [recovery-test-b-beacon.md](audit/recovery-test-b-beacon.md) |

Test A showed packets/residuals/disk beat stale session and chat memory. Test B showed the 0.5.4 recovery brief is sufficient for an amnesiac leader (simulated; same agent process).
