# Scale 100x (0.11.0) — after measurements

Captured 2026-12-16 on the integrated 0.11.0 working tree (VERSION `0.11.0`),
macOS arm64, Python 3.11.15, 64 GB host, same temp-git probes as
[baseline.md](baseline.md). Raw runs sit beside this page in the child
scratch archive and the numbers below come from those runs:
`bench_of.py --scale-gate --json` (9 runs / 50 packs) and a 5-sample
per-verb median probe on small fields. Host load average during the final
suite run was ~8.8 (18 logical CPUs), so wall times are conservative.

## 1. Read verbs: small field vs 50 children in flight

`python3 scripts/bench_of.py --scale-gate --json` (50 packed children,
9 timed runs each, gate exit 0):

| Surface | Baseline 0.10.0 (50 children) | After 0.11.0 median | Best | Worst | Threshold |
| --- | ---: | ---: | ---: | ---: | ---: |
| `of resume` | 1.14–1.17 s | **0.087 s** | 0.078 s | 0.092 s | ≤ 0.20 s |
| `of status` | 2.18–2.71 s | **0.093 s** | 0.089 s | 0.098 s | ≤ 0.20 s |
| `of doctor` | 0.79–1.01 s | **0.136 s** | 0.134 s | 0.139 s | ≤ 0.25 s |
| `of pulse` | 0.15–0.18 s | **0.063 s** | 0.062 s | 0.064 s | ≤ 0.20 s |

The scale gate measured `scale_gate.ok=true`, `children=50`, `runs=9`,
`failures=[]`. Mechanism: one authenticated WAL snapshot (`CURRENT` +
MANIFEST + verified bytes) is cached per command invocation and invalidated
on write/commit; `newest_mtime` reads filesystem stats without spawning
`git ls-files`; `packed_children`, verdicts, `load_packet`, and
`require_packet_artifact_paths` run once per command; `of doctor` verifies in
one pass. Proof: `tests/test_hotpath_cuts.py::HotPathCutTests`;
`tests/test_read_path_total.py::ReadPathTotal`; WAL/HMAC suites.

## 2. Mutating verbs (small field, median of 5 fresh fields)

| Verb | Baseline 0.10.0 | After 0.11.0 | Target |
| --- | ---: | ---: | ---: |
| `of init` | 0.186 s | **0.092 s** | ≤ 0.12 s |
| `of spec --add` | 0.186 s | **0.082 s** | ≤ 0.12 s |
| `of pack` | 0.264 s | **0.085 s** | ≤ 0.12 s |
| `of patch` | 0.183 s | **0.079 s** | ≤ 0.12 s |
| `of collect` (success) | 0.272 s | **0.086 s** | ≤ 0.12 s |
| `of integrate` (success) | 0.203 s | **0.093 s** | ≤ 0.12 s |
| `of close --checklist` | 0.214 s | **0.069 s** | ≤ 0.12 s |
| `of close` | 0.278 s | **0.070 s** | ≤ 0.12 s |

Ancestry resolves in one cached process-table batch (`ps` on macOS,
`/proc` on Linux) per invocation, and `spawned_child_id` runs at most once
per verb; `OF_CHILD` / `OF_HANDOFF_CHILD` / ancestor / registry / session
refusals stay green. Proof:
`tests/test_kernel_cli.py::ChildForgeBatchAndCache`;
`tests/test_security_run1.py::ScopeWriteConfigSemantics`.

## 3. Test suite

- Baseline: `python3 scripts/run_tests.py --top 25` = 1,929 tests in 89
  modules, wall **266.9 s**, module sum 2,954.7 s; `--fast` 55 tests (~3 s).
- After: full `python3 scripts/run_tests.py` = **1,980 tests in 91 modules,
  green**, wall **46.7 s** (`real 51.74 s`, exit 0; wave-8 receipt
  `full-scl004-w8.receipt.json`); the verifier's independent clean-env run
  measured **47.0 s**, exit 0. An earlier release-time run on a loaded host
  measured 65.4 s (not the gate run). `python3 scripts/run_tests.py --fast` =
  **56 tests in 8 modules, 7.2 s, green** (exit 0; test-only Darwin RAM-disk
  setup/teardown is included in that wall).
- The safe in-process CLI runner isolates cwd/env/stdout/stderr; signals,
  locks, argv0, timeouts, and quickstart still use real subprocesses.
  Production `durable_fsync` (`F_FULLFSYNC` on Darwin) is never overridden:
  `test_wal_chain.WalChainInProcess.test_durable_fsync_accepts_a_file_descriptor`
  asserts the real identity and exercises it. Proof:
  `tests/test_fast_runner.py`; `tests/test_wal_chain.py`;
  `tests/test_quickstart.py`.

