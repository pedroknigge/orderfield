# Contributing

The code uses the standard library only. `main` is protected, so each change goes through a pull request.

## Done means

1. A test fails without the change and passes with it.
2. The documents that describe the behavior match the code.
3. `python3 scripts/run_tests.py` and `bash scripts/validate-skill.sh` exit 0.

## Where things are

| Change | File |
|---|---|
| The request, requirements, proofs, close | `scripts/direct/core.py` |
| Typed board, detail store, grep, notices | `scripts/direct/board.py` |
| Process tree, subreaper, budget checks, wait | `scripts/direct/proc.py` |
| Single-workspace swarm and worker slots | `scripts/direct/swarm.py` |
| Children | `scripts/direct/run.py`, and one class for each agent CLI in `harness.py` |
| Models and quota | `scripts/direct/team.py` |
| Reviewers | `scripts/direct/loop.py` |
| Records of earlier sessions | `scripts/direct/trail.py`, `redact.py` |
| Harness hooks (start, pre, post, stop, Orca) | `scripts/direct/hook.py` |
| Plan list-item parser | `scripts/direct/items.py` |
| Defect reports via `of issue` | `scripts/direct/issue.py` |
| Move from 1.x | `scripts/direct/migrate.py` |
| What the agent must do | `SKILL.md` |
| Installation | `install.sh`, `install.py`, `install.ps1`, `scripts/skill_place.py` |
| Product page | `site/`, `tests/test_site.py` |

After a change in `harness.py`, run one real child in that CLI. The tests use a fake CLI, so they do not see a flag that a new version removed.

## Version and changelog

One version for each release with a real change of behavior. The current section of `CHANGELOG.md` needs a `**Proof:**` line that names its tests. `scripts/validate-skill.sh` checks this. `python3 scripts/set_version.py X.Y.Z` writes the version in all places. The release steps are in [PUBLISH.md](PUBLISH.md).

## CI

The required checks on `main` are `test` (Ubuntu and macOS, Python 3.11 and 3.13, three shards), `unused-imports` and `gitleaks`. Do not rename these jobs: the protection of the branch uses their names. The workflow in `.github/workflows/test.yml` also runs a `windows` job, and `unused-imports` also runs `scripts/check_dead_defs.py`. Pushing a `v*.*.*` tag triggers `.github/workflows/release.yml` to build and upload the release assets.

## Measuring changes

See [docs/design/measure-changes.md](docs/design/measure-changes.md) for durable checks and the A/B protocol for prompt and skill changes.

Security defects: [SECURITY.md](SECURITY.md).
