# Leader procedure — pack

**Read diet.** [Leader card](../leader-card.md) + this verb file only; never re-read raw `ORDER.json/REQUIREMENTS.json`. Use `--brief` on resume/contrast and `--quiet` on `of patch` (`rev=N` only); compact `of spec` output shows rev + counts.

### 2. Cut slices that match the phase (optional when owners are obvious)

One phase at a time. Do not mix `explore` with `build`.

Official phases: `explore | cut | build | verify | deliver`.

**Cut is optional.** Skip a dedicated cut wave when exclusive owners are already obvious (for example kernel vs docs) and record them in `ORDER.constraints`. Skipping the cut wave leaves wave 1 empty: after `of patch --done-when-closed`, `of phase build` is legal — do not `--force`. Run cut when owners are disputed, paths or schemas are unowned, or an adversary would catch a missing write matrix. That is when the phase earns its keep. Grok-build: cut for two obvious slices is theater. Documentation-manager adversary run: cut pays when it stops a false claim.

### 3. Pack. Do not dump history

**Sources list.** InitAskSkip Large (multi-slice / multi-role / will not fit one context): before any implementer, write `docs/plans/<owner>/sources.md` (**SourcesList**). `<owner>` is a short product slug, not a harness. One file. Each row is a tool plus the path or command behind it (`gh run list`, `gh run view <id> --log`, a repo-relative log path, a dogfood path, `gh issue list`). The adapter uses its own tools. Do not require Claude Desktop, Claude Projects, or Tag. Do not put this inventory in SPEC (`spec_hash` would churn). InitAskSkip Small skips the file and the explorer.

The first pack is the wave-0 explorer. `of pack` stores it on the live wave (`waves/001` on a fresh field). The slice names the sources path. The explorer proposes packs (slice, role, owner) in `result_ref`. Leave `proposed_patch` null — an explorer patch is `ignored_patch` and does not land. The leader packs those proposals with exclusive owners. The leader does not pick tickets. No new verb. Design: [docs/design/sources-list.md](../../docs/design/sources-list.md). Walk: [docs/demo/sources-triage.md](../../docs/demo/sources-triage.md). Template: `evals/fixtures/sources-list.md`. Proof: `SourcesTriagePath`.

**Before `of pack` (throughput checkpoint).** Name these four; a dimension that does not apply keeps `n/a: <reason>`:

- **Blocking first steps** — gates that must finish before same-wave fan-out (DAG first; `domain → store` is not parallel).
- **Independent workstreams** — disjoint `--owns-path` / `--owns-requirement` only. Same-wave overlap dies; path independence is not dependency independence.
- **Shared mutable state** — HEAD/index, schemas, one file two writers. Split first (`of worktree add` or series). Serialize only for a real invariant.
- **Smallest safe decomposition** — one child when the write set is one, or why. Do not pack a whole phase. Recurring lessons go in `of patch --constraints-add` / `of learn --protocol`, not more SKILL prose.

**Slice fields (packet template).** `--slice` / handoff / CHILD carry the brief — not an orch inbox. CONTEXT is file/SPEC pointers, never the parent transcript.

| Field | Maps to |
|---|---|
| GOAL | `--slice` one sentence |
| SCOPE | `--owns-path` / `--owns-requirement` |
| CONTEXT | `spec_ref` + paths; never parent chat |
| ACCEPTANCE | one done-because-of fact + a real-surface exercise (prove-it; blast-radius one-fact) |
| VERIFY | commands / artifact the child names in residual |
| TIMEBOX | `budget.seconds` only. No token budget |
| FORBIDDEN | ORDER.constraints + packet `workspace.forbidden` |
| REPORT | residual shape in CHILD (`status` / `result_ref` / `residual` / `metrics`) |

**Evidence-box (one checkable unit per child/wave).** Files · Build · You see · Verify (artifact). Not essays. Not PR-lane / ten-live-lanes / audit-tick ceremony.

**Published artifact before FACTIBLE / close.** Missions that publish a cronograma / invariant table: after schedule/staff land, before FACTIBLE or `of close`, name `published_artifact: <relpath>` in residual evidence (product bytes, not scratch). Collect fail-closed if those bytes are missing or the oracle refuses overlap/occupancy. In-repo oracle: `python3 <skill>/scripts/skill_artifact_prove.py <published>` (not `of prove`). Failure ⇒ A INFACTIBLE or D ROMPE; do not CUMPLE-wash. Self-attack F must cover the required occupancy window (not a 2-line "no conflict"). Verifier / adversary packets read those bytes. Each schedule/staff/invariant unit greens before the next wave synthesizes RESULT. Proof: `SkillArtifactProve`.

