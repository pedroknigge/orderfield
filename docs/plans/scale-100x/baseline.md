# Scale 100x (0.11.0) — baseline measurements (before)

Captured 2026-12-16 on the 0.10.0 checkout (`06b2f1b`, VERSION 0.10.0), macOS arm64,
Python 3.11.15, 64 GB host. Temp git repos with `OF_NO_UPDATE_CHECK=1`; no host
contention during the measured runs. These are the "before" numbers for the five
0.11.0 improvements.

## Read verbs: small field vs 50 children in flight

Temp git field: `of init --mission ... --phase explore --source ... --agent-band 10-50`,
then 50 `of pack --role explorer` packets.

| Surface | Small field (1 child) | 50 children in flight |
| --- | ---: | ---: |
| `of resume` | 0.064 s | 1.14–1.17 s |
| `of status` | 0.066 s | 2.18–2.71 s |
| `of pulse` | 0.044 s | 0.15–0.18 s |
| `of doctor` | 0.126 s | 0.79–1.01 s |

`of --help` = 0.047 s (interpreter + import floor).

Output bytes at 50 in flight: `of resume` 20,651 B, `of status` 4,036 B,
`of resume --json` 8,211 B. Small field: `resume` ~1.0 KB, `status` ~0.98 KB.

Two-wave field (100 packets, 2 waves, 2 WAL generations after integrate):
`resume` 1.18 s, `status` 2.10–2.12 s, `doctor` 0.79–0.83 s, `pulse` 0.18 s.
Current manifest at 100 packets: 33,470 B / 309 files.

### Where the 50-child time goes (cProfile 0.10.0)

- `of resume` (per profile): `_field_view_bytes` 262 calls -> `_committed_generation`
  264 -> `_authenticated_manifest` 269 -> `_read_manifest` 269 (1.06 s cum);
  `child_pulse_verdict` 50 -> `child_pulse_age` 50 -> `newest_mtime` 50
  `subprocess.run` (`git ls-files`) = 0.61 s cum; `packed_children` 2 calls;
  `require_packet_artifact_paths` 400 calls.
- `of status` (50 children): `newest_mtime` 100 `subprocess.run` = 1.47 s cum;
  `_field_view_bytes` 470 -> `_read_manifest` 478 = 1.1 s cum;
  `require_packet_artifact_paths` 500 calls; `load_packet` 200 calls.
- `of status` (50 children after residuals + 101 WAL gens): `_field_view_bytes`
  1,036 -> `_read_manifest` 1,048 (2.18 s cum); `packed_children` 8 calls.
- `of doctor` (100 packets, 2 waves): 309 `_verified_bytes` (0.23 s cum) plus
  `wal_drift` (0.30 s cum) re-hash the current manifest; 17 worker tasks.

## Mutating verbs (small field)

| Verb | Wall time |
| --- | ---: |
| `of init` | 0.186 s |
| `of spec --add` | 0.186 s |
| `of pack` | 0.264 s (0.345–0.418 s with 10 children) |
| `of patch` | 0.183 s |
| `of collect` | 0.272 s |
| `of integrate` | 0.203 s |
| `of spec --verified-contract --run` | 0.241 s |
| `of close --checklist` | 0.214 s |
| `of close` | 0.278 s |

`of pack` profile: 65 `subprocess.run` calls (0.268 s of 0.474 s profiled):
2x `refuse_child_forge` -> `spawned_child_id` (0.166 s; `ps` per ancestor via
`process_origin.py:123`) plus 7 git calls (0.092 s). `of patch` profile:
50 `subprocess.run` calls (0.138 s cum; 2x `refuse_child_forge` 0.152 s cum).
All mutating verbs pay the double child-forge guard and ancestry walk.

## Test suite

`python3 scripts/run_tests.py --top 25` (default/full): 1,929 tests in 89 modules;
wall **266.9 s**; module sum **2,954.7 s**; green. Slowest modules:
`test_kernel_field` 266.9 s, `test_kernel_spec` 223.0 s, `test_kernel_pack` 180.0 s,
`test_kernel_cli` 162.9 s, `test_kernel_regime` 152.2 s, `test_reaudit_gaps` 147.5 s,
`test_review_witness` 116.2 s, `test_spawn_trust` 104.1 s.
`python3 scripts/run_tests.py --fast`: 55 tests (~3 s).
`tests/_harness.py:67` (`run_of`) spawns `python3 scripts/of.py` per command.

## Surface / context budgets

- `SKILL.md`: 18,996 B; target 19,000 B (4 B free), hard cap 20,000 B.
- `references/skill-appendix.md`: 117,666 B, read as one file per verb.
- Install payload: 1,760,849 B measured vs 1,761,049 B ceiling (200 B free),
  61 files; `tests/test_packaging.py:261-262`.
- `docs/audit/claims-matrix.md`: 193,561 B, 507 lines, 196 claim IDs, score 97.7.
- `docs/` tree: 1.1 MB.

## Open defects / invariants (start of field)

- `gh issue view 464`: (1) `collect` marks read-only explorer residuals `INVALID`
  via `ScopeWrite` when the worktree was already dirty at baseline and unchanged;
  (2) `of new` mid-flight promotes the active field and the spawn wrapper prints
  `no ORDER` / residual lands twice.
- `gh issue view 459`: `owns-path` overlap is case-sensitive on case-insensitive
  hosts (macOS default).
- `gh issue view 460`: `write_field_bytes` check/write TOCTOU under
  `.orderfield/`.

## Gates at baseline

`bash scripts/validate-skill.sh` OK; `python3 docs/audit/check-claims.py` OK
(196 unique claim IDs, score 97.7); `python3 scripts/check_dead_defs.py` OK;
`python3 scripts/check_unused_imports.py` OK (56 files);
`python3 scripts/check_packaging_bump.py` OK.
