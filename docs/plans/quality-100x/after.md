# After measurements — 0.10.0 (post waves 1–4)

Captured on this checkout after integrating waves 1–4. Raw JSON files sit next to this page:
`bench_before.json`, `bench_after.json`, `bench_scale50.json`. Baseline page: [baseline.md](baseline.md).

Host note: measurements ran on a shared macOS host with heavy unrelated CPU load (many Node processes), so wall-clock seconds are noisy; `best_s` is the cleanest signal. Relative deltas and byte counts are the durable facts.

## Commands (`scripts/bench_of.py`)

| Measure | Baseline 0.9.23 (median / best) | After 0.10.0 (median / best) | Notes |
| --- | --- | --- | --- |
| `of doctor` | 2.213 s / 1.646 s | 0.805 s / 0.733 s | default is local-only; no `gh`/network; `--online` keeps repo metrics |
| `of pulse` (3 in-flight) | 0.521 s / 0.479 s | 0.281 s / 0.203 s | verdict no longer walks repo mtimes / `git ls-files` |
| `of resume --json` | 0.477 s / 0.420 s | 0.393 s / 0.314 s | interpreter floor dominates; a smaller host load at capture |
| `of --help` | 0.189 s / 0.187 s | 0.172 s / 0.124 s | grouped lifecycle help |

## WAL written bytes

- Controlled 7-commit temp probe (`cut_wal`): baseline mean **19,266.7 B written/commit** (0 linked) → after mean **4,225.7 B written/commit** + **15,041.0 B reused** (44 linked file entries over 7 commits, **78% less blob data written**); steady checkpoint **426 B written / ~26,857 B reused**.
- `bench_of.py` 3-pack quick probe: baseline written 25,513 / 30,476 / 35,439 B (median 30,476); after 24,260 / 7,659 / 8,476 B (median **8,476 B**, ~72% less median). Commit 1 writes all new files; commits 2–3 reuse unchanged blobs by hardlink.
- N=50 scale probe (`--runs 1 --packs 50 --json`, exit 0): `packs=50`, median written **27,022 B** / median new generation **138,110 B** (~80% reused), total written 1,368,710 B over 50 commits; first 24,260 B → last 47,259 B (new packet/prompt bytes only; old field files are linked, not rewritten).

## Tests

- New `python3 scripts/run_tests.py --fast`: curated 8-module tier, **55 tests in 1.8–3.1 s** (was no fast tier; full suite ~6.15 min).
- Full suite gate remains the parallel `scripts/run_tests.py` run; targeted suites for every cut are green (see CHANGELOG Proof bullets). Under the shared-host load above the first full run hit 3 per-module 900 s timeouts (`test_kernel_field`, `test_kernel_pack`, `test_kernel_spec`) while 86/89 modules passed; the rerun of those 3 modules with `--timeout 1800` was green: 391 tests OK (`test_kernel_pack` 92, `test_kernel_spec` 108, `test_kernel_field` 191). Two release-archive tests compare `git archive HEAD` VERSION against the worktree VERSION and therefore expect the 0.10.0 release commit to exist.

## Gates

- `bash scripts/validate-skill.sh`: OK (after fixture `bound_bytes: 117666`, install budget measured 1,760,849 B / 61 files, ceiling 1,761,049 B).
- `python3 docs/audit/check-claims.py`: OK, 196 unique claim IDs, advertised score 97.7.
- `python3 scripts/check_packaging_bump.py`: OK packaging bump 0.10.0 (24 cuts).
- `python3 scripts/check_dead_defs.py`: OK (0 candidates); `python3 scripts/check_unused_imports.py`: OK (56 files); `python3 scripts/check_agent_lessons.py`: OK.
- `of contrast` / `of close --checklist` / `of close`: recorded in the field `CLOSE.json` (CLOSE.json binds this plan dir).