```bash
python3 <skill>/scripts/of.py pack \
  --slice "map pricing models, do not decide the phase" \
  --role explorer \
  --requires-tool browser \
  --owns-requirement CLI-001 \
  --out .orderfield/waves/001/packets/p1.json
```

`--out` is optional. When set, it accepts the logical `.orderfield/waves/…` path **or** the physical `.orderfield/fields/<id>/waves/…` path `of pack` prints. Omit `--out` to write that same location.

`max_children` (default 4) is the parallel cap **in one wave**. `max_across_per_wave` is reserved leftover math; it does **not** serialize implementers. Pack multiple implementers in the **same** build wave when write sets are disjoint **and** each has its own git worktree (or they run in series):

```bash
of pack --role implementer --child-id state --owns-path src/store.py --owns-requirement LEASE-001
of pack --role implementer --child-id http --owns-path src/http_api.py --owns-requirement HTTP-001
of worktree add --child-id state
of worktree add --child-id http
```

**Disjoint `--owns-path` is not enough.** `--owns-path` is a file write-set. A git worktree has one HEAD and one index, shared by every process in it. Two implementers with disjoint files still overwrite each other's branch and staged files. Pack refuses `shared_worktree` when a second `--role implementer` is packed and no `of worktree add` is recorded for the unsheltered children (`of pack --force` shares one worktree anyway). Isolate with `of worktree add --child-id` for each, or spawn them in series (collect the first before the second starts). Same-wave overlapping `--owns-path` still dies. A second implementer in the wave **must** pass `--owns-path`. Cross-wave reuse of a path prints a note (`consider continuing <child>`) — not a lock. If the next work is the same files, that child is in-flight: continue from scratch; do not pack a sibling. Same `child_id` next wave: `of spawn` the new packet. Matching `scratch_bind` is not a second writer; do not `--force-spawn`.

