# Orderfield 100x quality cuts — sources

| Tool | Path / command |
| --- | --- |
| `of` CLI | `scripts/of/cli/`, `scripts/of/cli/ops.py`, `scripts/of/cli/wave.py`, `scripts/of/cli/__init__.py` |
| Kernel | `scripts/of/wal.py`, `scripts/of/field.py`, `scripts/of/events.py`, `scripts/of/notify.py`, `scripts/of/repo_metrics.py`, `scripts/of/doctor.py` |
| Docs / contract | `README.md`, `SKILL.md`, `references/skill-appendix.md`, `docs/events.md`, `docs/performance.md`, `docs/audit/claims-matrix.md` |
| Tools | `scripts/run_tests.py --fast`, `scripts/bench_of.py`, `scripts/of_dashboard.py` |
| Tests / gates | `python3 scripts/run_tests.py`, `bash scripts/validate-skill.sh`, `python3 docs/audit/check-claims.py`, `python3 scripts/check_packaging_bump.py`, `python3 scripts/check_dead_defs.py`, `python3 scripts/check_unused_imports.py`, `python3 scripts/check_agent_lessons.py` |
| Measurements | [baseline.md](baseline.md) · [after.md](after.md) · `bench_before.json` · `bench_after.json` · `bench_scale50.json` |
| Prior audit | `docs/audit/invariants.md`, `docs/audit/p0-stall-latency.md`, `docs/audit/claims-matrix.md` |

Docs sync: wave 1–4 findings landed in the release docs above (`README.md`, `SKILL.md`, `references/skill-appendix.md`, `docs/events.md`, `docs/performance.md`, `docs/architecture.md`, `docs/roadmap.md`, `docs/feature-map.md`, `docs/audit/claims-matrix.md`, `CHANGELOG.md`). Evidence pages live in this folder.
