# Token diet 0.13.0 — blind A/B evidence (TOKEN-004)

Date: 2026-12-23. Baseline: `main` (0.12.4, extracted with `git archive`).
After: current checkout (phases 1-4, including compact mutating `of spec`,
`--brief` on contrast/resume, leader card, session guardrail tools).

## Commands

```bash
python3 scripts/bench_token_diet.py --before-ref main --seed 1223 --json
python3 scripts/bench_token_diet.py --before-ref main --seed 1223 --json --reveal
```

The first run is blind (no mapping in stdout; labels A/B shuffled by seed).
The second run with the same seed revealed the mapping
`A = before` (main), `B = after` (current checkout). Both runs exited 0.

## Numbers (stdout bytes per battery step)

| Step | Baseline bytes | After bytes | Baseline rows | After rows | Exits (base/after) |
| --- | ---: | ---: | ---: | ---: | --- |
| `of spec --add ADD-001 --text ...` | 281 | 189 | 1 | 0 | 0 / 0 |
| `of spec --from-file` (30 reqs) | 3,715 | 143 | 31 | 0 | 0 / 0 |
| `of spec --verified-contract BENCH-007 --cite evidence.txt` | 3,709 | 143 | 31 | 0 | 0 / 0 |
| `of contrast` (CLOSE BLOCKED) | 10,308 | 10,308 | 0 | 0 | 2 / 2 |
| `of resume` | 1,104 | 1,104 | 1 | 1 | 0 / 0 |
| `of patch --notes ... --quiet` | 6 | 6 | 0 | 0 | 0 / 0 |
| `of spec` (read-only listing, parity) | 3,709 | 3,727 | 31 | 31 | 0 / 0 |
| **Total** | **22,832** | **15,620** | **95** | **32** | matched |

## Parity and verdict

- Read-only `of spec` listing parity: **ok**. Requirement rows 31 → 31,
  ids equal, row lines equal. The 18-byte summary delta is the renamed
  `verified_contract` / `verified_internal` count labels, not hidden rows.
- Exits match: **true** (all 7 steps; expected exits 0/0/0/2/0/0/0).
- Battery ok: **true**. No measured diet step grew: **true**.
- Total stdout bytes: 22,832 → 15,620 (**−7,212 B, −31.6%**).
- Requirement rows printed: 95 → 32 (**−63 rows**).

**Verdict: `after_better: true`.** The blind A/B says the token diet is
better; `RELEASE-001` may proceed. Raw runs are archived in
`.orderfield/fields/ord_65170fb5/work/scratch/diet-bench/blind.json` and
`reveal.json`.
