# Orderfield

Your request stays on disk, word for word. Each part of it needs a proof before the work can close.

The product page is [https://pedroknigge.github.io/orderfield/](https://pedroknigge.github.io/orderfield/).

<p align="center">
  <strong>v2.0.11</strong> · MIT · Python 3.11+ standard library · <a href="https://agentskills.io">Agent Skill</a> and CLI
</p>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/install-one%20line-111827?style=for-the-badge" alt="Install with one line" /></a>
  <a href="./SKILL.md"><img src="https://img.shields.io/badge/skill-2.0.11-0ea5e9?style=for-the-badge" alt="Skill version" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-10b981?style=for-the-badge" alt="License" /></a>
</p>

In your agent, write `/of` and your goal. The agent runs the commands, and asks you when a decision is yours.

| Problem | What Orderfield does |
|---|---|
| The chat is compacted, or the session dies | `of resume` prints the request, each proof, the decisions, and what the earlier sessions found |
| You change the agent or the model | The same files work in Claude Code, Codex, Grok, Antigravity (agy), OpenCode and fx |
| A short request hides 80 details | Each detail gets its own row, with its source and its evidence |
| The agent says "done" and it is not | `of close` runs each proof again, and refuses while one row is open |
| Two agents write the same file | The second one does not start; a PreToolUse hook also blocks leader edits to a child's files |
| You want it faster | Children work at the same time, each with its files and its check |

Do not use it for a change of one or two files, or for work that one session can finish.

## Install

Paste this in Claude Code, Codex, Grok, Antigravity, OpenCode, or fx:

```
Install Orderfield globally.
On macOS or Linux, run:
curl -fsSL https://github.com/pedroknigge/orderfield/releases/latest/download/install.sh | bash -s -- --global --from-release
On Windows, run:
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://github.com/pedroknigge/orderfield/releases/latest/download/install.ps1 | iex"
Then run of --version and report the version.
If the shell cannot find of on macOS or Linux, put ~/.local/bin on PATH and run of --version again.
If the shell cannot find of on Windows, put %USERPROFILE%\.local\bin on PATH and run of --version again.
```

Install by hand on macOS or Linux:

```bash
curl -fsSL https://github.com/pedroknigge/orderfield/releases/latest/download/install.sh | bash -s -- --global --from-release
```

Install by hand on Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://github.com/pedroknigge/orderfield/releases/latest/download/install.ps1 | iex"
```

Then run `of --version`. The Windows installer adds `%USERPROFILE%\.local\bin` to the user PATH. A shell that was already open can need that directory on PATH. On macOS or Linux, put `~/.local/bin` on PATH.

The installer fetches the latest release archive. It checks the SHA-256 of that archive before it copies files.

A check of `install.sh` against `SHA256SUMS` from the same release adds no extra protection. Both files come from the same origin. `install.sh --from-release` already pins the archive and checks its hash.

The default install writes one real copy in `~/.agents/skills`. Claude Code gets one adapter symlink. `--link` is accepted and does nothing. `--generic` writes only the canonical copy. `--uninstall` removes the copies that this installer manages.

`install.sh doctor` lists leftover copies. It writes nothing. Exit 0 means clean. Exit 1 means findings. `install.sh doctor --fix` moves owned leftovers into `~/.agents/.skill-trash/<YYYYmmdd-HHMMSS>/`. Restore a moved copy by moving it back from that directory. A second `--fix` moves nothing.

The same lines and the same prompt are on the [site](https://pedroknigge.github.io/orderfield/#start) and in [PUBLISH.md](PUBLISH.md).

<details>
<summary>Verify install.sh by hand</summary>

This path is optional. Download the installer and the sums of one release. Check the installer hash. Then run the installer.

```bash
release_tag=v2.0.11
curl -fsSLO "https://github.com/pedroknigge/orderfield/releases/download/${release_tag}/install.sh"
curl -fsSLO "https://github.com/pedroknigge/orderfield/releases/download/${release_tag}/SHA256SUMS"
grep ' install.sh$' SHA256SUMS | shasum -a 256 -c -
bash install.sh --global --from-release
```

On Linux, use `sha256sum -c -` in place of `shasum -a 256 -c -`.

</details>

## Commands

You do not have to learn these. The agent uses them.

```bash
of start <<'EOF'      # the message of the user, word for word
EOF
of need L1 --from 'photo 7' 'The sofa is grey'     # what a short line demands
of plan docs/plan.md  # each list item becomes a requirement
of keep 'scale is 1:50' --from chat                # a decision or typed board entry (--fail, --fact, --grep)
of resume             # the state and the next step
of amend --changes L5 # later words win; --changes all reopens every line
of prove L5-L9 'python3 -m unittest tests.test_a'
of run a L5 'Build a and its tests.' --files src/a.py --check 'python3 -m unittest tests.test_a' &
of wait               # exits 0 done, 3 timeout, 4 stalled, 5 failed
of swarm --workers 2 --files 'L1=a.py;L2=b.py' --check 'pytest -q'   # one shared workspace, no worktrees
of watch              # live view for you; --json outputs one snapshot
of close              # runs each proof again; refuses while a line is open
```

On Windows PowerShell the same verbs use `py -3` and a here-string:

```powershell
@"
the message of the user, word for word
"@ | of start
of prove L5-L9 "py -3 -m unittest tests.test_a"
of run a L5 "Build a and its tests." --files src/a.py --check "py -3 -m unittest tests.test_a"
```

`of start` and `of amend` accept `--budget-usd`, `--budget-tokens`, and `--protect`. `of run` supports `--retries`, `--nudge-after`, and `--allow-protected` inside one shared workspace with no worktrees.
`of loop` is on by default on macOS and Linux. New reviewers try to break each line until a pass finds no defect. Use `--racers` for parallel review angles and `--budget` to cap case time. Before work on a plan, `of loop --plan` audits the stored requirements against your words and sources. Turn it off with `of start --no-loop` or `of loop --off 'why'`.
On Windows a loop case runs in `cmd.exe`. A portable case is `py -3 -c "import pathlib,sys; sys.exit(0 if pathlib.Path('x').is_file() else 1)"`.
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
- The tests run on macOS, Ubuntu and Windows.

More: [architecture](docs/architecture.md) · [troubleshooting](docs/troubleshooting.md) · [principles](PRINCIPLES.md) · [contributing](CONTRIBUTING.md) · [changelog](CHANGELOG.md)
