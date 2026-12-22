# Sources — harness 30-day changelog review (2026-11-22 → 2026-12-22)

Mission: review the last 30 days of changelogs/release notes for every officially supported
headless harness adapter except `opencode` (done in 0.12.2) and `cursor` (now unified into
Grok Build), select actionable improvements / bug / process fixes for orderfield, and
implement them for the next patch release (0.12.3).

Do not review opencode again. Cursor is not a separate review target: its CLI now resolves to
the unified Grok Build binary (`agent` / `cursor-agent` / `grok`). Upstream entries that are
only context are not kernel claims.

## Harness changelog sources

| Harness | Tool / source |
| --- | --- |
| claude | `gh release list --repo anthropics/claude-code --limit 80 --json tagName,publishedAt,isPrerelease`; `gh release view <tag> --repo anthropics/claude-code --json body,publishedAt` (tags v2.1.331..v2.1.355 in window); local `claude --help`, `claude --version`; docs https://code.claude.com/docs/en/headless and https://code.claude.com/docs/en/errors |
| codex | `gh release list --repo openai/codex --limit 100 --json tagName,publishedAt,isPrerelease`; `gh release view <tag> --repo openai/codex --json body,publishedAt`; `gh api repos/openai/codex/contents/CHANGELOG.md --jq .download_url` then fetch raw; local `codex --help`, `codex exec --help` |
| grok | local `~/.grok/CHANGELOG.md` (entries 2.0.16–2.0.21, 2026-12-07..2026-12-11), `~/.grok/README.md`, `grok --help` (headless flags, output formats, permission modes, sandbox, resume), `agent --version` / `cursor-agent --version` (unified Grok Build CLI 2.0.21). Cursor is excluded from separate review; https://cursor.com/changelog may provide context only. |
| agy | local `~/.gemini/antigravity-cli/cache/CHANGELOG.md`; `gh api repos/google-antigravity/antigravity-cli/contents/CHANGELOG.md --jq .download_url` then fetch raw; `agy --help`; https://antigravity.google/docs/cli/headless |
| orca | https://orca.dev/changelog (curl / Python urllib, entries Nov 22–Dec 22 2026, app 1.4.3xx); local `orca --help`, `orca agent-context --json`, `orca --version` (1.4.318) |
| qwen | `gh release list --repo QwenLM/qwen-code --limit 100 --json tagName,publishedAt,isPrerelease`; `gh release view <tag> --repo QwenLM/qwen-code --json body,publishedAt` (v0.29.x..v0.31.0 in window); `gh api repos/QwenLM/qwen-code/contents/CHANGELOG.md --jq .download_url` then fetch raw; local `qwen --help` |

## Repository sources

| Area | Tool / source |
| --- | --- |
| Adapter tables / argv / trust / resume / models | Read / `rg`: `scripts/of_adapters.py`, `scripts/of/cli/wave.py`, `scripts/of/field.py` |
| Existing adapter proof | Read / `rg`: `tests/test_spawn_trust.py`, `tests/test_stream_json.py`, `tests/test_wave_integrity.py`, `tests/test_spawn_*`, `tests/test_kernel_*` |
| Adapter docs | Read: `docs/features/adapters/README.md`, `references/adapters.md`, `docs/architecture.md`, `docs/audit/claims-matrix.md` |
| Release contract | Read: `PUBLISH.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `VERSION` (`0.12.2`), `README.md`, `SKILL.md`, `of/SKILL.md`, `install.sh`, `tests/test_packaging.py`, `scripts/set_version.py`, `scripts/check_packaging_bump.py`, `scripts/check_release_assets.py` |
| Model classification / catalog | `python3 scripts/of.py models --adapter agy --json`; https://antigravity.google/docs/models/ (model tiers, efforts, Orchestrator planner/executor guidance, fetched 2026-12-22); https://antigravity.google/docs/cli/headless/ (slugs/efforts); `scripts/of/model_discovery.py`, `scripts/of/model_enrich.py`, `scripts/of/model_catalog.py`, `docs/model-catalog.json`, `docs/model-catalog.md`, `tests/test_model_discovery.py` |
| agy swarm / Orchestrator | https://antigravity.google/docs/swarm/ (fetched 2026-12-22: `/swarm` preview, workers/reviewers/monitor, shared board); `agy --help` (`--mode`, `--settings`, `--no-server`, `--agent`), `agy agents`, `agy models`; user steering: better model classification + swarm/Orchestrator integrated in Antigravity |
| New models steering (2026-12-22) | `python3 scripts/of.py models --json --timeout 30`; Claude v2.1.354 release notes (Opus 5.6 `claude-opus-5-6` $4/$20, Sonnet 5.6 `claude-sonnet-5-6` $2/$10, 1M context; default on most plans); Codex rust-v0.179.0 / CHANGELOG (`gpt-6.3-astra` default for eligible accounts; live discovered `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6.1-sol`, `gpt-6.1-terra`, `gpt-6-sol`, `gpt-6-luna`); Grok unified `grok models` lists cross-provider `claude-opus-5-6`, `claude-sonnet-5-6`, `gemini-helium`, `gemini-4-neon/carbon/argon`, `gpt-6.3-astra`; agy `agy models` lists `gemini-helium-*`, `gemini-pro-orchestrator*`, `claude-opus-5-5-*`, `claude-sonnet-5-5-*`. User rule: `--fast` modes often consume double tokens; do NOT promote them (do not infer frontier/mid just because base family is frontier; keep honest cheap/unknown + note). |
| Verification | `python3 scripts/run_tests.py --top 20`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check` |
| Git / release | `git status --short`, `git log --oneline -15`, `gh release list --repo pedroknigge/orderfield` |
