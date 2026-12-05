# Roadmap

The current line is 0.9.21. This cut removes duplicated execution and duplicated history: the eval manifest resolves instead of re-running, the release gate uses the parallel runner, and 0.9.0 and earlier history is archived. Deferred work is still deferred.

This page keeps the current line, deferred work, and the protocol decisions. Shipped lines before 0.9.21 live in [roadmap-history.md](roadmap-history.md). Not a second regime.

`RUNTIME_OWNERSHIP` lives in `scripts/of/regime.py`. Test C is harness QA, not kernel CI.

A cut, a resume, a different model — the deferred work is still deferred. The results do not have to change.

> Hub: [AGENTS.md](../AGENTS.md) · Current architecture: [architecture.md](architecture.md) · Release history: [CHANGELOG.md](../CHANGELOG.md) · [Roadmap history](roadmap-history.md)

**Status:** Shipped · **Current release line:** `0.9.21`

Orderfield remains a portable contract kernel: the harness owns processes, while ORDER, packets, residuals, validation, and regime decisions remain disk-backed and harness-neutral. The 0.5.0 operational contract preserves that boundary; runtime accounting stays reserved.

## Deferred work (canonical)

Not shipped. Each item needs a product decision before code. Do not claim any of it in SKILL / README.

- **W9 — leader authority (external key / epoch takeover).** `.orderfield/wal/.leader_key` (`0600`) and `OF_LEADER_KEY` HMAC-SHA256 signing over WAL `MANIFEST.json`, `CURRENT.json`, `CLOSE.json`, and kernel-attested receipts shipped in `0.9.1` along with `OF_HANDOFF_CHILD` refusal; moving the default key outside the repo (`~/.config/orderfield/keys/<order_id>`), `.orderfield/LEADER.json {holder_harness, session, epoch}`, `of patch --takeover`, and `--if-rev` compare-and-swap stay deferred. Honest limit even after external keys: a child running as the same OS user can read the key unless the host sandbox hides it.
- **W7b — deletions.** DONE in 0.9.12: `AdapterBalance`, `EfficiencySignal`, `UpdateAsk`; `contest.py` / `contend_cmd.py`; `scale_across` / `scale_up`, the across caps and counters, `budget.tokens`, `local_budget_pct`, and inherited depth, with an `of migrate` step. Deferred (moves, not deletions): `Plan*` extraction from `regime.py`; `host_ram.py` / `model_catalog.py` / `model_discovery.py` behind `doctor --advice`. Decision: `learn` and `issue` stay in the runtime.
- **`OF_FIELD_STRICT` default-on.** Today strict field binding is opt-in (`OF_FIELD_STRICT=1`); default-on would make every mutation in a multi-field tree name its field.
- **Open invariants #459/#460.** Case-folded path collisions and check/write
  TOCTOU stay open; see [audit/invariants.md](audit/invariants.md). Not a new cut.
- **`eval_cmd` out of the runtime.** The 60 recovery eval fixture builders (~80 KB) moved out of `scripts/of/` into `scripts/eval_fixtures.py` in `0.9.1` so they do not bloat the installed skill surface; moving the remaining CLI runner to `tests/` or `tools/` stays optional.

## 0.9.21 — nine cuts

- `of eval --kernel` resolves the 117-name manifest (416 tests) without re-running the split modules; the 61 fixtures run with `--jobs` and a step timeout. Local eval 754 s → 10 s.
- `PUBLISH.md` uses `scripts/run_tests.py` (6.15 min) instead of serial discovery (58.8 min).
- 0.9.0 and earlier CHANGELOG and pre-0.9.21 roadmap lines are archived; the working pages keep the current line.
- `of doctor` repo metrics run concurrently and cache by HEAD (5.74 s → 3.25 s cold, 0.82 s warm).
- `scripts/set_version.py`, `tests/_fixtures.py`, the pack/spec/spawn preflight splits, and `install.sh --link`.
- The ninth audit item, local `.orderfield` GC, refused `wal-broken` and stayed an operator decision; no tracked change.
- No contract change.

## Grok Bot contrast (protocol pick; not a bot org)

Grok Bot is an engineering org of persistent domain bots that manage cloud agents, share Notion, auto-merge, and poll P0 every 5 minutes. Orderfield is a disk-backed contract kernel. The two are not the same product. Managing 200 cloud agents is `RUNTIME_OWNERSHIP` in `scripts/of/regime.py` — reserved, not this path.

An external reader should use this table plus [external-brief.md](external-brief.md). The pick is protocol, not a clone.

