# Long mission

A long mission is one ORDER that outlives a context. Epic, then waves, then a mid-flight amend, then close is proof. Disk is the session.

> Hub: [AGENTS.md](../AGENTS.md) · Nested: [nested-fields.md](nested-fields.md) · RFC: [close-is-proof.md](close-is-proof.md) · Close: [close-honesty.md](close-honesty.md) · Theater: [external-brief.md#long-task-residual-theater](external-brief.md#long-task-residual-theater)

This page is the operator walk. The threat model stays on the brief. Do not invent a supervisor to hold the loop.

## 1. Epic

Open one field. Keep it.

```bash
of init --mission "…" --source "<verbatim brief>"
of resume          # every later turn; execute printed next
of fields          # several homes: * is ACTIVE; packs = in-flight across homes
of fields --json   # epic-dashboard object (not status --json)
```

A phase of this epic with its own close: `of new --parent`. An unrelated second mission: `of new`. The same product, extra ask: `of spec --amend` / `of patch` — not a second field. Map: [nested-fields.md](nested-fields.md).

`done_when` must name contrast RESOLVED or a concrete ID. Generic placeholders die (`recovery/done-when-lint`).

Not `of merge`. Close of a `--parent` field returns ACTIVE to the epic (`recovery/nested-field-lifecycle`).

## 2. Waves

One parallel pack. Live wave is `state.wave`.

Large (multi-slice): before any implementer, write `docs/plans/<owner>/sources.md` and pack one explorer. It proposes packs. You pack those. Walk: [demo/sources-triage.md](demo/sources-triage.md).

### Charting fog vs requirement

Large missions start fuzzy. Matt Pocock's [/wayfinder](https://github.com/mattpocock/skills/blob/HEAD/skills/engineering/wayfinder/SKILL.md) skill names a similar walk; Orderfield already keeps most of it on disk (resume, explorer-first, Gate A, `done_when`, proof at close). Two conventions belong on this page.

**Fog vs requirement.** At Large init, bind only *sharp* questions as binding IDs in SPEC. Dim work stays in notes *outside* SPEC — under `docs/plans/<owner>/` (captures, headings not yet cited, `sources.md` prose) or explorer scratch — so `spec_hash` does not churn on every brainstorm. Promote when an explorer residual sharpens a slice:

```bash
of spec --add SHARP-001 --text "…"   # new binding ID
of spec --amend "…"                    # dated block when the human moves the brief
of patch --constraints-add "…"         # shared procedure on ORDER
of patch --done-when "…"               # current phase criteria
of patch --done-when-mission "…"       # stable mission checklist
```

REQUIREMENTS is an index; SPEC is truth. Do not compress foggy chat into faux requirements in `--source` alone (#415; [plan-ingress-fidelity.md](design/plan-ingress-fidelity.md)).

**Decisions so far (digest convention).** After each resolved explorer or research slice, append one line to a leader-maintained index — default `docs/plans/<owner>/decisions-so-far.md`, or `.orderfield/work/scratch/leader/DECISIONS.md` when no plan tree exists:

```text
- W1 auth store: session cookies, not JWT — .orderfield/waves/001/residuals/explorer-abc.json · docs/plans/foo/auth-notes.md#session
```

One-line gist + pointer to residual path or plan section. The file is an **index**, not the store — reasoning stays in residuals and plan docs. A later session reads the digest, then follows pointers. Wave-debrief shape (root cause, predicted, observed, evidence cite) and the read-before-pack rule: [design/wave-memory.md](design/wave-memory.md). Surfacing in `of status` / `of resume` waits until the convention earns it.

**Charting phase before implementers.** Foggy Large work may close explore/charting `done_when` on a *buildable* SPEC — binding IDs owned, appendix **Production mode** Gate A honest — before any `--role implementer` pack. Wave-0 explorer proposes packs; integrate; close the charting slice on disk, then advance phase when regime allows:

```bash
of patch --done-when-closed
of phase build                        # or other printed <next> after integrate
of pack --explain --slice "…" --role explorer   # dry-run; no implementer until Gate A
```

That is explorer-first plus Gate A, not a second doctrine.

```bash
of pack --slice "…" --owns-requirement ID
of pack --explain --slice "…" --role explorer   # dry-run; no write
of handoff --packet …   # or of spawn
of collect --wave N
of integrate --wave N   # if SPEC cites docs/plans/…: Mode A patch those docs or Mode B write work/scratch/leader/DOCS_SYNC.md and ask to promote
of resume               # execute printed next same turn; report is not a stop (`DriveAfterIntegrate`)
of doctor               # docs_sync stale|pending is WARN, not a close gate (`PlanDocSync`)
of phase <next>     # when regime is phase, or empty wave after --done-when-closed
of next-wave        # do not --recompute the prior wave; ordinary next-wave is not a consent ask
of wave list
of wave show
of status --json
```

While a residual is MISSING, `of status` / `of resume` / `of pulse` print `running` plus the last `PULSE` progress lines. Quote one line to the human each turn while `next=HOLD`. Do not collect. Do not treat harness chrome as the field. `of handoff` without `--packet` is the mid-epic field packet — do not unpack.

Read the three activity lines before a long step. `contract` is the binding-requirement checklist (`verified_contract/total verified · N in flight · N unowned`, plus `failed` when >0; `0/0 verified — no binding requirements` when none) — a count of checkpoints, not effort, never a percent bar. `evidence` is `last evidence <age> ago · silent past <threshold>` from the freshest spawn/scratch signal; past the threshold (default 300 s, `--silence-after SECONDS`) it turns `SILENT past <threshold> — quote the last PULSE line or of pulse --watch`; a dead-man warning, not process health. While waiting, wait in one bounded read-only pulse slice `of pulse --wait --timeout 90` and quote the PULSE line — no daemon, no cron auto-continue. `budget` compares the spawn clock with the packet `budget.seconds` estimate for the soonest in-flight child (`<t> elapsed of an estimated <t> · <t> left`, or `<t> elapsed · past its <t> estimate (not a limit)`; it stops nothing; prefix `soonest <child_id>:` when several fly). Quiet fields omit evidence/budget — the kernel never invents activity. `--json` carries `contract` / `evidence` / `budget`; `of status --json` also adds `requirements.in_flight`.

A field residual (`mission` / `phase` / `constraints` / `done_when` / `workspace`) is `escalate_up`. That is not a stop. Printed `next` names one `of patch --<flag>` (`rev must exceed blocked_at_order_rev`) then `of next-wave`. Spawned flying: HOLD / collect then patch — do not `of patch` mid-flight. The rev gate stays (`recovery/threshold-stop-spawn`; `EscalateUnblockNext`).

The child writes a structured residual. A chat dump cannot collect (`recovery/wave-report-quality-gate`).

Before the next wave, quote honest signals only: residual quality and `of detect` present/missing. No published balance/session probe → say **unknown**; never invent. Propose cheap/frontier rebalance and/or harness mix when signals exist; **must ask** before `of patch --model-hints` / `--harness`.

## 3. Mid-flight amend

A new human ask on the same product amends SPEC. It does not open a field and does not rewrite wave-1 packets.

```bash
of spec --amend "<new user request>"
of patch --constraints-add "…"
of next-wave
of pack --owns-requirement ID
```

The next packet carries the dated `## Amendment N` block and the patched constraint. The prior packet stays (`recovery/midflight-amend`, `recovery/multi-wave-residual`). A deictic go-ahead (`dale` / `do it`) is steer: execute `next`. It is not `--amend "dale"`.

## 4. Close is proof

Slice `done` is not SPEC closed. Contrast RESOLVED **and** residual empty, then one stamp. Empty residual on the live wave is the honest end of flying — not the close. `of close --checklist` is that proof; it does not stamp. Same turn: leftover field `of learn` notes and reportable errors are a HITL ask (appendix **Wave-end / pre-close surplus**) — not auto-promote-all, not a close gate.

```bash
of spec --verified-contract ID --run '<cmd>'   # or --cite <file that names ID>
of contrast          # CLOSE BLOCKED or RESOLVED
of contrast --diff   # prose of the same facts; RESOLVED is not CLOSED
of close --checklist # contrast + residual empty + speak; quote the printed speak line; exit 2 while flying or OPEN
of close             # refused until RESOLVED and residual empty
cat .orderfield/CLOSE.json
```

Success writes `spec_closed` + `done_when_closed` + `CLOSE.json` together. A public-surface ID cannot close on unit tests. A stack of `status=done` residuals is not SPEC closed. RFC: [close-is-proof.md](close-is-proof.md). Templates: [close-honesty.md](close-honesty.md). Theater (dump, slogan, rewrite, amend amnesia, chrome-as-done): [external-brief.md#long-task-residual-theater](external-brief.md#long-task-residual-theater).

## What this is not

Not a process supervisor. Not a bot org. Not `RUNTIME_OWNERSHIP`. Not a fake token budget. Not `of merge`. The harness starts processes. The field holds the plan. Skill teaching: appendix **Production mode** — **Gate A before features** (`--role implementer`) uses this walk, not a second doctrine.

## Proof

These already exist. This page does not add a fixture.

| Step | Fixture |
|---|---|
| Nested epic phase; close returns ACTIVE | `recovery/nested-field-lifecycle` |
| Wave roster marks live | `recovery/wave-list-show` |
| Mid-flight amend lands on the next packet | `recovery/midflight-amend` |
| Three-wave loop + amend | `recovery/multi-wave-residual` |
| Threshold stops spawn | `recovery/threshold-stop-spawn` |
| Contrast then atomic close | `recovery/contrast-close-contract` · `recovery/atomic-close-flag-lag` |
| Multi-wave close checklist | `recovery/multi-wave-close-checklist` |
| Dual-truth / fake tokens / unpack theater | `recovery/adversarial-dual-truth` |

Re-run: [external-brief.md](external-brief.md#how-a-reviewer-re-runs-the-proof).