## 4. Surface and context budgets

| Measure | Baseline 0.10.0 | After 0.11.0 |
| --- | ---: | ---: |
| `SKILL.md` (target ≤ 19,000 B / cap 20,000 B) | 18,996 B | **18,948 B** |
| `references/skill-appendix.md` read per verb | 117,666 B single file | 1,028 B index + one verb file; max load **28,711 B** (close; verb file 27,683 B) |
| Combined appendix surface (`SkillHalfLife` bound) | 117,666 B | 117,798 B |
| `of resume` text at 50 children (≤ 4 KB target) | 20,651 B | **2,613 B** |
| `of resume --json` at 50 children (full detail kept) | 8,211 B | 20,171 B |
| `of status` text / `--json` at 50 children | 4,036 B | 4,279 B / 17,007 B |
| `docs/audit/claims-matrix.md` | 193,561 B, 196 IDs, 97.7 | 196,046 B, 196 IDs, 97.7 |
| Install payload (`bash install.sh --generic --root TMP`) | 1,760,849 B, 61 files | **1,801,544 B, 67 files**; ceiling 1,801,744 B (+200 B) |

Default `of resume` text at 50 children prints the summary plus action rows
and keeps `next` / `speak`; `--json` retains full child and verdict detail.
`SkillSurface.verb_errors` enforces the 30 KB per-verb budget and routes;
`LivingMap` / `SkillArtifactProve` scan the combined surface through the
single `SkillSurface.APPENDIX_PAGES` order; claims honesty scans the index
and every verb file. Proof: `tests/test_hotpath_cuts.py`;
`tests/test_skill_half_life.py`; `tests/test_claims_honesty.py`;
`tests/test_packaging.py`; `scripts/skill_surface.py`;
`docs/audit/check-claims.py`.

## 5. Correctness and release 0.11.0

- **#464 (SCL-007):** `collect` accepts a read-only explorer residual when the
  worktree was already dirty at baseline and those paths did not change; dirty
  churn still fails `rule=ScopeWrite`. `of new` mid-flight keeps the finisher
  home and writes one residual (no `no ORDER` wrapper output). Proof:
  `tests/test_kernel_field.py::ReadOnlyExplorerDirtyBaseline`;
  `tests/test_kernel_new.py::NewMidFlightFinisher`.
- **#459 (SCL-008):** `case_insensitive_host` folds `owns_paths_overlap` on
  Darwin/Windows so `Src/a.py` and `src/a.py` collide fail-closed on `of pack`;
  Linux keeps the lexical comparison. Proof:
  `tests/test_kernel_pack.py::CaseFoldOwnsPathCollision`;
  `tests/test_properties.py::OwnsPathProperties`.
- **#460 (SCL-009):** POSIX `.orderfield/` writes (`write_field_bytes`,
  `append_field_text`, `dump_bytes`) traverse with `dir_fd` + `O_NOFOLLOW`
  and temp+rename inside the pinned parent directory; non-`dir_fd` platforms
  keep the documented check-only fallback. Proof:
  `tests/test_hotpath_cuts.py::HotPathCutTests.test_write_field_bytes_pins_dir_fd_across_symlink_swap`;
  `tests/test_security_run1.py::NoFollowWrites`;
  `tests/test_properties.py::PathContainmentProperties`.
- **SCL-010:** a stale previous-field `plan-baseline.json` no longer
  invent-holds `of new` with new plan docs. Proof:
  `tests/test_kernel_new.py::NewFieldPlanBaseline`.
- **Gates green at 0.11.0:** `python3 scripts/run_tests.py` (full suite),
  `bash scripts/validate-skill.sh`, `python3 docs/audit/check-claims.py`
  (196 unique claim IDs, score 97.7), `python3 scripts/check_packaging_bump.py`
  (0.11.0, 25 cuts), `python3 scripts/check_agent_lessons.py`,
  `python3 scripts/check_dead_defs.py`, `python3 scripts/check_unused_imports.py`,
  `python3 scripts/set_version.py --check`, and
  `python3 scripts/bench_of.py --scale-gate --json`.
- **Release assets:** `tests/test_release_archive.py` builds and installs the
  release archive from the 0.11.0 tree snapshot and asserts `of doctor`
  reports kernel 0.11.0 ok; `scripts/check_release_assets.py` validates the
  three asset names (`install.sh`, `orderfield-0.11.0.tar.gz`, `SHA256SUMS`).
  Tag `v0.11.0`, push, GitHub release upload and remote
  `install --from-release` verification are the leader's post-commit step
  (this slice does not commit/push/tag).
