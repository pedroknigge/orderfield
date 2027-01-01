# Dependencies

**Third-party runtime packages: none.** Orderfield uses the Python 3.11+ standard library. There is no `requirements.txt`, `pyproject.toml` or lockfile.

| Kind | What |
|---|---|
| Runtime | CPython standard library |
| Children | One of these CLIs on PATH: `claude` 2.1.333+, `codex` 0.180.0+, `grok` 2.0.6+, `agy` 1.5.22+, `opencode` 2.4.4+, `fx` 0.0.21+. Orderfield supports a harness CLI for 30 days. An older CLI must be updated. fx children are advisory: stable fx has no pre-write hooks. Native Windows has no fx build. |
| Optional | `git` (the list of changed files), `gh` (only `of issue`), `orca` (status line and quota) |
| CI | `actions/checkout`, `actions/setup-python`, `gitleaks/gitleaks-action`; for the site `actions/configure-pages`, `actions/upload-pages-artifact`, `actions/deploy-pages`; each pinned to a full commit SHA. Dependabot proposes updates each week |

A new package needs a decision of the owner and a line in the changelog.
