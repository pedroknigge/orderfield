# Writing standard

Orderfield uses an ASD-STE100-aligned writing standard for internal docs and `of` human text. It is a project standard, not a certified ASD-STE100 dictionary. The rules apply to English text. They do not override machine contracts.

## Scope

| Surface | Rule |
| --- | --- |
| Internal docs | Prose in `AGENTS.md`, `SKILL.md`, `of/SKILL.md`, `CHILD.md`, `README.md`, `references/skill-appendix.md`, `references/adapters.md`, `references/verbs/*.md`, `docs/context-control.md`, `docs/harness-budget-handoff.md`, `docs/glossary.md`, and this file |
| `of` human text | Notes, hints, errors, help text, checklist lines, and speak lines in single-line string literals under `scripts/of/**/*.py` and `scripts/of.py` |
| Standard terms | Approved terms in [docs/glossary.md](../glossary.md) |

## Rules

1. One sentence holds one idea.
2. A prose sentence has 25 words or fewer.
3. Use active voice. Name the actor and the action.
4. Use present tense and simple verb forms.
5. Use imperative voice for steps and instructions.
6. Use a plain verb. Prefer "use" to wordy alternatives.
7. Use one term for one object. Take the term from [docs/glossary.md](../glossary.md).
8. Name the count or the item. Do not use vague quantifiers.
9. State a fact or an action. Remove theater, filler, and self-praise.
10. Use "must" for a requirement and "can" for permission or capability.
11. Keep a list parallel. Put one item per line.
12. Define an abbreviation on first use unless it is a contract ID or flag.
13. Put steps in order. Use a numbered list for a sequence.
14. Quote exact commands, paths, IDs, and machine values in backticks.

## Avoid list

The linter reads this list from `AVOID` in `scripts/check_writing.py`. Keep this table and [docs/glossary.md](../glossary.md#avoid-list) in sync.

| Term | Reason | Use instead |
| --- | --- | --- |
| mission complete | theater | Name the closed requirement and its proof |
| all delivered | theater | Name the delivered path or test |
| ready to ship | theater | State the passing gate |
| 100% honest | theater | Cite the claims score and matrix |
| 100% of claims | theater | Cite the claims score and matrix |
| all claims verified | theater | Cite the claims score and matrix |
| fully delivered | theater | List the paths and tests |
| production ready | theater | Cite the gate results |
| all features delivered | theater | Cite the feature map and tests |
| 100% coverage | theater | State the measured count |
| world-class | theater | State a measured fact |
| best-in-class | theater | State a measured fact |
| cutting-edge | theater | State a measured fact |
| state-of-the-art | theater | State a measured fact |
| revolutionary | theater | State a measured fact |
| game-changing | theater | State a measured fact |
| robust | vague | State the failure mode and the guard |
| seamless | vague | State the behavior |
| powerful | vague | State the capability |
| comprehensive | vague | State the covered items |
| effortless | vague | State the steps |
| frictionless | vague | State the steps |
| simply | filler | Delete it or name the step |
| just | filler | Delete it or name the step |
| clearly | filler | Delete it or show the fact |
| obviously | filler | Delete it or show the fact |
| easily | vague | State the action or the cost |
| quickly | vague | State the time or the action |
| appropriately | vague | Name the condition |
| various | vague | Name the items or count |
| several | vague | Name the count |
| etc. | ambiguous | List the items or close the list |
| and/or | ambiguous | Use "and" or "or" |
| should | ambiguous requirement | Use "must" or "can" |
| ensure | vague | Say what the check does |
| utilize | wordy | Use "use" |
| leverage | vague | Use "use" |
| e.g. | Latin abbreviation | Use "for example" |
| i.e. | Latin abbreviation | Use "that is" |
| very | filler | Delete it or give a measure |
| really | filler | Delete it or give a measure |

## Machine-contract exemptions

The standard does not change machine contracts. Do not reword these surfaces for style:

- JSON keys, values, schemas, and serialized output.
- CLI verb names, flags, exit codes, and machine lines.
- Requirement IDs, packet IDs, field IDs, event names, and test names.
- Code, comments, docstrings, identifiers, and test assertions about code.
- Tables, fenced code blocks, inline code, URLs, and raw IDs in prose.
- Quoted user input, file output, and generated artifacts.

Human text changes must keep the same meaning and the same machine facts. Split a long sentence or replace a vague word. Do not rename a verb, key, ID, or exit code.

## Input language

Use the language of the user input for the answer. Spanish input gets a Spanish answer. Do not translate a user brief, quote, or proper name. The English rules apply to English prose and to English docs. For other languages, keep the same intent: short sentences, active voice, approved project terms, and no theater.

## Enforcement

`scripts/check_writing.py` is the stdlib linter. It checks prose in the normative markdown surfaces and single-line human string literals in the `of` package. It skips code, tables, URLs, and IDs. It reports a violation for a sentence over 25 words or an avoid-list term.

```bash
python3 scripts/check_writing.py
python3 scripts/check_writing.py --self-test
```

`scripts/validate-skill.sh` runs the linter. `tests/test_writing_standard.py` holds the regression tests.
