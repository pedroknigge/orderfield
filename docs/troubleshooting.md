# Troubleshooting

The field looks broken. The temptation is to rewrite `ORDER.json` by hand.

Recovery is an `of` command: stale packets, missing residuals, lock waits, SPEC, contrast. Never a silent edit.

A fully stale wave is `of next-wave`. Close stays contrast.

A cut, a resume, a different model — disk still reconstructs. The results do not have to change.

Stranger-facing recovery for common field failures. Kernel commands only — do not hand-edit `ORDER.json`.

## Stale packets

**Symptom:** `of pack` / `collect` / `integrate` dies with stale packet language; `of resume` may say `NEXT-WAVE` or `UNPACK --FORCE`.

**Meaning:** For a 0.4.2 packet, its registered wave or exact ORDER revision no longer matches the live field. Legacy packets use the pre-0.4.2 id/phase/mission check.

A **fully stale wave** (every packet stale vs live ORDER) is recoverable without hand-editing `ORDER.json`. When a child is still flying (no residual), `of resume` / `of status` print `UNPACK --FORCE` — spawn and `of handoff --packet` refuse the old `order_rev`. `of unpack --force --child-id <id>` releases that child (scratch is kept). `of next-wave` still skips occupied stale dirs and does **not** require a report first. If every stale packet already has a packet-bound residual **at the physical field-home path**, `of collect` / `of integrate` may still reduce that complete wave. `of spec --add` / `--amend` prints an advisory note that the rev bump stales N packet(s).

