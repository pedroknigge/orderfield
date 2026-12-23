# STE-100 of human output — blind A/B evidence (STE-003)

Date: 2026-12-23. Baseline: `v0.13.0`. After: this checkout (STE-003
human-text review; machine lines, JSON keys, IDs, verb names, flags, and
exit codes unchanged).

## Commands

```bash
python3 scripts/bench_token_diet.py --before-ref v0.13.0 --seed 1223 --json --reveal
```

The run exited 0. The reveal line printed `A=before`, `B=after`. Raw JSON
for both sides is archived under
`.orderfield/fields/ord_d1831bec/work/scratch/ste-cli/bench_before.json`
and `bench_after.json`.

## Numbers (stdout bytes per battery step)

| Step | Before bytes | After bytes | Before rows | After rows | Exits before/after |
| --- | ---: | ---: | ---: | ---: | --- |
| `of spec --add ADD-001 --text ...` | 189 | 189 | 0 | 0 | 0 / 0 |
| `of spec --from-file` (30 reqs) | 143 | 143 | 0 | 0 | 0 / 0 |
| `of spec --verified-contract BENCH-007 --cite evidence.txt` | 143 | 143 | 0 | 0 | 0 / 0 |
| `of contrast` (CLOSE BLOCKED) | 10,308 | 10,298 | 0 | 0 | 2 / 2 |
| `of resume` | 1,104 | 1,104 | 1 | 1 | 0 / 0 |
| `of patch --notes ... --quiet` | 6 | 6 | 0 | 0 | 0 / 0 |
| `of spec` (read-only listing, parity) | 3,727 | 3,727 | 31 | 31 | 0 / 0 |
| **Total** | **15,620** | **15,610** | **32** | **32** | matched |

## Parity and verdict

- Read-only `of spec` listing parity: **ok**. Requirement rows 31 → 31,
  ids equal, row lines equal, bytes 3,727 → 3,727.
- Exits match: **true** for all 7 steps. Expected exits hold.
- Battery ok: **true**. No measured step grew: **true**.
- Total stdout bytes: 15,620 → 15,610 (**−10 B**, from the shorter
  `of contrast` next line).
- Requirement rows printed: 32 → 32.
- Verdict: **`after_better: true`**.

## Human text review notes

- Fixed prose over 25 words in multi-line and template messages that the
  single-line linter does not scan.
- Fixed the `ContrastReport.NEXT_BLOCKED` data-table message over 25 words.
- Split long `of` notes in `field.py`, `learn.py`, `wal.py`, `doctor.py`,
  and the child prompt in `pack.py`. Replaced fragment sentences and a
  vague quantifier while keeping machine facts and tested phrases.
- `python3 scripts/check_writing.py` passes.