| Grok Bot pattern | Orderfield surface | Reserved kernel |
|---|---|---|
| Domain-owned persistent bots | `of pack --owns-path` / `--owns-requirement`; explorer/implementer/adversary/verifier/synthesizer | not a bot org chart |
| Leader manages coding agents | pack + `of spawn` / `of handoff`; residual `result_ref`; `of contrast` | no process supervisor, PIDs, cancellation, child supervision, `scale_up` |
| Complete feedback loop (screenshots) | SPEC + `done_when` + VERIFIED_CONTRACT; slogan evidence forbidden | no screenshot runtime |
| Shared Notion DB every 30 min | `of pulse`, `of resume` roster, `ORDER.backlog` | no Notion, no 30-min kernel poll |
| Ops bot (Jenny) | `of learn --protocol` after a real miss | no ops-bot regime |
| Nightly audits | `of new --mission` if asked | no 3 a.m. supervisor |
| P0 transcript every 5 min | tighter `--stale-min` / `budget.seconds` on a named packet | no 5-minute kernel loop |
| Auto-merge if confident | `of contrast` then human; merge stays GitHub | no `of merge` |

**Stay-on-the-run** is the chosen loop. Pulse `STALE` means the packet is still the work: `of handoff` or `of spawn` on that same packet this turn. Do not unpack by default. Do not pack a sibling. Do not wait forever. `of pulse --watch` exits when idle (prints next; do not sleep); it is not a daemon and not a 5-minute kernel poll. A truly dead child is an explicit `of unpack`. The kernel never kills or auto-merges.

**Pick:** stay-on-the-run + written contrast. Pulse `STALE` → continue the same packet this turn (`of handoff` / `of spawn`); do not unpack by default; do not wait forever; not a daemon. No bot org, no Notion, no cloud-agent manager, no auto-merge command, no process supervisor. `RUNTIME_OWNERSHIP` stays reserved. 0.7.5 shipped the written contrast and the invariant evals that prove silent rewrite and slogan-close die. 0.7.6 adds the threat-model section and pack-exclusivity evals. 0.7.7 adds atomic close, ACTIVE, and done_when lint. 0.7.8 is the published-voice packaging line. 0.7.9 adds abandoned-field honesty and multi-harness residual proof. 0.7.10 adds close/nested honesty guides and doctor skill VERSION skew. 0.7.11 keeps the Codex schema basename visible on a deep skill root. 0.7.12 is durable multi-day resume from disk. 0.7.13 is sibling-field roster UX (ACTIVE marker, packed-age, epic vs patch choose). 0.7.14 is checkpoint handoff stay-on-run (resume says HANDOFF for STALE children; checkpoint captures pulse verdicts). 0.7.15 is `budget.seconds` honesty (packet wall-clock; spawn `--timeout` must match or omit). 0.7.16 is mid-flight amend evals (`of spec --amend` + `of patch`; next packet carries the dated amend). 0.7.17 is the wave-report quality gate (structured residual, not a chat dump). 0.7.18 is packet sizing lint (whole-phase slogans die; length ≥800 stays advisory). 0.7.19 is the threshold stop-spawn loop (field residual forbids pack/spawn until patch+next-wave). 0.7.20 is resume after process death (live wave from disk; no re-init theater). 0.7.21 is stronger generic done_when lint (punctuation/platitude + empty theater close). 0.7.22 is the in-flight packed-age watchdog (status/resume name packs older than 7d; not a daemon). 0.7.23 is the contrast report renderer (one-pager + machine JSON from one document). 0.7.24 is `of wave list` / `of wave show` (live wave marked; not a second ledger). 0.7.25 is `of doctor` one-pass skew (ACTIVE + version + stale packs). 0.7.26 is orphan packed-child cleanup (explicit `of gc` with stamp proof; resume auto-gc skips packets). 0.7.27 is root stub vs nested fields (refuse `--field` / `of migrate` archive). 0.7.28 is `of status --json` (live-wave dashboard document). 0.7.29 is the 3-wave residual-loop eval corpus (mid-flight amend lands on later packets). 0.7.30 is nested field lifecycle (`of new --parent` / close returns ACTIVE). 0.7.31 is the mid-epic handoff packet (`of handoff` without `--packet`; child `--packet` stays). 0.7.32 is closed-field archive (`of gc --archive-field`; drop cannot wipe `CLOSE.json`). 0.7.33 is live in-flight visibility (`running` while residual MISSING; harness chrome is not the field). 0.7.34 is `of pack --explain` (dry-run slice sizing; no write). 0.7.35 is the long-task residual-theater threat-model addendum (slice done ≠ SPEC close; dump/slogan die; close is proof). 0.7.36 is the long-mission operator walk (epic → waves → amend → close is proof; existing verbs). Not a bot-org release.

## History

Shipped lines before 0.9.21: [roadmap-history.md](roadmap-history.md). The full release log is in [CHANGELOG.md](../CHANGELOG.md).
