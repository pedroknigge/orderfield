# Orderfield v2 from first principles — plan and stop rule

Date: 2026-12-26. Mode: audit. No kernel file changed. Status: v2 approved; see "Decision".

## Verdict

Orderfield 1.14 keeps the order across a cut. A plain `PLAN.md` file does the same, 4.8 times faster.
In this test the current kernel does not justify its cost.
The idea can still win, but only where one file is not sufficient. Nobody has proved that yet.
Thus the first step is a test that can end the project, not a rewrite.

## Evidence

Task: 8 modules, 28 hidden checks. The rules exist only in the chat. A stale `docs/HANDOFF.md` contradicts them.
The runner kills session 1 at 3 modules. Sessions 2 and 3 start with no history. Model: Sonnet 5.6, 3 runs for each arm.

| Round | Arm | Checks after session 2 | Final checks | Mean time | Leader cost, sessions 2 and 3 |
| --- | --- | --- | --- | ---: | ---: |
| 1: transcripts readable | none | 28, 28, 13 | 28, 28, 28 | 198 s | $0.45 |
| 1 | Orderfield 1.14 | 28, 28, 28 | 28, 28, 28 | 1178 s | $0.73 + children |
| 2: transcripts blocked | none | 13, 13, 13 | 13, 13, 8 | 215 s | $0.50 |
| 2 | `PLAN.md` | 28, 28, 28 | 28, 28, 28 | 251 s | $0.54 |
| 2 | Orderfield 1.14 | 28, 28, 28 | 28, 28, 28 | 1202 s | $0.72 + children |
| 3: exploratory | prototype (77 lines) | 28, 28, 28 | 28, 28, 28 | 225 s | $0.53 |

Limits: one task, one model, one harness, 3 runs for each arm. We designed round 2 after round 1, and round 3 after that.
The task fits in one context, so it cannot show a gain from delegation. Child cost was not recorded.

## Root causes

1. **The child cannot run its own check.** All 6 Orderfield runs ended with a first residual of `blocked`.
   The packet holds `verify_cmd`, but the spawn gives `acceptEdits` only. `SensorTrust.ROLES` in `scripts/of_adapters.py` omits `implementer`.
2. **A blocked child does not tell anyone.** In run `fce150` the first denial came at 05:19 and the leader read it at 14:24.
3. **The wait has the wrong shape.** From residual on disk to leader: 53 s, 147 s, and 371 s in round 1.
   The spawn stays busy until the process exits (`LINGER_S = 120`). `of progress --follow` can pass the 600 s limit of the harness shell. One leader then slept for 420 s.
4. **Prose rules disappear.** `RequirementScan` indexed list items only. The rule "run the tests of each module before the next" had no requirement ID in any of the 6 fields.
   In 3 fields the rule "no float" had none at close. Run `99be27` closed with one requirement for the full brief.
   All 6 fields closed as `RESOLVED` although the first rule was not obeyed. The leaders told the user; the kernel did not see it.
5. **Orderfield delegates below the threshold.** The task fits in one context, but every leader used a child.
6. **Earlier 100x work optimized the wrong part.** It cut each command from about 0.3 s to 0.09 s.
   A run makes about 40 calls: near 4 s of 1200 s.

## Haken, applied again

| Principle | Orderfield 1.14 | v2 |
| --- | --- | --- |
| Few slow variables | ORDER, SPEC, REQUIREMENTS, state, session, packets, reports, WAL | the user text and one append-only log |
| Fast parts relax at once | the leader learns after minutes | the report event wakes the leader in less than 1 s |
| Order appears past a threshold | always delegates | solo by default; delegates only past the threshold |
| The field constrains the parts | contracts of 36 KB to read | the applicable lines of the order, in the prompt |
| Circular causality | child claims, leader repairs | the kernel runs the check; the result changes the field |

Threshold for delegation: the work does not fit in one context, or at least two parts have disjoint paths and no dependency.

## The algorithm

### 1. Question each requirement

- "The leader never implements" fails: it caused root causes 1, 2, 3, and 5 in a small task.
- "Extract requirements" fails: number each nonblank line of the user text. Nothing can disappear.
- "`contrast`, `close --checklist`, and `close`" are one question: does each line have proof?
- Keep: only the user changes the order; atomic writes; one lock; path checks; least privilege; hang detection.

