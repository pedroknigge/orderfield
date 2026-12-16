# Baseline measurements — 0.9.23 (before wave 1)

Captured on this checkout (macOS, Python 3, contended during wave 1 start; relative deltas are the signal).

| Measure | Baseline |
| --- | --- |
| `of doctor` (repo, default includes `gh` repo metrics) | 1.69 s – 3.15 s (network variance) |
| `of pulse` (temp field, 3 in-flight children) | 0.23 s – 0.65 s (includes repo mtime walk) |
| `of resume --json` (temp field) | 0.07 s – 0.19 s |
| `of status --json` (temp field) | 0.17 s – 0.39 s |
| WAL new-generation bytes per `of pack` commit (tiny temp field, commits 1→3) | 26,083 → 31,927 → 37,771 bytes (every field file rewritten each commit) |
| `scripts/run_tests.py` fast tier | does not exist; full suite ~6.15 min (85 modules, 1,892 tests, 0.9.21 note) |

Notes:

- Interpreter + import floor is ~40–60 ms (docs/audit/invariants.md).
- WAL generation sizes grow with the whole field because `FieldWal.commit()` writes every inherited blob with fsync.
- `of doctor` spends most of its time in two network `gh` calls (repo/PR metrics); those do not change `ok`.
- Measurements were captured before integrating wave 1; final numbers are measured on the integrated tree in `after.md`.
