# Close honesty

A session can say CLOSED. Disk can disagree. Only disk is allowed to win.

`of close` is one stamp. Contrast RESOLVED, then `spec_closed` + `done_when_closed` + `CLOSE.json` in the same WAL generation. There is no `--soft`. A slogan, a green unittest, or a child-forged `verified_contract` is not a close.

> Hub: [AGENTS.md](../AGENTS.md) · RFC: [close-is-proof.md](close-is-proof.md) · Gate: [external-brief.md](external-brief.md) · Walk: [long-mission.md](long-mission.md) · Words: [glossary.md](glossary.md)

## Dual-truth failure

The failure is two facts that cannot both be true:

| Session says | Disk says |
|---|---|
| CLOSED / RESOLVED / “we shipped” | `done_when_closed` is false, or `CLOSE.json` is missing |
| CLOSE BLOCKED, then later “done enough” | contrast still OPEN (`MISSING` / `DELIVERED` / `VERIFIED_INTERNAL` / `PAIR` / `FAILED`) |

Before 0.7.7 a leader could narrate CLOSED while done-when stayed open. Atomic close killed that split. `recovery/atomic-close-flag-lag` fails if the flags and the proof file diverge. `recovery/contrast-close-contract` fails if a public ID closes on unit tests or a child stamp.

If those two columns disagree, the session is lying. Re-run `of contrast`. Read `.orderfield/CLOSE.json` (or the field-home copy). Do not patch the story.

A published schedule that says FACTIBLE / D CUMPLE while labeled beds overlap is the same split. Check the artifact bytes, not D. Residual `published_artifact:` is a collect fail-closed hook when product bytes are missing. Fail ⇒ INFACTIBLE or ROMPE. `SkillArtifactProve`.

## What the disk is

- **Contrast** prints a human one-pager (`CLOSE BLOCKED` exit 2, or `RESOLVED` exit 0) and one machine JSON object from the same `ContrastReport` document. `--json` / `OF_JSON=1` repeats those facts on the `contrast` event. Slice `done` is not SPEC closed.
- **`of close`** refuses while the loop is open. Success writes `ORDER.spec_closed`, `ORDER.done_when_closed`, and `CLOSE.json` together (`CloseProof.stamp`).
- **`CLOSE.json`** is the durable proof: `verdict=RESOLVED`, both flags true, `spec_hash`, `order_id`, `rev`. Same WAL generation as ORDER. A repaired field that already had `spec_closed` still gets the proof (`REPAIRED`). `of gc --archive-field` moves that proof with the home to `.orderfield/archive/<id>/`. `--drop-field` dies while `CLOSE.json` exists unless `--force --reason`.

Trust the proof file. Do not trust a transcript that says CLOSED.

`CLOSE.json` `review` lists each adversary and verifier finding by the bucket the judge already used. `open` (`act`, `consider`, unrecognized evidence, and `dismissed` that cites no path, test, or SHA) is printed on `of close` and `of close --checklist`. `noted` is terminal. A review child with no open finding is a `claims` row with an author. It is not a proof flag. The witness names the git head and tree from collect and the sha256 of the `review_scope` cites. It is stale when those paths change. Open findings do not refuse close. A missing or stale witness on a review child refuses `of close` with exit 3 (`ReviewWitness`, `review-undecided`). A `CLOSE.json` with no `review` key still verifies.

## Templates

Copy the shape. Fill the IDs. Do not invent a fourth verdict.

### BLOCKED

Use when `of contrast` prints `CLOSE BLOCKED`. Name the open row. Do not stamp.

```text
CLOSE BLOCKED
id: CLI-001
verdict: VERIFIED_INTERNAL
reason: unit tests only; public CLI not exercised
next: of spec --verified-contract CLI-001 after a real CLI run
disk: spec_closed false; CLOSE.json absent
```

Pair-shaped IDs need both sides (including webhook HMAC + replay and idempotency):

```text
CLOSE BLOCKED
id: REQ-035
verdict: PAIR
reason: success path stamped; fail path missing
next: of spec --verified-contract REQ-035 --both-sides
disk: spec_closed false; CLOSE.json absent
```