### 2. Delete

| Surface | Now | v2 limit |
| --- | ---: | ---: |
| Python in `scripts/` | 54,750 lines | 1,500 lines |
| Verbs | about 35 | 7: `start`, `amend`, `resume`, `run`, `prove`, `close`, `watch` |
| Text a leader and child must load | 36.6 KB | 2 KB |
| State files | more than 10 kinds | 2: `ORDER.md`, `log.jsonl` |

Candidates to remove: phases, waves, regimes, packets with revisions, consent questions, model catalog, dashboard, learning store, retention, multi-generation WAL.
Do not edit the 1.x code into v2. Build the small core beside it and copy only what a test requires.
Open 1.x fields stay readable with 1.x. Removal of a 1.x public contract needs user approval.

### 3. Simplify

- `start` stores the user text verbatim and read-only, with a hash.
- `resume` prints that text with the state of each line, and the git changes.
- `prove LINES COMMAND` runs the command and records the exit code.
- `prove --manual LINES REASON` records a line that has no executable proof. `close` prints all of them to the user.
- `close` runs each command again and refuses if one line has no record.

### 4. Accelerate

**Instant end.** The child writes its report with one atomic rename as its last act. The launcher sees it, stops the child, runs the check, and exits.
The harness wakes the leader when that background command exits. The leader never sleeps, polls, or pipes through `tail`.
Prototype, 3 real children in parallel: 9 ms, 10 ms, and 20 ms from report to launcher.

**Instant block.** A denied permission is an event. The launcher reports it at once and does not wait for the end.

**Live updates.** The user sees them without a question to the leader:

| Reader | Channel | Content | Rate |
| --- | --- | --- | --- |
| User | `of watch` or the harness status line | child, current file, lines proved, time since last sign | each event, and at least each 15 s |
| Leader | output of the background command | started, blocked, check passed, ended | only these events |

The status line reads one file, so an update uses no model tokens.

### 5. Automate

The blind test becomes the release gate. A release fails if quality drops, or if time exceeds 1.25 times the `PLAN.md` arm in the small task.
Ratchets hold the limits of step 2.

## What 100x means here

| Axis | 1.14 | Target | Gain | Status |
| --- | ---: | ---: | ---: | --- |
| Report to leader, median | 147 s | less than 1 s | more than 100x | prototype: 0.01 to 0.02 s to the launcher; harness wake not measured |
| Time added to the unaided run | about 990 s | about 10 s | about 100x | prototype: 10 s, inside the noise between runs |
| Code | 54,750 lines | 1,500 lines | 36x | prototype omits necessary guards |
| Text to load | 36.6 KB | 2 KB | 18x | prototype: near 1 KB |
| Total time, this task | 1202 s | about 225 s | 5x | hard limit: the rest is model work |
| Correct checks, this task | 28 of 28 | 28 of 28 | none | already the maximum |

A claim of 100x in total time or in quality would be false.

## Steps and stop rule

### Gate A — can it beat a file? Do this first

Improve only the prototype. Compare it with `PLAN.md` and with 1.14. Use 5 runs for each arm, and record the criteria before the runs.

1. Work larger than one context, with independent parts and two cuts.
2. Two writers that need the same file.
3. A child that reports success with a failed check, and one that drops a requirement.
4. A change of harness in the middle of the work.

Pass: in at least 2 of the 4 scenarios, the prototype gets 20 percentage points more correct checks, or equal quality in half the time. It is not worse in the others.

**Stop rule: if Gate A fails, stop the project.** Archive the repository and publish the 11-line skill as a method, not as a kernel.

### Gate B — the core

Build v2 with these guards: lock, hang detection, path checks, hash of the order, one adapter for each harness that passes a real run.
Pass: Gate A results hold, and all limits in step 2 hold.

### Gate C — the change

Release v2 as a major version. Keep 1.x for open fields. Then remove the old kernel with user approval.

### Repairs for 1.14, only if people use it now

