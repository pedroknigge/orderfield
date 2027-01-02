# Documentation claims audit

> Hub: [AGENTS.md](../../AGENTS.md)
> **Code is source of truth.** Docs do not override implementation.
> **Living claims v0:** anchors + severity.

**Date:** 2027-01-01
**Scope:** project
**Audit-scope:** full-tree (opt-in)
**Intent:** audit
**Out:** root
**Auditor:** documentation-manager

## Summary

| Verdict | Count |
|---|---:|
| OK | 16 |
| Partial | 0 |
| Missing | 0 |
| Contradicted | 0 |
| Unverifiable | 0 |

| Severity | Count |
|---|---:|
| critical | 5 |
| normal | 11 |

**Truth score (advisory):** `100` (`(16 * 100 + 0 * 50) / 16`) — not a merge gate.
**CI gate:** fail if any **critical** + **Contradicted** (local `audit-claims.sh`).

**Go/no-go (ops, not this matrix):** production Gate A/B is a signed **TO-BE** record (not present in this repo). **living-claims CI ≠ production go/no-go**.

**Top risks:**
1. `docs/audit/claims-matrix.md` is not yet wired into `.github/workflows/test.yml` as a CI gate.

**Recommended next Intent:** none (sync complete, including `scripts/check_release_assets.py` docstrings).

## Code inventory (high level)

| Kind | Evidence (paths / symbols) | Notes |
|---|---|---|
| CLI entry & engine | `scripts/of.py`, `scripts/direct/*.py` | Remeasure: `ls scripts/direct/*.py \| wc -l` |
| Harness adapters | `scripts/direct/harness.py` (`Claude`, `OpenCode`, `Codex`, `Grok`, `Agy`, `Fx`) | Minimum CLI versions enforced at runtime |
| Hooks & Claude plugin | `hooks/hooks.json`, `hooks/codex-hooks.json`, `hooks/cursor-hooks.json`, `hooks/run.sh`, `.claude-plugin/plugin.json`, `.claude-plugin/band.tsx` | PreToolUse, PostToolUse, session, and live status band |
| Installers | `install.sh`, `install.py`, `install.ps1` | macOS/Linux and Windows release installers |
| CI & release workflows | `.github/workflows/test.yml`, `.github/workflows/release.yml`, `.github/workflows/pages.yml` | Actions pinned to full commit SHAs |
| Static site | `site/index.html`, `site/llms.txt`, `site/llms-full.txt`, `site/sitemap.xml`, `site/robots.txt` | Published by `pages.yml` |
| Tests & gates | `scripts/run_tests.py`, `scripts/validate-skill.sh`, `tests/test_*.py` | Remeasure: `ls tests/test_*.py \| wc -l` |

## Claims matrix

