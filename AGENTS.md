# Orderfield — rules for any harness

**Two engines.** New work uses [SKILL.md](SKILL.md) and `scripts/direct/` (field file `.orderfield/ORDER.md`): `of start`, `need`, `plan`, `keep`, `amend`, `split`, `prove`, `note`, `run`, `loop`, `team`, `close`. `tests/test_direct_*.py` prove it. The rules below are for a 1.x field (`.orderfield/ORDER.json`); its contract is [references/kernel-1x.md](references/kernel-1x.md). `of start --migrate` moves an open 1.x field to the direct engine. Do not mix the engines in one field.

Resume-first. If `.orderfield/` exists (root `ORDER.json` or nested `fields/<id>/`), start with `of resume` and do the printed `next`. `of resume --json` is `{action, reason_code, label, detail, targets[].argv, inputs_digest}` (`tests/test_resume_next.py`). Run each non-empty `targets[].argv`. An empty argv on a child target means wait. No targets: the leader acts on the printed label/detail. Do not invent a parallel contract.

Kernel refusals: `MissionRewriteRefused`; `ChildForgeLeaderVerbs` (`OF_CHILD` ancestry and `OF_HANDOFF_CHILD`); `test_live_order_tamper_is_restore_and_from_current_fixes`; `test_5a_w9_leader_key_detects_forged_wal_and_handoff_child_refused`. A same-OS-user who can read `wal/.leader_key` is outside the kernel ([SECURITY.md](SECURITY.md)).

0. **Open field auto-continues.** If `.orderfield/` exists and `spec_closed` is false, every turn starts with `of resume` and executes the printed `next` in the same turn. After collect+integrate, that is still next-wave/pack/spawn — a status report is not a stop; do not wait for ok/pulse. HOLD = continue existing packets, not invent a consent ask. Interleaved chats, compaction, and unrelated work in other threads do not pause the mission. Only explicit user pause/stop/cancel (`pause`, `stop`, `wait on the field`, `cancel the mission`, `of init --force`) or `spec_closed` ends auto-continue. Resume-only turns on an open field are broken. Cloning or checking out a tree with an open `.orderfield/` plus an installed skill still auto-continues — operator risk, not an escape.
1. `of resume` first (continue in-flight; do not re-init). `next` `REPAIR` / `RESTORE` / `CLOSE UNPROVEN` / a `wal-broken` refusal are leader acts, not stops (`NextPlan`). Flags: `OfFlagsSpelledInFull`.
2. Leader: do not implement the slice. Pack and delegate. A large mission writes `docs/plans/<owner>/sources.md` and lets the wave-0 explorer propose packs (`SourcesTriagePath`). Do not route tickets.
3. Slave world: packet plus scratch ([CHILD.md](CHILD.md)). Do not mutate ORDER, state, or `session.json` except through `of`. Nonempty scratch with no residual stays in flight (`scratch_unclaimed`, `tests/test_resume_next.py`).
4. Child close-out: `ResidualValidation`.
5. Spawn, collect, and integrate go through `scripts/of.py` (or `of` on PATH).
6. One phase at a time. Escalate-up before spawn. A field residual (`mission` / `phase` / `constraints` / `done_when` / `workspace`) blocks spawn until patch and guarded `next-wave` (`ThresholdStopSpawn`, `StateMachineGuards`).
7. **Same harness only** by default. Ask same-harness categories vs a multi-harness mix before pack (`SkillHarnessAsk`). Pin with `of patch --harness <adapter>`. Mix only after an explicit yes; then `of detect` (PATH is not login).
8. Mission vs phase `done_when`: `MissionVsPhaseDoneWhen`. Do not rewrite mission criteria only to change phase.
9. Cut is optional when exclusive owners are obvious (put them in constraints). Orderfield pays for a mission that will not fit one context, colliding writers, and a false public claim. A bump plus an obvious feature is theater.
10. **HITL GitHub issues.** Orderfield auto-reports defects in itself to `pedroknigge/orderfield` after HITL confirm via `of issue`. A child never posts. Procedure: [SKILL.md](SKILL.md), [CHILD.md](CHILD.md). Not a second contract (`HitlIssueFileSurface`).

**Code wins.** After a kernel or adapter change, update the docs the claims matrix names and run `python3 docs/audit/check-claims.py` (`ClaimsHonesty`).

Repeated mistakes are a check: `python3 scripts/check_agent_lessons.py` (the FAIL line is the fix).

## Writing standard

Write English internal docs and `of` human text in the ASD-STE100-aligned standard: [docs/design/writing-standard.md](docs/design/writing-standard.md). Approved terms and the avoid list live in [docs/glossary.md](docs/glossary.md). The linter is `python3 scripts/check_writing.py`; `scripts/validate-skill.sh` runs it.

Input-language rule: answer in the language of the user input. Spanish input gets a Spanish answer. Do not translate user briefs, quotes, or proper names. English prose follows the writing standard.

Machine contracts are exempt: JSON, machine lines, IDs, verb names, flags, exit codes, schemas, code, tables, URLs, and quoted input keep their exact bytes.

Living map: checklist → of contrast / of close / residual (`LivingMapGate`). Not a second checklist.

## Docs

Load-bearing: [README.md](README.md) (product surface) · [SKILL.md](SKILL.md) (protocol) · [references/kernel-1x.md](references/kernel-1x.md) (1.x leader core) · [of/SKILL.md](of/SKILL.md) (`/of` alias) · [references/skill-appendix.md](references/skill-appendix.md) (leader appendix index; load one verb file in `references/verbs/`, ≤30KB) · [CHILD.md](CHILD.md) (child contract) · [PRINCIPLES.md](PRINCIPLES.md) → [references/principles.md](references/principles.md) (invariants).

Also: [CONTRIBUTING.md](CONTRIBUTING.md) (change/release/debt) · [DEPENDENCIES.md](DEPENDENCIES.md) (stdlib-only) · [SECURITY.md](SECURITY.md) (scope + vuln reports) · [docs/feature-map.md](docs/feature-map.md) (feature→command→proof) · [docs/troubleshooting.md](docs/troubleshooting.md) (field failure recovery) · [docs/roadmap.md](docs/roadmap.md) (deferred work) · [CHANGELOG.md](CHANGELOG.md) (releases).

Full index: `docs/` (architecture, design notes, audits — `docs/audit/claims-matrix.md` is the claims gate), `evals/` (recovery fixtures).

Skill: `/of` aliases `/orderfield`. Native adapter is `agy`. Destinations are the harness skill dirs plus `~/.agents/skills/orderfield/` (generic), `~/.gemini/antigravity-cli/skills/orderfield/` (agy Global), `~/.gemini/skills/orderfield/` (agy Shared), and `~/.gemini/config/skills/orderfield/` (optional legacy). Unknown harnesses use `of spawn --adapter generic`.
