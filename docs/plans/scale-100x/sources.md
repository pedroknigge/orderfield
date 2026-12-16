# Scale 100x (0.11.0) — sources

| tool | behind |
| --- | --- |
| `of` CLI | `scripts/of/cli/`, `scripts/of/cli/ops.py`, `scripts/of/cli/wave.py`, `scripts/of/cli/field_cmd.py` |
| kernel | `scripts/of/wal.py`, `scripts/of/field.py`, `scripts/of/pack.py`, `scripts/of/spawn_registry.py`, `scripts/of/process_origin.py`, `scripts/of/regime.py`, `scripts/of/spec.py` |
| tests / harness | `tests/_harness.py`, `scripts/run_tests.py`, `tests/test_hotpath_cuts.py`, `tests/test_kernel_field.py`, `tests/test_kernel_pack.py`, `tests/test_kernel_cli.py`, `tests/test_kernel_spec.py`, `tests/test_properties.py` |
| docs / contract | `SKILL.md`, `references/skill-appendix.md`, `README.md`, `docs/performance.md`, `docs/roadmap.md`, `docs/audit/claims-matrix.md`, `docs/audit/invariants.md`, `CHANGELOG.md`, `PUBLISH.md`, `VERSION` |
| measurements | `docs/plans/scale-100x/baseline.md`, `docs/plans/scale-100x/after.md`, `scripts/bench_of.py` |
| open issues | `gh issue view 464`, `gh issue view 459`, `gh issue view 460` |
| gates | `python3 scripts/run_tests.py`, `bash scripts/validate-skill.sh`, `python3 docs/audit/check-claims.py`, `python3 scripts/check_packaging_bump.py`, `python3 scripts/check_dead_defs.py`, `python3 scripts/check_unused_imports.py`, `python3 scripts/check_agent_lessons.py`, `bash install.sh --from-release` |
