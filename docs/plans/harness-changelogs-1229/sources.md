# Sources — harness changelog review (2026-12-22 → 2026-12-29)

Incremental review for Orderfield 2.0.1. Version 2.0.0 removed the 1.x kernel
(`scripts/of_adapters.py`, model catalog and claims matrix). The review uses the current
2.0.1 surfaces: `scripts/direct/harness.py`, `scripts/direct/team.py`,
`scripts/direct/run.py`, `tests/test_direct_harness.py`, `tests/test_direct_team.py`.
`of 0.12.3` was not used because the checkout is 2.0.1.

## Upstream harness sources

| Harness | Source |
| --- | --- |
| claude | `gh release list --repo anthropics/claude-code`; `gh release view v2.1.356/v2.1.357/v2.1.358`; local `claude --version` (2.1.358) |
| codex | `gh release list --repo openai/codex`; `gh release view rust-v0.180.0`; local `codex --version` (0.180.0), `codex exec --help` |
| grok | `~/.grok/CHANGELOG.md` (2.0.28–2.0.30); local `grok --version` (2.0.30), `grok --help`, `grok models`; cursor is not reviewed separately |
| opencode | `gh release list --repo sst/opencode`; `gh release view v2.6.7/v2.7.0`; local `opencode --version` (2.6.7), `opencode run --help` |
| orca | `gh release list --repo stablyai/orca`; `gh release view v1.4.319`–`v1.4.326`; local `orca --version` (1.4.322), `orca worktree --help` |
| agy | `https://raw.githubusercontent.com/google-antigravity/antigravity-cli/main/CHANGELOG.md` (1.6.2–1.6.5); `gh api repos/google-antigravity/antigravity-cli/releases`; local `agy --version` (1.6.4), `agy --help`, `agy models` |
| qwen | `gh release list --repo QwenLM/qwen-code`; `gh release view v0.31.1/v0.32.0/v0.33.1/v0.34.0`; local `qwen --version` (0.32.0). Qwen is not a 2.0.1 child harness |

## Repository sources

- `scripts/direct/harness.py`: argv, permissions, stream readers.
- `scripts/direct/team.py`: session model/effort detection and model lists.
- `scripts/direct/run.py`: child start and model/effort fallback.
- `tests/test_direct_harness.py`, `tests/test_direct_run.py`, `tests/test_direct_team.py`.
- Validation: `python3 scripts/run_tests.py --top 20`, `bash scripts/validate-skill.sh`,
  `python3 scripts/set_version.py --check`, `git diff --check`.
