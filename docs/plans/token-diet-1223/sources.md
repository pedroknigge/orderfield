# Sources — token diet 0.13.0 (4 phases + blind A/B + release)

Mission: implement the four token-optimization phases from the 2026-12-23
Grok session audit, prove improvement with a blind A/B comparison against
`main`, prepare the next path release, and publish it only if the comparison
says the new cut is better.

## User brief

`@of implementa las 4 fases y prepara todo para el próximo path release. Haz un
blind test, compara y si es mejor publica el path release.`

## Audit evidence (read-only)

| Tool / path | What it proves |
| --- | --- |
| `~/.grok/agent-host/sessions/de2373ee-1c93-4935-9ef3-273672f32421/usage.json` | Session S1: 240,529,971 input tokens (228,283,520 cached), 2,941 calls, 101 turns, 80 compaction segments |
| `~/.grok/agent-host/sessions/3764a5e9-75bb-4145-b383-433ec85bf923/usage.json` | Session S2: 191,487,501 input tokens (182,199,680 cached), 1,373 calls, 56 turns, 16 compaction segments |
| `~/.grok/agent-host/projects/.../agent-transcripts/*/compaction/segment_*.md` | 96 segments (64.4 MB + 14.0 MB); static Turn1 base 212 KB; weighted replay breakdown |
| `~/.grok/agent-host/sessions/*/session.sqlite` tool-result blobs | `Read` 29.1 MB raw; `Shell` 23.9 MB raw; `of spec` 6.29 MB + 5.57 MB (8× 425 KB) |
| `~/.grok/agent-host/sessions/*/grok-session-tally` | compactions 154 / 54; tool call counts |
| Claude profile transcript `18a1ed25-...jsonl` (deduped by message.id) | 461.0 M input over 2,198 calls; 13 compactions; cache_read 98.8% |
| `docs/harness-budget-handoff.md` | existing cut recipe and the boundary: harness owns the cut, Orderfield owns continuation |

## Repository surfaces

| Area | Path |
| --- | --- |
| Spec output / contrast | `scripts/of/cli/spec_cmd.py`, `scripts/of/cli/__init__.py` |
| Resume output | `scripts/of/cli/ops.py` (`cmd_resume`), `scripts/of/cli/__init__.py` |
| Skill surface | `SKILL.md`, `references/skill-appendix.md`, `references/verbs/*.md`, `scripts/skill_surface.py`, `evals/fixtures/skill-half-life.md` |
| Context / budget docs | `docs/context-control.md`, `docs/harness-budget-handoff.md` |
| Tests | `tests/test_kernel_spec.py`, `tests/test_kernel_cli.py`, `tests/test_kernel_field.py`, `tests/test_skill_half_life.py`, `tests/test_packaging.py` |
| Bench / tools | `scripts/bench_of.py` (pattern), `scripts/run_tests.py`, `scripts/validate-skill.sh` |
| Release contract | `PUBLISH.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `VERSION` (`0.12.4`), `README.md`, `of/SKILL.md`, `install.sh`, `scripts/set_version.py`, `scripts/check_packaging_bump.py`, `scripts/check_release_assets.py`, `docs/audit/claims-matrix.md`, `tests/test_packaging.py` |
| Blind A/B evidence | `docs/plans/token-diet-1223/after.md` (written after the run) |
| Git / release | `git status --short`, `git log --oneline -10`, `gh release list --repo pedroknigge/orderfield` |

## Four phases (from the audit)

1. **Output diet** — `of spec` mutating output compact by default, `--verbose` restores rows; `of contrast --brief`; `of resume --brief`.
2. **Read diet** — `references/leader-card.md` + `docs/context-control.md` + one-verb loading; no raw ORDER/REQUIREMENTS rereads.
3. **Session discipline and polling** — `docs/harness-budget-handoff.md` measured Grok `usage.json` recipe + polling rules in verbs.
4. **Measurement and guardrail** — `scripts/bench_token_diet.py` blind A/B, `scripts/session_budget.py` Grok cut guard, `docs/plans/token-diet-1223/after.md` evidence.

Release: `0.13.0` only if the blind A/B says better (`RELEASE-001`), with the
PUBLISH gate and remote tag/release verification.

## Verification

```bash
python3 scripts/run_tests.py --top 20
bash scripts/validate-skill.sh
python3 docs/audit/check-claims.py
python3 scripts/check_packaging_bump.py
python3 scripts/set_version.py --check
python3 scripts/bench_token_diet.py --before-ref main --json
git diff --check
```
