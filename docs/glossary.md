# Glossary

One term for one object, in documents and in the text that `of` prints.

## Approved terms

| Term | Meaning |
| --- | --- |
| field | The directory `.orderfield/` of a project |
| request | One message of the user with its later messages, stored word for word in `ORDER.md` |
| line | A line of the request that is not empty: `L5` |
| requirement | A fact to check that a line, or its source, demands: `L5.3` |
| part | A step of a line that was split: `L5.1` |
| proof | A command that passed for a line. `of close` runs it again |
| evidence | A file that an agent looked at. If the file changes, the line opens again |
| note | What the agent saw, for a line that no command can prove |
| gap | A line that is not done, with the reason |
| decision | What the next agent and the children need to know: `of keep` |
| leader | The session that works for the user |
| child | An agent that `of run` starts for some lines |
| reviewer | A child of `of loop` that tries to break the work |
| case | A command of a reviewer that fails because of a defect |
| pass | One round of reviewers |
| harness | The agent CLI: Claude Code, Codex, Grok, agy, OpenCode, fx |
| trail | The copies of the records of earlier sessions |
| board | Typed entries (`FACT`, `OBSERVED`, `FAIL`, `CLAIM`, `SUGGESTION`, `UPDATE_SUMMARY`, `ONBOARD`, `RETIRE`) stored in `log.jsonl` and `notes/` |
| claim | A board entry that marks files and work owned by one worker inside the shared workspace |
| generation | One task-and-token cycle of an `of swarm` worker slot before `RETIRE` and `ONBOARD` |
| version 1 | The kernel before 2.0, with `ORDER.json`, waves and packets |

## Avoid list

Do not use these terms in English prose or `of` human text. State the fact or the action.

| Term | Reason | Use instead |
| --- | --- | --- |
| mission complete | theater | Name the closed requirement and its proof |
| all delivered | theater | Name the delivered path or test |
| ready to ship | theater | State the passing gate |
| 100% honest | theater | Name the test |
| 100% of claims | theater | Name the test |
| all claims verified | theater | Name the test |
| fully delivered | theater | List the paths and tests |
| production ready | theater | Cite the gate results |
| all features delivered | theater | Name the tests |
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

## Machine words

Verbs, flags, file names, states and exit codes keep their exact form in each language.
