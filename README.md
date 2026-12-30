# Orderfield

Your request stays on disk, word for word. Each part of it needs a proof before the work can close.

<p align="center">
  <strong>v2.0.6</strong> · MIT · Python 3.11+ standard library · <a href="https://agentskills.io">Agent Skill</a> and CLI
</p>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/install-SHA--256%20pin-111827?style=for-the-badge" alt="Install SHA-256 pin" /></a>
  <a href="./SKILL.md"><img src="https://img.shields.io/badge/skill-2.0.6-0ea5e9?style=for-the-badge" alt="Skill version" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-10b981?style=for-the-badge" alt="License" /></a>
</p>

In your agent, write `/of` and your goal. The agent runs the commands, and asks you when a decision is yours.

| Problem | What Orderfield does |
|---|---|
| The chat is compacted, or the session dies | `of resume` prints the request, each proof, the decisions, and what the earlier sessions found |
| You change the agent or the model | The same files work in Claude Code, Codex, Grok, Antigravity (agy) and OpenCode |
| A short request hides 80 details | Each detail gets its own row, with its source and its evidence |
| The agent says "done" and it is not | `of close` runs each proof again, and refuses while one row is open |
| Two agents write the same file | The second one does not start; a PreToolUse hook also blocks leader edits to a child's files |
| You want it faster | Children work at the same time, each with its files and its check |

Do not use it for a change of one or two files, or for work that one session can finish.

## Install

The trusted path is tag-pinned **v2.0.6** with a SHA-256 check. Do not pipe an unsigned `main` into a shell. From a checkout or a verified `install.sh`:

```bash
ORDERFIELD_REF=v2.0.6 bash install.sh --global --from-release
of --version    # ~/.local/bin must be on PATH
```

The commands that download and verify `install.sh` are on the [site](https://pedroknigge.github.io/orderfield/#start) and in [PUBLISH.md](PUBLISH.md). `--link` keeps one copy for all agents. `--uninstall` removes all of them.

## Commands

You do not have to learn these. The agent uses them.

```bash
of start <<'EOF'      # the message of the user, word for word
EOF
of need L1 --from 'photo 7' 'The sofa is grey'     # what a short line demands
of plan docs/plan.md  # each list item becomes a requirement
of keep 'scale is 1:50' --from chat                # a decision for the next agent
of resume             # the state and the next step
of amend --changes L5 # later words win; --changes all reopens every line
of prove L5-L9 'python3 -m unittest tests.test_a'
of run a L5 'Build a and its tests.' --files src/a.py --check 'python3 -m unittest tests.test_a' &
of watch              # live view for you
of close              # runs each proof again; refuses while a line is open
```

`of loop` is on by default on macOS and Linux. New reviewers try to break each line until a pass finds no defect. Before work on a plan, `of loop --plan` audits the stored requirements against your words and sources. Turn it off with `of start --no-loop` or `of loop --off 'why'`.
`of team --all` prints the agents and the models that children can use. `of issue` prepares a report of a defect in Orderfield, and posts it only after you say yes.

Everything is in `.orderfield/`, which Git ignores. `REQUIREMENTS.md` there is the list for people. The directory also holds copies of the earlier sessions on this work, with known forms of secrets removed. See [SECURITY.md](SECURITY.md).

## Move from version 1

Version 2 has one engine. The 1.x kernel (waves, packets, `ORDER.json`) is gone. Its last release is `v1.15.3`.

`of start --migrate` moves an open 1.x field. The open requirements need a proof, and the old records stay in `.orderfield/1x/`. A closed 1.x field needs nothing: `of start` begins a new request.

## What was measured

A project with 8 modules and 60 hidden checks, 2 runs each, December 2026:

| | Time | Hidden checks |
|---|---|---|
| One agent without Orderfield | 138 and 152 s | 60 of 60 |
| A leader with 8 children | 78 and 87 s | 60 of 60 |

The swarm cost about 1.7 times more. One loop on a finished run found 4 defects that its own tests missed, and the hidden checks went from 59 to 60. This is one project, not a general result.

## Limits

- It is a contract between processes of the same user. It is not a sandbox.
- It does not prove that code is correct. It proves that the selected commands pass at close. A weak command gives a weak proof.
- It sums tokens, cache reads, and cost that a harness reports. It has no pricing table of its own.
- The tests run on macOS and Ubuntu. On Windows, CI runs a smaller set, and `of loop` does not work there.

More: [architecture](docs/architecture.md) · [troubleshooting](docs/troubleshooting.md) · [principles](PRINCIPLES.md) · [contributing](CONTRIBUTING.md) · [changelog](CHANGELOG.md)