Timeout / idempotency / health / version IDs are public-surface VERIFIED_CONTRACT (`ContractSurface`). Unit tests are not enough. `--surface internal` cannot hide them, or a `CLI-` or `HTTP-` ID. `/version` or a release header is the same shape as `/health`. A mis-declared default-contract ID that was never public is `of spec --surface internal ID`, not `--supersede`. A factual claim that names a primary source (`primary source: <url-or-path>`) can resolve from one cite (`VERIFIED_SOURCE`). That sentence does not cover HEALTH / CLI.

```text
CLOSE BLOCKED
id: HEALTH-001
verdict: VERIFIED_INTERNAL
reason: unit tests only; GET /health not exercised
next: of spec --verified-contract HEALTH-001 after a real /health run
disk: spec_closed false; CLOSE.json absent
```

```text
CLOSE BLOCKED
id: TIMEOUT-001
verdict: VERIFIED_INTERNAL
reason: unit tests only; timeout bound not exercised at the surface
next: of spec --verified-contract TIMEOUT-001 after a real timeout run
disk: spec_closed false; CLOSE.json absent
```

```text
CLOSE BLOCKED
id: VERSION-001
verdict: VERIFIED_INTERNAL
reason: unit tests only; GET /version or release header not exercised
next: of spec --verified-contract VERSION-001 after a real /version or release-header run
disk: spec_closed false; CLOSE.json absent
```

```text
CLOSE BLOCKED
id: IDEMP-001
verdict: PAIR
reason: first write stamped; duplicate/conflict path missing
next: of spec --verified-contract IDEMP-001 --both-sides
disk: spec_closed false; CLOSE.json absent
```

### RESOLVED

Use when contrast is clean and you have not yet closed — or after `of close` when the proof exists.

```text
RESOLVED
contrast: no open loop
next: of close
```

After the stamp:

```text
CLOSED
proof: .orderfield/CLOSE.json
flags: spec_closed true; done_when_closed true
rev: <ORDER.rev>
```

If `of close` prints `already spec_closed`, the proof was already complete. Do not rewrite ORDER by hand.

### Soft + reason

Soft is a reason you did **not** close. It is not a flag. It is not `of close --soft` (that command does not exist). Write it when the loop is still open and the honest move is to stop.

```text
soft: not closed
reason: CLI-001 still VERIFIED_INTERNAL; adversary can catch a slogan
disk: spec_closed false; done_when_closed false; CLOSE.json absent
next: exercise the public surface, then of spec --verified-contract CLI-001
```

A residual may say `status=done` with a `result_ref`. That closes a slice. It does not close SPEC. Done close evidence must name `artifact_sha:` (sha256 of `result_ref` bytes) and `rollback:` a command — not captions (`CloseEvidence`). Collect refuses a mismatch or a slogan rollback. `integrate --apply` may set `done_when_closed` from a residual; `of phase` stays explicit; `of close` still needs RESOLVED.

## How to prove it

```bash
of contrast          # CLOSE BLOCKED or RESOLVED
of close --checklist # contrast + residual empty + speak; does not stamp
of close             # refused until RESOLVED and residual empty; one stamp on success
cat .orderfield/CLOSE.json
of eval recovery/atomic-close-flag-lag --strict
of eval recovery/contrast-close-contract --strict
of eval recovery/adversarial-dual-truth --strict
of eval recovery/multi-wave-close-checklist --strict
```

Same turn as `--checklist`: leftover field `of learn` notes and reportable errors are a HITL ask (appendix **Wave-end / pre-close surplus**). Not auto-promote-all. Not a close gate.

Generic done-when (`current phase criteria closed with evidence`, `done.`, `all done`) dies at init/patch. Empty or theater active sets cannot stamp `done_when_closed`. That theater is `recovery/done-when-lint`. Production-mode / day-90 fields must also name a repo-relative runbook path in `done_when` before close (`RunbookPath`); toy fields stay on the contrast-bound default.

A stack of `status=done` residuals across waves is still not SPEC closed. Long-task residual theater — dump, slogan, silent rewrite, amend amnesia, chrome-as-done — and the disk-contract defense: [external-brief.md#long-task-residual-theater](external-brief.md#long-task-residual-theater).
