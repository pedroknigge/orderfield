# Troubleshooting

Start with `of resume`. Its last lines say what to do next. Each refusal says how to continue.

## Install

| What you see | What to do |
|---|---|
| `of: command not found` | The Windows installer adds `%USERPROFILE%\.local\bin` to the user PATH. Open a new terminal. On macOS or Linux, put `~/.local/bin` on PATH, or run `python3 ~/.agents/skills/orderfield/scripts/of.py` |
| `Orderfield needs Python 3.11+` | Install a newer Python. macOS has an old one in `/usr/bin` |
| `of --version` is not the version that you installed | `which -a of` shows a second copy. Install again with `--global` |
| `SHA-256 mismatch` | Do not continue. Download the release again |
| `doctor` lists a leftover copy | Run `install.sh doctor --fix` or `python3 install.py doctor --fix`. Restore a path from `~/.agents/.skill-trash/` if you still need it |
| `doctor needs Python 3.11+` | Install Python 3.11 or newer, then run `doctor` again |

## The field

| Message | Reason and next step |
|---|---|
| `no field here` | There is no `.orderfield/` between this directory and the root of the repository. `of start` makes one |
| `is a field of version 1` | `of start --migrate`. If a 1.x child runs, wait for it first |
| `more than one request is open here` | `of resume N`. The user says which one |
| `another session has an open request here` | `of resume` continues it. `of new` is for a different request |
| `ORDER.md was changed outside of amend; restored` | Nothing is lost. New words of the user go in with `of amend` |
| `no requirement has lines 4-6` | `of` found text in a plan that is not a list. Read it. Then `of need`, or `of keep` if it demands nothing |
| `changed after you looked at it` | The evidence file of a note is new. Look at it again and write the note again |

## Proof and close

| Message | Reason and next step |
|---|---|
| `cannot fail, and it proves nothing` | The last command hides the result of the test: `\| tail`, `\| sort`, `\|\| true`, `; echo done`, `; rc=$?`, a loop. Remove it, or write `\|\| exit 1` after the test in the loop. `of` prints only the end of the output |
| `is in a temporary directory` | Move the check to the tests of the project, or to `.orderfield/checks/` |
| `a requirement needs a proof` | Give a command, or a note with `--evidence FILE` |
| `changed while the command ran` | The user added words in that time. Read the line again and prove it again |
| `printed more than 1024 MB` | The check prints without an end. Repair it, or make it print less |
| `NOT CLOSED` | It names the lines. Only the user can drop one of their lines |
| `fails now` | The proof passed before. Something changed after it. Repair the project, not the proof |
| `is not recognized` | On Windows a case runs in `cmd.exe`. Rewrite it as a portable command, for example `py -3 -c "import pathlib,sys; sys.exit(0 if pathlib.Path('x').is_file() else 1)"` |

## Children

| Message | Reason and next step |
|---|---|
| `collides` | Another child writes that file now. Wait, or change `--files` |
| `writes ... now` (PreToolUse) | A running child owns that file. Wait for it, or run `of stop NAME` |
| `waits for a free place` | The memory of the machine allows no more children now. `OF_MAX_CHILDREN` changes the limit |
| `this harness is not known` | Ask the user which agent CLI the children can use. Then `--with NAME` |
| `is not on PATH` | Install that CLI, or do the part yourself |
| `fx has no native Windows build` | Run the fx child on macOS, Linux, or WSL. Do the slice yourself on native Windows |
| `is older than` | Update that CLI. The minimums are in [DEPENDENCIES.md](../DEPENDENCIES.md) |
| `did not give a version` | The CLI did not answer `--version`. Update that CLI, then run the command again |
| `PERMISSION DENIED` | The child tried a tool or a file that it does not have. Its report says if this matters |
| `WROTE OUTSIDE ITS FILES` | Look at that file. Another child can have the same one |
| `HUNG` | 15 minutes with no output and no processor time. Change this with `--quiet-limit S`; 0 never stops the child |
| `Stopped: permission denied 5 times` | The child hit five permission denials. Adjust `--files` or do the step yourself |
| `Stopped: repeated ... times with no progress` | The child repeated one tool call six times. Read `.orderfield/live/NAME.out` and change the task |
| `hit a rate limit until` | A sibling hit a rate limit on that harness. Wait for reset, or run `of team` and ask the user |
| `did not finish, so L5 has no proof` | The check passes, but the child stopped before its report. Read its files, then `of prove` |
| `still runs` at `of close` | A child works, or its launcher died and the child did not. Wait, or `of stop NAME` |
| `lost` | The launcher died. `of stop NAME` ends the child, and then start it again |
| `Codex sandbox` | A child has no network there. Use a native sub-agent, or run the command with escalation |
| `budget exceeded` | Spending or tokens reached `--budget-usd` or `--budget-tokens`. Raise limits with `of amend` |
| `protected pattern` | `--files` or a write matched `--protect`. Adjust the path, or pass `--allow-protected` to `of run` |
| `amended` | `of amend` changed the child's lines mid-run. Start again with the new request |
| `of wait` exits `3`, `4`, or `5` | `3`: timeout, `4`: all children quiet past `--idle`, `5`: failure, hang, stop, or check failure |

The raw output of a child is in `.orderfield/live/NAME.out`.

## Loop

| Message | Reason and next step |
|---|---|
| `NO PROGRESS` | Three passes did not make it better. The user decides how to continue |
| A case reads the request wrong | `of loop --reject c3 'why'` |
| `the result changes from run to run` | The project has a race, or the case is not stable. The text of the case is in `.orderfield/cases/` |

## A defect of `of`

`of issue 'TITLE'` prepares the report and looks for the same one. It posts only after you say yes. For a security defect, use [SECURITY.md](../SECURITY.md).
