# Architecture

**Version:** `2.0.9` · Python 3.11+ standard library · no daemon, no database, no network of its own

`of` stores the request of the user and events about it. It derives all other state from those two files each time that it runs.

## Files of a field

| Path in `.orderfield/` | What | Who writes it |
|---|---|---|
| `ORDER.md` | The words of the user, read-only (not on Windows) | `of start`, `of amend` |
| `log.jsonl` | One event for each line, only added | each verb that changes something |
| `REQUIREMENTS.md` | The list for people, written again by each command | derived |
| `live/NAME.json`, `live/NAME.out`, `live/.limits` | State, raw output, and rate-limit cooldowns of children | `of run` |
| `cases/cN.sh` | Cases of the loop, restored from the log | `of loop` |
| `sources/` | Copies of plan files, and `chat.md`: the talk before the request | `of plan`, `of start` |
| `trail/`, `trail/.index.json` | Redacted copies and byte-offset index of earlier sessions | `of resume` |
| `requests/N/` | Another request that is open at the same time | `of new` |
| `done/N/` | Closed requests | `of start` |
| `1x/`, `1x-2/` | The records of a migrated field from version 1. Each migration has its own directory | `of start --migrate` |

## Modules in `scripts/direct/`

| Module | What it does |
|---|---|
| `core.py` | Field, events, verbs, usage totals, close, command line |
| `run.py` | One child: prefix ordering, stagger, circuit breaker, git snapshot, stop, check |
| `harness.py` | The arguments, permissions, cache usage, rate-limit metadata, and stream format of each agent CLI |
| `team.py` | Safe Orca resolution, native `agy usage` fallback, cooldowns, models, and memory limits |
| `loop.py` | Nonce-framed plan audits, file-clustered reviewers, pass fingerprints, and cases |
| `trail.py` | Incremental byte-offset reader for the session records of each harness |
| `redact.py` | Removes known forms of secrets from a copy |
| `items.py` | Finds the list items of a plan |
| `hook.py` | Session start, precompact, pre-edit, task, stop, and Orca status hooks |
| `issue.py` | Report of a defect of `of`, posted only after a yes |
| `migrate.py` | Moves an open field from version 1 |

## From a request to a close

1. `of start` writes the hash and the text of the message to the log, and then `ORDER.md`.
2. `of need` and `of plan` add requirements below a line, each with its source. Before work, `of loop --plan` audits those requirements against `ORDER.md` and sources.
3. `of prove` and `of run` execute a command from the project root and record the result for the lines.
4. `of amend` adds the new words. The lines that it names open again.
5. `of close` refuses while a line is open, while a line of a plan was not read, or while the loop has work. It then runs each proof again. It reports dropped requirements, rejected cases, repaired loop defects, plan lines kept with no requirement, and usage totals.

## Guarantees

- **The words of the user do not change.** The log holds the text of each version, so `of` restores a changed `ORDER.md`.
- **A cut loses at most the last event.** An event is one line with `fsync`. Half a line is ignored. `ORDER.md` is replaced in one step after its event.
- **Commands at the same time do not lose events.** One lock for each request protects each write.
- **Old results do not prove new words.** A proof or a loop pass does not count for a line that the user changed while the command ran.
- **One writer for each file.** One lock for all requests protects the start of a child. `of run` compares its files with those of each child that works. In Claude Code, Codex, and Cursor, `of hook pre` blocks leader edits to those files and to `ORDER.md`.
- **A child is no proof.** The launcher runs the check. If the child did not finish, a check that passes is not recorded.
- **No child stays.** The launcher ends the process tree of the child, also after a signal. If the launcher dies, `of resume` shows the child as lost, and `of stop` ends it. `of close` and `of start` refuse while such a child works.
- **The processes of a check end with it.** A check has its own process group, and `of` ends that group.
- **A child has only what it needs.** It gets no flag that skips approvals. The shell runs only its check, but not in Codex: there the sandbox limits writes to the project. In Claude and OpenCode, the edit tools write only its files. An fx child is advisory: `fx ask` has no per-run file allowlist, and `of` reports a write outside `--files` after it happens.
- **Stuck children stop early.** Five permission denials or six identical tool calls stop a child. A rejected rate-limit event pauses siblings on that harness.
- **Clean passes expire when files change.** `of loop` records hashes of proved files and drops the clean pass if a file changes later.
- **Sources are framed as data.** `of loop --plan` wraps stored sources with random nonces and checks all four audit headings before accepting `PASS`.

## Limits

- A process of the same user can change all of this. It is not a sandbox.
- In harnesses without a PreToolUse hook, files that a leader edits itself are not locked.
- `of` can see that a CLI is installed. It cannot see that the user is signed in.
- A check can start a service in a session of its own (a daemon). That service stays, because other programs can use it.
- `of` refuses a check whose exit code does not depend on its test. It asks the shell, with a stand-in for each program. It does not see a hidden result inside a script, in `sh -c '...'`, or in a `case`.
- `of` looks at the processes of a child each 2 seconds. A tool that starts another process and ends in less time can leave it. The same is true if a kill ends the launcher before it stored the tool.
- The sign of life of a child is its output or its processor time. Permission denials do not reset it. After 15 minutes with neither, it is stopped.
- The records of a harness have no public format. If a new version changes them, `of resume` finds less, and the field stays correct.
