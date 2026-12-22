# Sources — issues #469 / #472 / #473 and similar-error audit

Mission field: `ord_057d3e22`. Sources for the audit and fix slices. Do not pick extra tickets; read these files and commands.

| Tool | Source |
| --- | --- |
| `gh` | `gh issue view 469 --repo pedroknigge/orderfield --json number,title,body,comments` |
| `gh` | `gh issue view 472 --repo pedroknigge/orderfield --json number,title,body,comments` |
| `gh` | `gh issue view 473 --repo pedroknigge/orderfield --json number,title,body,comments` |
| Read / `rg` | `scripts/of/cli/spec_cmd.py` (`ReviewWitness`, `CloseChecklist`), `scripts/of/cli/wave.py` (`cmd_spawn`, `cmd_collect`, spawn retries), `scripts/of/pack.py` (`ReviewScope`), `scripts/of/field.py` (`SpawnRecord`) — issue #469 |
| Read / `rg` | `scripts/of_adapters.py` (`HostMcp`, `materialize`), `tests/test_spawn_trust.py` (`HostMcpIsolate`) — issue #472 |
| Read / `rg` | `scripts/of/regime.py` (`PlanIngress.write_baseline` / `apply`) and `scripts/of/spec.py` (`archive_previous_field`), `scripts/of/cli/init_cmd.py`, `tests/test_kernel_new.py` — issue #473 |
| `rg` | similar-error sweep: `rg -n 'started_at|review_start|write_baseline|overwrite|symlink_to|materialize\\(|_new_attempt|archive_previous_field' scripts/of scripts/of_adapters.py` |
| `python3` | `python3 scripts/run_tests.py tests/test_review_witness.py`, `python3 scripts/run_tests.py tests/test_spawn_trust.py`, `python3 scripts/run_tests.py tests/test_kernel_new.py` |
| `python3` | `python3 docs/audit/check-claims.py`, `python3 scripts/check_packaging_bump.py`, `python3 scripts/set_version.py --check` |
| `bash` | `bash scripts/validate-skill.sh` |
| `git` | `git log --oneline -15`, `git show --stat <sha>` |
| Markdown | `PUBLISH.md`, `CONTRIBUTING.md`, `docs/features/kernel/wave-review-scope.md`, `docs/features/kernel/README.md`, `CHANGELOG.md`, `VERSION`, `SKILL.md` |
