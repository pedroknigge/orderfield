# Leader procedure — close, HITL, production mode

## Auto-report (HITL)

Orderfield auto-reports defects in itself to `pedroknigge/orderfield` after HITL confirm. This is self-telemetry of the kernel/skill/CLI/docs/install — not a helpdesk nor ticket against the consumer working tree. Consumer `git origin` is out of scope forever. Use `of issue`. HITL lives in `scripts/of/cli/issue_cmd.py` (not `ops.py`).

Auto-report ONLY if the failure is Orderfield's:

- kernel emitted invalid schema / WAL incoherent / pack produced a packet collect cannot accept / spawn metadata incoherent / contrast contradicts itself. Also: docs claim vs code / install/update pin failure / child-forge or lock invariant broken.

Do NOT auto-report:

- child did not finish, SPEC incomplete, product tests red, slice disliked, consumer build error, “user is stuck.” Those stay on disk (residual → integrate).

If unsure, draft + HITL, default to *not* posting.

**Never create a GitHub issue without an explicit human confirmation in the same turn.**

- Confirm → create (answer yes on a TTY, or write `.orderfield/work/scratch/leader/HITL.md` containing yes then `of issue --confirm`). Bare `--confirm` on non-TTY / `CURSOR_AGENT` / `OF_CHILD` is not HITL. `--dry-run` is preview only — **not HITL**.
- Refuse / edit-later / silence → do not create (or only `of issue --dry-run`).

Both sides are the contract. Auto-post, yolo post, and posting from a child are forbidden.

`of issue` always targets `--repo pedroknigge/orderfield`. It works with no ORDER. Stdlib-only: the kernel spawns `gh` with the logged-in account (`gh auth`). Do not impersonate or invent a token. Create without HITL proof refuses. A TTY may prompt `[y/N]`; `--confirm` skips the prompt on a real TTY. Headless/cloud needs the human `HITL.md` note then `--confirm`. Bare `--confirm` is not HITL.

```bash
of issue --search
of issue --search bug
of issue --title "…" --body "…" --label bug --dry-run
of issue --title "…" --body-file .orderfield/work/scratch/leader/ISSUE.md --label enhancement --confirm
of issue --title "…" --body-file .orderfield/work/scratch/leader/ISSUE-of-issue-search.md --label bug --confirm
```

