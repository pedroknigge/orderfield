# Orderfield feature map

One row per user-facing feature. The rows are the README command table, plus Field WAL. Reach is the `of` subcommand. The `/of` skill runs that command. A proof token is a test module (`tests/test_*.py`), an `of` subcommand, or a verify-of feature (`verify-of <id>`).

`python3 scripts/check_agent_lessons.py` rule `feature-map` fails when a named proof does not exist. The failure line names the fix.

| Feature | Reach | Proof |
|---|---|---|
| Init | `of init` | `tests/test_kernel_new.py`; `verify-of init-plan` |
| Resume | `of resume` | `tests/test_resume_next.py` |
| Status | `of status` | `tests/test_kernel_cli.py` |
| Activity lines (contract/evidence/budget) | `of status` | `tests/test_kernel_field.py` |
| Detect | `of detect` | `tests/test_kernel_cli.py` |
| Doctor | `of doctor` | `tests/test_kernel_cli.py`; `verify-of doctor` |
| Pack | `of pack` | `tests/test_kernel_pack.py`; `verify-of pack-wave` |
| Spawn | `of spawn` | `tests/test_spawn_trust.py` |
| Supervision by signs of life | `of spawn` | `tests/test_supervision.py` |
| Live requirement progress | `of progress` | `tests/test_supervision.py` |
| Stop one child | `of stop` | `tests/test_supervision.py` |
| Worktree for every adapter | `of spawn` | `tests/test_guarantees.py`; `tests/test_worktree_proof.py` |
| Close runs the proof again | `of close` | `tests/test_guarantees.py` |
| Quota hold | `of status` | `tests/test_spawn_trust.py` |
| Collect | `of collect` | `tests/test_kernel_pack.py`; `tests/test_wave_integrity.py`; `verify-of collect-wave` |
| Integrate | `of integrate` | `tests/test_kernel_regime.py` |
| Contrast | `of contrast` | `tests/test_kernel_spec.py` |
| Close | `of close` | `tests/test_close_proof.py`; `verify-of close-field` |
| Evidence close | `of close` | `tests/test_done_when_evidence.py`; `verify-of evidence-close` |
| Plan feature map | `of init` | `tests/test_plan_feature_map.py`; `verify-of plan-feature-map` |
| Learn checks | `of learn` | `tests/test_learn_checks.py`; `verify-of learn-checks` |
| Sibling fields | `of new` | `tests/test_kernel_fields.py` |
| Patch | `of patch` | `tests/test_kernel_field.py` |
| Spec | `of spec` | `tests/test_kernel_spec.py`; `tests/test_kernel_verify_argv0.py` |
| Handoff | `of handoff` | `tests/test_spawn_trust.py` |
| Issue | `of issue` | `tests/test_issue_cli.py` |
| Field WAL | `of resume` | `tests/test_wal_chain.py`; `verify-of wal-resume` |
| Repo rates | `of doctor` | `tests/test_repo_metrics.py`; `verify-of local-metrics` |
| Doctor local-first | `of doctor` | `tests/test_hotpath_cuts.py` |
| Closed-field archive hint | `of fields` | `tests/test_hotpath_cuts.py` |
| Pulse bounded wait | `of pulse` | `tests/test_hotpath_cuts.py` |
| Spawn progress + notify hook | `of spawn` | `tests/test_notify_cuts.py` |
| WAL blob reuse | `of resume` | `tests/test_wal_incremental.py` |
| Transient read cache | `of resume` | `tests/test_hotpath_cuts.py`; `tests/test_read_path_total.py` |
| N=50 scale gate | `of status` | `tests/test_bench_scale.py` |
| Fast in-process test runner | `of eval` | `tests/test_fast_runner.py` |
| Compact resume at scale | `of resume` | `tests/test_hotpath_cuts.py` |
| One-batch child-forge guard | `of patch` | `tests/test_kernel_cli.py`; `tests/test_security_run1.py` |
| Read-only dirty baseline | `of collect` | `tests/test_kernel_field.py`; `tests/test_kernel_new.py` |
| Case-folded owns-path collision | `of pack` | `tests/test_kernel_pack.py`; `tests/test_reaudit_gaps.py` |
| dir_fd containment | `of pack` | `tests/test_hotpath_cuts.py`; `tests/test_security_run1.py`; `tests/test_properties.py` |
| Implementer verify-cmd note | `of pack` | `tests/test_kernel_pack.py` |
| Reported usage provenance | `of status` | `tests/test_kernel_field.py` |
| Worktree child contract path | `of spawn` | `tests/test_spawn_trust.py` |
| Review witness refresh (#469) | `of spawn` | `tests/test_review_witness.py`; `tests/test_review_fixes.py` |
| HostMcp temp overlay + symlink guard (#472) | `of spawn` | `tests/test_spawn_trust.py` |
| Init plan baseline refresh (#473) | `of init` | `tests/test_kernel_new.py` |
| Nested-field spawn progress (PULSE-001) | `of spawn` | `tests/test_review_fixes.py`; `tests/test_stream_json.py` |
| OpenCode v2 permissions + milestones (OPENCODE-001..005) | `of spawn` | `tests/test_spawn_trust.py`; `tests/test_stream_json.py`; `tests/test_wave_integrity.py` |
| Grok permission profiles + sensor allowlist | `of spawn` | `tests/test_spawn_trust.py` |
| Codex approve-for-me + JSON fixtures | `of spawn` | `tests/test_spawn_trust.py`; `tests/test_stream_json.py` |
| Qwen auto→auto-edit | `of spawn` | `tests/test_spawn_trust.py` |
| agy no-server / schema / resume probes | `of spawn` | `tests/test_spawn_trust.py`; `tests/test_output_schema.py`; `tests/test_adapter_resume.py` |
| Claude keep_alive / is_error / account guard | `of spawn` | `tests/test_stream_json.py`; `tests/test_adapter_resume.py` |
| Model classification + fast guard | `of models` | `tests/test_model_discovery.py`; `tests/test_packaging.py` |
| agy Orchestrator / swarm boundary | `of models` | `tests/test_model_discovery.py`; `tests/test_spawn_trust.py` |
| Replay ESCALATE + empty-wave next-wave (#476) | `of resume` | `tests/test_replay_policy.py`; `tests/test_kernel_regime.py`; `tests/test_resume_next.py` |
| Token diet output (compact spec + `--brief`) | `of spec` | `tests/test_token_diet.py` |
| Leader card + one-verb read diet | `of resume` | `tests/test_leader_card.py` |
| Session budget cut + polling rules | `of resume` | `tests/test_leader_card.py`; `tests/test_token_tools.py` |
| Blind A/B token-diet bench | `of spec` | `tests/test_token_tools.py` |
| Grok session cut guard | `of resume` | `tests/test_token_tools.py` |
| Writing standard linter | `of status` | `tests/test_writing_standard.py` |
| First-principles acceleration (1.13.2) | `of status` | `tests/test_cli_parser.py`; `tests/test_kernel_cli.py`; `tests/test_hotpath_cuts.py`; `tests/test_field_wal.py` |