**`--owns-path` must cover every path `--slice` names.** Tests and components count. Pack WARNs `owns_path_incomplete` when a slash-containing slice path sits outside the write set (packet is still written). Implementer with empty `--owns-path` WARNs `owns_path_empty` at pack and is `owned_write_missing` at collect unless a recorded worktree has a content change. Do not pack an incomplete write set and hope the child invents the rest — that is escalate-or-zero-writes theater. `of unpack --child-id <id>` then re-pack with `--owns-path` (repeatable). Distinct from collect-time zero owned writes (`OwnedWrite` / #251 / #252 / #286). Parallel ark-check of sibling WIP is project-harness noise — not an OF cut.

**Path independence ≠ dependency independence.** Same-wave implementers need disjoint write sets **and** no unresolved hard dependency on another in-flight packet. A DAG slice (`domain → store → cli`) is not parallelizable only because paths differ — pack for the **width** of independent work, not `max_children`. Example: `state machine + HTTP + docs` may share a wave; `domain → store → (cli | http)` does not.

Identify the invariant-dense slice **early** (not necessarily first): do not leave lease/audit/races for final integration.

The packet must fit on one screen. **The specification does not have to.** **Do not pack a whole phase as one slice.** ORDER may compress reasoning (leader chat, discarded alternatives, transcripts). It must **never** compress the contract (CLI, schemas, types, exit codes, invariants, deliverables).

**Do not write `PROMPT.md` / `prompt.md` at the project root.** Ingest the **verbatim user brief** into the field, never into the product tree. The brief is the work the user asked for, not necessarily the current message. A deictic go-ahead (`dale`, `hacelo`, `do it`, `go ahead`, `as discussed`) pointing at a prior conversation is **steer**, not a contract:

| Situation | Leader does |
|---|---|
| Same session, no ORDER, go-ahead | Reconstruct the prior request into `--source` / `.orderfield/ingest.md`. Do not init with the two words. If the work fits this same agent, skill beats child — do not open a field. |
| Same session, ORDER open, go-ahead | Steer: `of resume`, execute `next`. Do not `of init --force`. Do not `of spec --amend "dale"`. |
| New session / compacted, go-ahead, no ORDER | Disk only. Ask for the actual brief or refuse to init — do not invent SPEC from chat you no longer have. |
| Child | Packet only. Never parent chat. |

`of init --source` / `of spec --amend` / `--revise` print an advisory **note** when the text looks like a go-ahead; the SPEC is still written. Expand and `--revise-file` if you already landed a deictic.

```bash
# short brief (the actual request, never "dale"):
python3 <skill>/scripts/of.py init --mission "build LedgerLab" --source "<verbatim user request>"
# long brief (gitignored field scratch; discarded after copy):
# write .orderfield/ingest.md then:
python3 <skill>/scripts/of.py init --mission "build LedgerLab" --source-file .orderfield/ingest.md
```

That writes `.orderfield/SPEC.md` (lossless) plus a `spec_hash`. A product-root `prompt.md` left over from ingest is discarded. Mid-flight new requests are **amendments**, not a rewrite of the original and not a second root prompt:

```bash
python3 <skill>/scripts/of.py spec --amend "<new user request>"
# or: of spec --amend-file .orderfield/ingest.md
```

The original stays. The new request is a dated `## Amendment N` block. Requirement IDs continue (`CLI-003`, not a reset). To drop a requirement that no longer applies: `of spec --supersede REQ-001`. To reclassify a mis-declared surface (never public): `of spec --surface internal ID` (refused for a `CLI-` or `HTTP-` ID) — WAL records REQUIREMENTS.json; coverage stays. Do not `--supersede` to make the report look better. `--surface` without `--add` or ID refuses (no silent ignore). `ContractSurface` still cannot hide timeout / health / version. Full replace (rare) is `of spec --revise-file`; previous SPEC bytes go to `.orderfield/spec-log/` (episodic, dumped after 7 days). `of spec --add` / `--from-file` / `--extract` maintains binding IDs. **SPEC is truth. REQUIREMENTS is an index** (`origin` + `source.spec_line_*`); contrast cites `SPEC.md:N`. `of spec --add ID` leaves the ID visible in SPEC.md: if missing, it appends a dated binding line (original brief stays) and refreshes `spec_hash`. Extract is a conservative heuristic (`LEASE-` / `AUDIT-` / `IDEMP-` / `TIMEOUT-` / `HEALTH-` / `VERSION-` / `HTTP-` / `CLI-`); misses go to `--add`. **Pack with `--owns-requirement CLI-001`**. Pack without owners is refused while IDs are unowned. Exception: this `--child-id` already owns a binding requirement (continuation; exclusive owner across different children still dies). Invalid ids keep `PREFIX-001` (PREFIX must not contain `-`). A packet that owns REQ-001, REQ-027, REQ-031 and leaves idempotency unowned is the LedgerLab 0.5.0 miss. Render reference-loads SPEC.md; the slice is a cut of work, not a replacement of the brief. `of spec-diff` lists UNOWNED / UNVERIFIED / FAILED / ORDER_OMISSION. `of phase deliver` is refused while binding requirements are unowned, unverified, or failed. `phase --force` to `deliver` still runs those SPEC gates. The verifier reads SPEC, not only ORDER — otherwise a compressed field verifies a compressed product. Verifier `done` needs nonempty evidence that names what was checked plus a nonempty `result_ref` (`"all tests passed"` is invalid). Unit tests are VERIFIED_INTERNAL; a CLI/HTTP/file/exit-code requirement closes only as VERIFIED_CONTRACT (pair-shaped: `--both-sides`).

Do not copy the leader's thinking into the child. Shared procedure belongs in `ORDER.constraints` (`of patch --constraints-add`), not pasted into every `--slice`. Use `--requires-tool` to gracefully gate requests (for example in explore phase) if the chosen adapter lacks specific capabilities.

**Agent-band + multi-model (once per field).** At init / first wave **must ask** once (task-dependent; store `of patch --agent-band 1-4|5-10|10-50` and `--multi-model yes|no`, or pass the same flags on `of init`). Do not re-ask each wave (breaks auto-continue). That store sets max_children to the top of the range (`1-4` → 4, `5-10` → 10, `10-50` → 50). Pack refuses above that cap. The band does not launch the children; the leader still packs them. Task + adapters are the model ceiling, not a second cap. Children default **medium** effort on implementer slices (`adapter_hints.effort`; high is ORDER authoring, not a child slice). `of doctor` / `of init` print `ram_total_gb` (+ optional avail) and a suggested band from stdlib host RAM (Linux `/proc/meminfo`, macOS `sysctl hw.memsize`, Windows `GlobalMemoryStatusEx`). Leader host RAM is not a cloud/remote worker — confirm; do not silently size a VM. Optional low-avail note is WARN only, never a spawn refuse. Large-band scoped review is #282. No new verb.

**Per-task model hints (leader initiative).** **InitAskSkip** Large: when you understand a real multi-slice / multi-role wave (once per field: init / first pack), **consult** [docs/model-catalog.md](../../docs/model-catalog.md) (or `docs/model-catalog.json`) first. Then **must propose** a distribution in chat before packing. Example: "¿Distribuyo explorer/boilerplate/synthesizer en cheap y implementer/adversary/verifier/threshold en frontier?" Use the catalog's list prices and notes — do not assume smarter = more tokens or more expensive. On yes, write it — do not invent a model, do not silently switch. InitAskSkip Small (1-2 exclusive slices; bump / obvious) is not this beat. Never silent switch. No token budget exists.

```bash
of patch --model-hints field                 # or wave (this wave only); off clears
of patch --model-hints field --model-tier cheap
of pack --slice "…" --role explorer --model-tier cheap
of pack --slice "…" --role implementer --model-tier frontier --model opus
```

**Live models before recommendations.** Run `of models --adapter HARNESS --json` before any model recommendation, including efficiency rebalancing or a named-model suggestion in a small field. For a mix, query each harness. Require `status=ok`; surface missing/unsupported/error rather than recommending a static fallback. Read provider descriptions, efforts, defaults and alias resolution without guessing rank or selecting lexical “latest”. The static catalog is supplemental pricing with `last_checked`; new model prices remain unknown. A fresh harness process can still use the harness's own cache. Discovery does not write hints, ORDER, or change the consent procedure.

**Headroom before fan-out.** On a big task, before packing a mix, read `headroom` and `roster` on `of models --headroom --json` (no `--adapter`; opt-in because a probe may spend a turn). Each row is one harness: smallest-window used percent, reset time, source `orca`, `native`, or `none`. `roster` spends the most remaining margin in that smallest window first, then the earliest reset. Missing numbers are `sin dato`. They never block and never fail the command. Orca `account list --json` `rateLimits` wins when it is present; otherwise each installed harness is probed. Do not ask the user to run this. `of doctor` only points at the list.

`of pack --model-tier` / `--model NAME` is consent for that packet even without a field write. Field consent without pack flags inherits: explorer/synthesizer → cheap, implementer/adversary/verifier → frontier. Wave consent does not inherit after `of next-wave` — ask again. `of spawn` passes `--model` for claude / codex / cursor / grok / agy / opencode when the packet names a model (claude also maps cheap→haiku, frontier→opus). Cursor has no cheap/frontier alias (catalog: no frontier row). Spawn `--adapter cursor` with a consented tier and no `--model` **refuses** before launch — do not wait QUIET with no log. Pass `--model NAME` (a live advertised id). Do not invent a Cursor alias. When `ORDER.harness` is `cursor`, pack `--model-tier` without `--model` refuses the same way. Grok, agy, and opencode have no cheap/frontier aliases — named model only; tier-only is no-op argv. Put `--model` before `-p` on agy (and grok); opencode takes it before the positional prompt. Orca `task-create`, qwen, and generic stay no-op. For opencode propose subscription ids (`opencode-go/*` via `of models --adapter opencode`), never free `opencode/*` rows — children default `OPENCODE_DISABLE_FREE_MODELS=1` (free trains on request data; `OF_SPAWN_FREE_MODELS=1` opts in). `of doctor` prints pass vs no-op vs cursor refuse. This is argv passthrough, not a model router. Proof: `of eval recovery/cursor-tier-model`.

**Wave harness plan (leader initiative).** **InitAskSkip** Large: after you understand the mission (and after the cheap vs frontier propose when it applies), **consult** the catalog, then run `of detect`. Before first pack, **must ask** once per field in chat: same-harness roles on the `session:` adapter vs a multi-harness mix. The same-harness name is that `session:` line. `session: unknown` means ask which CLI this chat is. Do not copy an example name. Do not treat `default:` as this chat when `session:` is unknown. Claude haiku/opus aliases apply only when `session:` is claude. Later waves: only on efficiency propose or an explicit harness change. Playbook below. InitAskSkip Small on the current harness is not this beat. Never silent mix. Never invent adapters. Not a router.

#### Multi-harness mix

Default is **roles on one harness**. Mix is opt-in after consent. Captions-only "use many CLIs" is not a plan.

**When to stay same-harness (roles on one adapter).** Explorer / implementer / verifier / adversary on the session CLI. The name is the `session:` line from `of detect`. Pin that name: `of patch --harness <session>`. A line that names claude, cursor, or grok is an example of a pin, not the harness of this chat. Cheap vs frontier is `of pack --model-tier`, not a CLI mix. Claude haiku/opus aliases apply only when that pin is claude. Opencode has no cheap/frontier alias. Then pack the roles and `of spawn` them all on that adapter.

**When mix is justified (after explicit yes).** A slice needs a CLI the session adapter lacks, and that CLI is already on PATH. Example with Pedro's typical set (claude / codex / cursor / grok / agy): cursor implements UI, codex writes a kernel slice, grok adversarially reviews, agy explores. Only adapters `of detect` marks **present**. `of doctor` adds version; that is still not login. PATH≠auth. Missing stays off the wave. A cheaper catalog sheet on another harness is not a silent mix.

**Consent then the same verbs.** **Must ask** in chat. On mix: `of doctor` then `of detect` (present / missing / PATH≠auth). Then `of pack` (exclusive owners) → `of spawn --adapter <present>` → `of collect` → `of contrast` → `of close`. Never invent a supervisor, bot org, runtime-ownership layer, token budget, or `of merge`.



Pack is the cap surface. `max_children` and `spawn_blocked` bind here even if you later use Agent / `of handoff` / `of render` instead of `of spawn`. When `of detect` is **present:none** (no CLI on PATH and no `OF_AGENT`), a second `of pack` in the same wave WARNs (`SpawnAdapterMissing`). Implicit `of spawn` (no `--adapter generic`) refuses — not silent `mode=handoff`. Do not pack a second child for dogfood. Explicit `--adapter generic` without `OF_AGENT` stays the paste-handoff path. `of handoff --packet` is same-session or a native Agent primitive — **not** a spawned child wave and **not** multi-agent dogfood/proof. Cloud OF arms without an adapter are single-session only.

An oversized `--slice` (≥ 800 chars) prints an advisory **note** — the packet is still written and still charged. Do not refuse. The note names the fix: split into multiple `of pack --slice` with exclusive `--owns-requirement` / `--owns-path`; shared procedure goes in `of patch --constraints-add`; `of unpack --child-id <id>` releases a bad pack. `of pack --explain` dry-runs the same `SliceLint` and prints why the slice is oversized (length, whole-phase slogan) without writing or charging. A whole-phase slogan (`do the whole explore phase`) is refused (`slice.phase`) with that same fix path — one pack is not a whole phase. To take a pack back, run `of unpack --child-id <id>`: it deletes the packet/prompt and **refunds `children_spawned`**. Deleting the packet file by hand does not refund the counter. `unpack` refuses a child that already wrote a residual, and refuses nonempty scratch without `--force` (scratch is kept either way — it is evidence). Unpacking a reporter to look finished is theater — collect/integrate. Spawn prints that harness paid usage is not measured; that line is not a budget. `budget.seconds` is a wall-clock estimate (default 600, `--seconds N`) for the `budget` line. It stops nothing. `of spawn --timeout N` is an optional hard limit and does not need to match it. After a timeout, spawn the same packet again. Dual-truth close, fake token theater, and unpack-of-reporter: `of eval recovery/adversarial-dual-truth`.

New packets carry a canonical `packet_id`, content hash, ORDER id/revision, wave, child, and role. Render/handoff/spawn reject unregistered, tampered, noncanonical, or stale-revision packets. Collect/integrate require residuals to echo that identity; a `done` result must name an existing project-relative path. Pre-0.4.2 packets remain readable for recovery, using their legacy id/phase/mission stale check.

Same-repo worktrees are cooperative, not a jail: slaves use their own worktree and install there; do not symlink the leader's toolchain. The kernel does not create worktrees. Collect's `ScopeWrite` checks product paths against `owns_paths` in the child's recorded worktree when that path is a worktree of this repository. Otherwise it checks the field checkout. A field-checkout write in that window is the leader's. Worktree/process bounds are honesty surfaces, not a security guarantee. Doctrine: `CHILD.md`. Optional: `of worktree add --child-id <id>` (not a process manager). For a recorded worktree, native Codex uses `-C <worktree>`. It passes `--add-dir` for the field home (residual and PULSE), the private gitdir, and each existing Git common subdirectory `objects`, `refs`, and `logs`. Missing, malformed, or non-Git records refuse before launch with remove/re-add guidance; no record leaves Codex argv unchanged. Every other adapter also starts in the recorded worktree. Claude, Cursor, agy and Qwen get `--add-dir <field-home>`; OpenCode gets a permission rule; an Orca worker gets only the path in its prompt. **Leader duty:** if you used `of worktree add`, run `of worktree land --child-id <id>` after successful `of collect`, then `of worktree remove --child-id <id>`. On abandon, `of worktree remove --child-id <id> --force` discards the work. Orca `worker-stop` / `worker-release` do not delete worktrees or Host project panes. If the child used an Orca-created worktree (`worker-start --worktree new-child` / `orca worktree create`), run `orca worktree rm --worktree id:<repoId>::<path> --force`. Leftover tabs: `orca terminal close --terminal <handle> --tab`. Prefer `--worktree current` unless isolation is required. `of doctor` / close WARN when a recorded of-worktree is orphaned vs a settled child. If every child needs isolation, put it in constraints, not in `--slice`.
