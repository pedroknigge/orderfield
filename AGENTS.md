# Orderfield — rules for any harness

To use Orderfield on a project, follow [SKILL.md](SKILL.md). This page is for work on this repository.

1. If `.orderfield/` exists, start with `of resume` and do the printed `next`. Continue until the request is closed or the user stops it.
2. The engine is `scripts/direct/`. `scripts/of.py` only checks the Python version and starts it. The engine imports the standard library and nothing else.
3. Code wins. After a change of behavior, update the documents that describe it, and add a test that fails without the change.
4. Less code is better. Before you add a verb, a flag or a file, look for one that can go.
5. Commit on a branch. A push, a tag and a release need the yes of the user.
6. Defects of `of` go to the public issues only through `of issue`, and only after the user says yes. A child never posts.
7. Version 1 (`ORDER.json`, waves, packets) is not here. Its last code is the tag `v1.15.3`. `scripts/direct/migrate.py` moves an open field.

| Work | Command |
|---|---|
| All tests | `python3 scripts/run_tests.py` |
| Some tests | `python3 scripts/run_tests.py test_direct_core test_direct_run` |
| All other gates | `bash scripts/validate-skill.sh` |
| New version | `python3 scripts/set_version.py X.Y.Z` |

## Writing standard

Write English documents and the text that `of` prints in the ASD-STE100-aligned standard: [docs/design/writing-standard.md](docs/design/writing-standard.md). Terms are in [docs/glossary.md](docs/glossary.md). The linter is `python3 scripts/check_writing.py`.

Input-language rule: answer in the language of the user. Spanish input gets a Spanish answer. Do not translate the user's words, quotes, or names.

## Documents

- [README.md](README.md): what it is and how to install it
- [PRINCIPLES.md](PRINCIPLES.md): what must not change
- [docs/architecture.md](docs/architecture.md): files, events and guarantees
- [docs/troubleshooting.md](docs/troubleshooting.md): messages and what to do
- [docs/roadmap.md](docs/roadmap.md): work that is not done
- [docs/design/measure-changes.md](docs/design/measure-changes.md): durable checks and A/B protocol for prompt and skill changes
- [docs/audit/claims-matrix.md](docs/audit/claims-matrix.md): structural claims audit against code
- [CONTRIBUTING.md](CONTRIBUTING.md), [PUBLISH.md](PUBLISH.md), [SECURITY.md](SECURITY.md), [DEPENDENCIES.md](DEPENDENCIES.md), [CHANGELOG.md](CHANGELOG.md)
