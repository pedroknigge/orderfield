# Sources — issue #476 replay ESCALATE / empty-wave next-wave

Mission: fix #476 and carry it to the next patch release (0.12.4).

| Tool | Source |
| --- | --- |
| `gh` | `gh issue view 476 --repo pedroknigge/orderfield --json number,title,body,comments` |
| Read / `rg` | `scripts/of/replay.py` (`DiscoveryReplay._escalated`, `decide`, `unstable`, `_red_streak`) |
| Read / `rg` | `scripts/of/regime.py` (`wave_transition_blockers`, `phase_transition_errors`, `wave_transition_errors`) |
| Read / `rg` | `scripts/of/cli/ops.py` (`NextPlan.wave_gate`, `WAVE_BLOCK_ACTION`, `Compute`, `next_legal_action`) and `scripts/of/field.py` (`EscalateUnblock`) |
| Tests | `tests/test_replay_policy.py` (`ReplayChecks`, `ReplayPolicy`), `tests/test_kernel_field.py` (`EscalateUnblockNext`), `tests/test_kernel_regime.py` (empty wave / phase), `tests/test_resume_next.py` |
| Reproduction | build a temp field with a requirement red over two waves whose wave integrate report is `regime=escalate_up` for a field residual reason without the requirement id; patch + next-wave empties the current wave; `of resume` / `of resume --json` must not stay on ESCALATE and `of next-wave` must accept an empty unintegrated wave; add CLI/unit regressions |
| Release contract | Read: `PUBLISH.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `VERSION` (`0.12.3`), `README.md`, `SKILL.md`, `of/SKILL.md`, `install.sh`, `docs/architecture.md`, `docs/features/kernel/README.md`, `docs/features/adapters/README.md`, `docs/audit/claims-matrix.md`, `docs/context-control.md`, `docs/external-brief.md`, `docs/feature-map.md`, `docs/roadmap.md`, `docs/glossary.md`, `references/adapters.md`, `references/verbs/*.md`, `tests/test_packaging.py`, `scripts/set_version.py`, `scripts/check_packaging_bump.py`, `scripts/check_release_assets.py` |
| Verification | `python3 scripts/run_tests.py --top 20`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check` |
| Git / release | `git status --short`, `git log --oneline -15`, `gh release view v0.12.3 --repo pedroknigge/orderfield` |