`of collect` / `of integrate` also find a leftover canonical write under `.orderfield/waves/…` via `packet_residual_file` (#48). `complete_stale_wave_recoverable` and `of unpack` use the same lookup: a valid residual at the leftover location counts for a complete stale wave, and `of unpack` refuses that child without `--force`. Incomplete leftover packets (no residual) still fail collect/integrate; use `of next-wave` or `of unpack`.

For an older packet without a `wave` field, collect looks for the spawn record in the selected wave. `of collect --wave N` selects wave N. With no override, collect uses the current wave.

**Recover:**

```bash
of resume
# flying + identity-stale (no residual):
of unpack --force --child-id <id>   # scratch kept; do not spawn
of next-wave   # skips dirs whose packets are stale; no hand-edit
# complete stale wave (residuals already on disk) can also:
of integrate --wave N
```

## Unsafe, unregistered, or tampered packet

**Symptom:** render/handoff/spawn/collect/integrate reports `unsafe --packet`, `unregistered packet location`, `packet_hash`, `noncanonical residual_path`, or `symlink component`.

**Meaning:** The artifact is not the canonical `.orderfield/waves/NNN/{packets,residuals}/<child>.json`, its content changed after pack, or some path component is a symlink. Absolute packet paths are intentionally rejected even when they point inside the project.

**Recover:** Do not copy or hand-edit packets. If the packet never produced a residual, release it with `of unpack --child-id <id>`, advance only when the wave guard permits it, then pack a fresh child. `of unpack` refuses a child that already reported, also at the leftover canonical path (`.orderfield/waves/NNN/residuals/<id>.json`). Do not use `--force` there: it discards the residual. Collect/integrate that leftover instead (#48). Remove path indirection outside Orderfield; kernel artifact directories must be real directories under the project.

## Residual identity or result reference rejected

**Symptom:** collect reports `must match canonical packet` or `done result_ref must be an existing path under the project`.

**Recover:** The child must echo `packet_id`, `packet_hash`, `order_id`, `order_rev`, `wave`, `child_id`, and `role` exactly from its live packet. A done child must write its result first and use a canonical project-relative `result_ref`; traversal, absolute paths, missing targets, and symlink escapes are rejected. Close evidence must name `artifact_sha:` (sha256 of the proof file) and `rollback:` a verb command (`CloseEvidence`); captions, a bare filename, and mismatched hashes die. Implementer / `--owns-path` must hash owned product or a published artifact, not scratch. Implementer / `--owns-path` `status=done` must also make a content change under those paths or the recorded worktree since spawn (`OwnedWrite`); mtime-only is not a write. Empty `--owns-path` without a worktree is `owned_write_missing`. Explorer / adversary / verifier without `--owns-path` may touch zero product files. A cited `evidence_receipt:` must pass the deterministic gate (`EvidenceReceipt`); tamper/hash/exit/quote fail is INVALID, not green. Fall back to the archived original. File reads/search do not use the reducer.

Start from the template pack wrote (`.orderfield/waves/NNN/prompts/<id>.RESIDUAL.template.json`, identity prefilled) and check with `of validate --packet <packet.json> <residual.json>` — it runs the exact collect gate.

## `next REPAIR` / residual INVALID (`ScopeWrite`, `ResidualPin missing`, receipts)

**Symptom:** resume prints `next REPAIR` (`reason invalid_residual`), or collect prints `INVALID … rule=ScopeWrite` / `ResidualPin missing` / a receipt error and writes `<residual>.invalid.txt`.

**Recover:** Do not collect again; the residual exists but fails the gate (truncated JSON, wrong identity, product writes outside `owns_paths`, a cited receipt with exit ≠ 0 or a missing citation). Re-run that child on the same packet — run the printed `targets[].argv` — and let it rewrite the residual; `of validate --packet` checks it before collect. A ScopeWrite line that says `nothing to revert` names a `.git/` path or a path that was already dirty at baseline: `of collect --revert-out-of-scope` prints the same skip and does not `git checkout` it; re-running the child keeps that baseline. `ResidualPin missing` means the spawn had no pin (typically a pre-0.9.0 in-flight spawn): re-run it.

## `next RESTORE` / `LIVE!=CURRENT`

**Symptom:** resume / status / doctor print `LIVE!=CURRENT <file>` and `next RESTORE`; writers refuse.

**Recover:** A live ORDER / SPEC / packet differs from the committed WAL generation (hand edit, sync tool, planted file). Leader: `of patch --from-current` restores live from CURRENT and keeps the live copy under `wal/orphans/` for inspection. If the edit was intended, make it again through `of patch` / `of spec`.

## `wal-broken` refusal

**Symptom:** `of: error: wal-broken: WAL refused: …` on a mutating verb (missing `wal/` at any ORDER rev, unreadable or zeroed `CURRENT.json`, torn CURRENT generation, rewritten head MANIFEST).

**Recover:** Nothing was deleted: inspect `wal/orphans/` and the live files. When live is what you want, the **leader** re-runs the command with `OF_WAL_ADOPT_LIVE=1` (adopts live as the new chain head; refused under `OF_CHILD`), or `of init --force`. A v0.8.34 field needs none of this — it is adopted automatically.

## Spawn refused: live claim or unwatched scratch

**Symptom:** `of spawn` dies with `has a live handoff claim` or `nonempty scratch, no residual, and no of spawn record`.

**Recover:** Another writer may hold the packet (an `of handoff` claim under `waves/NNN/claims/<id>.json`, or a native child writing scratch). Wait for its residual or the lease (a fresh `PULSE` line keeps it live). To take over deliberately: `of spawn --packet … --force-spawn --reason TEXT` (recorded as a `spawn_claim_override` warning).

## Missing residual / collect exit 2

**Symptom:** `of collect` prints `MISSING <child_id>` and exits 2.

**Recover:**

```bash
# child still working — wait, then collect again
# child abandoned — release budget:
of unpack --child-id <id>
# some residuals landed — reduce what you have:
of integrate --wave N --partial
```

The report stays `hold` with `partial:true` and `skipped_in_flight`. The reason says landed residuals are complete and names the flying siblings. `wave closed` is reserved for a complete-wave integrate.



## `spawn_blocked`

**Symptom:** pack/spawn refused after a field residual (`escalate_up`).

**Recover:**

```bash
of patch --constraints-add "…"   # or --mission / --done-when*
of next-wave
# emergency only:
of pack … --force-spawn
```

`--force-spawn` bypasses only the spawn lock. It does not bypass stale packet identity or phase/wave transition guards. After `escalate_up`, `of resume` / `of status` name one `of patch --<flag>` and `rev must exceed blocked_at_order_rev`, then `of next-wave`. That is not a stop. After the legal bump, printed `next` is `NEXT-WAVE`. Spawned children still flying: HOLD / collect then patch — do not `of patch` mid-flight (rewrite: `of unpack --force --child-id <id>` then `of patch`). Packed-only leftover may still patch. The rev gate stays. On a started-only spawn record it also refuses while the recorded pid is still running; dead or missing-and-not-found-live may override. `of spawn` stops its child as `hung` after `--hang-seconds` (default 30 minutes) with no sign of life. When resume or status prints HOLD for a live pid with no sign of life, run `of stop --child-id <id>`, then `of spawn` the same packet or switch the adapter. Do not claim done. `of doctor` names such an open spawn `stuck` (`hung`, or `dead-without-metadata` when its process is gone). Elapsed time against `budget.seconds` is never a reason.

## No adapter on PATH (`present: none`)

**Symptom:** `of detect` prints `present: none` and `next: HOLD`. Typical Cursor cloud / hosts with no harness CLI. A second `of pack` in the wave WARNs `spawn_adapter_missing`. Implicit `of spawn` (no `--adapter generic`) dies. It also dies with `no harness is named` when CLIs are on PATH but no adapter is named: use `of spawn --adapter <name>` or `of patch --harness <name>`. The old path was pack → silent generic `mode=handoff` → same-session implement — that looked like a spawned child wave.

**Meaning:** there is no headless child harness. Cloud OF without an adapter is **single-session only**. `of handoff --packet` is same-session or a native Agent primitive — not a spawned child and not multi-agent dogfood/proof. Related: packed-never-spawned pulse wording is `#274` (not this cut).

**Recover:**

```bash
of detect
# install a harness CLI, or:
export OF_AGENT='my-agent --headless'
of spawn --adapter generic --packet .orderfield/waves/NNN/packets/<id>.json
# or stay single-session: one pack + implement as leader; do not pack a second child
```

`--force-spawn` does not invent an adapter. Explicit `--adapter generic` without `OF_AGENT` stays the documented paste-handoff.

## Mid-flight `of patch` refused

**Symptom:** `of: error: patch_rev_stale_flying: … next: HOLD`

**Meaning:** a spawned child is still flying. Bumping `ORDER.rev` would PacketRevStale every packet (`#253`).

**Recover:** HOLD — continue existing packets. Put `--mission` / `--constraints-add` / `--constraints-rm` before the first pack of the wave. After HITL rewrite: `of unpack --force --child-id <id>` then `of patch`. After residuals land: `of patch` then `of next-wave`.

## Integration replay or changed inputs

**Symptom:** integrate says inputs changed after report creation.

**Meaning:** `report.json` exists, but the current packet/residual/options digest differs. A plain replay is intentionally accepted only when inputs are identical; that path also repairs state if the prior process stopped after writing the report.

**Recover:** Restore the canonical inputs if they were changed accidentally. If the change is intentional and reviewed, run `of integrate --wave N --recompute` (plus the same `--partial` / `--apply` choices). The replacement points to a content-addressed integration record and retains history. `of resume` / `of status` print `INTEGRATE --RECOMPUTE` (not `NEXT-WAVE`) when `report.json` exists but the covering digest drifted. Spawn finalization of `session_id` / `denied_actions` after integrate is not drift (`IntegrationDigest`). `done_when_closed` is part of that digest (#49): after `of patch --done-when-closed`, a plain replay is refused; `--recompute` selects `phase` instead of replaying hold.

## Phase or next-wave refused

The transition error names the missing proof: in-flight children, no integration report (when packets exist), changed integration digest (`of integrate --wave N --recompute`), unclosed phase, non-sequential target, wrong report regime, or no ORDER revision after escalation. An empty wave has nothing to integrate — `of phase <next>` after `--done-when-closed` does not need `--force`. Close that condition and retry. `phase --force --reason "…"` is the audited break-glass path for phase movement; `next-wave` has no force flag. `--force` to `deliver` still requires `of close` / coverage / matching `spec_hash`.

A successful `of phase` refreshes the just-integrated wave's covering digest (`PhaseDigest`) in the same transition. Do not `integrate --recompute` that completed wave before `of next-wave`. `--recompute` remains for real input changes (packets, residuals, or `of patch --done-when-closed` before the first `phase` report — #49).

## Pack `--owns-path` overlap

**Symptom:** pack dies with `owns_path … overlaps … in wave N` or `wave already has an implementer`.

**Meaning:** Two implementers in the same wave must have disjoint product paths. The first may omit `--owns-path` (pack WARNs `owns_path_empty`); a second must pass it. This is pack exclusivity, not a file lock.

**Recover:** Give disjoint `--owns-path` values, or `of unpack` the colliding child. Cross-wave reuse of a path is allowed and prints `consider continuing <child>`.

## Pack `--owns-path` incomplete vs `--slice`

**Symptom:** pack prints `of: note —` / `owns_path_incomplete` / `owns_path_empty`, or the child escalates / touches zero product files while the slice named tests or components.

**Meaning:** `--owns-path` is the write set. Slash-containing paths in `--slice` that sit outside that set are unowned. Implementer with empty `--owns-path` is the same footgun. Distinct from collect-time zero owned writes (`OwnedWrite` / #251 / #252). Parallel ark-check of sibling WIP is project-harness noise — not an OF cut.

**Recover:** `of unpack --child-id <id>` then `of pack --owns-path PATH` (repeatable) covering every path `--slice` names. The packet was still written.

## Implementer packet without `--verify-cmd`

**Symptom:** `of pack --role implementer` prints `of: note — implementer packet has no --verify-cmd; bind a deterministic command so collect can attest a receipt` (`--json` warning `kind=implementer_verify_cmd`).

**Meaning:** the packet was written, but `of collect` has no deterministic command to run for a receipt. `--verify-cmd` is optional; the note makes the gap visible. `--verify-req` binds the receipt to owned requirement IDs; it is never a PAIR.

**Recover:** re-pack or patch the packet with `--verify-cmd "pnpm agent:verify"` (or your repo entrypoint) and `--verify-req ID` when the packet owns a binding requirement. A `--verify-cmd` receipt is kernel-attested at collect; file reads and prose are not receipts.

## Missing `.orderfield/SLAVE.md`

**Symptom:** a child or a repo instruction tries `cat .orderfield/SLAVE.md` and the file does not exist.

**Meaning:** the field copy exists only inside an open field (`of init` / `of pack` / `of handoff` / `of spawn` sync it from `CHILD.md`); there is no ORDER, no copy. A recorded `of worktree` checkout also holds no `.orderfield/`; for a child with a recorded worktree, on every adapter, the prompt names each field file by its absolute path. Prompts for a child without a worktree keep the repo-relative path.

**Recover:** `of resume` first — with no ORDER, do not read `.orderfield/SLAVE.md` and do not invent the file. In a worktree, spawn through `of spawn` (or re-handoff from the field home) so the prompt names the readable contract path. Use the skill's `CHILD.md` only as the documented fallback when the field copy is missing.

## Session budget cut (harness hook → handoff)

**Symptom:** the session is near its context limit, compaction repeats, an autonomous Stop/goal check never turns green, or a CI event wakes a live session.

**Meaning:** Orderfield does not measure tokens, run harness hooks, route CI events, or supervise processes. The harness/repo hook owns the budget and the cut; the field on disk owns the continuation.

**Recover:** at the cut the leader runs `of handoff` (or a child writes its residual; nonempty scratch stays in flight) and the session stops. A fresh session runs `of resume` and executes the printed `next`. One task/issue per field or phase; new work uses `of new` (or `of new --parent`). CI events open a fresh field/phase after dedupe by `(repo, PR, head SHA, check)`. Full recipe: [harness-budget-handoff.md](harness-budget-handoff.md).

## Two implementers, one branch

**Symptom:** pack dies with `two implementers share one git HEAD/index` / `shared_worktree`, or two children's commits land on one branch.

**Meaning:** `--owns-path` does not isolate HEAD or the index. A second unsheltered implementer is refused. Two implementers in one worktree share the branch pointer and staging area.

**Recover:** `of worktree add --child-id` for each implementer before pack, or run them in series (collect the first before packing the second). `of pack --force` is the operator override. Disjoint paths stay required; they are not a substitute for two worktrees.

## Spawn residual extract refused

**Symptom:** `of spawn` prints `invalid residual extracted from stdout; not written:` plus `$.path` constraints (and sometimes `stdout JSON is a harness envelope (status='SUCCESS')`).

**Meaning:** Headless stdout JSON was not a schema-valid residual. The refuse names the failing path (`$.status`, `$.usage.tokens`, unexpected `error`). Codex-null optional fields (`v`, `usage.tokens`) are omit — they are not a refuse. A SUCCESS / error envelope without `structured_output` / `result` / `result_json` / `output` is not a residual.

**Recover:** Re-spawn so the child writes `packet.residual_path` or emits a residual-shaped object (status `done`/`blocked`/`threshold`). Do not hand-edit a leftover extract. Do not loosen the public residual contract.

## Residual unexpected property

**Symptom:** collect prints `INVALID` with `unexpected properties: ['docs_sync']` (or `notes`, `tokens`, …).

**Meaning:** The key is real, but it is on the wrong object. `docs_sync` / `notes` belong under `residual.proposed_patch`; `tokens` belongs under `usage`. The refuse now names the key and the home (`did you mean residual.proposed_patch.docs_sync?`).

**Recover:** Append the home to `scratch/<child>/notes.md` and re-spawn the same packet. Do not hand-edit the residual JSON.

## Verifier residual refused

**Symptom:** collect prints `INVALID` with `verifier done requires nonempty evidence`, `platitude`, `result_ref is empty`, `artifact_sha`, `rollback`, or `bad receipt is not green`.

**Meaning:** A verifier `status=done` must name what was checked (requirement id, command, or path) and point at a nonempty `result_ref`. `"all tests passed"` is not evidence. Any `status=done` residual must also name `artifact_sha:` (sha256 of the proof file) and `rollback:` a verb command — not captions (`CloseEvidence`). Implementer / `--owns-path` hashes owned product or a published artifact, not scratch.

**Recover:** Rewrite the residual with a transcript path, evidence that cites the IDs or CLI you actually ran, the sha256 of `result_ref`, and a rollback command.

## Field lock wait exceeded

Another mutating `of` process holds `.orderfield/field.lock`. The error includes owner pid/command/time when readable. Wait for that command or inspect the pid; do not delete the lock file while a process is active. The OS releases the lock after owner death. `OF_FIELD_LOCK_WAIT_SECONDS` changes the default 10-second wait.

## Unpack / reopen

| Need | Command |
|------|---------|
| Release packed child, refund `children_spawned` | `of unpack --child-id <id>` (`--force` if scratch nonempty) |
| Spawn ended as `timeout` | The `of spawn --timeout N` limit was reached. Run the same packet again without `--timeout`; it continues the session |
| Spawn ended as `hung` | No output, scratch write or CPU for the hang window. Run the same packet again, or raise `--hang-seconds N` (0 = never stop) |
| A child must stop now | `of stop --child-id <id>`. Never `pkill` or `killall`: a name pattern also matches other sessions |
| Reopen closed done_when for current phase | `of patch --reopen` |
| New mission must not inherit closure | `of patch --mission "…"` (auto-reopens) |

## Corrupt `session.json`

**Symptom:** `of: warning — corrupt session.json ignored (…)`.

**Meaning:** Snapshot unreadable; kernel continues with empty session facts. Checkpoint summary may be lost. Safe to continue; next mutation rewrites `session.json`.

Other generated JSON (`ORDER.json`, state, packets, reports) is validated against its public schema and mutations use atomic replacement. Multi-file publishes also write `wal/<generation>/MANIFEST.json` then `wal/CURRENT.json`.

**Readers vs writers (C-071).** Ordinary CLI readers (`status` / `resume` / `render` / `pulse` / `contrast` / `spec-diff` / `handoff` / `spawn` / `validate`) select the CURRENT generation; live disk is cache/tamper. A crash **before** CURRENT flips leaves the previous published generation as that read view. A crash **after** CURRENT (`OF_WAL_CRASH=after-current`) is coherent for those readers. Mutating commands rematerialize CURRENT onto stale live files before inherit; immediate `checkpoint` keeps the committed children and packets. A newer live `SPEC.md` rewrite is still refused (`of spec --revise-file`). WAL crash consistency is not a restorable dump of deleted files.

A schema error is not a cue to hand-edit around the contract; recover the invalid artifact from a trusted copy or rebuild the affected packet/wave through the CLI.

## `of doctor`

**Symptom:** adapter missing, field not writable, schemas absent, or lock stuck.

**Meaning:** Doctor prints kernel-verifiable local checks in one pass. With `--online`, a `repo` block prints revert and rewrite counts for this git checkout, and PR data when `gh` is installed and authenticated. The counts are measurements. They do not change ok, WARN, or FAIL. Missing git or `gh` prints a skip line. The rest of the pass is: Python, kernel VERSION, writable field + scratch, public schemas, whether `.orderfield/field.lock` is acquirable, skill VERSION skew, ACTIVE pointer/stub skew, leftover root ORDER.json migrate-required, sibling fields open without CLOSE, stale packs, and tree-audit size. It scans known HOME dests that already exist (`.agents`, `.claude`, `.codex`, `.cursor`, `.opencode`, `.grok`, `.gemini/…`) and compares each readable `VERSION` / `SKILL.md` metadata to this checkout. Missing dests are silent — doctor does not invent installs. Skill VERSION `SKEW` is advisory: `doctor WARN` / exit 0 and `ok_skills=false` on the doctor event. Tree audit `OVER` or a fat scratch child (8 MiB) is the same WARN (`AuditPressure`); `of close` / `--checklist` print the note too — not a close gate. `--keep-field` still silences. Cited plan docs (`docs/plans/…` in SPEC / constraints) that are older than last integrate print `docs_sync stale` (`PlanDocSync`); a fresh `work/scratch/leader/DOCS_SYNC.md` is `pending` (ask to promote). Open project findings without a dump print `findings`. A cited on-disk plan heading ID with no packed child prints `plan_cover orphan` (`PlanCoverage`; `#279` / `#312`). Init prints `plan_ingest N headings` when the cited file exists. Heading IDs only in SPEC / chat paste / `@folder` print `plan_cover paste` and do not count as ingested. Constraint `plan_cover fail-closed` HOLDs `of close`. WARN / exit 0 default. Not FAIL. Not a CMS. A leftover root `ORDER.json` after nested homes exist prints `migrate required` plus `SKEW` and FAIL (exit 2) — run `of migrate` (never a silent delete). A dangling `.orderfield/ACTIVE`, an in-flight `packed_at` older than the 7-day SLA on an **open** field, or an **open-field** `order_rev` stale pack print `SKEW` / `packed_age` and FAIL (exit 2). Two or more sibling homes still open with no `CLOSE.json` print `open N fields no CLOSE` as hygiene WARN (not FAIL). Closed-field historical packs (retained `order_rev` / `packed_age` older than the final ORDER) print field id + wave as informational and do not FAIL. Do not rewrite `CLOSE.json` or retained packets to green the current field. Adapter lines show PATH + best-effort `--version`. Probes run as bounded `Popen` calls and cache by binary path/stat signature in `~/.cache/orderfield/adapter-versions.json` (24 h positive, 10 min negative). Delete that file to force fresh probes. **PATH is not auth, credentials, session authority, or readiness** — doctor prints `auth=not-verified` / `ready=not-verified` on purpose. Kernel verifies PATH/argv/residual; the harness promises approval/auth/ready. Doctor does not write ACTIVE.

**Recover:** Install a harness CLI onto PATH if you need headless spawn. `of init` if there is no field. Do not treat a PATH hit as logged-in. Skill SKEW alone is not a broken field — `bash install.sh --global` (or copy this checkout) into the dest that printed skill `SKEW`. Audit OVER / fat scratch: `of gc` to shrink (`of gc --audit` is plan-only) / `--keep-field` / `--drop-field` before `of close`. Successful `of close` then wipes `work/scratch` and wave logs/spawns/prompts (`ClosedScratch`); `--checklist` does not. For leftover root ORDER.json SKEW: `of migrate` (archives the stub). For ACTIVE stub/dangling: `of fields` then `--field` / `of new`. For aged **open-field** packs: `of resume` / `of handoff` (not a daemon). For **open-field** `order_rev` stale packs: `of next-wave`. For sibling fields without CLOSE: `of fields` then `of close` or `of gc --archive-field` (closed trail). Closed-field historical packs are informational — leave the audit trail.

## Episodic retention (`of retain` / `of gc`)

**Symptom:** old logs, archived waves, or leftover learnings accumulating under `.orderfield/`.

**Meaning:** Retention is episodic, not archaeology and not a backup. `of retain` is a read-only keep/drop/dump plan. `of gc` applies it as **permanent unlink deletion** (`Path.unlink` / `rmtree` on selected artifacts under `.orderfield/`). There is no export, archive tarball, or restorable dump. Backup is **operator-owned** (copy the field tree before `of gc` if you need it). WAL crash consistency is not a restorable dump of what `gc` unlinked.

Retention keeps symlinks and protects their in-field targets when those targets also appear in the deletion plan. Cleanup checks the physical path again before deletion.

Keep still-useful current-wave / live-order residuals and **protocol** learnings (`kind=protocol`; user cache `~/.cache/orderfield/learnings.json` is not deleted). Drop inapplicable **field** learnings (wrong `order_id` or a closed phase that is not current). `of retain` / `of gc` walk **every** field home (`fields/<id>/` plus leftover top-level). Non-risky ephemeral (logs, spawns, prompts, ingest, spec-log, `waves-archived-*`, completed-child scratch) uses a **7-day** TTL. A `spec_closed` field dumps that ephemeral immediately. Successful `of close` applies the same dump to `work/scratch` and wave logs/spawns/prompts without waiting for `of gc`. In-flight current-wave scratch and contract files stay. A packed child that is no longer live in-flight (closed field, leftover top-level home, inapplicable `order_id`, or stale prior wave) is an **orphan**: `of retain` prints `orphan packed`; explicit `of gc` unlinks the packet and appends `gc-stamp.json` `orphans[]`. Resume opportunistic gc never unlinks packets. Open current-wave in-flight is `packed_age`, not this. The plan action named `dump` means unlink — not “write a dump file.” Protocol lessons are not unlinked. Tree size over 64 MiB (`OF_GC_BUDGET`) or a child scratch over 8 MiB prints `audit` of **open** fields; the kernel never auto-drops an open ORDER. HITL: `of gc --keep-field <id>`, `of gc --archive-field <id>` (closed home → `.orderfield/archive/<id>/`, keeps `CLOSE.json`), or `of gc --drop-field <id>` (open drop or a `CLOSE.json` trail needs `--force --reason`). `gc` never unlinks `.orderfield/archive/`. `gc` takes the field lock. Resume may apply a **safe** dump if the stamp is older than 7 days and the lock is free (`OF_NO_GC_AUTO=1` disables); not a daemon. Write path: `of learn TEXT` (field, default) / `of learn --protocol TEXT` / `of learn --promote ID` / `of learn --forget ID` (also removes legacy items without provenance).

```bash
of retain                 # plan + audit
of gc --dry-run           # same, no deletes
of gc --audit             # plan only: tree budget + sizes; no deletes
of gc --keep-field ID     # HITL keep (silence nag 7d or until size doubles)
of gc --archive-field ID  # move closed fields/<id>/ to archive/<id>/ (keeps CLOSE.json)
of gc --drop-field ID     # unlink fields/<id>/ (refuses CLOSE.json unless --force --reason)
of gc                     # permanent unlink of selected artifacts
```

## Pre-0.4.2 artifacts / `of migrate`

**Symptom:** identity-free packets, missing `integration_history`, or an ORDER that uses a writable alias instead of `writable_by_slaves`.

**Meaning:** New packets bind identity. Pre-0.4.2 packets remain recovery-only until migrated. `of migrate --list` prints the versioned catalog. `of migrate --dry-run` plans. `of migrate` rewrites packets (adds `packet_id` / `order_id` / `packet_hash`), fills state defaults, and maps writable aliases onto `workspace.writable_by_slaves`. It does **not** invent integration hashes and does **not** rename `.orderfield/SLAVE.md`.

```bash
of migrate --list
of migrate --dry-run
of migrate
```

Recovery without migrate still works for collect/integrate on identity-free packets. Render/handoff/spawn still refuse them until migrate (or a fresh pack).

## Worktree helper

**Symptom:** leader and child share a dirty tree.

**Recover:** `of worktree add --child-id <id>` creates a **detached** worktree *outside* the project (git refuses nested worktrees). It does not spawn, kill, or supervise the child. Install inside that worktree; do not symlink `node_modules` or `.orderfield`. After collect, run `of worktree land --child-id <id>`, then `of worktree remove --child-id <id>`; remove and `of close` refuse work that is not landed. For an abandoned child, `of worktree remove --child-id <id> --force` discards the work. `of spawn` starts the child in the recorded worktree, but it never adds or removes one. `of doctor` / close WARN when a recorded entry is orphaned vs a settled child (advisory; not FAIL; not an Orca process poll).

**Symptom:** `of worktree land` dies with `Author identity unknown`, and `of worktree remove` only offers `--force`.

**Meaning:** The land commit needed a git author. A machine with no `user.name` / `user.email` (CI, a fresh cloud box) failed, and `--force` discards the worktree.

**Recover:** `of worktree land --child-id <id>`. When git has no author, that command passes a kernel identity for the invocation and does not write git config. The worktree stays either way. A conflict prints the same command and the worktree path. `of worktree remove --force` still discards; it is not the recovery.

## Orca worker retain leak

**Symptom:** After `/of` in OrcaDev, `orca orchestration worker-list` shows succeeded workers with `terminal=retained`. Host resources / pooler stay held.

**Meaning:** The interactive skill taught `worker-start` without teardown. `of spawn --adapter orca` is one-shot `task-create`, not this leak. `worker-stop` does not delete worktrees or tabs.

**Recover:** After residual + `of collect` (and on abandon): `orca orchestration worker-stop --dispatch <id>` then `orca orchestration worker-release --dispatch <id>`. Default is release. Retain only when debugging. If `of worktree add` was used, `of worktree remove --child-id <id>`. Host project panes survive stop/release — `orca worktree rm --worktree id:<repoId>::<path> --force` for an Orca-created child worktree; leftover tabs: `orca terminal close --terminal <handle> --tab`. Prefer `--worktree current`. Orderfield does not auto-kill Orca processes. If an OrcaDev project sidebar stays green after `worktree rm`, that is upstream.

## SPEC / `PROMPT.md` / hash mismatch

**Symptom:** `SPEC.md hash mismatch (silent rewrite)`; leftover `PROMPT.md` at the project root; `of patch --source` refused.

**Meaning:** The verbatim brief lives at `.orderfield/SPEC.md`. A product-root `prompt.md` is ingest scratch and is discarded after copy. Changing the brief is `of spec --amend` (append) or `of spec --revise-file` (replace + spec-log). Silent rewrite of SPEC.md is a field error.

**Recover:** `of spec --revise-file PATH` for an explicit replacement. Do not write `PROMPT.md` in the product tree.

## Deictic `--source` / `--amend` note

**Symptom:** `of: note — --source looks like a go-ahead, not a brief.`

**Meaning:** The leader ingested `dale` / `do it` / `as discussed` as SPEC. That compresses the contract. Children never see the prior chat.

**Recover:** Expand the prior request into `.orderfield/ingest.md` and `of spec --revise-file .orderfield/ingest.md`. If the field was already open, the go-ahead was steer — `of resume` and execute `next`. Revert a deictic amendment with `--revise-file` of the real brief.

## Cloned an open field and an agent continued it

**Symptom:** After clone/checkout (`git clone` / a copied tree / a cloud checkout), the leader runs `of resume` and executes `next` without asking.

**Meaning:** An open `.orderfield/` (`spec_closed` false) plus an installed skill (HOME dest copies under `~/.agents` / `~/.claude` / `~/.cursor` …) is rule 0. Operator risk, not an escape. Auto-continue is the contract, not a checkout bug. The kernel does not offer a silent skip.

**Recover:** Explicit `pause` / `stop` / `wait on the field` / `cancel the mission`, or `of close` when the field is yours to close. Leave `.orderfield/` out of the clone when you do not want the next agent to continue. Do **not** invent `OF_NO_AUTO_CONTINUE` / a checkout mode / a silent escape. Do **not** gut rule 0.

## Pack refused: unowned requirements

**Symptom:** `of pack` dies with `binding requirements are unowned`.

**Meaning:** SPEC extracted binding IDs. A packet that owns none does not govern the work (LedgerLab 0.5.0: 45/48 unowned).

**Recover:** `of pack --slice "…" --role implementer --owns-requirement REQ-035` (repeatable). `of status` prints `next pack --owns-requirement` while unowned remain.

## Contrast CLOSE BLOCKED

**Symptom:** `of contrast` exit 2; `of close` refused; `VERIFIED_INTERNAL` / `PAIR` / `MISSING`.

**Meaning:** Slice `done` is not SPEC closed. Unit tests and an internal store are `VERIFIED_INTERNAL`. A CLI/HTTP/file/exit-code/timeout/idempotency/health/version requirement needs `of spec --verified-contract ID` after exercising that surface (`/health`, `/version`, or a release header included). Pair-shaped IDs (same/different, idempotency, webhook HMAC + replay) need `--both-sides`; without it `of spec --verified-contract ID` refuses (exit 1) and does not stamp. A mis-declared default-contract ID that was never public is `of spec --surface internal ID` — not `--supersede` (that shrinks coverage). `--surface` without `--add` or ID refuses. `--surface internal` cannot hide timeout / idempotency / health / version, or a `CLI-` or `HTTP-` ID (`ContractSurface`). A day-90 / Prod§15 / runbook field also dies at close until `done_when` names a repo-relative runbook path (`RunbookPath`).

**Recover:**

```bash
of contrast
of spec --verified-contract CLI-001 --run '<cmd that exercises the surface>'
of spec --verified-contract REQ-035 --both-sides --cite <file that names REQ-035>
of contrast   # RESOLVED
of close
```

## More

- Architecture: [architecture.md](architecture.md)
- Performance probes: [performance.md](performance.md)
- Publish gate: [../PUBLISH.md](../PUBLISH.md)
