# Sources — ASD-STE100 writing standard (path release 1.13.1)

Mission: adopt ASD-STE100-aligned writing for Orderfield internal text and
`of` human output, enforce it with a stdlib gate, keep the machine contract
stable, and publish path release 1.13.1.

## User brief

- `Como estándar quisiera adoptar qué todo internamente y lo que genera of sea ASD-STE100 así también ahorra tokens y es más efectivo.`
- `Si, adoptar pero path release 1.13.1`

## Surfaces

| Area | Path |
| --- | --- |
| Standard and terms | `docs/design/writing-standard.md` (new), `docs/glossary.md`, `AGENTS.md` |
| Normative prose | `SKILL.md`, `of/SKILL.md`, `CHILD.md`, `README.md`, `references/skill-appendix.md`, `references/adapters.md`, `references/verbs/*.md`, `docs/context-control.md`, `docs/harness-budget-handoff.md` |
| Linter and gate | `scripts/check_writing.py` (new), `scripts/validate-skill.sh`, `tests/test_writing_standard.py` (new) |
| `of` human text | string literals in `scripts/of/**/*.py` and `scripts/of.py`; machine lines, JSON, IDs, verb names and exit codes stay unchanged |
| Baseline and measurement | `v0.13.0` tag; `scripts/bench_token_diet.py --before-ref v0.13.0 --json`; `docs/plans/ste100-standard/after.md` |
| Release | `VERSION`, `CHANGELOG.md`, `README.md`, `SKILL.md`, `of/SKILL.md`, `install.sh`, docs lockstep, `tests/test_packaging.py`, `PUBLISH.md` |

## Baseline counts (2026-12-23, v0.13.0)

- Markdown prose (normative files, code/table/URL stripped): 2,578 sentences.
- Violations of sentence length > 25 words or banned theater words: 101.
  Top files: README (17), `references/verbs/resume.md` (14), `references/verbs/spawn.md` (12),
  `docs/glossary.md` (12), `references/verbs/pack.md` (9).
- `scripts/of/**/*.py` single-line string literals: 1,739 sentences; 23 violations
  (top: `scripts/of/spec.py` 5, `scripts/of/receipt.py` 4, `scripts/of/cli/ops.py` 3).

## Verification

```bash
python3 scripts/check_writing.py --self-test
python3 scripts/check_writing.py
python3 scripts/run_tests.py --top 20
bash scripts/validate-skill.sh
python3 scripts/bench_token_diet.py --before-ref v0.13.0 --seed 1223 --json
python3 scripts/set_version.py --check
python3 scripts/check_packaging_bump.py
git diff --check
```
