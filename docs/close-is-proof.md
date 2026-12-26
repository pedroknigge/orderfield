# Close is proof

Closed is one disk fact. Contrast RESOLVED **and** residual empty, then one stamp. A slogan is not a close.

> Hub: [AGENTS.md](../AGENTS.md) · Honesty: [close-honesty.md](close-honesty.md) · Walk: [long-mission.md](long-mission.md) · Theater: [external-brief.md#long-task-residual-theater](external-brief.md#long-task-residual-theater)

This page is the durable contract. Templates stay on honesty. The operator walk stays on the long-mission guide. The threat table stays on the brief. Do not invent a supervisor to hold the loop.

## What closed means

A field is closed only when all three are true on disk:

1. Contrast is RESOLVED (`of contrast` exit 0; no OPEN row).
2. Residual is empty (no packed child residual MISSING across waves).
3. `of close` wrote `ORDER.spec_closed`, `ORDER.done_when_closed`, and `.orderfield/CLOSE.json` in one WAL generation.

`of close --checklist` prints that proof (`CloseChecklist`) and does not stamp. It also prints `speak` (`do not claim shipped unless contrast RESOLVED and residual empty`) and an `evaluator` row (`EvaluatorPacket`). At init / first wave ask once: "At the end, run fresh-context adversary + verifier (both)?" Store `ORDER.evaluator_consent` via `of patch --evaluator-consent yes|no`; do not pack/spawn. Stored yes → after each wave settle pack+spawn both on that wave residual before next-wave. Stored no → skip review; contrast → close. Missing key is evaluator unset (not ask). Missing that packet does not refuse `of close`. After close, ask `of learn` / `--promote`, not the review-role ask. Empty residual is the honest end of flying — not the close. Claiming shipped without those two disk facts, or without quoting the printed `speak` line, is theater.

Trust `.orderfield/CLOSE.json`. Do not trust a transcript that says CLOSED.

## Invariants

1. **Residual empty is required.** `of close` dies while any packed child across waves is `SpawnRecord.flying` (MISSING residual, or a started-only spawn that dominates a leftover residual). `--checklist` exit 2 names the flying IDs. Flying is not closed. Empty means `CloseChecklist.flying` is `[]` — not “the live wave looks quiet.” Proof: `recovery/multi-wave-close-checklist`; leftover + started-only: `CloseChecklistFlying`.
2. **Residual empty is not sufficient.** The end of flying is not SPEC closed. Contrast must still be RESOLVED, then the stamp. A stack of `status=done` residuals is still open. Proof: same eval plus [external-brief.md#long-task-residual-theater](external-brief.md#long-task-residual-theater).
3. **Contrast RESOLVED is required.** Contrast stays OPEN while MISSING / DELIVERED / VERIFIED_INTERNAL / PAIR / FAILED remain. A public-surface ID cannot close on unit tests. `/version` or a release header is the same `ContractSurface` shape as `/health`. An implementer `done` on CLI / HTTP / health / version cannot reach VERIFIED_CONTRACT without a kernel `--run` of that surface (accepted receipt; not `true`, a slogan, or a unit cite). A verifier residual is only the fallback when no hard signal is possible (`OutsideVerifier`). A leader-only cite, with no implementer residual, stays the existing proof. VERIFIED_CONTRACT, then RESOLVED, then `of close`. A factual claim that names a primary source is the exception: one owning explorer or verifier cite (`PrimarySource`, verdict `VERIFIED_SOURCE`) resolves that ID with no adversary residual. HEALTH / CLI / timeout / version stay `ContractSurface` and still need the outside verifier. Not code. Proof: `recovery/contrast-close-contract`; `tests/test_outside_verifier.py`; fact lane: `PrimarySourceGate`.
4. **One stamp, three facts.** Success writes `spec_closed` + `done_when_closed` + `CLOSE.json` together. Flags and the proof file cannot diverge. There is no `--soft`. Soft is a reason you did **not** close. Proof: `recovery/atomic-close-flag-lag`. Templates: [close-honesty.md](close-honesty.md).
5. **`CLOSE.json` is the proof.** Verdict `RESOLVED`, both flags true, `spec_hash`, `order_id`, `rev`. Same WAL generation as ORDER. A residual or ORDER flag that says CLOSED is dual-truth until the file exists. A child-forged close leaves it absent. Proof: `recovery/adversarial-dual-truth`.
5b. **Close proves the product again (`CloseRecheck`).** A stamp proves the product at the time of the stamp. Close runs each distinct proof command again, in the field checkout, and refuses when one fails. A command that works only once must first remove its own output. Close refuses while a child worktree holds work that is not landed (`of worktree land`). A cited file has no command to run, so close compares the product files that the owning children own with the files at the stamp. A later packet, or a file that a run leaves behind, is not a change. When a requirement has no owner either, close names it in a note and in `CLOSE.json` (`recheck.not_run`). A cited file must name its requirement: the ID, a path from its text, or half of its words. Field records, the brief, and empty files are refused. Proof: `tests/test_guarantees.py`.
5a. **`CLOSE.json` v2 binds evidence (0.9.0).** It records git HEAD + tree (or `no-git`), every residual `{path, sha256}`, every cited evidence receipt `{path, sha256, exit, source}`, and every requirement `{id, status, kind, proof_sha}`. `of spec --verified-contract ID --cite PATH` must name an existing file inside the project (free text is refused). A RESOLVED close refuses a cited receipt with exit ≠ 0. Close copies each bound file content-addressed to `<field>/deliverables/evidence/` before the scratch wipe, so the evidence survives. `CloseProof.verify(root)` re-hashes all of it from disk on any harness; `of resume` treats a field as closed only when `spec_closed` is set **and** it verifies — otherwise `next` is `CLOSE UNPROVEN` and auto-continue stays on. A v1 `CLOSE.json` (closed by ≤0.8.34) binds nothing; it stays terminal and verify reports it as legacy. Proof: `tests/test_close_proof.py`; `tests/test_resume_next.py` (`test_forged_spec_closed_keeps_auto_continue`).
6. **Slice `done` is not SPEC closed.** `status=done` plus `result_ref` closes a slice. Chat-dump and slogan evidence cannot collect. Done close evidence must name `artifact_sha` (sha256 of `result_ref`) and `rollback:` a command — not captions (`CloseEvidence`). `integrate --apply` sets `done_when_closed` from a residual only for a verifier/adversary citing an accepted evidence receipt; `of close` still needs RESOLVED and residual empty. Production-mode / day-90 `done_when` must name a repo-relative runbook path before the stamp (`RunbookPath`). Proof: `recovery/wave-report-quality-gate`, `recovery/slogan-evidence-refused`, `recovery/done-when-lint`.
7. **The trail survives archive.** `of gc --archive-field` keeps `CLOSE.json` under `.orderfield/archive/<id>/`. `--drop-field` dies while the proof exists unless `--force --reason`. Proof: `recovery/closed-field-archive`.
8. **Nested close is not merge.** Close of an `of new --parent` field returns `.orderfield/ACTIVE` to the epic. Not `of merge`. Proof: `recovery/nested-field-lifecycle`.
9. **Closed is terminal.** After a successful stamp the field must not stay the live ACTIVE surface. `of pulse` must not report `ALIVE` when nothing is in flight or the field is closed. `spawn_blocked` clears (or is irrelevant). Status/doctor treat the home as closed, not a spawn surface. After a successful stamp, wipe `work/scratch` and wave logs/spawns/prompts (`ClosedScratch`; the same `closed-ephemeral` dump `of gc` already plans). Wipe is not a WAL snapshot name. Contract files stay. Proof: `recovery/post-close-terminal` (ACTIVE / pulse / `CLOSE.json`). Wipe proof: `ClosedScratchWipe`.

## What this is not

Not a process supervisor. Not a bot org. Not `RUNTIME_OWNERSHIP`. Not a fake token budget. Not `of merge`. Not a new CLI, schema, or eval. The harness starts processes. The field holds the plan. The stamp is the close.

## Proof

These already exist. This page does not add a fixture.

| Invariant | Fixture |
|---|---|
| Residual empty required; `--checklist` dry-run; flying cannot stamp | `recovery/multi-wave-close-checklist` |
| Contrast OPEN / public ID on VERIFIED_INTERNAL cannot close | `recovery/contrast-close-contract` |
| Flags + `CLOSE.json` one generation | `recovery/atomic-close-flag-lag` |
| Child-forged close leaves `CLOSE.json` absent | `recovery/adversarial-dual-truth` |
| Chat-dump / slogan cannot collect; done evidence needs artifact SHA + rollback | `recovery/wave-report-quality-gate` · `recovery/slogan-evidence-refused` · `CloseEvidenceGate` |
| Generic or empty done-when cannot stamp | `recovery/done-when-lint` |
| Archive keeps the trail | `recovery/closed-field-archive` |
| Nested close returns ACTIVE | `recovery/nested-field-lifecycle` |
| Closed field is not ACTIVE / pulse ALIVE / spawn_blocked | `recovery/post-close-terminal` |
| After a successful stamp, wipe scratch / spawns / prompts | `ClosedScratchWipe` |

Re-run: [external-brief.md](external-brief.md#how-a-reviewer-re-runs-the-proof). Walk the verbs: [long-mission.md](long-mission.md).
