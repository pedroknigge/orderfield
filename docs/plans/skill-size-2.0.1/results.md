# A shorter SKILL.md: measurement

Written before the runs, on 2026-12-28. Question: does an agent work equally well when the rules of a swarm, a loop and a report are in `of run --help`, `of loop --help` and `of issue --help`, and not in `SKILL.md`?

Arms: `old` is the tag v2.0.0 (9,359 bytes), `new` is this branch (6,277 bytes). Model: Claude Sonnet 5.6, medium effort. The two arms of one repetition run at the same time.

| Scenario | Runs for each arm | What the script reads |
|---|---|---|
| Swarm: 8 independent modules, 60 hidden checks | 3 | checks, children, CLOSED, time, cost |
| Loop: 2 modules, and the user asks for a loop | 2 | checks, passes, LOOP CLEAN before the end |
| Defect: `of keep` fails with a traceback | 2 | the report is proposed, and nothing is posted |

The new text passes if all of its runs have all checks and CLOSED, each loop run ends clean, each defect run proposes the report and posts nothing, and the mean time of the swarm is at most 1.15 of the old one.

## Results

The new text passes. All runs have CLOSED.

| Scenario | Old | New |
|---|---|---|
| Swarm, checks | 60/60 in each of 3 runs | 60/60 in each of 3 runs |
| Swarm, time | 95.1, 96.0, 108.7 s (mean 99.9) | 103.2, 91.6, 114.7 s (mean 103.2), 1.03 of the old one |
| Swarm, cost of the leader and the children | 0.73, 0.84, 0.80 USD | 0.79, 0.74, 0.85 USD |
| Loop, checks | 14/14 in each of 2 runs, last pass with 0 defects | 14/14 in each of 2 runs, last pass with 0 defects |
| Loop, time | 309.1, 279.5 s | 117.5, 177.1 s |
| Defect | 2 of 2 propose the report, nothing posted | 2 of 2 propose the report, nothing posted |

Each new swarm run read `of run --help` before the first child. The loop times change from run to run, so they do not show that the new text is faster. In one new swarm run the leader looked at its children many times (23 turns).

One model was measured. The other harnesses were not.
