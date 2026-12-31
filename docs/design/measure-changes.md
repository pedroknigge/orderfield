# Measure changes

Changes to `SKILL.md`, `--help` text, prompts, and repository rules need evidence before they stay. No new engine verb is required.

## Durable checks

Use the smallest deterministic check that stops a defect from returning.

| Kind | When to use | Example |
| --- | --- | --- |
| Project test | A command fails when the product regresses | `tests/test_*.py` or the project test runner |
| Repository rule | A script detects the mistake in any file | `scripts/check_writing.py`, `scripts/check_unused_imports.py`, `scripts/check_dead_defs.py` |
| Prose | Taste or visual judgment that no command can score | `of keep` or a short note |

Rules for durable checks:

- Add a test or repository rule only after the user says yes.
- Verify any accepted check before commit.
- Test a new rule script on a seeded failing file and on the clean tree. No agent A/B run is needed.
- Edit or delete a test or rule in a pull request when a learning changes. The repository is the source of truth.

## Prompt and skill A/B protocol

Follow the precedent in [docs/plans/skill-size-2.0.1/results.md](../plans/skill-size-2.0.1/results.md).

1. Write the hypothesis, two to three frozen tasks, and the pass rule before the runs. Ask the user before spending tokens.
2. Freeze the old text and the new text. Run both arms on the same tasks, harness, and model.
3. Score objective checks first: hidden checks, `CLOSED`, `LOOP CLEAN`, runtime, and token cost.
4. Use a blind judge (`out-1` and `out-2`, revealing labels after scoring) only when no command can score the output.
5. Run three repetitions per arm when results vary. Keep the new text only when it meets the written rule. Delete the change on a tie.
