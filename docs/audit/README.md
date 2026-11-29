# Audit

Docs rot. Code does not wait.

The matrix is the verdict. Recovery reports A/B/C are evidence, not a second SSOT. Test C is optional harness QA.

Start here. Do not treat a recovery story as the claims list.

A cut, a resume, a different model — code still wins. The results do not have to change.

| Doc | Role |
|-----|------|
| [claims-matrix.md](claims-matrix.md) | Docs vs code claims |
| [out-of-scope.md](out-of-scope.md) | Auditor items that are not this product (do not re-score) |
| [invariants.md](invariants.md) | Executable invariant ledger: proofs, properties, counterexamples (2026-11-29) |
| [recovery-test-a-quarry.md](recovery-test-a-quarry.md) | Test A — dirty wave (0.5.3) → minor friction |
| [recovery-test-b-beacon.md](recovery-test-b-beacon.md) | Test B — leader amnesia sim (0.5.4) → clean |
| [recovery-test-c-harness-kill.md](recovery-test-c-harness-kill.md) | Test C — real process kill (optional harness QA) |
| [pstack-v0.8.16.md](pstack-v0.8.16.md) | Adversarial design review of tag v0.8.16 (report only) |
| [p0-stall-latency.md](p0-stall-latency.md) | P0 TIME/STALLS audit (2026-09-17): hang catalog + lean cuts; no VERSION bump |
| [roles-and-tools-402.md](roles-and-tools-402.md) | Role inventory + tools-over-hats preference (#402); complements persona ban #392 |

Honesty gate: `python3 docs/audit/check-claims.py` (duplicate C-IDs fail; advertised truth score matches the table and stays ≤98%; critical Contradicted fails; marketing theater on SKILL / `/of` / README fails). Wired into `validate-skill.sh`. Test C stays optional harness QA, not kernel CI.

**Recovery line (0.5.4):** complete. Test A motivated the recovery brief; Test B validated it. Test C documents optional harness-level kill/restart QA (not kernel CI).
