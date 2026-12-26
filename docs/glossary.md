# Glossary

Every contract word is a disk path or an `of` verb. If a word cannot be typed, it is not in this list.

SPEC, ORDER, packet, residual, regime, contrast. A slice cuts work from SPEC + ORDER. It does not replace the brief.

Product surface: [README Compared-to](../README.md#compared-to) (planning-with-files is same category, different product). Leader procedure: [SKILL.md](../SKILL.md). Invariants: [references/principles.md](../references/principles.md).

Writing rules: [docs/design/writing-standard.md](design/writing-standard.md).

## writing standard

ASD-STE100-aligned rules for internal docs and `of` human text. Rules, scope, and machine-contract exemptions: [docs/design/writing-standard.md](design/writing-standard.md). Approved terms and the avoid list are above. `scripts/check_writing.py` lints prose and human string literals; `scripts/validate-skill.sh` runs it. Proof: `tests/test_writing_standard.py`. No new verb or schema.

## Approved terms

| Term | Meaning | Do not use |
| --- | --- | --- |
| field | The `.orderfield/` state for one ORDER | project, session state |
| ORDER | Mission, phase, constraints, `done_when`, and workspace for one field | plan, ticket |
| SPEC | The lossless user brief plus amendments | prompt, request |
| packet | The bounded child assignment JSON | task, ticket |
| residual | The child close-out JSON | report, diary |
| slice | One cut of work from SPEC and ORDER | batch, task |
| wave | One parallel pack of children | round, batch |
| child | A packet-bound worker | slave, minion |
| leader | The agent that packs, collects, and integrates | boss, parent agent |
| sign of life | Output, a scratch write, or CPU use of a spawned child | heartbeat budget |
| hung | A live child with no sign of life for the hang window | unbounded, over budget |
| verb | One `of` subcommand | command group |
| gate | A check that can fail or block | guard rail |
| receipt | An archived evidence record with a hash | proof blob |
| contrast | The Intent vs Delivered review | audit report |
| regime | One closed menu value chosen at integrate | mode |
| scratch | The child work directory under `.orderfield/fields/<id>/work/scratch/` | temp dir |
| worktree | A git worktree recorded for a child | clone, checkout |

## Avoid list

Do not use these terms in English prose or `of` human text. State the fact or the action.

| Term | Reason | Use instead |
| --- | --- | --- |
| mission complete | theater | Name the closed requirement and its proof |
| all delivered | theater | Name the delivered path or test |
| ready to ship | theater | State the passing gate |
| 100% honest | theater | Cite the claims score and matrix |
| 100% of claims | theater | Cite the claims score and matrix |
| all claims verified | theater | Cite the claims score and matrix |
| fully delivered | theater | List the paths and tests |
| production ready | theater | Cite the gate results |
| all features delivered | theater | Cite the feature map and tests |
| 100% coverage | theater | State the measured count |
| world-class | theater | State a measured fact |
| best-in-class | theater | State a measured fact |
| cutting-edge | theater | State a measured fact |
| state-of-the-art | theater | State a measured fact |
| revolutionary | theater | State a measured fact |
| game-changing | theater | State a measured fact |
| robust | vague | State the failure mode and the guard |
| seamless | vague | State the behavior |
| powerful | vague | State the capability |
| comprehensive | vague | State the covered items |
| effortless | vague | State the steps |
| frictionless | vague | State the steps |
| simply | filler | Delete it or name the step |
| just | filler | Delete it or name the step |
| clearly | filler | Delete it or show the fact |
| obviously | filler | Delete it or show the fact |
| easily | vague | State the action or the cost |
| quickly | vague | State the time or the action |
| appropriately | vague | Name the condition |
| various | vague | Name the items or count |
| several | vague | Name the count |
| etc. | ambiguous | List the items or close the list |
| and/or | ambiguous | Use "and" or "or" |
| should | ambiguous requirement | Use "must" or "can" |
| ensure | vague | Say what the check does |
| utilize | wordy | Use "use" |
| leverage | vague | Use "use" |
| e.g. | Latin abbreviation | Use "for example" |
| i.e. | Latin abbreviation | Use "that is" |
| very | filler | Delete it or give a measure |
| really | filler | Delete it or give a measure |

## SPEC vs ORDER

**SPEC** (`.orderfield/SPEC.md`) is the lossless user brief: original request plus dated amendments. It is truth for CLI, schemas, types, exit codes, invariants, and deliverables. A deictic go-ahead (`dale` / `do it` / `as discussed`) is not a brief — expand the prior request, or steer an open field.

**ORDER** (`.orderfield/ORDER.json` or `.orderfield/fields/<id>/ORDER.json`) is the slow field the leader designs: mission, phase, constraints, `done_when`, workspace. ORDER may compress reasoning (chat, discarded alternatives, transcripts). It must not compress the contract. Packets are a cut of work from SPEC + ORDER together; a slice does not replace SPEC. Render/handoff compact the prompt's ORDER view; the canonical packet JSON on disk stays full.

## sibling field

A second (or Nth) ORDER in the same working tree. `of new` opens one without closing the others — that is an unrelated epic, not a patch of the bound field. `of new --parent` opens a nested phase of the bound epic (`ORDER.parent`); `of close` returns `.orderfield/ACTIVE` to that parent. Same product, new constraints / done-when / phase on **this** ORDER: `of patch`. Mid-flight extra ask on the same product: `of spec --amend`. Product files stay at the repo root; only contract artifacts are namespaced under `fields/<id>/`. `.orderfield/ACTIVE` names the field `of status` / `of resume` bind when `--field` / `OF_FIELD` / origin session do not. `of fields` marks that pointer with `*`, counts open/closed, and prints phase / wave / packed-age (`parent=` when set) plus a `packs` section of in-flight children across open homes (`of fields --json` / `PackRoster`). A leftover top-level ORDER stub is ignored for auto-bind when nested homes exist; `--field` of a different-id stub dies; `of migrate` archives it (`RootStub`). A closed sibling leaves the live roster via `of gc --archive-field` (`.orderfield/archive/<id>/` keeps `CLOSE.json` / SPEC / REQUIREMENTS). `--drop-field` dies while `CLOSE.json` exists unless `--force --reason`. `--field` of an archived id dies. `of resume` with multiple unmatched open fields and no ACTIVE prints a roster (`choose` + `PICK --field | of new`) and exits 2. Not a file locker: overlapping in-flight `--owns-path` across open siblings dies at pack. Not `of merge`. When to `of new` vs `--parent` vs patch, ACTIVE resolve, root-stub trap: [nested-fields.md](nested-fields.md). Proof: `recovery/nested-field-lifecycle`.

## spec_hash

SHA-256 of current SPEC bytes, stored on ORDER (`spec_ref` + `spec_hash`). `of close` and `of phase deliver` refuse a SPEC that no longer matches. Silent rewrite of the brief is a field error; new human requests go through `of spec --amend`.

## wave

One parallel pack of children under `.orderfield/waves/NNN/`. Live wave is `state.wave`. `of wave list` walks existing wave dirs plus the live number and marks live with `*`. `of wave show [N]` names packets, residuals, and whether that wave is live. Status and resume stay one-screen on the live wave. Not a second ledger and not process health (`of pulse`). Proof: `recovery/wave-list-show`.

## packet

The child's bounded assignment: one JSON object under `.orderfield/waves/NNN/packets/`. It names identity (`packet_id`, hash, ORDER id/rev, wave, child, role), the slice, exclusive owners (`--owns-requirement`, `--owns-path`), and where the residual must land. The packet is the intended context boundary. It is not a process, not a transcript, and not a replacement of SPEC. Mid-epic, `of handoff` without `--packet` prints a field packet (`HandoffReport`) that points at those child packets so a human or next harness can continue without unpacking. `--json` is the machine object. No on-disk `HANDOFF.json`.

## sources.md

**SourcesList.** One file, `docs/plans/<owner>/sources.md`, written on a large init before the first implementer pack. `<owner>` is a product slug, not a harness. Each row is a tool plus a path or command (`gh run`, logs, dogfood paths, `gh issue list`). The first pack is one `--role explorer` whose slice names that file; proposed packs land in `result_ref`. An explorer `proposed_patch` is `ignored_patch` and does not change ORDER. InitAskSkip Small skips the file. Not a SPEC section. Not a verb. Design: [design/sources-list.md](design/sources-list.md). Walk: [demo/sources-triage.md](demo/sources-triage.md).

## residual

The child's close-out: one JSON object (`status`, `result_ref`, `residual`, `metrics`), not a diary and not a transcript. Optional `session_id` is harness-reported provenance for adapter `--resume` (`AdapterResume`); omit when unknown; never invent. Residuals echo packet identity (`packet_id`, `packet_hash`, `order_id`, `order_rev`, `wave`, `child_id`, `role`). `status=done` names an existing project-relative `result_ref`. Done close evidence must name `artifact_sha:` (sha256 of those bytes) and `rollback:` a command (`CloseEvidence`); captions alone cannot collect. Implementer / `--owns-path` `status=done` also needs a write under those paths or the recorded worktree since spawn (`OwnedWrite`); zero owned files is `owned_write_missing`. Build/test output above the size floor may cite `evidence_receipt:` (`EvidenceReceipt`). The deterministic gate accepts or falls back to the archived original. A cited bad receipt cannot collect. Wave-end verifier prefers receipts + published artifacts over narrative. The leader consumes residuals, not child logs. Collect/integrate refuse a chat dump in `evidence` or `proposed_patch.notes` (`ResidualQuality`; `recovery/wave-report-quality-gate`). Structured evidence over 4000 chars is not a dump when it names counts, paths, or shas; the line cap and transcript heuristic stay. The wave report is the structured reduction. Slice `done` is not SPEC closed. Oversized residual speak (≥10KiB) is a handle (`ObservationPack`: path + size + head/tail excerpt); full bytes stay on disk. Do not strip `OF_EVIDENCE_RECEIPT`. Wave-end roles read paths, not pasted blobs. Proof: `recovery/observation-pack` / `recovery/evidence-receipt`. Long-task residual theater (dump, slogan, rewrite, amend amnesia) and the disk-contract defense: [external-brief.md#long-task-residual-theater](external-brief.md#long-task-residual-theater).

## token diet

The 0.13.0 output/read diet: mutating `of spec` (`--add`, `--from-file`, `--verified-contract`, `--verified-internal`, amend/revise) prints a compact rev + requirement-counts summary by default and `--verbose` restores rows; read-only `of spec` still lists rows. `of contrast --brief` and `of resume --brief` print compact gate/next output; defaults and `--json` are unchanged. The [leader card](../references/leader-card.md) (≤2 KB) + one verb file is the reading path; never re-read raw `ORDER.json/REQUIREMENTS.json`. A harness session cut (context ≥150 k, 2 compactions, or 10 M input tokens) runs `of handoff`; a fresh session runs `of resume`. `scripts/bench_token_diet.py` is the blind A/B bench and `scripts/session_budget.py` reads a Grok session (`usage.json` + `grok-session-tally`) for the cut verdict. Proof: `tests/test_token_diet.py`; `tests/test_leader_card.py`; `tests/test_token_tools.py`; `docs/plans/token-diet-1223/after.md`.

## regime

The closed menu `of integrate` may choose: `escalate_up | scale_out | human | hold | phase`. The kernel owns the menu; harnesses do not invent a new one. The reserved `scale_up` / `scale_across` enums were removed in 0.9.12 (W7b).

## escalate_up

The field is insufficient. A residual that names `mission` / `phase` / `constraints` / `done_when` / `workspace` selects this regime. Pack and spawn in that wave are forbidden until the leader patches ORDER and runs guarded `of next-wave`. A threshold residual does not mutate ORDER by itself. Replay counts the `escalate_up` regime on the wave report for that wave's requirements even when `reason` names a field residual rather than a requirement id. A patched empty unintegrated wave (zero packets) advances with `of next-wave`. A wave with packets still requires integrate (#476). Proof: `tests/test_replay_policy.py`; `tests/test_kernel_regime.py`; `tests/test_resume_next.py`.

## parked

In-flight: a packed child whose residual is missing, or whose current spawn is started-only (`SpawnRecord.unsettled`). A leftover residual from a prior collect refuse does not hide that re-spawn. Disk is the session. `of resume` lists parked children (`parked_reason`, scratch, owners, `agents_note`) and prints `next`. While a spawned residual is MISSING, `of status` / `of resume` / `of pulse` print `running` — harness chrome is not the field (`InFlightSignal`) — plus the last 1–3 `PULSE` milestone lines (`PulseProgress`). Packed-never-spawned (no spawn record / no live pid) prints `packed` / `not spawned` / `next SPAWN` — not `running` as if flying (`parked_reason=not_spawned`). `of spawn` may append harness stream-json / JSON events to that same file (`StreamJson`; claude/cursor/codex + grok `streaming-json` + opencode NDJSON `tool`/`cmd` milestones). In a nested field that is the active field's physical scratch `PULSE`. A missing `PULSE` on a spawned child stays `running`. Human `of pulse` prints `cpu=` on `no writes yet` when a live pid exists (`proc_pcpu`; hung 0% vs starting). `of status --json` includes `in_flight_detail` (pulse, residual MISSING, `progress`) and `next`. `of status` / `of resume` print `packed_age` when `packed_at` is older than seven days (same window as abandoned; not a daemon). `of status --json` is the same live snapshot as one JSON object (`StatusReport`). `of handoff` without `--packet` is the mid-epic field packet (`HandoffReport`) so a human or next harness can continue without unpacking. A packed child that is no longer live in-flight is an orphan: `of retain` / `of gc` name it (`OrphanPacked`); explicit `of gc` leaves `gc-stamp.json` `orphans[]`; resume auto-gc does not unlink packets. `of doctor` names that aged pack together with ACTIVE pointer/stub skew and skill VERSION skew. Authority is `state.wave` plus packets/residuals — stale `session.json` does not win. Nonempty scratch + missing residual means continue the same slice, do not restart, do not re-init. A later session of the unique open field auto-continues (`recovery/multi-day-resume`). After collect+integrate, idle + actionable `next` prints `DriveAfterIntegrate.speak` (report is not a stop; execute `next` this turn; ordinary next-wave is not a consent ask). A dead spawn host is the same disk (`recovery/process-death-resume`). Spawn metadata stores `pid`; `--force-spawn` refuses while that process is running; `of doctor` / `of status` name `stuck` (`hung` or `dead-without-metadata`). A live pid with old activity keeps pulse QUIET (`#245`). When no sign of life came for the hang window, HOLD names `of stop --child-id ID`, then `of spawn` of the same packet or another adapter (`LiveQuietStuck`; `#256`). Do not claim done. `of spawn` stops a hung child that it watches, and `of stop` ends one recorded child. A settled spawn stamped `quota_exhausted` stays in flight on that same packet: `of status` prints `outcome=quota_exhausted`, `next` is HOLD, and the target argv is empty (no automatic retry). The leader relaunches with `of spawn --packet` or switches harness. `integrate --partial` still skips that flying child. A live QUIET process stays in flight until it exits, `of spawn` stops it as `hung`, an explicit `--timeout` ends it, or the leader runs `of stop`.

## contrast

The close-the-loop review: Intent (SPEC) vs Delivered vs missing (`of contrast`). One document, two audiences: a human one-pager and machine JSON (`ContrastReport`). `--diff` is the prose form of those rows plus `spec-diff` flags (`ContrastDiff`; RESOLVED is not CLOSED). `--json` / `OF_JSON=1` repeats those facts on the `contrast` event. Verdicts: MISSING / DELIVERED / VERIFIED_INTERNAL / VERIFIED_CONTRACT / VERIFIED_SOURCE / PAIR / FAILED. Exit 2 is **CLOSE BLOCKED**. Slice `done` is not SPEC closed. Multi-wave close proof is `of close --checklist` (`CloseChecklist`: contrast + residual empty). `--checklist` prints `speak` (`do not claim shipped unless contrast RESOLVED and residual empty`) and an `evaluator` row. The evaluator row carries `EvaluatorPacket` and `ORDER.evaluator_consent` yes|no. A missing key is unset, not an ask. Stored yes packs and spawns both after each wave settle. Stored no skips review, then contrast → close. It is never silent at init and is not a close gate. Claiming shipped without those two disk facts or without quoting the printed `speak` line is theater. `of close` stamps only when contrast is RESOLVED **and** no packed child residual is MISSING; success writes `spec_closed`, `done_when_closed`, and `CLOSE.json` in one WAL generation. Flying is not closed. Generic done-when placeholders (`current phase criteria closed with evidence`, `done.`, `all done`) are refused at init/patch. Empty or theater active sets cannot stamp `done_when_closed`. Production-mode / day-90 fields must name a repo-relative runbook path in `done_when` before close (`RunbookPath`). When SPEC / constraints cite plan docs (`docs/plans/…`), `of doctor` / `of close --checklist` print `docs_sync stale|pending` if those files are older than last integrate (`PlanDocSync`; Mode A patch or Mode B `work/scratch/leader/DOCS_SYNC.md` + ask). Not a close gate. Not a CMS. Honesty templates (BLOCKED / RESOLVED / soft+reason) and the dual-truth failure: [close-honesty.md](close-honesty.md). RFC invariants: [close-is-proof.md](close-is-proof.md). Proof: `recovery/multi-wave-close-checklist` / `recovery/plan-doc-sync`.

## VERIFIED_CONTRACT vs VERIFIED_INTERNAL

**VERIFIED_INTERNAL** is an internal unit test or store. It is not the public contract.

**VERIFIED_CONTRACT** closes a public surface named in SPEC (CLI, HTTP, file format, exit code, timeout, idempotency, health, version). Pair-shaped requirements need both sides (`of spec --verified-contract ID --both-sides`). `CLI-` / `HTTP-` / timeout / idempotency / health / version IDs are contract (`ContractSurface`); `--surface internal` cannot hide them. `/version` or a release header is the same shape as `/health`. Idempotency stays PAIR. Webhook HMAC signature + replay is PAIR (`WebhookPair`: accept valid and reject replay/bad signature). A mis-declared default-contract ID that was never public is `of spec --surface internal ID` (`RequirementSurface`), not `--supersede`. `of close` stays blocked while a public-surface ID is only internally verified.

**VERIFIED_SOURCE** closes a factual claim whose text names a primary source (`primary source: <url-or-repo-path>`). One owning explorer or verifier cite is enough (`PrimarySource`). Adversary is not packed when every active ID is that shape. HEALTH / CLI / HTTP / timeout / version stay `ContractSurface` and still need an outside verifier. Not a code close.

## slaving (packet bound)

The child moves freely inside the packet. It does not redefine mission, phase, constraints, or done-when. If the packet is not enough: `status=threshold` plus evidence. Do not wander. The word is a contract bound, not a moral claim. Protocol keys `workspace.writable_by_slaves` and `.orderfield/SLAVE.md` stay frozen.

## protocol learning vs field learning

**Protocol** (`of learn --protocol`, or `of learn --promote <id>` from a field lesson): a durable lesson about running Orderfield (not the product). Lives in the user cache (`~/.cache/orderfield/learnings.json`, `OF_LEARNINGS`). Survives `of init --force` and `of gc`. Child prompts see none of them (render omits protocol learnings); resume and `--list` show up to 8. They are not SPEC. `--protocol` / `--promote` refuse when `OF_CHILD` is set. Length over 400 chars is advisory (still stored); over 4 lines still refuse dumps.

**Field** (`of learn TEXT`, the default): this ORDER only. Dropped when the mission or a closed phase no longer applies. A child may write a field note (`source=child`); it cannot stamp `source=leader` or promote itself. At wave-end / before `of close`, leftover field notes and reportable errors are a HITL ask (promote OF-runtime, write product findings, keep, or discard) — not auto-promote-all. Skill: appendix **Wave-end / pre-close surplus**.

## verb-split skill appendix

Hosts load the short `SKILL.md` core (≤19,000 B target, ≤20,000 B cap). The rest of the leader procedure is a router index (`references/skill-appendix.md`) plus one file per verb under `references/verbs/` (`resume`, `pack`, `spawn`, `collect`, `close`, `reference`). A verb reads the index and its one routed file; each load is ≤30KB (`SkillSurface.verb_errors`; before 0.11.0 the single appendix was 117,666 B). `evals/fixtures/skill-half-life.md` bounds the combined appendix surface; `LivingMap` and `SkillArtifactProve` scan the combined surface. Not a second contract and not a second skill. Proof: `tests/test_skill_half_life.py`; `python3 scripts/skill_surface.py`.

## transient read cache

One authenticated WAL snapshot (`CURRENT` + MANIFEST + verified bytes) cached for a single command invocation and invalidated on write/commit (0.11.0, SCL-001). `newest_mtime` uses filesystem stats without spawning `git ls-files`, and `packed_children`, verdicts, `load_packet`, and `require_packet_artifact_paths` read once per command. At 50 packed children `of resume` stays under 4 KB (`--json` keeps full detail). 1.13.2 extends that command-scoped cache to resolved paths, directory checks, JSON objects, `wal_drift`, manifest checks, and immutable verified blob hashes. A write clears mutable entries; verified blob hashes remain keyed by stat signature. Proof: `tests/test_hotpath_cuts.py::HotPathCutTests`; `tests/test_read_path_total.py`; `tests/test_field_wal.py`.

## scale gate

`python3 scripts/bench_of.py --scale-gate --json` (0.11.0, SCL-002): packs 50 children in a throwaway git field, times `of resume`, `of status`, `of doctor`, and `of pulse`, and exits 1 when a median exceeds 0.20 / 0.20 / 0.25 / 0.20 s. Stdlib only, outside the kernel; baseline and after numbers in `docs/plans/scale-100x/`. `--quick` uses 2 runs and still packs 50 children. Proof: `tests/test_bench_scale.py`.

## case-folded owns-path collision

On case-insensitive hosts (Darwin/Windows), `owns_paths_overlap` folds both spellings with `casefold()`. Thus `Src/a.py` and `src/a.py` collide fail-closed on pack (#459, SCL-008). `require_owns_paths` dedupes case-folded spellings, and `ScopeWrite._within` plus collect match owned and pinned-contract paths case-folded (0.11.1). Linux keeps lexical comparison throughout. Proof: `tests/test_kernel_pack.py::CaseFoldOwnsPathCollision`; `tests/test_reaudit_gaps.py::CaseFoldCollectMatching`; `docs/audit/invariants.md` law 8.

## dir_fd containment

POSIX writes under `.orderfield/` (`write_field_bytes`, `append_field_text`, `dump_bytes`) traverse with `dir_fd` + `O_NOFOLLOW` and temp+rename inside the pinned parent directory, so a symlink swap cannot redirect bytes outside (#460, SCL-009). 0.11.1 extends the pin to leader-key create (`create_private_nofollow`), synced `CURRENT`/`MANIFEST`/`MATERIALIZED` writes, WAL generation blobs, and hardlink reuse. Platforms without `dir_fd` keep the documented check-only fallback. Proof: `tests/test_hotpath_cuts.py::HotPathCutTests`; `tests/test_security_run1.py::NoFollowWrites`; `docs/audit/invariants.md` law 5.

## read-only dirty baseline

A read-only explorer residual collects when the worktree already held dirty tracked, untracked, or ignored generated paths at spawn baseline. Those bytes must not change during the run. Churn on any of them still fails `rule=ScopeWrite` (#464, 0.11.1). `of new` mid-flight keeps the finisher home and one residual. Proof: `tests/test_kernel_field.py::ReadOnlyExplorerDirtyBaseline`; `tests/test_kernel_new.py::NewMidFlightFinisher`.

## skill beats child

Same identity plus a procedure already on the agent = invoke the skill, do not spawn. A harness name alone is not a trigger. One ordinary subagent, or work a single skill can close, is theater for a field.

## review_attackers

Optional count on `ORDER.review_attackers` (`of patch --review-attackers`). How many cheap-tier `--role adversary` packets the wave-end review packs beside one `--role verifier` judge. Absent uses the band default: 2 on `1-4` or unset N≤4, else 3. Ceiling 3, so a `10-50` band cannot ask for 10. The judge classifies findings `act` / `consider` / `noted` / `dismissed` (CHILD.md). Only the verifier's `act` escalates. Attackers may spawn on a cheaper adapter (`of spawn --adapter`). Class: `ReviewAttackers`. Close projects the same buckets onto `CLOSE.json` `review` (`ReviewWitness`). `act`, `consider`, and unrecognized evidence are `open` and printed. `noted` is terminal. `dismissed` is terminal only when evidence cites a path, a test, or a SHA. Otherwise it prints as `open`. A review child with no open finding is a claim with its author, not proof. Collect writes `waves/NNN/review/<child>.json` once, naming the git head and tree and the sha256 of the `review_scope` cites. Those paths changing marks the witness stale. Open findings are not a close gate. A missing or stale witness refuses `of close` with exit 3. Not a new verb.

## agent_band

Once-per-field band on `ORDER.agent_band` (`1-4` / `5-10` / `10-50`) plus optional `multi_model`. Asked at init / first wave and stored (`of init` / `of patch --agent-band` / `--multi-model`). Do not re-ask each wave. Storing the band sets `caps.max_children` to 4, 10, or 50. Pack refuses above that cap. The band does not spawn the children. `of doctor` / init print `ram_total_gb` and a suggested band from stdlib host RAM (`HostRam`); the suggestion is not the cap until stored. Task + adapters are the model ceiling, not a second cap. Leader host RAM is not a cloud/remote worker. Children default medium effort. Class: `AgentBand` / `HostRam`. Large-band review scope is #282.

## adapter_hints

Optional consented model/tier preference on `ORDER.adapter_hints` (field or wave) and `packet.adapter_hints` (one child). The `/of` skill consults the [model catalog](model-catalog.md), then must propose a cheap vs frontier distribution in chat on a multi-role pack plan. The kernel writes only after consent (`of patch --model-hints field|wave|off` and `of pack --model-tier` / `--model`). `of spawn` may pass `--model` for claude / codex / cursor / grok / agy / opencode. Claude maps cheap→haiku and frontier→opus. Cursor has no cheap/frontier alias (catalog: no frontier row); a consented tier without `--model` refuses pack/spawn so Cursor cannot go QUIET with no log. Grok/agy/opencode pass a named model only (tier-only is no-op); for opencode propose subscription ids (`opencode-go/*`), never the free `opencode/*` rows. Orca `task-create`, qwen, and generic stay no-op. Absent unless the user opted in. Not a router, not a token budget, not a supervisor. Living sheet: [model-catalog](#model-catalog).

## model-catalog

Advisory living table of harness / model id / tier hint / public `$/unit` / notes / `last_checked`. Machine copy: [model-catalog.json](model-catalog.json). Cite public sheets or mark unknown. Smarter is not always costlier. Not IQ ranks. Not a token budget. Skill consults before propose/mix; kernel does not route spawn from it. Class: `ModelCatalog`. Live enrichment (`model_enrich`) infers family tokens (`sonnet`/`terra` mid, `neon`/`carbon`/`argon`/`orchestrator` frontier, `helium`/`hydrogen` cheap) and carries `tier_note`; `-fast`/`-ultrafast` variants are never promoted (they often consume about 2x tokens, so they stay cheap/unknown). `agy models` trailing effort suffixes parse into `efforts`/`default_effort`. `docs/model-catalog.json`/`.md` carry live 2026-12-22 rows (Claude 5.6, Codex 6.3, Grok 4.7) with sourced or unknown prices. Proof: `tests/test_model_discovery.py`; `tests/test_packaging.py::ModelCatalogHonesty`.

## Orchestrator / swarm (agy)

Antigravity Orchestrator (`gemini-pro-orchestrator*`) is user/harness-side: orderfield only passes it via consented named `--model NAME` (tier-only no-op) and never selects it silently. Antigravity `/swarm` is an upstream **preview** interactive feature (workers/reviewers/monitor, shared board). Orderfield does not pass swarm flags, launch, or supervise swarm workers. It starts one headless `-p` child per packet. Proof: `references/adapters.md`; `tests/test_model_discovery.py`.

## session_id (residual)

Optional residual key. Adapter resume/continue reads this only (`AdapterResume`). Missing or blank is a fresh spawn. Never invent. Never `--continue`. Not `ORDER.origin.session_id` (leader provenance) and not `session.json`. Codex `--output-schema` omits the key.

## denied_actions

Optional residual list of harness-reported refused tools. Conservative `agy` spawn copies nonempty `denied_actions` from the `--output-format json` envelope (`AgyDeniedActions`). Missing or empty is omit — not approval. `yolo` does not copy. Not a trust change. Host-hook `Write` names (`HostWriteDenial`) do not count as `metrics.tool_failures` for `escalate_up` — they are a host deny, not a slice failure.

**OutputSchema.** Spawn table for residual-schema flags. Codex `--output-schema` and agy `--json-schema` reuse `residual.codex.schema.json` (type unions unique; `usage` is `[object,null]`). Codex-null optionals are omit (`CodexNullOmit`). Invalid stdout extract names `$.path`. Claude omit: `--json-schema` is inline-only and would drop stream-json PULSE. Qwen omit: structured_output tool, not residual delivery. Not a second schema stack.

## HITL issue loop

Orderfield auto-reports defects in itself to `pedroknigge/orderfield` after HITL confirm via `of issue`. This is self-telemetry of the kernel/skill/CLI/docs/install — never consumer `origin`. Auto-report ONLY if Orderfield's: invalid schema / WAL incoherent / pack packet collect cannot accept / spawn metadata incoherent / contrast contradicts itself. Also: docs claim vs code / install/update pin failure / child-forge or lock invariant broken. Do NOT auto-report: child did not finish, SPEC incomplete, product tests red, slice disliked, consumer build error, “user is stuck.” Those stay on disk (residual → integrate). If unsure, draft + HITL, default to not posting. Confirm creates (TTY yes, or human `.orderfield/work/scratch/leader/HITL.md` yes then `of issue --confirm`). Bare `--confirm` on non-TTY/cloud is not HITL. `--dry-run` is not HITL. Refuse / edit-later / silence does not create. A child never posts: it writes `scratch/ISSUE.md` (or `issues/<slug>.md`) or runs `of issue --dry-run`, and names the draft in the residual. Search open issues first (`of issue --search [QUERY]`); empty or omitted lists all open; a query filters that list. Skip duplicates, secrets, transcripts, and field-internal residuals. One draft per distinct finding. Leader: [SKILL.md](../SKILL.md). Child: [CHILD.md](../CHILD.md).