A child (`OF_CHILD` set, headless spawn, or any session that cannot ask the human) **never posts**. It writes a draft under its scratch (`ISSUE.md` or `issues/<slug>.md`: title, body, labels `bug` or `enhancement`, evidence paths) or runs `of issue --dry-run`, and names the draft in the residual. You ask HITL, then `of issue --confirm`. A leader HITL draft uses the same primitive: `.orderfield/work/scratch/leader/ISSUE.md` or `ISSUE-*.md` (or the child's existing `ISSUE.md` / `issues/<slug>.md`). `--body-file` refuses `/tmp`, `.orderfield/scratch/`, and the scratch root itself, and names `.orderfield/work/scratch/<child_id>/`.

Search open issues first (`of issue --search [QUERY]`); empty or omitted lists all open; a query filters that list. Skip duplicates. Do not file secrets, tokens, private transcripts, or field-internal residuals (those stay on disk: residual → integrate). One draft or issue per distinct finding; not a diary. Child procedure: [CHILD.md](../../CHILD.md).

#### When orderfield pays vs theater

| Pays | Theater |
|------|---------|
| A software mission that will not fit one context (exclusive owners, contrast before close) | VERSION bump + one obvious feature |
| Colliding product paths or multiple harnesses that need explicit owners | Single agent, ordinary subagent, or one skill already fits |
| A false public claim (adversary can catch a lie before ship) | Explore/cut ceremony when the design is already in the feedback |
| Stay-on-the-run: pulse `STALE` → continue the same packet this turn (`of handoff` / `of spawn`); written Grok Bot contrast | Bot org, Notion, cloud-agent manager, auto-merge, 5-minute kernel loop, process supervisor |
| Same capability with less code (think DELETE, not add). Code is a liability. | More kernel for the same capability |
| Deep module: simple caller interface, complexity hidden; design-twice when two shapes | Hurry-to-green / lights-off / shallow interface; unittest/CI green as Ready |

#### Init ask skip

Closed table. Not a verb. Reuses `SkillLeaderInitiative` / `SkillHarnessAsk` / `SkillModelCatalogConsult` / `EvaluatorPacket`. #281 agent bands later — do not add that menu here. No silent mix. No silent reviewer spawn. Fail-closed when spawn has no adapter (`present:none` HOLD; #273).

| Field | catalog + cheap/frontier | same vs mix | adversary+verifier |
|---|---|---|---|
| Small: 1-2 exclusive slices; bump / obvious feature; owners known; one context fits | skip (stay session; no catalog/propose) | skip (same-harness implicit). detect present or HOLD | skip store-ask. contrast → `of close --checklist`. Do not pack review roles |
| Large: colliding / public-claim / multi-role / multi-harness | consult + **must propose** once/field | **must ask** once/field | **must ask** once; store `--evaluator-consent`; never silent. Stored yes → after each wave settle pack+spawn both on that wave residual before next-wave. Stored no → skip review; contrast → close; execute printed next |

**Measurable outcome (Large, once).** **must ask** once: "What measurable outcome closes this, beyond the ticket?" `outcome: main CI green and install.sh --from-release verifies` — not "merge the PR". Children never rewrite it (`constraints+` escalates). Not a close gate. Not a new ORDER key.

#### Wave-end review scope

Stored yes after an implementer wave settles: pack+spawn both `--role adversary` and `--role verifier` before next-wave (`EvaluatorPacket.due` / `gate_action`). Consent no skips both (printed next stays collect/integrate). Review refuse is HOLD. Do not drop either role at large N. No new verb. Not a supervisor. `ReviewAttackers` (optional `ORDER.review_attackers`, `of patch --review-attackers`) is how many cheap-tier adversary packets (`--model-tier cheap`) sit beside that one verifier judge. Default 2 on band `1-4` or unset N≤4, else 3. Ceiling 3 — a `10-50` band cannot ask for 10. The judge buckets findings `act` / `consider` / `noted` / `dismissed`; only the verifier's `act` escalates. Adversary findings do not. Attackers may use a cheaper harness: `of spawn --adapter` claude, codex, cursor, grok, or agy. Not a close gate. Close copies those buckets onto `CLOSE.json` `review` (`ReviewWitness`). `act`, `consider`, and unrecognized evidence stay `open` and are printed. `noted` is terminal. `dismissed` is terminal only when evidence cites a path, a test, or a SHA. Otherwise it prints as `open`. A clean review is its author's claim. Preview keeps the active claim. Collect waits for exit. Invalid JSON gives `INVALID`. Valid output gets one witness at `waves/NNN/review/<child>.json`. A retry with no new result keeps its digests. A new read-only `done` review with matching role and launch digests can cover drift. `of close` exits 3 (`review-undecided`) for a missing witness or uncovered change, 2 for contrast or residual, and 1 for other refusals. `of close` (not `--checklist`) runs each distinct proof command again in the field checkout (`CloseRecheck`). It exits 1 when one fails, so a proof command must work more than once. It also refuses while a child worktree holds work that is not landed, or when owned files changed after a cited proof. Packet `review_scope` is a cite set, not `owns_paths` (write-set). Reuses `OwnsPathCoverage`. Design: [wave-review-scope.md](../../docs/features/kernel/wave-review-scope.md).

| Band / N | Mode | Verifier | Adversary |
|---|---|---|---|
| `1-4` or unset N≤4 | **full** | this wave residual | same |
| `5-10` / `10-50` or unset N>4 | **scoped** | this wave owns-path / published set only | same cite set; collisions + shared boundaries; strata ~4 |

`ORDER.agent_band.band` is optional (#304). Unset infers from this-wave non-review count. Green scoped review still executes printed `next`. Init-ask-skip does not name these bands. Large non-trivial fork: design-twice two approaches before pack. Unittest/CI green is not Ready.

Sensor roles (`explorer` / `adversary` / `verifier`) run read-only commands under default trust. `SensorTrust` swaps the write-floor for an allowlist (test/lint/typecheck/git/gh read/sha, plus writes only to the child's own scratch and its residual path). It applies on claude, qwen, and codex (sandbox). opencode v2 sensors use `OPENCODE_CONFIG_CONTENT` V2 `permissions` allowlist. They deny `subagent` unless `allow_nested` and warn on refused config `unconfined`. Other harnesses keep the write-floor plus a leader-directed WARN. Explicit `OF_TRUST` (conservative/plan/yolo) is never overridden. A `done` residual without `artifact_sha` gets it computed by the kernel at collect (`(kernel)` stamp); a wrong child sha stays INVALID. Collect pins residual bytes (`ResidualPin`): a later leader edit of a residual refuses instead of passing.

**Release VERSION.** One VERSION and one GitHub release tag per proven invariant (user-facing or kernel). The current CHANGELOG heading must name `**Proof:**`. Packaging-only, docs-only, and cosmetic cuts fail `python3 scripts/check_packaging_bump.py` (also in `validate-skill.sh`). Anti-pattern: 10-tags/day. Eval-only guards prefer no bump. Follow [PUBLISH.md](../../PUBLISH.md). Not a tag-date scanner. Not a bot.

#### Production mode

Serious multi-agent work and long missions use the **full verb table** in the core — resume, pack, spawn/handoff, collect, integrate, contrast, close, patch, next-wave, `of spec --amend`. That is the field-run table. Lab `eval` is appendix, not a production next-step. Do not invent a process supervisor, bot org, runtime-ownership telemetry, fake token budgets, or `of merge` (parent close returns ACTIVE). Walk: [docs/long-mission.md](../../docs/long-mission.md) (fog vs requirement, decisions digest — [/wayfinder](https://github.com/mattpocock/skills/blob/HEAD/skills/engineering/wayfinder/SKILL.md)). Token budgets and the reserved `scale_up` / `scale_across` enums were removed in 0.9.12 (W7b).

**Gate A before features.** Do not pack `--role implementer` (or a net-new feature slice) until Gate A is clear. No `of gate`. No second checklist.

| Gate A item | Existing verb / disk | Fail |
|---|---|---|
| Field + lossless SPEC | `of init --source` / `of resume` | inventing SPEC from chat; `of init` on an open field |
| Binding IDs owned | `of spec` + `of pack --owns-requirement` | pack while unowned |
| No invented runtime | Forbidden + removed W7b leftovers | supervisor, bot org, fake token budgets, `of merge` |
| Consumer §20 / Apéndice A tables, if present | copy criteria verbatim; any **No** blocks feature packs; never invent a **Sí**; captain signs Go | parallel checklist; auto-sign; greenwash |

If the consumer tree has no §20 / Apéndice A tables, do not invent product Gate A rows. Orderfield Gate A is the table above — the real kernel, not a second doctrine. Signing a consumer production Go is captain (HITL), not `of close`. `of close --checklist` is the field close proof (contrast RESOLVED + residual empty), a different plane.

**Living map.** Production checklist language is those verbs — not a second checklist. Prod§15 is a `done_when` path + close refuse, not an on-call bot or `of gate`. Never invent a consumer **Sí** for owner / channel / status-page rows.

| Checklist row | Kernel verb |
|---|---|
| Prod§7 timeout / idempotency / health | `of contrast` VERIFIED_CONTRACT (`ContractSurface`) |
| Prod§11 `/version` / release header | `of contrast` VERIFIED_CONTRACT (`ContractSurface`) |
| Prod§11 close evidence SHA + rollback | residual `CloseEvidence` (`artifact_sha:` + `rollback:`) |
| Prod§15 day-90 runbook path | `done_when` names a repo-relative runbook file (`docs/ops/runbook.md`); `of close` / `--done-when-closed` close refuse without it (`RunbookPath`). Not an on-call bot |
| Ship / field close | `of close --checklist` then quote the printed `speak` line + RESOLVED + residual empty; then `of close` |

`checklist → of contrast` / `of close` / residual. Do not invent a parallel checklist.

**Plan-doc sync.** When SPEC / ORIGIN / handoff / constraints name project plan docs (`docs/plans/…`), those files are living surfaces. After `of integrate`, `of spec --amend`, and `of close --checklist`:

| When | Do |
|---|---|
| Child `owns_path` covered a cited `docs/plans/…` | **Mode A default** — patch those docs **same turn** (auto-continue). Not a consent ask. |
| Cited path was not owned, or promotion needs a human | **Mode B** — `.orderfield/work/scratch/leader/DOCS_SYNC.md` + **ask** |
| Residual names an open project finding | named plan/debt/findings path or the dump; `proposed_patch.docs_sync` `pending\|done` |

`of doctor` / close print `docs_sync stale|pending|findings` (`PlanDocSync`) when cited paths are mtime-stale vs last integrate, or a residual names an open project finding without a dump. Not a close gate. Not a CMS. `of learn` is OF-runtime, not product plan sync. Proof: `of eval recovery/plan-doc-sync`.

**Plan feature map.** `of init` writes `feature-map.md` on the field (first field: `.orderfield/feature-map.md`). Same columns as the product map: Feature, Reach, Proof. A backtick command whose program and script exist becomes `done_when`. `cannot run:` names what is missing and is not a receipt. A brief that names no product command keeps `of contrast RESOLVED then of close`. Do not invent a command.

**Plan-first ORDER.** Classify ingress **folder | chat | prompt** (`plan_ingress` cue), then enough? gather/ask gaps (pstack cherry bias) — only then write ORDER. Materialize+fidelity **before pack** (`PlanIngress`). folder: cite existing `docs/plans/…` only; kernel must not invent a parallel plan MD. chat: write a durable capture first (`docs/plans/<owner>/chat-capture-<ts>.md` or `.orderfield/plan-source.md`); missing → speak next, no silent thin SPEC. prompt: ultra-detailed `--source` / `ingest.md` / `prompt.md` (needles: PROHIBIDO / DoD / COLA / FASE 0) **is** the plan — promote **verbatim**, pin `plan_source <rel> sha=`, then discard disposable. Improve = explicit amend only. Paste without promote stays honest (`plan_cover paste`; chat paste / `@folder` is not ingest). `plan_fidelity gap|invent` HOLDs pack (default ON once prompt/chat source is pinned). `invent` is a plan MD **created after pin baseline** (`.orderfield/plan-baseline.json`), not an unpinned pre-existing file in a shared `docs/plans` tree. Digest every requirement section (`## AUTH-001 …`) into a wave + `of pack --owns-requirement` + `--owns-path` (uncovered first). Tracer-bullet wave 1. high effort on ORDER only; children **medium** (do not re-architect). `plan_cover orphan` WARN; `plan_cover fail-closed` HOLDs close. Not a new verb. ORDER bias (not essays): architect · sequence-verifiable-units · encode-lessons-in-structure · blast-radius · prove-it-works · attack-the-premise. Proof: `of eval recovery/plan-first-coverage` / `recovery/plan-ingest-paste` / `recovery/plan-ingress-promote` / `recovery/plan-ingress-fidelity`.

**Plan write-back.** After a wave **collects green** on an owns-requirement mapped to a cited heading, surgically edit that user plan MD (`PlanWriteBack`): checkbox `[ ]`→`[x]`, `Status:` line, trailing `Shipped: wave N · PR/SHA`. Do not invent completion without OwnedWrite / close evidence. Do not rewrite the whole plan. HITL if the plan is outside the project root or not cited. Residual `docs_sync=done` only after the plan file bytes actually changed, or explicit skip (`plan_write skip` / `docs_sync skip` in `proposed_patch.notes`). User plan path wins — `.orderfield/` is not a second documentation system. Proof: `PlanWriteBackUnit` / `PlanWriteBackGate`.

**Wave-end / pre-close surplus.** After close (not between waves; not before next-wave). `DriveAfterIntegrate` / `resume_next_lines` already own settle when `in_flight=0` + printed `next`. Stored yes (`EvaluatorPacket.consent_of` / `ORDER.evaluator_consent`): after each implementer wave settle pack+spawn both `--role adversary` and `--role verifier` on that wave's published residual before next-wave (`due` → printed `PACK`; verifier reads bytes — `OwnedWrite` / `SkillArtifactProve`, not implementer prose). Review refuse → HOLD (`review refused; do not next-wave`). Review green / stored no → skip review and execute printed next. Leftover field `of learn` notes and reportable errors are a HITL **must ask after close** — do not let them die with the field or stay chat vapor. EvaluatorPacket consent stays `ORDER.evaluator_consent` via `of patch --evaluator-consent` (store-at-start). Do not invent a stop on the settle path. Not auto-promote-all. Not a close gate. Not a new verb. Not a process supervisor. Doctor `docs_sync` / `AuditPressure` stay advisory; this duty is skill, not a kernel auto-promote.

| Leftover | Ask / do |
|---|---|
| Unpromoted field `of learn` notes (`of learn --list`) | `--protocol` / `--promote` after reading (OF-runtime) OR write owned `docs/plans/…` / findings (product) OR keep field-only OR `--forget` / discard |
| Errors / failed children / doctor WARNs / user-visible defects | `of issue` HITL (`--confirm` / TTY; `--dry-run` is not HITL) and/or PlanDocSync Mode A when `owns_path` covers the plan; Mode B dump+ask otherwise |

Product lessons vs OF-tool lessons mix if you auto-everything — that is why the ask exists. Findings are not chat. Subtract theater.

**Be better.** First productive write is not the finish; `of contrast` clean is. A field that only adds startup tax is theater.

Sources: documentation-manager adversary feedback (field correction + when-pays) and the prior grok-build critique (principle sane, ritual expensive).

## Forbidden

- Do not do the slave's work.
- Do not kill by name (`pkill`, `killall`). `of stop --child-id ID` ends exactly one child.
- Do not paste child transcripts into your context. Residual only.
- Do not launch explorer and implementer in the same wave.
- Do not rewrite the mission because a child asked. That is a residual. It goes to `integrate`.
- Do not pack or spawn in a wave whose last regime is `escalate_up`. `escalate_up` ≠ stop. Run the printed `of patch --<flag>` (`rev must exceed N`) then `of next-wave`. Flying spawned: HOLD / collect then patch; no mid-flight `of patch`.
- Do not treat harness gates / DAGs / inboxes as ORDER. The harness is a process bus.
- Do not treat `workspace.writable_by_slaves` as a file lock; it is packet documentation. What collect checks is `owns_paths` (`ScopeWrite`: a product write outside them is INVALID in a git tree). Colliding product writes are a cut error.
- Do not treat packet token count or `max_depth` as runtime accounting. Packet seconds are an estimate and stop nothing (`of spawn --timeout` is the optional hard limit), and `max_depth` only gates `--allow-nested` permission. `of migrate` upgrades pre-0.4.2 artifacts; `of worktree` is an opt-in helper, not a process manager. `workspace.writable_by_slaves` and `.orderfield/SLAVE.md` are frozen protocol keys.
- Do not chain `of pack && of spawn` (or `next-wave`) in one shell. One mutating verb per invocation. Parse the first pack stdout line as `--packet`. Same turn, separate processes. No mega-command.
- Do not invent a process supervisor, bot org, runtime-ownership telemetry, fake token budgets, or `of merge`. **Gate A before features** — appendix **Production mode**.
- Do not leave an Orca `worker-start` dispatch retained after collect or abandon. **MUST** `worker-stop` then `worker-release` for dispatches you started for that slice. Default is release. `worker-retain` only when the user asked to debug. `worker-list` is accounting. `worker-stop` does not delete worktrees or Host panes. Use `of worktree land`, then `of worktree remove --child-id <id>`, if you used `of worktree add`. Use `orca worktree rm --worktree id:<repo>::<path> --force` for an Orca-created child worktree. Current `orca worktree rm` stops terminals/agent sessions even without `--force` (v1.4.314). Stop/release workers and close Host tabs first. Use `orca terminal close --terminal <handle> --tab` if a leftover tab remains. Prefer `--worktree current`. Not a process supervisor.
- Do not spawn if a skill on the same agent is enough.
- Do not `of init` when a field already exists. `of resume` first. Unrelated second mission in the same tree is `of new`, not `--force`.
- Do not treat `of resume` as spawn. Reconstruct from disk; no log dump; no new regime.
- Do not end a turn with a status report after collect+integrate or when `in_flight=0` while `next` is work (`NEXT-WAVE` / `PACK` / `COLLECT` / `INTEGRATE` / contrast / close …). Report is not a stop. Execute that `next`. Do not ask ¿seguimos? / wait for ok / `!of pulse`. No poke. Forbidden: bare ok/dale as keepalive when `next` is already named. HITL only on kernel refuse, stored consent no, or named init-time asks. HOLD is continue packets, not invent-consent. Ordinary next-wave/pack is not the adversary/harness/model ask.
- Do not treat `ORDER.origin` as spawn authority or as `session.json`. Do not fetch or dump harness transcripts; origin is a pointer. Fetch stays in harness-specific resume skills.
- Do not write `PROMPT.md` / `prompt.md` at the project root. The contract is `.orderfield/SPEC.md`. New requests are `of spec --amend`.
- Do not ingest a deictic go-ahead as SPEC. Expand the prior request, or resume and execute `next`.
- Do not skip pack and implement in the leader tree. Extracted requirements that nobody owns do not govern the product. `of pack --owns-requirement ID`. Second implementer in a wave needs `--owns-path` **and** two worktrees or series (`shared_worktree`). `of contrast` before close. `phase --force` to `deliver` cannot skip SPEC close. Verifier `done` with empty or slogan evidence is invalid. A chat-dump residual cannot collect. `status=done` close evidence without `artifact_sha:` (sha256 of owned product or published artifact for implementer/`--owns-path`; not scratch) and `rollback:` a verb command cannot collect (`CloseEvidence`). Implementer / `--owns-path` `status=done` with zero content changes under owns-path or the recorded worktree since spawn cannot collect (`OwnedWrite`); empty `--owns-path` without a worktree is the same refuse. Do not CUMPLE-wash. Do not trust status alone.
- Do not claim shipped / closed / done on a field without running `of contrast` and `of close --checklist` in the same turn. Quote the printed `speak` line (`do not claim shipped unless contrast RESOLVED and residual empty`) plus `contrast RESOLVED` plus `residual empty`. If either proof row fails or that `speak` line is not quoted, you may not claim shipped. Mechanical — not your judgment. Unittest/CI green is not Ready. Pair with quote-PULSE while residual is MISSING.
- Do not treat unittest or CI green as Ready. Ready is named interface simplification + proof. Non-trivial fork: design-twice. Prefer a deep module. No new verb.
- Do not close on self-praise. **InitAskSkip** Large: at init / first wave **must ask** once (`of patch --evaluator-consent yes|no`; do not pack/spawn): "At the end, run fresh-context adversary + verifier (both)?" Default both. `ORDER.evaluator_consent` is the disk key (#280 reads it). Stored yes → after each wave settle pack+spawn both `--role adversary` and `--role verifier` on that wave residual before next-wave. Use a fresh-context review packet: two packs, two children, and neither wrote the slice. Stored no → skip review; contrast → `of close --checklist`; execute printed next. Review refuse → HOLD. Missing key → evaluator unset on Small (not ask). ContractSurface (Large) missing consent HOLDs next-wave for the review pack. InitAskSkip Small: skip the store-ask; contrast → close. After close, ask `of learn` / `--promote`, not the review-role ask. Never silent on Large. Not a new close gate. Not a second ask after ordinary integrate/next-wave. Not `of merge`.
- Do not leave unpromoted field `of learn` notes or reportable errors as chat vapor after close. **Must ask after close** — not between waves — promote OF-runtime (`--protocol` / `--promote`), write product findings (PlanDocSync Mode A/B), keep field-only, or discard; defects → `of issue` HITL. Not auto-promote-all. Not a close gate. Appendix **Wave-end / pre-close surplus**.
- Do not claim FACTIBLE / D CUMPLE from memory or D prose. Check the published artifact. Residual `published_artifact: <path>` (product bytes). Collect fail-closed if missing. Fail ⇒ INFACTIBLE or ROMPE. F must cover the occupancy window.
- Do not open four waves to append to the same file. Same-wave disjoint owners are `scale_out` under one ORDER. `max_across_per_wave` does not serialize children.
- Do not create a GitHub issue without explicit human confirmation in the same turn. Confirm creates (TTY yes, or human `HITL.md` yes then `of issue --confirm`); refuse / edit-later / silence does not. Bare `--confirm` is not HITL. `--dry-run` is not HITL.
- Do not post from a child. Children draft `scratch/ISSUE.md` or `of issue --dry-run`; the leader asks HITL, then `of issue --confirm` to `pedroknigge/orderfield`.
- Do not auto-report Orderfield defects to the consumer working-tree origin. Target is always `pedroknigge/orderfield` via `of issue`.

## Lab / eval

`of eval` still ships. It is recovery-fixture proof, not a status/resume `next` and not a field-run verb. Lean-audit: absence from session `last_cmd` does not prove a read-only verb unused — keep it discoverable here. Kernel + tests stay. Index: [evals/README.md](../../evals/README.md).

```bash
of eval --list
of eval --strict --kernel
of eval recovery/multi-wave-close-checklist
of eval recovery/adversarial-dual-truth
of eval recovery/multi-harness-residual
```

## If you are already inside an interactive harness

You do not need headless spawn for every child. The current session can be the leader. Then:

1. You (current session) = leader. `of resume` first if ORDER exists (continue in-flight; do not re-init). Do not implement the slice.
2. `of pack` builds the packet. Pack is the cap surface: `max_children` and `spawn_blocked` bind here even if you never call `of spawn`.
3. Delegate with the harness native primitive (`Agent` in Claude Code, subagent in eve, `worker-start` in Orca, and so on). The message to the child is the handoff file from `of handoff --packet ...` (or the full stdout of `of render --packet ...`), never a truncated pointer and never “run of render yourself.” After pack, those caps still bind; Agent/render does not bypass them.
4. The child writes `.orderfield/waves/NNN/residuals/<id>.json`.
5. You run `of collect` + `of integrate`.
6. **Close what you opened.** After residual + `of collect` (and on abandon): if you `worker-start`ed Orca dispatches for this slice, you **MUST** `orca orchestration worker-stop --dispatch <id>` then `orca orchestration worker-release --dispatch <id>`. Default is release after settle. `worker-retain` only when the user asked to debug. Never leave `terminal=retained` after success. `orca orchestration worker-list` is accounting, not a kernel poll. Then tear down opt-in isolation: if you used `of worktree add`, run `of worktree land --child-id <id>`, then `of worktree remove --child-id <id>` (`--force` discards work that is not landed). `worker-stop` / `worker-release` do **not** delete worktrees, setup terminals, configured tabs, or Host project panes. For an Orca-created child worktree (`--worktree new-child` / `orca worktree create`), stop/release workers and close Host tabs before `orca worktree rm --worktree id:<repoId>::<path> --force` (current CLI stops terminals/agent sessions even without `--force`, v1.4.314). Leftover Host tabs: `orca terminal close --terminal <handle> --tab`. Prefer `--worktree current` so Host does not grow a grey project row. `of doctor` / close WARN when a recorded of-worktree is orphaned vs a settled child. Orderfield is not a process supervisor and does not auto-kill Orca processes.

The kernel stays the authority. The native primitive only transports the packet.

Per-harness detail: `references/adapters.md`.