| ID | Claim (quote or paraphrase) | Source doc | Code evidence | Anchor path | Anchor symbol | Anchor hash | Severity | Verdict | Action |
|---|---|---|---|---|---|---|---|---|---|
| C-001 | Engine imports Python 3.11+ stdlib only | AGENTS.md, DEPENDENCIES.md | Architecture guardrail in `validate-skill.sh` restricts imports to `sys.stdlib_module_names \| {"direct"}` | scripts/validate-skill.sh | allowed | | critical | OK | keep |
| C-002 | Version `2.0.10` synchronized across `VERSION`, `SKILL.md`, `of/SKILL.md`, `README.md`, `docs/architecture.md`, `site/index.html`, `site/llms.txt`, `CHANGELOG.md` | SKILL.md, README.md, docs/architecture.md | `python3 scripts/set_version.py --check` exits 0 with `2.0.10` | scripts/set_version.py | --check | | critical | OK | keep |
| C-003 | Minimum child harness versions: `claude 2.1.333+`, `codex 0.180.0+`, `grok 2.0.6+`, `agy 1.5.22+`, `opencode 2.4.4+`, `fx 0.0.21+` | SKILL.md, DEPENDENCIES.md | Exact `min_version` values on `Claude`, `Codex`, `Grok`, `Agy`, `OpenCode`, `Fx` | scripts/direct/harness.py | min_version | | critical | OK | keep |
| C-004 | Release publishes 5 assets (`SHA256SUMS`, `install.ps1`, `install.py`, `install.sh`, `orderfield-<ver>.tar.gz`) verified by `scripts/check_release_assets.py` | PUBLISH.md | `ReleaseAssets.names()` returns the exact 5 asset names | scripts/check_release_assets.py | ReleaseAssets.names | | critical | OK | synced in 2027-01-01 pass; fixed stale "three names" text |
| C-005 | Tag push `v*.*.*` triggers automated release-asset build and upload | PUBLISH.md, CONTRIBUTING.md | `on.push.tags: ["v*.*.*"]` and `workflow_dispatch` build, verify, and upload all 5 assets | .github/workflows/release.yml | upload | | normal | OK | synced in 2027-01-01 pass; documented `release.yml` |
| C-006 | All `scripts/direct/` modules documented in `docs/architecture.md` and `CONTRIBUTING.md`, plus all 3 installers | docs/architecture.md, CONTRIBUTING.md | `board.py`, `proc.py`, `swarm.py`, `hook.py`, `items.py`, `issue.py`, `install.py`, `install.ps1` now listed | scripts/direct/core.py | verb | | normal | OK | synced in 2027-01-01 pass; added 6 missing modules and `install.py`/`install.ps1` to `CONTRIBUTING.md` |
| C-007 | Required CI checks (`test`, `unused-imports`, `gitleaks`), `windows` job, and `check_dead_defs.py` | CONTRIBUTING.md | Matching jobs and step exist in workflow | .github/workflows/test.yml | jobs | | normal | OK | synced in 2027-01-01 pass |
| C-008 | All CI GitHub Actions pinned to full commit SHAs | DEPENDENCIES.md | Every `uses:` entry uses a 40-char commit SHA | .github/workflows/test.yml | uses | | normal | OK | keep |
| C-009 | `.orderfield/` created with mode `0700`, `ORDER.md` with `0444`, `notes/GN.md` with `0600` | SECURITY.md, docs/architecture.md | `core.py` sets `0o700` and `0o444`; `board.py` opens temp notes with `0o600` | scripts/direct/core.py | 0o700 | | critical | OK | keep |
| C-010 | Session trail reader covers Claude, Codex, Grok, agy, and OpenCode | SECURITY.md, docs/architecture.md | `found()` inspects sessions for all 5 harnesses | scripts/direct/trail.py | found | | normal | OK | keep |
| C-011 | Typed board entry kinds: `FACT`, `OBSERVED`, `FAIL`, `CLAIM`, `SUGGESTION`, `UPDATE_SUMMARY`, `ONBOARD`, `RETIRE` | docs/glossary.md, docs/architecture.md | Exact tuple defined in `BOARD_TYPES` | scripts/direct/board.py | BOARD_TYPES | | normal | OK | keep |
| C-012 | Child stop guards: 5 permission denials, 6 repeated tool calls, 15m quiet limit, 85% warn / 100% stop budget | docs/architecture.md, docs/troubleshooting.md | `DENY_LIMIT = 5`, `REPEAT_LIMIT = 6`, `QUIET_LIMIT_S = 900`, `budget_state()` thresholds `0.85` / `1.0` | scripts/direct/run.py | DENY_LIMIT | | normal | OK | keep |
| C-013 | Linux subreaper (`PR_SET_CHILD_SUBREAPER`), `OF_WORKER_TAG`, and `of wait` exit codes `0/3/4/5` | docs/architecture.md, docs/troubleshooting.md | `enable_subreaper()`, `TAG_ENV`, `wait_cmd()`, `WAIT_RULES` | scripts/direct/proc.py | enable_subreaper | | normal | OK | keep |
| C-014 | PreToolUse and PostToolUse hooks wired for Claude Code, Codex, and Cursor | docs/architecture.md | Present in `hooks/hooks.json`, `hooks/codex-hooks.json`, `hooks/cursor-hooks.json` | hooks/hooks.json | PreToolUse | | normal | OK | keep |
| C-015 | `.claude-plugin/band.tsx` polls `of watch --json` every 2 seconds only when `.orderfield/` exists | docs/architecture.md | `POLL_MS = 2000` and `existsSync(join(cwd, '.orderfield'))` guard | .claude-plugin/band.tsx | POLL_MS | | normal | OK | keep |
| C-016 | Registered CLI verbs match docs (`start`, `new`, `resume`, `amend`, `need`, `plan`, `keep`, `split`, `prove`, `note`, `close`, `watch`, `hook`, `issue`, `loop`, `wait`, `run`, `stop`, `swarm`, `team`) | README.md, SKILL.md | All 20 verbs registered via `verb(...)` across `scripts/direct/` | scripts/direct/core.py | verb | | normal | OK | keep |

## Verdict definitions

| Verdict | Meaning |
|---|---|
| **OK** | Matches code |
| **Partial** | Exists but incomplete vs claim |
| **Missing** | Not found in code |
| **Contradicted** | Code conflicts with claim |
| **Unverifiable** | Not a structural claim |

## Follow-on plan (optional)

- [x] Update stale docstrings in `scripts/check_release_assets.py` (lines 4 and 24) from "three" to "five".
- [ ] Optionally wire `audit-claims.sh` into CI if the maintainer wants automated matrix gating.

## Related

- [AGENTS.md](../../AGENTS.md)
- [docs/architecture.md](../architecture.md)
- [CONTRIBUTING.md](../../CONTRIBUTING.md)
- [PUBLISH.md](../../PUBLISH.md)
