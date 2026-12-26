# Context control

The chat is fast. Compaction is faster. History stuffed into a packet is not a plan.

Put each fact on the narrowest surface: SPEC, ORDER, packet, origin, checkpoint. A go-ahead is steer, not a brief.

Reasoning may compress. The contract does not. Origin is a pointer, not a transcript.

A cut, a resume, a different model — come back to disk. The results do not have to change.

> Hub: [SKILL.md](../SKILL.md) (always-loaded core) · Appendix index: [references/skill-appendix.md](../references/skill-appendix.md) → `references/verbs/` · Eve analog: [context control](https://eve.dev/docs/concepts/context-control)

Orderfield is a contract kernel, not a model harness. Control context by putting information in the narrowest surface that needs it.

## Leader read diet (card + one verb)

- Start at [references/leader-card.md](../references/leader-card.md) (≤2 KB compact loop + reading rules), linked from [SKILL.md](../SKILL.md).
- Then load exactly **one verb file** through the [appendix index](../references/skill-appendix.md) (`SkillSurface.APPENDIX_PAGES` includes the card, so the gates scan both). Never read the whole appendix.
- Use `--brief` on `of resume` and `of contrast`; `--quiet` on `of patch` prints only `rev=N`; mutating `of spec` prints a compact rev + counts summary by default (`--verbose` restores rows).
- Never re-read raw `ORDER.json/REQUIREMENTS.json`: `of resume` / `of status`, `of contrast --brief`, and compact `of spec` output carry the facts.

| Need | Orderfield surface | What the leader/child sees |
| --- | --- | --- |
| Stable human brief + amendments | field-home `SPEC.md` + `spec_hash` | Lossless contract; packets reference-load via `--ref` |
| Mission / phase / caps | field-home `ORDER.json` (legacy `.orderfield/ORDER.json` or `fields/<id>/`) | Leader-only writes via `of patch` / integrate safe keys |
| Second mission, same tree | `of new` → `.orderfield/fields/<id>/` + `.orderfield/ACTIVE` | Resume/status follow ACTIVE; roster if unmatched and no pointer (`choose`: epic vs patch); `--field` / `OF_FIELD`; `of fields` marks ACTIVE and lists open packs (`--json`); not a product subfolder |
| Binding requirement IDs | `.orderfield/REQUIREMENTS.json` | Index over SPEC; contrast cites `SPEC.md:N` |
| Optional procedure | Harness skill (same identity) | Skill beats child — do not spawn |
| Always-loaded leader verbs | `SKILL.md` short core | Hosts inject this file; table names every `of` verb; links the leader card |
| Compact leader card | `references/leader-card.md` (≤2 KB) | Loop + reading rules; read the card, then one verb file |
| Full leader procedure | `references/skill-appendix.md` index + `references/leader-card.md` + `references/verbs/<verb>.md` | Card + one verb file (pack / spawn / collect / close); index + one verb file ≤30KB each; not a second skill |
| Ac bounded slice | Packet (`of pack`) | Slaving function: fresh context, no parent history |
| Tools and what sits behind them (CI, logs, dogfood, board) | `docs/plans/<owner>/sources.md` (SourcesList) | Wave-0 explorer reads the file; leader packs its `result_ref`. Not SPEC |
| Exclusive product writes | `--owns-path` on packet | Same-wave overlap dies; cross-wave reuse is a note; pack WARNs when `--slice` names a path outside the write set (`owns_path_incomplete`) or an implementer omits `--owns-path` (`owns_path_empty`) |
| Specialist with disjoint work | Child + residual JSON | Parent consumes residual; child never sees parent chat |
| Session continuity after compaction | Disk | `of resume` + `auto_continue`; not chat memory |
| Origin of the opening harness session | `ORDER.origin` (optional) | One-line pointer on `of resume` / `of status`; kernel does not fetch or store the transcript |
| Leader narrative one-liner | `of checkpoint --summary` | Optional; packets/residuals remain authority |
| Durable checkpoint (compaction analog) | Packet isolation + SPEC | Packets must not carry parent transcript; ref-load SPEC only |
| Deictic go-ahead, same session, no ORDER (`dale` / `do it` / `as discussed`) | Leader reconstructs the prior request into `--source` / `.orderfield/ingest.md` | `--source "dale"` compresses the contract. If the work fits this agent, skill beats child — do not open a field. |
| Deictic go-ahead, ORDER already open | Steer: `of resume` → execute `next` | Not `of spec --amend "dale"` and not `of init --force` |
| Deictic go-ahead, new session / compacted, no ORDER | Ask for the actual brief or refuse to init | Do not invent SPEC from chat the leader no longer has |
| Optional harness-reported usage | `residual.usage` → `of status --json` `reported_usage` | Provenance only, never a budget or score; omit when the harness reported none |

Kernel: `of init --source` / `of spec --amend` / `--revise` print an advisory **note** when the text looks like a go-ahead; SPEC is still written. Expand and `--revise-file` if a deictic already landed.

## Model-experience CONTEXT (per packet)

Pretend you are the child harness. You want **raw artifacts**, **documented tools**, and enough context to choose what to read. A leader-curated digest is not your only world. Packet **CONTEXT** is pointers (`spec_ref`, repo paths, SourcesList rows, what sits behind each command). It is not pasted summaries that replace those sources. Field-level tool inventory is [SourcesList](design/sources-list.md) (`docs/plans/<owner>/sources.md`); wave-0 explorer triage is the recipe in that doc—this section is **per-packet** discipline only.

| Good CONTEXT | Bad CONTEXT |
| --- | --- |
| `spec_ref`; `src/billing/rates.py`; `docs/plans/acme/sources.md` (read the `gh` row, then `gh run view …`) | Three paragraphs summarizing billing rules the child never opens |
| `evals/fixtures/foo.md`; run `python3 -m unittest tests.test_foo` per VERIFY | Leader’s mental model of the test file copied into `--slice` |

## Compaction analog (low priority)

Eve compacts model context inside the harness. Orderfield compacts **reasoning**, never the contract:

- Packets fit on one screen; SPEC may be long but is never silently rewritten. `of render` / `of handoff --packet` compact the prompt ORDER view to id/rev/mission/phase/spec_ref plus a line to read ORDER.json for constraints, backlog, and workspace. The canonical packet file stays full. `of handoff` without `--packet` is the mid-epic field packet (next + in-flight paths); it does not unpack the field.
- Nonempty scratch + missing residual → continue the packet (`HOLD`), do not repack.
- `of checkpoint --summary` is episodic leader memory, not a substitute for residuals.

## Session budget cut → handoff (harness recipe)

Orderfield does not measure tokens, run hooks, or supervise processes. A harness/repo hook owns the session budget. It warns near the limit, then stops the
turn at the cut. Example thresholds are 150k context proxy, 2 compactions, or 10M input
tokens. The measured Grok Build `usage.json` / `grok-session-tally` recipe is in
the doc below. At the cut the leader runs `of handoff`; a fresh session runs
`of resume` and executes the printed `next`. A packed child writes its
residual; if the cut lands before the residual, nonempty scratch stays in
flight and the leader continues the same packet. Polling stays one bounded wait
(`of pulse --wait --timeout 90` once; no repeated 90 s timeouts), prefer
harness `notify_on_output` shells, and batch read-only calls in one turn. One
task/issue per field or phase. The full recipe, including CI event routing and
Stop/goal circuit breakers, is
[docs/harness-budget-handoff.md](harness-budget-handoff.md).

## Out of scope (by design)

Orderfield does not park compute, run Workflow SDK steps, or host NDJSON session streams. Harnesses own process lifecycle; the field owns the contract on disk. `ORDER.origin` is a pointer to the opening harness session, not a transcript store and not resume authority.

## Surface diet (0.11.0, SCL-006)

`SKILL.md` stays the always-loaded core: 18,993 B, under the 19,000 B product target and the 20,000 B hard cap (`SkillSurface.CORE_TARGET_BYTES` / `CORE_MAX_BYTES`). The old 117,666 B single appendix is now a 1,044 B index. The appendix also holds a 1,194 B compact [leader card](../references/leader-card.md) (≤2 KB) and six verb files under `references/verbs/`. A verb reads the index and its one file; every route is measured against 30,000 B by `SkillSurface.verb_errors` and `python3 scripts/skill_surface.py`.

| Verb route | File | Load bytes (index + file) |
|---|---|---:|
| resume, status, init, new, spec, doctor, fields, handoff, learn, gc, migrate, worktree, checkpoint, validate, models, eval | `references/verbs/resume.md` | 28,018 B |
| pack | `references/verbs/pack.md` | 25,226 B |
| spawn, pulse, progress, stop | `references/verbs/spawn.md` | 21,868 B |
| collect, integrate, contrast, patch, phase, next-wave | `references/verbs/collect.md` | 15,256 B |
| close, close --checklist, issue | `references/verbs/close.md` | 29,366 B |
| flags / where things live / 0.10.0–0.9.1 cuts | `references/verbs/reference.md` | 10,923 B |

Before (one file): every verb read 117,666 B. After: max verb load 29,366 B (close), 75.0% smaller than the single file. `evals/fixtures/skill-half-life.md` binds the combined appendix surface (126,695 B, index + leader card + verb files) so growth still fails the half-life gate. `scripts/living_map.py` and `scripts/skill_artifact_prove.py` scan the combined split surface using the single `SkillSurface.APPENDIX_PAGES` order. The installed oracle keeps an identical fallback tuple when `skill_surface.py` is absent. `docs/audit/check-claims.py` scans the index and every verb file for theater. Install payload size is measured by `tests/test_packaging.py` (2,001,935 B / 73 files measured, 2,002,135 B ceiling = +200 B; `scripts/check_agent_lessons.py` re-measures it). The 0.12.3 lockstep updated `references/verbs/spawn.md` and `references/verbs/close.md` in place. It added adapter trust/sensor/resume/stream facts, model fast-variant guard, Orchestrator/swarm boundary, and Orca cleanup order. It added no new skill pages. The 0.12.4 #476 lockstep leaves the reference verbs and appendix unchanged (combined appendix surface still 119,442 B) and re-measures the install payload. The 0.13.0 lockstep adds the 1,194 B compact [leader card](../references/leader-card.md); combined appendix surface is 122,796 B. It keeps `SKILL.md` at 18,993 B under the 19,000 B target and re-measures the install payload. The 1.13.1 lockstep updates normative docs and `of` human text for the writing standard and re-measures the install payload. The 1.13.2 docs/skill sync adds no new skill pages; it documents the read-only `of spec` view and doctor version cache. It updates the appendix surface to 122,847 B and re-measures the install payload. The 1.13.3 lockstep ships those docs and skill references in the tag-pinned surface. It changes no kernel behavior and re-measures the install payload. The 1.14.0 lockstep adds supervision, `of progress`, and `of stop` to the spawn and close verbs.

## Audit closure (0.11.1, #464/#459/#460)

The 0.11.1 lockstep adds no new skill pages or context surface. The `SKILL.md` cut row names the audit closure while the core stays 18,947 B under the 19,000 B target. #464 covers unchanged tracked/untracked/ignored dirty baselines with churn still failing `ScopeWrite`. #459 folds owns-path dedupe and `ScopeWrite` matching on Darwin/Windows (Linux stays case-sensitive). #460 pins leader-key create and WAL synced/blob/hardlink writes with `dir_fd` + `O_NOFOLLOW`. Proof: `tests/test_kernel_field.py::ReadOnlyExplorerDirtyBaseline`; `tests/test_kernel_pack.py::CaseFoldOwnsPathCollision`; `tests/test_reaudit_gaps.py::CaseFoldCollectMatching`; `tests/test_hotpath_cuts.py::HotPathCutTests`.

## Read path and resume size (0.11.0, SCL-001/SCL-005)

One authenticated WAL snapshot per command removes repeated manifest reads and the per-child `git ls-files` call from `newest_mtime`. At 50 packed children `of resume` text is 2,613 B (summary plus action rows, vs 20,651 B baseline). `--json` retains the full 20,171 B detail. Measurements: `docs/plans/scale-100x/after.md`; gate: `python3 scripts/bench_of.py --scale-gate --json`.