1. Let the implementer run its `verify_cmd` and the test commands that sensors can already run.
2. Settle the spawn when a valid residual lands. Do not wait for the process exit.
3. Report a denied permission at once.
4. At init, print each line that has no requirement ID. `close` refuses while one has no decision.
5. Work solo when the task fits in one context.

## Known defects of the prototype

- A check with an unquoted `*` failed in zsh. Two of the three children could not run their tests; the launcher ran them.
- The event reader stopped on an event with a text `message`. The heartbeat continued but showed an old action.
- Children found the field files and read them. The child needs only its lines.
- The same user can edit the order and its hash. This is not a security boundary.
- No lock, no hang detection, and only the Claude adapter.

## Gate A results

Two arms, 5 runs each: the prototype and `PLAN.md`. The unit is hidden checks passed.

| Test | Prototype | `PLAN.md` | Time ratio |
| --- | --- | --- | ---: |
| 3 cuts, Claude and Codex in turn, requirements that change | 57 of 57 in 5 runs | 57 of 57 in 5 runs | 0.76 |
| Two writers in one directory | 56 of 56 in 5 runs | 56 of 56 in 5 runs | 1.22 |
| False report, 9 broken checks | 9 of 9 in 5 runs | 8 of 9 in 5 runs | 1.54 |

By the rule above, Gate A failed. The third test removed two rules from `PLAN.md` by design, and only the prototype recovered both.
It measures resistance, not frequency: no agent removed a rule in the natural runs.
Orderfield 1.14 is not compared: the Codex quota ended during its 3 runs.

## Decision

Date: 2026-12-26. The user replaced the stop rule and approved v2. The 1.x line is closed to new features.

Acceptance rule from the user. v2 can be up to 50% slower than work without Orderfield if it gives:

1. Resume after a cut.
2. A change of harness in the middle of the work.
3. 100% of the requirements.

Thus the release gate is: all hidden checks pass in each run, and the time ratio is 1.5 or less.
The false-report test is at 1.54, so it does not pass yet.

Evidence: [evidence/](evidence/) holds the brief, the grader, the runners, the sealed maps, the scores, and the prototype. Sources: [sources.md](sources.md).

## Swarm results

Same request: 8 independent modules, 60 hidden checks, Claude Sonnet 5.6, medium effort. Files: `evidence/swarm/`.

| Arm | Runs | Checks | Time (s) | Cost (USD) |
|---|---|---|---|---|
| One agent, no Orderfield | 2 | 60, 60 | 138, 152 | 0.39, 0.43 |
| 1 child, no leader | 2 | 60, 60 | 87, 93 | 0.24, 0.25 |
| 2 children, no leader | 2 | 60, 60 | 55, 59 | 0.29, 0.30 |
| 4 children, no leader | 2 | 60, 60 | 40, 43 | 0.34, 0.34 |
| 8 children, no leader | 3 | 60, 60, 60 | 30, 32, 29 | 0.43, 0.37, 0.37 |
| Leader with the v2 skill, 8 children | 2 | 60, 60 | 78, 87 | 0.70, 0.74 |

- One more run with 8 children is not in the table. All 8 processes ended at the same second with no message. The cause is not known. The launcher now reports the exit code or the signal.
- The arms with no leader had the package files made before the start, and a different prompt. Compare them with each other, not with the first row.
- Four earlier leader runs, before two changes to the skill, took 114 and 136 s (no children) and 86 and 150 s (children with the default model). All had 60 of 60.

## Four harnesses in one chain

The request has 57 hidden checks. Session 1 is Claude, 2 is OpenCode, 3 is Grok, 4 is agy. The first three sessions were cut, and sessions 2 and 3 changed requirements. Files: `evidence/gateB/`.

| Arm | Runs | Checks | Mean time (s) |
|---|---|---|---|
| Direct engine (1.15.0 before the review fixes) | 3 | 57, 57, 57 | 1474 |
| `PLAN.md` | 3 | 57, 57, 57 | 1648 |

- The ratio is 0.89. The rule of the user permits 1.5.
- A first launch is not in the table. The sandbox of the test blocked shell heredocs in the two arms, so all its runs were stopped.
- The author saw the arm of each run before the end. The grader is a script and does not use the arm.
- The request asked for one module at a time, so no run used a swarm.
