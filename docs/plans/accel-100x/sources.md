# Accelerate 100x (1.13.2) — sources

| tool | behind |
| --- | --- |
| `of` CLI | `scripts/of/cli/__init__.py`, `scripts/of/constants.py`, `scripts/of/lazyattr.py`, `scripts/of/cli/ops.py`, `scripts/of/cli/spec_cmd.py` |
| kernel | `scripts/of/field.py`, `scripts/of/fs.py`, `scripts/of/home.py`, `scripts/of/wal.py`, `scripts/of/pack.py`, `scripts/of/process_origin.py`, `scripts/of/spawn_registry.py`, `scripts/of/doctor.py`, `scripts/of/host_ram.py`, `scripts/of/schema.py`, `scripts/of/timeutil.py`, `scripts/of/jsonutil.py`, `scripts/of/retain.py`, `scripts/of/roster.py`, `scripts/of/learn_checks.py` |
| tests / harness | `tests/test_cli_parser.py`, `tests/test_kernel_cli.py`, `tests/test_field_model.py`, `tests/test_field_wal.py`, `tests/test_hotpath_cuts.py`, `tests/test_field_lock_race.py`, `tests/test_security_run1.py`, `tests/test_properties.py`, `tests/test_host_ram.py`, `tests/test_schema_subset.py`, `tests/_harness.py` |
| docs / contract | `docs/performance.md`, `docs/plans/accel-100x/after.md`, `docs/architecture.md`, `docs/roadmap.md`, `docs/features/kernel/README.md`, `docs/features/adapters/README.md`, `docs/glossary.md`, `docs/troubleshooting.md`, `docs/audit/invariants.md`, `docs/audit/claims-matrix.md`, `SKILL.md`, `of/SKILL.md`, `references/principles.md`, `references/adapters.md`, `references/verbs/reference.md`, `README.md`, `CHANGELOG.md`, `VERSION` |
| measurements | `scripts/bench_of.py`, `/tmp/bench_pair.py`, `/tmp/final_bench.py`; results in `docs/performance.md`, `docs/plans/accel-100x/after.md` |
| gates | `python3 scripts/run_tests.py`, `bash scripts/validate-skill.sh`, `python3 docs/audit/check-claims.py`, `python3 scripts/check_packaging_bump.py`, `python3 scripts/check_agent_lessons.py`, `python3 scripts/check_writing.py`, `python3 scripts/set_version.py --check`, `python3 scripts/bench_of.py --scale-gate --quick --json` |
