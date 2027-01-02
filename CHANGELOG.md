# Changelog

The first section is the current version. Old sections do not change.

## 2.0.11

The installer follows skill install contract v1. One real copy lives in `~/.agents/skills`. Claude Code gets one adapter symlink. Upgrade moves owned legacy copies to trash. `doctor` lists leftovers. `doctor --fix` cleans them.

- **Install:** the default install writes `~/.agents/skills/orderfield` and `~/.agents/skills/of`. Other harness folders stay empty. `--link` is a no-op. `--generic` writes only the canonical copy.
- **Doctor:** `install.sh doctor` lists leftover copies and writes nothing. `doctor --fix` moves owned leftovers to `~/.agents/.skill-trash/`. A foreign folder stays untouched.
- **Proof:** `tests/test_skill_contract.py`, `tests/test_packaging.py`, `tests/test_windows.py`, `tests/test_site.py`.

## 2.0.10

Adds single-workspace self-organization across three Haken-aligned waves with zero git worktrees, keeping the Python standard-library engine and no daemons.

- **Wave 1 (process safety, policy, and guards):** `proc.py` adds Linux subreaper setup, `/proc` scanning with `OF_WORKER_TAG`, wake-schedule ramps (`OF_WAKE_SCHEDULE`), and `of wait` (exit codes `0`, `3`, `4`, `5`). `of start` and `of amend` add `--budget-usd`, `--budget-tokens`, `--protect`, and `base_sha` capture. `of run` stops early on `of amend` or budget limits, warns at 85% budget, enforces `--protect` (unless `--allow-protected`), and sets Codex workspace trust. `of hook pre` enforces child file scope, protected globs, sibling files, board claims, `old_path`/`new_path`/`previous_filename`, and blocks recursive `Agent`/`Skill` calls.
- **Wave 2 (epistemic board, live retries, and loop racers):** `board.py` adds typed `of keep` entries (`--fail`, `--fact`, `--observed`, `--suggest`, `--summary`, `--claim`, `--files`, `--work`, `--detail` under `.orderfield/notes/`, `--unfold`, `--grep` boolean queries). `of hook post` delivers unread board notices and `[AMEND]` alerts mid-turn via atomic cursors; `of keep --unfold` and `--grep` are read-only inside `OF_CHILD`. `of run` adds live warm `--retries` for Claude, Codex (`app-server`), and Agy with accumulated multi-turn cost, `--nudge-after`, concurrent-sibling check retry, and automatic extraction of child `FAIL:`/`FACT:` notes. `of loop` adds `--racers` (1-4), `--budget`, diff tags (`[changed]`/`[pre-existing]`), defect deduplication, and a detail compression ladder. `of watch --json` feeds `.claude-plugin/band.tsx`.
- **Wave 3 (self-organizing swarm):** `of swarm` runs in one shared workspace with no worktrees. Workers dynamically post `CLAIM` entries, contract on overlap or `RETIRE: more_work=no`, rotate generations on task or token limits outside the final 15 minutes, run read-only continuous `of loop` passes on proved lines, and re-run open loop cases when a worker passes its check.
- **Guardrails:** Raises `scripts/validate-skill.sh` engine total cap from 4650 to 6450 (per-file caps unchanged) and `tests/test_packaging.py` installed payload cap from 300,000 to 400,000 bytes.
- **Proof:** `tests/test_direct_proc.py`, `tests/test_direct_board.py`, `tests/test_direct_swarm.py`, `tests/test_direct_hook.py`, `tests/test_direct_harness.py`, `tests/test_direct_run.py`, `tests/test_direct_loop.py`, `tests/test_direct_core.py`, `tests/test_packaging.py`, `tests/test_site.py`.

## 2.0.9

fx is a child harness in advisory mode. Stable fx has no pre-write hooks.

- **fx children:** `of run --with fx` starts `fx ask --stream-events --auto`. It passes `--model` and `--effort` when they are set. It sends the prompt on stdin. It never uses `--full-access`. The stream reader records tool starts, denials, and `final_output`.
- **Advisory writes:** fx cannot limit a child to `--files`. After an edit tool writes outside that list, `of` prints `WROTE OUTSIDE ITS FILES`. This is not hard enforcement.
- **Install:** the installer writes `~/.agents/skills/orderfield`. It does not write `~/.fx/skills/orderfield`, because two skills with the same name make fx load neither. fx reads the generic copy.
- **Detect:** `AI_AGENT=fx` selects fx. The installer treats `fx` on PATH, or a `.fx` directory, as present.
- **Windows:** a native Windows child for fx stops with `fx has no native Windows build`.
- **Minimum:** fx 0.0.21. Orderfield supports a harness CLI for 30 days.
- **Proof:** `tests/test_direct_harness.py`, `tests/test_direct_run.py`, `tests/test_direct_team.py`, `tests/test_packaging.py`, `tests/test_windows.py`, `tests/test_site.py`.

## 2.0.8

`of close` lists repaired loop defects, and the repository documents how to measure prompt, skill, and rule changes.

- **Close disclosure for repaired loop defects:** `of close` lists up to three repaired loop cases (with `(+N more)` when more exist) and asks the leader to confirm with the user before adding a missing project test or repository rule. Rejected cases stay out of that list. `of close` never blocks or writes files.
- **Skill and loop guidance:** `SKILL.md` and `of loop --help` tell the leader to ask before adding a missing test or repository rule and to verify any accepted check before commit.
- **Change measurement protocol:** `docs/design/measure-changes.md` defines when to add a project test, a repository rule, or prose, and sets the A/B protocol for prompt and skill changes (objective checks first, blind judge only for qualitative output, delete on a tie). `scripts/check_writing.py` lints it.
- **Proof:** `tests/test_direct_loop.py`, `tests/test_windows.py`, `tests/test_writing_standard.py`, `tests/test_packaging.py`, `tests/test_site.py`.

## 2.0.7

Windows is a first-class install and loop platform.

- **Windows install:** `install.ps1` finds Python 3.11+ through `py -3`, `python`, or `python3`, then runs `install.py`. `install.py` downloads the tag-pinned archive and checks its SHA-256. It installs the same skill directories under the user profile and writes `of.cmd` in `%USERPROFILE%\.local\bin`. It adds that directory to the user PATH. `irm | iex` reads `ORDERFIELD_RELEASE_BASE` when that variable is set.
- **Windows loop:** `of loop` no longer needs a POSIX shell. Cases run through the same command runner as `of prove`. The reviewer check is a Python runner. The reviewer prompt names `cmd.exe` on Windows. A case that `cmd.exe` cannot run prints that fact and a portable example. The loop lock uses the Windows file lock. On Windows the loop stays off until `of start --loop` or `of loop`.
- **Proof:** `tests/test_windows.py`, `tests/test_direct_loop.py`, `tests/test_packaging.py`, `tests/test_site.py`.

## 2.0.6

Codex children use `--effort`. An older harness CLI stops with a message to update.

- **Codex `--effort`:** `of run` passes `--effort` to `codex exec`. Codex 0.180.0 added that flag. `-c model_reasoning_effort` is gone.
- **Minimum harness versions:** `of run` and `of loop` stop before the child starts if the CLI is older than Claude 2.1.333, Codex 0.180.0, Grok 2.0.6, agy 1.5.22, or OpenCode 2.4.4. The message names the installed version and the minimum, and asks the user to update that CLI. The check reads the first `x.y.z` in `--version`, and it accepts a leading `v` as OpenCode prints. If `--version` gives no version that the check can read, the child still starts: an unread version is not proof that the CLI is old. If `--version` does not end, `of` tries once more, then stops.
- **Support window:** Orderfield supports a harness CLI for 30 days.
- **Proof:** `tests/test_direct_harness.py`, `tests/test_direct_run.py`, `tests/test_direct_loop.py`, `tests/test_site.py`.

## 2.0.5

Adds prefix-cache fan-out, circuit breakers, fast multi-harness hooks, incremental trail indexing, loop hardening, safe Orca resolution, and usage totals.

- **Prefix-cache sharing and staggered fan-out:** `of run` and `of loop` move shared request rows and decisions before per-child lines and hold matching cold siblings up to 5 seconds (`OF_PREFIX_STAGGER_S=0` disables the hold).
- **Zero-fork hook fast-path and multi-harness hooks:** `hooks/run.sh` exits without launching Python when no `.orderfield/` exists. `of hook` adds `precompact`, `task` (exit 2), nonce-framed `start`, and Cursor payloads. `install.sh` syncs `.codex/hooks.json` and `.cursor/hooks.json` only when changed and removes only Orderfield entries on `--uninstall`.
- **Circuit breakers and rate-limit cooldowns:** `of run` stops a child after 5 permission denials or 6 repeated identical tool calls with arguments, stops denials from resetting `--quiet-limit`, and records `.orderfield/live/.limits` on rejected rate limits so siblings pause.
- **Safe Orca CLI and native `agy usage`:** `team.orca_bin()` honors `ORCA_CLI_COMMAND`, prefers `orca-ide` on Linux, and skips the GNOME screen reader at `/usr/bin/orca`. `team.quotas()` falls back to `agy usage` when Orca has no data.
- **Git snapshot `--files` detection and prior-failure context:** `of run` diffs dirty Git paths across each child run (ignoring concurrent siblings) and appends bounded prior failure output to re-runs of the same child name.
- **Incremental transcript scanning:** `trail.py` keeps a redacted byte-offset cache in `.orderfield/trail/.index.json` (0 bytes read when unchanged, cold fallback on rewrite) and surfaces the last failed command in `of resume`.
- **Loop hardening and usage totals:** `of loop --plan` nonce-frames stored sources, checks all four audit headings before accepting `PASS`, and skips unchanged passed plans. `of loop` clusters lines by shared proved files, records `files_sha` to expire clean passes on later edits, and sums tokens, `cache_read`, and `usd` into `pass`, `plan_review`, `of resume`, `of status --json`, and `of close`.
- **Guardrails:** Raises `scripts/validate-skill.sh` caps (`core.py`: 1650, `run.py`: 750, total: 4600) and `tests/test_packaging.py` size cap (300,000 bytes).
- **Proof:** `tests/test_direct_run.py`, `tests/test_direct_loop.py`, `tests/test_direct_hook.py`, `tests/test_direct_harness.py`, `tests/test_direct_team.py`, `tests/test_direct_need.py`, `tests/test_packaging.py`, `tests/test_site.py`.

## 2.0.4

Adds pre-build requirements auditing, close disclosure for kept plan lines, cross-model review guidance, and full reopen via `of amend --changes all`.

- **Pre-build plan audit (`of loop --plan`):** Spawns a fresh read-only reviewer before work to audit stored requirements and `of keep` decisions against `ORDER.md` and `.orderfield/sources/*`. Reports `MISSING`, `WRONG`, `AMBIGUOUS`, and `UNVERIFIABLE` with `VERDICT: PASS | REVISE` and logs a `plan_review` event.
- **Close disclosure for kept plan lines:** `of close` reports plan lines marked read only through `of keep` with no requirement.
- **Cross-model review guidance:** `of team --all` and `of loop --help` note that the user can pick another installed harness for `of loop --with HARNESS` or `of loop --plan --with HARNESS`.
- **Full reopen (`of amend --changes all`):** Reopens a closed request and opens all earlier lines and requirements again from new words of the user.
- **Clarification rule in `SKILL.md`:** Guides agents to run `of loop --plan` before work on plans and batch blocking ambiguities into one question for the user.
- **Process-tree cleanup:** `of run` restores an exited child's process group before cleanup and signals it on POSIX so grandchildren holding stdout do not escape.
- **Proof:** `tests/test_direct_run.py`, `tests/test_direct_loop.py`, `tests/test_direct_need.py`, `tests/test_direct_team.py`, `tests/test_site.py`, `tests/test_packaging.py`.

## 2.0.3

Hardens child streams, leader edit locks, Windows process checks, and repository gates.

- **PreToolUse hook:** `of hook pre` blocks leader edits to `ORDER.md`, `log.jsonl`, and files of active children in harnesses with `PreToolUse` hooks. `.orderfield/checks/` stays writable.
- **Stream readers and exit drain:** All five harness readers guard malformed payloads. Claude `system/api_error` prints as a step, `rate_limit_event` does not reset `--quiet-limit`, and `of run` drains stdout for up to 0.5 s after process exit.
- **Windows:** `alive()` uses Win32 `OpenProcess` and `GetExitCodeProcess` via `ctypes` instead of `tasklist`. `Field.locked()` uses blocking `LockFileEx`, and `overlap()` normalizes backslashes.
- **Gates and fixtures:** `tests/fixtures/harness/` holds replay corpora for all five harnesses. `scripts/validate-skill.sh` checks that the engine imports only the standard library and tracks module line caps.
- **Proof:** `tests/test_direct_core.py`, `tests/test_direct_harness.py`, `tests/test_direct_hook.py`, `tests/test_direct_run.py`, `tests/test_site.py`.

## 2.0.2

`of loop` is now on by default on POSIX. A user who does not want it asks to turn it off.

- **Loop on by default:** `of start` and `of new` turn the loop on when `os.name == "posix"`.
- **Opt-out:** `of start --no-loop`, `of new --no-loop`, or `of loop --off 'why'` turns the loop off. `of close` prints when the loop was turned off, including `at start (--no-loop)`.
- **Windows:** the loop stays off by default because it needs a POSIX shell. `of loop --off` now works before the POSIX check.
- **Proof:** `tests/test_direct_loop.py`, `tests/test_direct_core.py`.

## 2.0.1

The skill uses less of the context of your agent. A new kind of test, and its review, found four defects of 2.0.0, and they are repaired here.

- **`SKILL.md` is one third shorter** (9,359 to 6,277 bytes). The rules of a swarm, of the loop and of a report are in `of run --help`, `of loop --help` and `of issue --help`, and an agent reads them only when it needs them. With Claude Sonnet 5.6, 7 runs with each text gave the same results: all checks passed, all requests closed, and the time of a swarm was 1.03 of the earlier one.
- **The alias `/of`** has `disable-model-invocation`. In Claude Code its description is not in the context of each conversation, and `/of` works as before.
- **Random tests:** `tests/test_direct_random.py` runs random commands, and compares each result with a second, small description of the rules. A second test starts commands at the same time and kills some of them. They check that no words of the user are lost, that a cancelled request stays cancelled, and that nothing closes without proof. On the commits before 2.0.0 they find defects that the reviews found one at a time.
- **A tool of a child does not stay after a stop.** If a child started a tool in the moment of `of stop`, or of a signal to `of run`, that tool continued. The processes of a child now stop before they are ended, so none can start another one.
- **A cancel wins.** If the user cancelled the request in the moment that `of close` started, `of close` could write CLOSED after it. `of loop` could open the request again.
- **A signal in the first moment of a command** gave a traceback.
- **Known limit, now documented:** if a kill ends `of run` before it stored a tool of its child, that tool can stay.
- **Process:** [PUBLISH.md](PUBLISH.md) says to open the pull request first, and to do one review round.
- **Proof:** `tests/test_direct_random.py`, `tests/test_direct_core.py`, [the measurement](docs/plans/skill-size-2.0.1/results.md).

## 2.0.0

One engine. The 1.x kernel (waves, packets, residuals, `ORDER.json`) is gone, and the engine that 1.15 added does all the work. The installed Python went from 48,273 to about 3,000 lines. The last release with the old kernel is `v1.15.3`.

**Before you update:** an open 1.x field moves with `of start --migrate`. If a 1.x child runs, wait for it first. The old records stay in `.orderfield/1x/`.

- **Defects of `of` (new here):** `of issue 'TITLE'` prints the report, similar open issues and a code. It posts only with that code, after the user says yes. A child cannot post. `SKILL.md` tells the agent when to propose it.
- **The end of a request:** `of close --abandon 'why'` ends a request that the user cancelled. `of resume` says CLOSED or ABANDONED, with the date, and gives no next step. `of resume --json` has `closed` and `abandoned`.
- **`of new`** is `of start --new`.
- **Corrections:** `of need --drop` takes a list and ranges. `of keep --drop` removes a wrong decision. `of loop --off` stops the loop. A proof that reads a temporary file and does not write it is refused after its run. A dropped requirement can come back. A proof that runs while the user cancels or starts a request does not go to the next one. A line that loses all its requirements is open again. A signal during a check always ends `of` and the check. No verb works on a request that the user cancelled, until `of amend`. A child that waits for a free place does not start if the user cancels the request. A check that prints more than 1 GB is stopped, and on Windows its processes end too.
- **Behavior change: `of amend --changes L1.2`** ends only that requirement. Before, it removed all requirements of the line, and `of close` did not say so. `--changes L1` opens all of them again.
- **Behavior change: a check that cannot fail is refused:** `... | tail`, `... || true`, `... ; echo done`, `... ; rc=$?`, a loop where only the last turn counts, an empty command. `of` does not guess. It puts a stand-in for each program of the command, and the shell tells if the exit code changes when the test fails. No program of the command runs for this. On Windows only the simplest forms are refused.
- **Behavior change: a child that did not finish proves nothing,** also if its check passes. An existing test suite is green before the work starts.
- **Behavior change: an unknown harness is not a guess.** `of run` asks for `--with`, because another harness is a different account.
- **Loop:** each requirement needs its own clean pass. A case that hangs, or that changes from run to run, does not make a line clean. New words of the user during a pass go to the next pass. One loop runs at a time.
- **Children:** `--files 'app/[id]/page.tsx'` is a name and not a pattern. A file behind a link is one file, and a link that goes out of the project is refused. `--quiet-limit 0` never stops a silent child. A silent child that uses the processor is not stopped, and a sleep of the machine does not count. During its check a child keeps its files. `of` tells what a child wrote outside its files, also in your home directory, and if it changed nothing. A background process of a check does not hold `of` for 15 minutes, and no process in the group of a check stays. If a launcher dies, `of stop` also ends its tools and its check, and `of close` refuses while they work.
- **Plans:** a changed plan is read again only where it changed. A heading with no text below it is named. Two plans with the same name do not hide each other. The same item in two plans is work for each one. A directory with no `.md` file is refused, and `of plan .` does not read the files of `of`. If a later line names the same plan, it gets only the new items. A cut stores the complete plan or nothing. `--from plan.md:1,3-5` names lines as `of` prints them. The same words from another line are another requirement. An item with fewer than 8 characters ("Login") is a requirement too. `of close` names each plan that changed after it was stored.
- **Earlier sessions:** the work of another session does not cut the talk before your request. In agy the talk is read too. Words from another project with a similar path stay out. A record that cannot be read does not stop `of`. More forms of secrets are removed from the copies and from the report of `of issue`, and e-mail addresses or numbers in a request stay. The report of `of issue` has nothing after `password:` or `token:` on that line, also if it is a normal word.
- **Resume:** `of resume` prints the command or the file that proves each line, also if it fails now. The last line is always the next step. It names another open request of the same session, and each file with no commit.
- **Limit of children:** it counts the children of all requests in the project.
- **Speed:** the processor time went from 429 to 244 ms for `of start`, and from 313 to 162 ms for `of resume`, on the machine of the author.
- **Hooks:** no message at the end of each turn after a stored gap. A damaged field does not stop a session. The hooks tell each open request of a session, also after it closed a later one.
- **Requests at the same time:** many sessions can use `of new` in the same moment. In a harness with a session id (Claude, Codex, OpenCode), a correction goes to the request that `of resume N` selected, also if it is closed. In Grok and agy, put `OF_REQUEST=N` before the command. A number that does not exist is refused. Without it, `of amend` refuses if more than one request is here. All closed requests go to `.orderfield/done/`.
- **Migration:** a goal of a 1.x phase comes too, and a request of this engine that is in the same place stays open. The number of an old process does not stop it. An old copy of a field at the top of `.orderfield/` is not a second field, and a closed 1.x field in a package does not hide the request of the project. A requirement is verified only if 1.x accepted it for its close and neither the file of its proof nor the product changed, and it opens again if the product changes later. The command of a 1.x receipt runs again at `of close`. Other sessions wait until the migration ends. `of` names a worktree with work that the project does not have, and the count of advisory requirements.
- **Security:** the field has mode 0700, also if an earlier version made it. [SECURITY.md](SECURITY.md) says what is read and stored.
- **Install:** `install.sh` in an installed copy deleted that copy. `--link` deleted the generic copy if the directory of an agent was a link to it. `--uninstall` left links that point to nothing, and removed another skill with the name `of`.
- **Not here any more, or with another name:** the table below has each command and setting of 1.x.
- **Windows:** `of amend` failed, because Windows does not replace a read-only file. There `ORDER.md` is not read-only now.
- **Not proven:** the engine was not run on Windows by a person. The loop ran to its end on two projects.
- **Proof:** `tests/test_direct_*.py`, `tests/test_packaging.py`.

### From 1.x to 2.0.0

| In 1.x | In 2.0.0 |
|---|---|
| `init`, `spec`, `patch` | `of start`, `of need`, `of plan`, `of amend`, `of keep` |
| `new`, `fields`, `--field`, `OF_FIELD`, `OF_SESSION_ID`, `OF_ORIGIN` | `of new`, `of resume N`, `OF_REQUEST`. A field inside another one (`--parent`) is gone |
| `spawn`, `stop`, `progress`, `pulse`, `wave` | `of run`, `of stop`, `of watch`. The limit in time (`--timeout`) is gone. A second try is a new child: it does not continue the session of the first one, and it finds the files on the disk |
| `--hang-seconds`, `OF_HANG_SECONDS` (0 = never), `OF_PROGRESS_SECONDS` | `of run --quiet-limit S` for each child: 900 s, before 1800 s; 0 = never. The line "working" comes each 15 s |
| `pack --verify-cmd`, `--verify-timeout` | `of run --check`. It is necessary for each child, and it can take 900 s |
| `pack --requires-tool`, `--seconds`, `--allow-nested`, `collect --revert-out-of-scope` | Gone. A child cannot start children. `of run` names each file that a child wrote outside its files |
| `patch --backlog-add`, `--notes`, `--constraints-add`, `init --cite` | `of keep` for a decision or a step, `of plan` for a document |
| `patch --pin-contract`, `--unpin-contract` | `of keep 'no child changes PATH'`, which goes to each child. `of` does not stop a change; `of run` names it if the file is not one of the child |
| `patch --harness`, `--model` (for all children) | A child gets the harness and the model of your session. `of run --with`, `--model` and `--effort` change them for one child |
| `--model-tier`, `--model-hints`, `--multi-model`, `--agent-band`, `models --refresh-prices` | Gone. `of team --all` shows the models and the quota, with no prices |
| `spec --revise`, `--supersede`, `--failed` | `of amend --changes`, `of need --drop`, `of note --gap` |
| `spec --non-binding`, `--both-sides`, `--surface` | Gone. Each requirement needs a proof or a note. Store two sides as two requirements |
| `close --abandoned` | `of close --abandon 'why'` |
| The question about a new version one time each day, `OF_NO_UPDATE_CHECK` | Gone. `of` never looks for a new version. The README has the command |
| `phase`, `pack`, `unpack`, `render`, `collect`, `integrate`, `next-wave`, roles | Gone, with no replacement. One request, and one child for each part |
| Roles `verifier` and `adversary`, consent for them | `of loop` |
| `contrast`, `close --checklist`, `spec-diff`, `CLOSE.json` | `of resume` shows what is open, and `of close` runs each proof again |
| `handoff`, `checkpoint` | Not necessary. `of resume` reads the disk and the records of the earlier sessions |
| Handoff mode: a prompt that you paste in any agent. `OF_AGENT`: any other CLI as a child. Cursor, Qwen Code and Orca as children | Gone. A child is Claude, Codex, Grok, agy or OpenCode. Any agent with a shell can lead |
| `learn`, `OF_LEARNINGS` | `of keep`, for one request. Lessons across projects are gone |
| `worktree` | Gone. Children work in one directory, on different files. Use `git worktree` yourself |
| `detect`, `models`, `doctor`, `OF_ADAPTER` | `of team --all`, `of --version`, `OF_HARNESS`. The repair of a field is not necessary: the log is the source |
| `retain`, `gc`, `OF_GC_BUDGET`, `OF_NO_GC_AUTO` | Gone. You can delete `.orderfield/done`, `.orderfield/trail` and `.orderfield/1x` |
| `validate`, `eval`, JSON schemas, the signature of the files (WAL, HMAC, `OF_LEADER_TOKEN`, `OF_FIELD_STRICT`, `OF_WAL_ADOPT_LIVE`) | Gone. `log.jsonl` is one file that is only added to, with no signature |
| `migrate` | `of start --migrate` |
| `OF_FIELD_LOCK_WAIT_SECONDS` | Gone. A command waits until the other one releases the lock |
| `issue` | `of issue` |
| `--json` and `OF_JSON` (events), `OF_NOTIFY_CMD` (your command after a child or a close), the dashboard | Gone. `of resume --json` and `of status --json` give the state. A harness hook can call your command |
| `OF_TRUST`, `OF_SPAWN_ENV`, `OF_SPAWN_MCP`, `OF_SPAWN_FREE_MODELS`, `--dry-run` | Gone. The permissions of a child are fixed. A child has your environment, and Grok and agy load your MCP servers. OpenCode uses a free model only if you name it |
| `OF_DEBUG` | Gone. An error of `of` always prints its traceback |

## 1.15.3

Open 1.x work can move to the direct engine, and the state files say more about what is not done.

- **Requirements (#491):** `SKILL.md` says which lines `of note` can close without `--evidence`, how to store a proposal that the user accepted, and how to call `of` in zsh.
- **Exceptions (#491):** `of close` names the lines that have an exception and no proof. `REQUIREMENTS.md` shows what stays out of a line.
- **Long lists:** with more than 60 requirements, `of resume` shows the first 40 open ones and the count of the others. `REQUIREMENTS.md` has all of them.
- **Migration:** `of start --migrate` moves an open 1.x field to the direct engine. The open requirements need a proof, the verified ones become notes that `of close` prints, and all 1.x records stay in `.orderfield/1x/`. It refuses while a 1.x child runs.
- **Proof:** `tests/test_direct_core.py`, `tests/test_direct_migrate.py`.

## 1.15.2

The requirements come back: a short request keeps a list of what it demands, each with its source and its evidence. The next agent also gets what the earlier sessions found.

- **Requirements:** `of need L1 --from SOURCE 'REQUIREMENT' ...` stores what a line of the user, or its source, demands. Each requirement needs a proof before `of close`. 1.15.0 kept only the lines of the user, so a request such as "build this flat, exact" had one check for the complete work. `of need --drop L1.4 'why'` removes a wrong one, and `of close` prints it.
- **Plans:** `of plan FILE` keeps a copy of a plan, and each list item becomes a requirement, word for word, with its line number. `of close` refuses while a line of the plan is in no requirement and no decision. A plan that changes later is reported.
- **The talk before the request:** `of start` stores the messages of the session that came before the request in `.orderfield/sources/chat.md`. For a short request ("do it"), the next step is to store what the user accepted there.
- **Evidence for the eye:** `of note L1.2 'what you see' --evidence render.png` stores the hash of the file. If the file changes, the requirement opens again. A requirement with no command and no evidence file is refused.
- **Behavior change:** `of prove` and `of run` refuse a check whose file is in a temporary directory, because it cannot run again later.
- **Decisions:** `of keep 'text' --from SOURCE` stores a choice or a finding. `of resume` prints it, and each child gets it.
- **REQUIREMENTS.md:** `.orderfield/REQUIREMENTS.md` shows the requirements, their state, their evidence and the decisions. `of` writes it again after each command.
- **Resume with no session context:** `of resume` reads the records of the earlier sessions in this directory (Claude, Codex, Grok, agy, OpenCode). It prints the words of the user that the request does not have, the last conclusions, and the files that they wrote. It keeps a copy in `.orderfield/trail/`, with secrets removed. The agent does not have to write notes for this.
- **Sessions at the same time:** two sessions can have different requests in one directory (`of start --new`, `.orderfield/requests/N/`). Each session continues its own request. A child cannot write a file that a child of another session writes. The files that a leader edits itself are not locked; `of resume` tells which session was active in the last 3 minutes.
- **Loop (off by default):** `of start --loop` or `of loop`. New reviewers that do not know the work try to break each line. A defect counts only if a command fails and its rule is in the words of the request. A line with a clean pass leaves the loop, so the number of passes depends on the work. After 3 passes with no progress, `of` tells the agent to ask the user.
- **Behavior change: a line can have many children.** Only a file has one writer. Before, `of run` refused a second child on the same line. In a real run, two of three children did not start for this reason.
- **Behavior change: a new request after `of close`** starts clean. The closed one goes to `.orderfield/done/N/`, so its proofs do not run again.
- **Checked:** one loop pass with OpenCode and DeepSeek found 8 of 8 defects that were put in a project with passing tests, and the real defect of an earlier run that all its own proofs missed.
- **Checked:** a talk of two turns, a plan file and "ok, do it" with OpenCode and DeepSeek. The agent stored 12 requirements with their sources and used the later price of the user in place of the price in the plan. The page passed 12 of 12 checks.
- **Checked:** four sessions of OpenCode were cut after they read data that the source gives one time only. A new session finished each one with 35 of 35 facts. The comparison with 1.15.1 is not valid: those agents found the data in files of other runs on the same machine.
- **Checked:** one real Codex child (18 s).
- **Checked:** a complete loop on that earlier run: 3 passes with 3, 1 and 0 defects. The second pass found a defect in the repair of the first. The hidden checks went from 59 to 60 of 60. The first pass took 405 s; the repairs and the other passes took 312 s.
- **Not proven:** the loop was run to its end on one project only, and it was not compared with a fixed number of passes.
- **Proof:** `tests/test_direct_need.py`, `tests/test_direct_loop.py`, `tests/test_direct_core.py`, `tests/test_direct_run.py`.

## 1.15.1

The first corrections from daily use of the direct engine.

- **Parts of one line:** `of split L1 'PART' 'PART'` gives each step of a line its own proof, for a request such as "update all, and if all is good, push" (`L1.1`, `L1.2`). The words of the user stay. New words for the line remove the parts.
- **What stays out:** `of note --except L1 'item: why'` records an item that stays out of a line that is done. `of close` prints it. The line still needs its proof.
- **Behavior change: children use the model of the session.** A child gets the harness, the model and the effort of the session that starts it (Claude, Codex, OpenCode; Grok and agy use the default of the user). Before, a Claude child used Sonnet, and a Codex child ignored the model of the user. `--model` changes it.
- **Quota:** with Orca, `of run` does not start a child on a harness with no quota. From 85% used, it stops, and `of team` prints one question for the user: the harnesses with quota and their models. An answer with `--with` starts the children. With no data, nothing stops.
- **Limit of children:** one for each 4 GB of memory of the machine, from 2 to 16. `of run` holds the others until a place is free. The load of the machine does not count. `OF_MAX_CHILDREN` changes the limit.
- **Fixed:** in Grok and agy, `of run` with no `--with` used the first harness on PATH.
- **Fixed:** the swarm example of `SKILL.md` defines a shell function. A command in a variable fails in zsh.
- **Fixed:** `of status`, `of --help` and `of --version` answered from the 1.x kernel in a direct field. A 1.x field verb, such as `of init`, no longer starts a second field in a direct field.
- **Checked:** OpenCode with DeepSeek started eight children, and the result passed 60 of 60 hidden checks. With a low quota (simulated) and no answer from the user, it started no child and passed 60 of 60.
- **Not proven:** the change of speed was not measured. More than eight real children at the same time were not run. A model of another harness is not stopped by the kernel: the rule to ask the user is an instruction.
- **Proof:** `tests/test_direct_core.py`, `tests/test_direct_team.py`.

## 1.15.0

The direct cut: the request stays on disk word for word, each line needs proof, and children work at the same time. New work uses the new engine (`scripts/direct/`). A field from 1.14 or earlier (`ORDER.json`) continues with the 1.x kernel; `of` selects the engine from the field, and `of start` refuses while a 1.x field is open.

- **Behavior change: a new default protocol.** `SKILL.md` is 3.5 KB and has seven rules. The 1.x contract is [references/kernel-1x.md](references/kernel-1x.md). The 1.x verbs (`of init`, `of pack`, `of spawn`, …) still work.
- **The request, verbatim:** `of start` stores the message of the user. `of amend --changes L5` adds later words, opens the lines that they change, and keeps the history. A change to `ORDER.md` outside these verbs, or its removal, is restored from the log.
- **Proof for each line:** `of prove L5-L9 'COMMAND'` runs the command and records the result, but not for a line that the user changed during the run. `of note` is for lines that no command can prove, and `--gap` marks a line that is not done. `of close` runs each proof again and refuses while a line is open.
- **Swarm:** `of run NAME LINES TASK --files A,B --check CMD` starts one child. Start one for each part at the same time. The launcher shows each step, reports a refused permission at once, ends when the final message arrives (OpenCode: when its process ends), and runs the check itself. A second writer on the same file or line is refused before it starts.
- **Children in five harnesses:** claude, codex, grok, agy, opencode, with no bypass flag. If a child ends with no report, `of run` exits 1. The check still decides the state of the line.
- **Hooks for Claude Code:** the start of a session and a compaction put the open lines in the context. The stop hook tells a session that worked on the field which lines are open, one time in each turn.
- **Orca:** the workspace card shows the progress. Only a comment in the form `of 3/12` is replaced.
- **`of resume` with no field** now prints the direct protocol, and `--json` prints the lines, their state and the children.
- **Measured:** one request went through Claude, OpenCode, Grok and agy, with three cuts and two changes of requirements. The 3 runs, with the engine before the final review fixes, passed 57 of 57 hidden checks, in 0.89 of the time of a `PLAN.md` file, which also passed. Data: `docs/plans/first-principles-v2/plan.md`.
- **Not proven:** Codex as a child was tested only with recorded output. Claude Desktop, Codex Desktop and Grok Build were not run. The stop hook is only for Claude Code. On Codex, Grok and agy, `--files` is not enforced by the harness.
- **Proof:** `tests/test_direct_core.py`, `test_direct_run.py`, `test_direct_hook.py`, `test_direct_harness.py`; engine selection is `owns` in `scripts/direct/__init__.py`; the 1.x suite stays green.

## 1.14.0

The guarantees and supervision cut: the kernel refuses what it cannot prove, and the leader sees each requirement without a clock. This release changes behavior; read the bullets marked **Behavior change** before you update a script.

- **Worktrees for every adapter:** the child process starts in its recorded worktree, on every adapter and not only Codex. For `orca`, only the `task-create` command starts there; the prompt names the checkout. The gates read that same checkout. The prompt names field files with absolute paths. When the child ends by itself, an uncommitted change in the field checkout during that run prints `field_checkout_changed`. An invalid record refuses before launch.
- **Close runs the proof again (`CloseRecheck`):** each distinct command of a kernel-signed `--run` receipt runs again in the field checkout, and a failure refuses close. Work that is still in a child worktree refuses close too. For a cited file, close compares the files that the owning children own; with no such file, close prints a note and records the ID in `recheck.not_run`. **Behavior change:** a proof command must work more than once.
- **Evidence names its requirement:** `--cite` refuses an empty file, a field record, the brief, the bare text of the requirement, and a file with no ID, no named path and fewer than half of the words of the requirement. A test or build receipt, a negative requirement and `--takeover` do not need this tie. The check does not judge the content. `--surface internal` can no longer hide a `CLI-` or `HTTP-` requirement.
- **Supervision by signs of life (`ChildWatch`):** `of spawn` returns when the child ends and prints a report of each owned requirement. Output, scratch writes, and work in the process tree (CPU, a new process) count as signs. Time in which the computer sleeps is not silence. With no sign for 30 minutes (`--hang-seconds`, `OF_HANG_SECONDS`; 0 = never) the child is stopped as `hung`. A child that is silent for 2 minutes after a new valid residual is closed as finished.
- **No time budget:** **Behavior change:** `budget.seconds` is an estimate and never stops a child. `of spawn --timeout` is the optional hard limit and does not need to match the packet. The lease of `of handoff` is 30 minutes, and each PULSE heartbeat extends it.
- **`of progress`:** one row per requirement and per child; `--follow` and `--until-change` end when there is work for the leader; `--json` is one snapshot.
- **`of stop --child-id ID`:** ends the process tree of one recorded child, also tools that run in a session of their own. The contracts now forbid a kill by name.
- **Interrupts and exit codes:** Ctrl-C, SIGTERM and SIGHUP to `of spawn` also end the child. `--force-spawn` refuses while another `of spawn` still starts or settles that packet. **Behavior change:** `of spawn` exits 1 when the child failed or left no valid residual.
- **No unnamed harness:** without `--adapter`, `ORDER.harness`, `OF_ADAPTER`, `OF_AGENT` or a session harness, spawn refuses. **Behavior change:** it no longer starts the first CLI on PATH.
- **Harness fixes from real runs:** codex 0.180 refuses `--sandbox` beside `--approve-for-me`, and `exec resume` refuses both, `-C` and `--add-dir` after the subcommand; the argv follows that now. Grok gets no `--add-dir`, because it refuses a folder outside its trust list. `OF_TRUST=auto` gives grok `--permission-mode auto`; under `acceptEdits` grok refuses every shell command.
- **Worktree waves:** `of worktree land` moves the base, so a second wave in the same worktree lands. `of worktree remove` refuses to drop work that is not landed. After land, `of spec --verified-contract ID --run` runs in the field checkout; the packet `--verify-cmd` still runs in the worktree at collect. `of` in a child worktree finds the field through `OF_FIELD_HOME`.
- **The report names the cause:** `of spawn` prints a line from the harness log, or the reason of an invalid residual. A child that is starting or finishing is no longer shown as dead.
- **Removed WAL:** a field that committed before and has no `wal/` refuses writes at any rev, also a new sibling field. `OF_WAL_ADOPT_LIVE=1` stays the leader's way out.
- **One verdict:** `of resume` and `of contrast` agree on `verified_internal` requirements. Each hint of `of resume` names flags that exist (`tests/test_hint_flags.py`).
- **Renamed:** **Behavior change:** `over_budget` is `stuck` in `of status --json` and doctor, and its kind `unbounded` is `hung`. In `of resume --json`, `live_over_budget` is `live_hung`, and its target is `of stop --child-id ID`.
- **Session detection:** the search for the session harness ends at the first process of another user, so it starts no `ps` on macOS.
- **Docs and skill sync:** the skill, the child contract, the verb files and the docs were compared with the code. `CHILD.md` told the child to remove its own worktree; it now forbids that. The verb files teach `land` before `remove`, the close recheck, and the harness order.
- **Tests that do not depend on machine load:** macOS inspects each new executable file on its first start, and under load that wait used up the 3 to 6 second timeouts under test. `write_stub` (`tests/_harness.py`) now links each fake harness CLI in those tests to one launcher that already started once.
- **Proof:** `tests/test_supervision.py`; `tests/test_guarantees.py`; `tests/test_worktree_proof.py`; `tests/test_hint_flags.py`; `python3 scripts/run_tests.py` (2146 tests, 99 modules); `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check`.
- Packaging: VERSION 1.14.0; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 2,002,135 B (measured dest 2,001,935 B, ceiling 2,002,135 B, 73 files, cap 80).

## 1.13.3

The capability docs and skill sync cut: it ships the 1.13.2 documentation corrections in the tag-pinned installer surface. No kernel code, verb, schema, or regime changes.

- **Read-only spec and lock boundary docs (DOCS-001):** README, principles, architecture, invariants, and feature docs state that read-only `of spec` is a verified view read without the writer lock or child-forge refusal. Proof: `tests/test_field_lock_race.py::MutatingCommandsHonesty`; `tests/test_packaging.py`; `python3 docs/audit/check-claims.py`.
- **Doctor probe cache and read cache docs (DOCS-002):** architecture, glossary, troubleshooting, feature docs, and `references/adapters.md` document the command-scoped read cache and bounded doctor version cache (`~/.cache/orderfield/adapter-versions.json`, 24 h positive / 10 min negative). `references/verbs/reference.md` documents `bench_of.py --scale-gate [--quick]`. Proof: `tests/test_skill_half_life.py`; `tests/test_claims_honesty.py`; `python3 scripts/check_writing.py`.
- **Skill surface lockstep (DOCS-003):** appendix bound is 122,847 B; install payload is re-measured in `tests/test_packaging.py` (1,914,879 B measured / 1,915,079 B ceiling; 70 files). Proof: `tests/test_packaging.py`; `bash scripts/validate-skill.sh`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/context-control/feature-map/claims matrix/`install.sh` at 1.13.3; install payload re-measured in `tests/test_packaging.py`; tag/release publication stays with the leader.
- **Proof:** `python3 scripts/run_tests.py --jobs 18` (2086 tests, 95 modules); `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check`.
- Packaging: VERSION 1.13.3; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,915,079 B (measured dest 1,914,879 B, ceiling 1,915,079 B, 70 files, cap 80).

## 1.13.2

The first-principles acceleration cut: lazy CLI dispatch and a fast parser, read-scope memoization, native process identity helpers, a smaller write path, cached doctor probes, and optimized schema, timestamp, and packet-list paths. Same contract line; no new verb, schema, or regime.

- **Lazy CLI + fast parser (ACCEL-001):** `of.cli` loads command handlers on dispatch, and `_fast_parse` handles common valid invocations without importing `argparse`. Help, errors, and unsupported shapes fall back to the full parser with byte-identical output. `of.cli` compatibility names resolve through `of/lazyattr.py`. Proof: `tests/test_cli_parser.py::FastParserParity`; `tests/test_cli_error_boundary.py`; `tests/test_hotpath_cuts.py`.
- **Read path and process identity (ACCEL-002):** one command-scoped read cache memoizes paths, directory checks, JSON objects, `wal_drift`, manifest verification, and immutable blob hashes. Read-only `of spec` takes the shared verified view without the writer lock. macOS uses `libproc`/`sysctl`, Linux uses `/proc`, and at most one cached `ps` batch remains as fallback. Proof: `tests/test_kernel_cli.py`; `tests/test_field_wal.py`; `tests/test_hotpath_cuts.py`; `tests/test_security_run1.py`; `tests/test_properties.py`.
- **Write path, doctor, and helpers (ACCEL-003):** `field_lock` passes the verified head to materialization, `_materialize_generation` reads one `lstat`/`O_NOFOLLOW` pass, `settle_orphans` exits early, and `ScopeWrite.snapshot` starts `git status` and `git config` together. Doctor probes use bounded `Popen` processes with a stat-keyed cache (`~/.cache/orderfield/adapter-versions.json`), reuse cached wave packets, and read host RAM through `os.sysconf`. `parse_utc`, public schemas, and packet listing use fast paths. Proof: `tests/test_field_lock_race.py`; `tests/test_kernel_pack.py`; `tests/test_host_ram.py`; `tests/test_schema_subset.py`; `tests/test_kernel_field.py`.
- **Boundary and measurements (ACCEL-004):** this cut keeps the single-process CLI. A literal 100× per invocation needs a resident daemon or native CLI; neither is in this cut. Final CPU medians: `resume` 128 → 94 ms (small) / 240 → 159 ms (N=51), `status` 135 → 99 ms / 283 → 181 ms, `spec` 188 → 83 ms / 289 → 100 ms, `doctor` 1,101 → 117 ms / 1,396 → 173 ms. The N=50 quick scale gate passes: `resume` 0.161 s, `status` 0.196 s, `pulse` 0.140 s, `doctor` 0.182 s. Evidence: `docs/performance.md`; `docs/plans/accel-100x/after.md`; `python3 scripts/bench_of.py --scale-gate --quick --json`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/glossary/context-control/feature-map/claims matrix/`install.sh` at 1.13.2; install payload re-measured in `tests/test_packaging.py`; tag/release publication stays with the leader.
- **Proof:** `python3 scripts/run_tests.py --jobs 18` (2086 tests, 95 modules); `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check`.
- Packaging: VERSION 1.13.2; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,914,416 B (measured dest 1,914,216 B, ceiling 1,914,416 B, 70 files, cap 80).

## 1.13.1

The writing-standard cut: `docs/design/writing-standard.md` defines the ASD-STE100-aligned rules, scope (internal docs and `of` human text), machine-contract exemptions, and input-language rule; `docs/glossary.md` holds approved terms and the avoid list; `AGENTS.md` records the standard. `scripts/check_writing.py` (stdlib) lints normative prose and `of` human string literals for sentences over 25 words and avoid-list terms, ignores code, tables, URLs, and IDs, supports `--self-test`, runs in `scripts/validate-skill.sh`, and has tests in `tests/test_writing_standard.py`. Normative docs and `of` human text follow the standard without changing machine output; blind A/B vs `v0.13.0` is 15,620 → 15,610 stdout bytes (`after_better: true`, `docs/plans/ste100-standard/after.md`). Same contract line; no new schema, verb, or regime.

- **Writing standard (STE-001):** `docs/design/writing-standard.md` defines the rules, scope, and exemptions; `docs/glossary.md` holds approved terms and the avoid list; `AGENTS.md` records the standard and the input-language rule. No new regime or schema. Proof: `tests/test_writing_standard.py`; `scripts/check_writing.py --self-test`.
- **Linter and gate (STE-002):** `scripts/check_writing.py` lints prose in normative markdown surfaces and single-line human string literals in `scripts/of/**/*.py` for sentences over 25 words and banned theater or ambiguous words; it ignores code, tables, URLs, and IDs, supports `--self-test`, runs in `scripts/validate-skill.sh`, and has tests in `tests/test_writing_standard.py`. All violations are fixed without changing machine output. Proof: `tests/test_writing_standard.py`; `python3 scripts/check_writing.py`; `bash scripts/validate-skill.sh`.
- **Human output (STE-003):** `of` human text (notes, hints, errors, help descriptions, checklist and speak lines) follows the standard; machine lines, JSON keys, IDs, verb names, flags, and exit codes stay unchanged. Blind A/B vs `v0.13.0`: stdout bytes 15,620 → 15,610, requirement rows 32 → 32, parity ok, exits match, `after_better: true` (`docs/plans/ste100-standard/after.md`). Proof: `docs/plans/ste100-standard/after.md`; `python3 scripts/check_writing.py`; `bash scripts/validate-skill.sh`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/glossary/context-control/feature-map/claims matrix/`install.sh` at 1.13.1; install payload re-measured in `tests/test_packaging.py`; tag/release publication stays with the leader.
- **Proof:** `python3 scripts/run_tests.py --top 20`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check`.
- Packaging: VERSION 1.13.1; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,867,166 B (measured dest 1,866,966 B, ceiling 1,867,166 B, 68 files, cap 80).

## 0.13.0

The token-diet cut: compact mutating `of spec` output (`--verbose` restores rows), `--brief` for `of contrast` / `of resume`, a compact leader card plus one-verb read diet, the measured Grok session-budget recipe with polling rules, and the blind A/B bench + session guard tools (`scripts/bench_token_diet.py`, `scripts/session_budget.py`). Same contract line; no new schema or regime.

- **Compact spec mutation + `--brief` (TOKEN-001):** mutating `of spec` calls (`--add`, `--from-file`, `--verified-contract`, `--verified-internal`, amendments/revise) print a compact summary by default (rev + requirement counts, no per-requirement rows); plain read-only `of spec` still lists the rows; `--verbose` restores the rows after a mutation. `of contrast --brief` prints the compact gate/coverage/blocking/next output and `of resume --brief` prints `next` plus its reason/digest without the full field header; default output and `--json` stay unchanged. Proof: `tests/test_token_diet.py`; `tests/test_first_principles_upgrades.py`.
- **Leader read diet (TOKEN-002):** `references/leader-card.md` (≤2 KB) is the compact leader loop + reading rules, linked from `SKILL.md`; `SKILL.md` stays 18,981 B under the 19,000 B target / 20,000 B cap; the appendix index plus leader card plus verb files totals 122,637 B (half-life fixture `bound_bytes`). `docs/context-control.md` and the verb docs teach card + one verb file, `--brief` / `--quiet`, and never re-reading raw `ORDER.json/REQUIREMENTS.json`. Proof: `tests/test_leader_card.py`; `evals/fixtures/skill-half-life.md`; `python3 scripts/skill_surface.py`.
- **Session discipline and polling (TOKEN-003):** `docs/harness-budget-handoff.md` documents the measured Grok Build `usage.json` / `grok-session-tally` cut recipe (thresholds: context ≥150 k or 2 compactions or 10 M input tokens → `of handoff`, fresh session `of resume`) and the polling rules (one bounded wait, no repeated 90 s timeouts, `notify_on_output` shells, batch independent read-only calls); `references/verbs/resume.md`, `spawn.md`, `pack.md` and `collect.md` carry the short rule. Proof: `tests/test_leader_card.py`.
- **Measurement and guardrail (TOKEN-004):** `scripts/bench_token_diet.py` runs a blind A/B battery on two checkouts (labels A/B shuffled by seed; `--reveal` shows mapping) and reports stdout bytes, requirement rows, read-only `of spec` parity, exits, and `after_better`; `scripts/session_budget.py` reads a Grok session and prints the cut verdict plus `of handoff`. Blind A/B vs `main` (0.12.4): total stdout bytes 22,832 → 15,620 (−7,212 B, −31.6%), requirement rows 95 → 32, read-only `of spec` parity ok, exits match, `after_better: true` (`docs/plans/token-diet-1223/after.md`). Proof: `tests/test_token_tools.py`; `docs/plans/token-diet-1223/after.md`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/glossary/context-control/feature-map/claims matrix/`install.sh` at 0.13.0; install payload re-measured in `tests/test_packaging.py`; tag/release publication stays with the leader.
- **Proof:** `python3 scripts/run_tests.py --top 20`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check`.
- Packaging: VERSION 0.13.0; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,866,137 B (measured dest 1,865,937 B, ceiling 1,866,137 B, 68 files, cap 80).

## 0.12.4

The #476 replay/empty-wave repair cut: `DiscoveryReplay` counts every wave report with `regime=escalate_up` for the requirements of that wave (even when `reason` names a field residual, not a requirement id), and `of next-wave` accepts an empty unintegrated wave (zero packets) while still refusing a wave with packets. Same contract line; no new verb, schema, or regime.

- **#476 replay ESCALATE + empty-wave next-wave:** `DiscoveryReplay._escalated` returns true on `report.regime == "escalate_up"` without requiring the requirement id in `reason`, and `wave_transition_blockers` raises `NOT_INTEGRATED` only when the current wave has packets; after `of patch` the printed next works (`of next-wave` advances an empty unintegrated wave to the next wave, and `of resume` / `of resume --json` report CONTINUE instead of ESCALATE). Proof: `tests/test_replay_policy.py` (`test_escalate_regime_counts_even_when_reason_names_another_target`, `test_field_residual_escalation_unblocks_after_patch_and_empty_wave`); `tests/test_kernel_regime.py` (`test_next_wave_accepts_empty_wave_and_rejects_in_flight`, `test_next_wave_rejects_unintegrated_wave_with_packets`); `tests/test_resume_next.py` (`test_empty_wave_after_patch_allows_next_wave`).
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/glossary/context-control/feature-map/claims matrix/reference verbs/`install.sh` at 0.12.4; install payload re-measured in `tests/test_packaging.py`; tag/release publication stays with the leader.
- **Proof:** `python3 scripts/run_tests.py --top 20`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check`.
- Packaging: VERSION 0.12.4; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,859,343 B (measured dest 1,859,143 B, ceiling 1,859,343 B, 67 files, cap 80).

## 0.12.3

The harness 30-day changelog cut: adapter trust/sensor/resume/stream fixes for the official headless CLIs (F1–F9), current model classification (Claude 5.6 / Codex 6.3 live rows, family tokens, fast-variant guard), and the agy Orchestrator/swarm boundary. Same contract line; no new verb, schema, or regime.

- **Adapter trust and sensor fixes (F1–F9):** Grok documented `--permission-mode` trust profiles (`default` conservative, `acceptEdits` write-floor, `plan`) plus a read-only sensor allowlist (`--permission-mode dontAsk` + `--allow`/`--deny` rules, write-shaped `git branch` flags denied, `of` never allowed); Codex write-floor adds `exec --approve-for-me` for configured-approval runs and `--json` warning events never parse as residuals while hook/subagent items yield ≤10-word milestones; Qwen `auto` maps to `--approval-mode auto-edit` (0.31.0 auto declines outside-workspace reads headless); agy `--no-server` keeps a child on an embedded server, conservative emits no invalid `--mode default` (1.6.2 accepts only `accept-edits`/`auto`/`plan`), stale `--conversation` fails loud nonzero, and the bundled `--json-schema` probe passes the external-ref block; Claude stream-json skips `keep_alive`, keeps `is_error: true` nonzero non-residual, and never bypasses the cross-account resume guard; Grok headless exit-code and Orca cleanup-order notes. Proof: `tests/test_spawn_trust.py`; `tests/test_stream_json.py`; `tests/test_adapter_resume.py`; `tests/test_output_schema.py`; `tests/test_adapter_hints.py`.
- **Model classification and catalog:** `model_enrich` infers family tokens (`sonnet`/`terra` mid, `neon`/`carbon`/`argon`/`orchestrator` frontier, `helium`/`hydrogen` cheap), carries `tier_note`, and never promotes `-fast`/`-ultrafast` variants (cheap/unknown stay, about 2x tokens); `agy models` parses trailing effort suffixes into `efforts`/`default_effort`; `docs/model-catalog.json`/`.md` carry live 2026-12-22 rows (Claude Opus 5.6, Sonnet 5.6, Haiku 5.5, Fable 5.2; Codex gpt-6.3-astra and discovered peers; Grok 4.7 / gemini-helium) with sourced or unknown prices. Proof: `tests/test_model_discovery.py`; `tests/test_packaging.py::ModelCatalogHonesty`.
- **agy Orchestrator / swarm boundary:** Orchestrator (`gemini-pro-orchestrator*`) stays user/harness-side and is only passed via consented named `--model`; Antigravity `/swarm` preview is documented as not launched or supervised by orderfield (one `-p` child per packet, no invented swarm flag). Proof: `tests/test_model_discovery.py`; `tests/test_spawn_trust.py`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/glossary/context-control/feature-map/claims matrix/reference verbs/`install.sh` at 0.12.3; install payload re-measured in `tests/test_packaging.py`; tag/release publication stays with the leader.
- **Proof:** `python3 scripts/run_tests.py --top 20`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`; `git diff --check`.
- Packaging: VERSION 0.12.3; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,859,430 B (measured dest 1,859,230 B, ceiling 1,859,430 B, 67 files, cap 80).

## 0.12.2

The audit-repair cut: #469 review witness refresh, #472/#473 HostMcp and plan-baseline fixes, PULSE-001 nested-field progress, and HARDEN-001 / OPENCODE-001..005 opencode v2 permissions and milestones. Same contract line; no new verb or schema.

- **#469 review witness refresh (`ReviewWitness`):** a real respawn/force-spawn after cited bytes change refreshes a stale witness via a fresh `attempt_id` and completed `review_start`; bare stamp or recollect never refreshes; failed, dry-run, or no-completed-review spawns never launder a stale witness; a later-wave same-role reviewer pack inherits stale prior-wave witness paths in `review_scope` and covers them; review roles are not refused by unrelated unowned binding requirements. Proof: `tests/test_review_witness.py`; `tests/test_review_fixes.py`.
- **#472 / HARDEN-001 HostMcp isolation (`HostMcp`):** the `spawn-home` overlay is created with `tempfile.mkdtemp("of-spawn-home-")` outside the repo and `$HOME` (fallback `/tmp`, `/var/tmp`; `_repo_root` reads `.orderfield` ancestry lexically before resolve; `_temp_overlay` excludes the repo root; cleaned after success/timeout/error/missing-binary via `HostMcp.cleanup`) and never symlinks entries or subtrees that overlap the overlay, an ancestor, or inside it (direct or nested symlink chains, deep/late symlinks to overlay or ancestors incl. TMPDIR); `_subtree_overlaps` is fail-closed on budget exhaustion (`max_dirs=4096` / shared `max_entries=20000`) and on scandir/iteration `OSError`, while normal large HOME dirs (2100 files) still link. Proof: `tests/test_spawn_trust.py`.
- **#473 `of init --force`:** archives old `plan-baseline.json` / `plan-source.md` and refreshes the baseline snapshot to the current tree (`PlanIngress.apply(overwrite_baseline=force)`), so merged `docs/plans/*.md` do not trigger `plan_fidelity invent`; `of new` sibling behavior stays. Proof: `tests/test_kernel_new.py`.
- **PULSE-001 nested-field progress:** nested-field spawn stream milestones append to the active field's physical scratch `PULSE` (contextvars copied into reader threads), and plain-mode `of spawn` prints readable `spawn progress <child>: ...` lines while running (JSON mode keeps `spawn_progress` events). Proof: `tests/test_review_fixes.py`; `tests/test_stream_json.py`.
- **OPENCODE-001..005 opencode v2 integration:** NDJSON `--format json` events parse into `tool <name> [basename]` / `cmd <command>` milestones (step / message.updated / noise skipped) that feed PULSE and spawn progress; per-spawn `OPENCODE_CONFIG_CONTENT` V2 `permissions` gives sensor roles (`explorer` / `adversary` / `verifier`) a read-only allowlist (edit deny + scratch/residual allows; shell deny + `SensorTrust.COMMANDS` allows with exact read-only `git branch` forms; redirects, substitution, chaining, `--output`, destructive flags, webfetch, and websearch denied; `of` removed from sensor shell allowlists for every adapter), and all opencode children deny `subagent` unless `packet.allow_nested`; generated configs carry `_orderfield_trust` so nested children replace inherited per-spawn rules while preserving the operator base; refused or incompatible `OPENCODE_CONFIG_CONTENT` reports `unconfined` (never a false allowlist). Keeps `--standalone --archived --format json` argv. OpenCode 30-day changelog (v2.4.x–v2.6.6) was reviewed; selected items enforced in code: NDJSON `tool`/`cmd` milestones, V2 `permissions` via `OPENCODE_CONFIG_CONTENT` (not V1 `permission` / `bash` / `task`), `subagent` deny unless `allow_nested`, and kept `--standalone --archived --format json` argv. Other upstream entries (cwd, `--auto` metadata, `-p` alias/model default, foreground shell cap, non-interactive env defaults/quiet cancel, immediate first delta, GUI/streaming perf) are context, not kernel claims. Proof: `scripts/of_adapters.py`; `scripts/of/cli/wave.py`; `tests/test_spawn_trust.py`; `tests/test_stream_json.py`; `tests/test_wave_integrity.py`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/context-control/feature-map/claims matrix/`install.sh` at 0.12.2; install payload re-measured in `tests/test_packaging.py`.
- **Proof:** `python3 scripts/run_tests.py`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`.
- Packaging: VERSION 0.12.2; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,847,159 B (measured dest 1,846,959 B, ceiling 1,847,159 B, 67 files, cap 80).

## 0.12.1

The observability cut: `of status` and `of resume` print a `contract` checklist fraction, an `evidence` age line with a dead-man `SILENT` warning, and the soonest in-flight `budget` deadline, all as plain English text and additive JSON keys. No percent bar, no invented data, no daemon or cron, no new verb or schema.

- **Contract checklist fraction:** `contract N/M verified · X in flight · Y unowned` (plus `Z failed` when >0), or `0/0 verified — no binding requirements`. Numerator is `verified_contract`, denominator is active requirements; `in_flight` counts active requirements owned by a flying child. A count of checkpoints, never effort or a percent bar. Proof: `tests/test_kernel_field.py::ActivityReportHonesty` (`test_status_and_resume_show_contract_evidence_budget`, `test_idle_field_does_not_invent_activity`, `test_over_budget_failed_and_soonest_are_named`).
- **Evidence age and SILENT warning:** `evidence last evidence <age> ago · silent past <threshold>` from the freshest spawn/scratch signal across flying children; past the threshold (default 300 s, `--silence-after SECONDS` on `status`/`resume`) it prints `SILENT past <threshold> — quote the last PULSE line or of pulse --watch`. With no signal the line is omitted. Proof: `tests/test_kernel_field.py::ActivityReportHonesty` (`test_silent_evidence_warns_and_silence_after_overrides`, `test_silence_after_refuses_non_positive`); `tests/test_hotpath_cuts.py::HotPathCutTests`.
- **Soonest in-flight budget deadline:** `budget <used> used of <total> · <left> left` or `... · over budget` for the soonest in-flight packet `budget.seconds` against the spawn clock (`soonest <child_id>:` prefix when several fly); omitted when no spawned packet has a budget. A deadline signal, not paid usage, a ledger, or a kill. Proof: `tests/test_kernel_field.py::ActivityReportHonesty` (`test_over_budget_failed_and_soonest_are_named`).
- **Additive JSON and events:** `status --json` and `resume --json` carry top-level `contract` / `evidence` / `budget`; `status --json` adds `requirements.in_flight`; status/resume events share the same facts; `--json`/`OF_JSON=1` parity covered. Proof: `tests/test_kernel_field.py::ActivityReportHonesty` (`test_status_and_resume_show_contract_evidence_budget`, `test_silent_evidence_warns_and_silence_after_overrides`).
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/context-control/feature-map/claims matrix/`install.sh` at 0.12.1; install payload re-measured in `tests/test_packaging.py`.
- **Proof:** `python3 scripts/run_tests.py`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`.
- Packaging: VERSION 0.12.1; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,823,415 B (measured dest 1,823,215 B, ceiling 1,823,415 B, 67 files, cap 80).

## 0.12.0

The handoff cut: an implementer `--verify-cmd` advisory, the resolved field-contract path for native Codex children in recorded worktrees, optional `residual.usage` provenance in `of status --json`, and the harness session-budget → handoff recipe. Same contract line; no new verb, no token budget, no hook or supervisor in the kernel.

- **Implementer verify-cmd note:** `of pack --role implementer` without `--verify-cmd` emits an advisory `implementer_verify_cmd` note (`of: note — …` in plain mode; warning event kind in JSON mode); the packet is still written. A supplied `--verify-cmd` is silent. Proof: `tests/test_kernel_pack.py::ImplementerVerifyCmdNote` (`test_missing_verify_cmd_warns_and_writes_packet`, `test_present_verify_cmd_is_silent`, `test_explorer_without_verify_cmd_is_silent`, `test_json_warning_kind`).
- **Recorded-worktree contract path:** a native Codex child spawned with a recorded `of worktree` gets the resolved field `.orderfield/SLAVE.md` path in its prompt (the field home is granted with `--add-dir`); ordinary pack/handoff prompts stay repo-relative. Proof: `tests/test_spawn_trust.py::CodexRecordedWorktree` (`test_codex_worktree_prompt_points_at_absolute_field_contract_path`); `tests/test_kernel_pack.py::RefLoadHandoff`.
- **`reported_usage` provenance:** `of status --json` copies optional harness-reported `residual.usage` (`tokens?`, `model?`) from live-wave residuals into `reported_usage` rows (`child_id` plus reported fields; omitted when none). Provenance only — not a budget, score, or ledger; missing stays omitted. Proof: `tests/test_kernel_field.py::StatusReportJson` (`test_reported_usage_is_provenance_only`, `test_live_wave_document_matches_helpers`).
- **Harness budget recipe:** [docs/harness-budget-handoff.md](docs/harness-budget-handoff.md) documents the harness hook → `of handoff` / `of resume` cut, CI event routing, Stop/goal circuit breakers, and the boundary: budgets, hooks, and process supervision stay in the harness/repo, not the kernel. Linked from README, `docs/context-control.md`, and `docs/troubleshooting.md`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/architecture/features/roadmap/external-brief/context-control/reference appendix/feature-map/claims matrix/`install.sh` at 0.12.0; install payload re-measured in `tests/test_packaging.py`.
- **Proof:** `python3 scripts/run_tests.py`; `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`.
- Packaging: VERSION 0.12.0; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,810,196 B (measured dest 1,809,996 B, ceiling 1,810,196 B, 67 files, cap 80).

## 0.11.1

The audit closure cuts: #464 read-only baseline covers tracked, untracked, and ignored generated paths; #459 case-folded ownership applies to dedupe and collect matching; #460 dir_fd containment covers leader-key create and WAL synced/blob/hardlink writes. Same contract line; no new regime.

- **#464 read-only dirty baseline in collect:** unchanged tracked, untracked, and ignored generated paths that were already dirty at baseline collect for a read-only explorer; dirty churn on any of them still fails `ScopeWrite` (`rule=ScopeWrite`), and `of new` mid-flight keeps the finisher home with one residual. Proof: `tests/test_kernel_field.py::ReadOnlyExplorerDirtyBaseline` (`test_unchanged_untracked_baseline_collects`, `test_unchanged_ignored_generated_baseline_collects`, `test_untracked_baseline_churn_is_violation_even_read_only`, `test_ignored_generated_baseline_churn_is_violation_even_read_only`); `tests/test_kernel_new.py::NewMidFlightFinisher`.
- **#459 case-folded owns-path enforcement:** `require_owns_paths` dedupes case-folded spellings on case-insensitive hosts (Linux keeps both); `ScopeWrite._within` and collect match owned and pinned-contract paths case-folded on Darwin/Windows while Linux stays case-sensitive. Proof: `tests/test_kernel_pack.py::CaseFoldOwnsPathCollision` (`test_require_owns_paths_dedupes_casefolded_spellings`, `test_collect_scope_write_matching_folds_owned_paths`); `tests/test_reaudit_gaps.py::CaseFoldCollectMatching::test_collect_accepts_casefolded_owned_path`.
- **#460 dir_fd pinned field writes:** POSIX writes under child-writable `.orderfield/` — leader-key create (`create_private_nofollow`), `CURRENT`/`MANIFEST`/`MATERIALIZED` synced writes (`_write_synced`), WAL generation blobs (`_write_generation_blob`), and hardlink reuse — traverse via `dir_fd` + `O_NOFOLLOW` pinned parents so a symlink swap cannot redirect bytes outside; non-`dir_fd` platforms keep the documented check-only fallback. Proof: `tests/test_hotpath_cuts.py::HotPathCutTests` (`test_leader_key_create_pins_dir_fd_across_symlink_swap`, `test_write_synced_pins_dir_fd_across_symlink_swap`, `test_wal_blob_write_pins_dir_fd_across_symlink_swap`, `test_wal_hardlink_pins_dir_fd_across_symlink_swap`); `tests/test_security_run1.py::NoFollowWrites`; `tests/test_properties.py::PathContainmentProperties`.
- **Release lockstep:** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/PUBLISH/architecture/features/roadmap/external-brief/glossary/context-control/performance/invariants/feature-map/claims matrix/`install.sh` at 0.11.1; install payload re-measured in `tests/test_packaging.py`. Tag/release publication stays with the leader.
- **Proof:** `bash scripts/validate-skill.sh`; `python3 scripts/run_tests.py`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/set_version.py --check`.
- Packaging: VERSION 0.11.1; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,805,990 B (measured dest 1,805,790 B, ceiling 1,805,990 B, 67 files, cap 80).

## 0.11.0

The scale 100x cuts: one authenticated WAL snapshot per command, a N=50 scale gate, one-batch child-forge ancestry, a fast in-process CLI test runner, compact `of resume` at 50 children, a verb-split skill appendix, and the #464/#459/#460 correctness fixes. Same contract line. No new regime; `RUNTIME_OWNERSHIP` stays reserved.

- **O(1) reads per command (SCL-001):** one authenticated WAL snapshot (`CURRENT` + manifest + verified bytes) is cached for the invocation and invalidated on write/commit; `newest_mtime` spawns no `git ls-files` subprocess per child; `packed_children`, verdicts, `require_packet_artifact_paths`, and `load_packet` are read once per command; `of doctor` verifies in one pass. At 50 packed children the scale gate is green: `resume` 1.14–1.17 s → 0.087 s median (0.078 s best), `status` 2.18–2.71 s → 0.093 s, `doctor` 0.79–1.01 s → 0.136 s, `pulse` 0.15–0.18 s → 0.063 s (`docs/plans/scale-100x/after.md`). Proof: `tests/test_hotpath_cuts.py::HotPathCutTests`; `tests/test_read_path_total.py::ReadPathTotal`; `tests/test_wal_chain.py`; `tests/test_wal_head.py`; `tests/test_field_wal.py`.
- **N=50 scale gate (SCL-002):** `python3 scripts/bench_of.py --scale-gate --json` packs 50 children in a throwaway git field, measures `resume`, `status`, `doctor`, `pulse`, emits a `scale_gate` JSON object, and exits 1 when a median exceeds 0.20 / 0.20 / 0.25 / 0.20 s; `--quick` keeps 50 packs with 2 runs. Documented in `docs/performance.md`. Proof: `tests/test_bench_scale.py::ScaleGateContractTests`; `python3 scripts/bench_of.py --scale-gate --json` (exit 0).
- **One child-forge ancestry batch (SCL-003):** process ancestry is resolved in one cached batch (`ps` / `/proc`) per invocation; `spawned_child_id` runs at most once per command and the guard keeps `OF_CHILD` / `OF_HANDOFF_CHILD` / ancestor / registry / session refusals, plus git's own config scope resolution (`GIT_CONFIG_GLOBAL` / `GIT_CONFIG_SYSTEM` / `includeIf` / symlinks). Mutating verbs on a small field: `init` 0.186 s → 0.092 s, `spec --add` 0.186 s → 0.082 s, `pack` 0.264 s → 0.085 s, `patch` 0.183 s → 0.079 s, `collect` 0.272 s → 0.086 s, `integrate` 0.203 s → 0.093 s, `close --checklist` 0.214 s → 0.069 s, `close` 0.278 s → 0.070 s (all ≤ 0.12 s). Proof: `tests/test_kernel_cli.py::ChildForgeBatchAndCache`; `tests/test_security_run1.py::ScopeWriteConfigSemantics`.
- **Fast in-process test runner (SCL-004):** `scripts/run_tests.py` runs safe CLI tests in-process with isolated cwd/env/stdout/stderr and keeps real subprocesses for signals, locks, argv0, timeouts, and quickstart; granular class/test scheduling and worker GC tuning bring the full suite from 266.9 s baseline to ≤ 60 s while `--fast` stays green. Proof: `tests/test_fast_runner.py`; `python3 scripts/run_tests.py`.
- **Compact resume at scale (SCL-005):** at more than 10 children in flight, default `of resume` text prints a summary plus action rows (2,613 B at 50 children vs 20,651 B baseline, ≤ 4 KB); `next` / `speak` stay; `--json` keeps the full detail. Proof: `tests/test_hotpath_cuts.py::HotPathCutTests.test_resume_compact_text_is_bounded_with_action_rows` and `test_resume_text_is_compact_at_scale_and_json_keeps_detail`.
- **Verb-split skill appendix (SCL-006):** `references/skill-appendix.md` is a 1,028 B router index plus `references/verbs/{resume,pack,spawn,collect,close,reference}.md`; each verb reads index + one file ≤ 30 KB (max 28,711 B close vs 117,666 B single file); `SkillSurface.verb_errors` enforces routes and budget; `SKILL.md` stays 18,948 B under the 19,000 B target / 20,000 B cap; `LivingMap` / `SkillArtifactProve` scan the combined surface through `SkillSurface.APPENDIX_PAGES`; claims honesty scans the index and every verb file. Proof: `tests/test_skill_half_life.py`; `tests/test_claims_honesty.py`; `python3 scripts/skill_surface.py`; `python3 scripts/living_map.py`.
- **Dirty-baseline read-only and mid-flight `of new` (SCL-007, #464):** `collect` accepts a read-only explorer residual when the worktree was already dirty at baseline and those paths did not change (dirty churn still fails `rule=ScopeWrite`); `of new` mid-flight keeps the finisher's home and writes one residual, with no `no ORDER` wrapper output. Proof: `tests/test_kernel_field.py::ReadOnlyExplorerDirtyBaseline`; `tests/test_kernel_new.py::NewMidFlightFinisher`.
- **Case-folded owns-path collision (SCL-008, #459):** `case_insensitive_host` folds `owns_paths_overlap` on Darwin/Windows so `Src/a.py` and `src/a.py` collide fail-closed on pack; Linux keeps the lexical comparison. Proof: `tests/test_kernel_pack.py::CaseFoldOwnsPathCollision`; `tests/test_properties.py::OwnsPathProperties`.
- **dir_fd containment boundary (SCL-009, #460):** `write_field_bytes`, `append_field_text`, and `dump_bytes` under `.orderfield/` traverse with `dir_fd` + `O_NOFOLLOW` and do temp+rename inside the pinned parent directory on POSIX; a symlink swap cannot redirect bytes outside. Non-`dir_fd` platforms keep the documented check-only fallback. Proof: `tests/test_hotpath_cuts.py::HotPathCutTests.test_write_field_bytes_pins_dir_fd_across_symlink_swap`; `tests/test_security_run1.py::NoFollowWrites`; `tests/test_properties.py::PathContainmentProperties`.
- **Stale plan baseline at `of new` (SCL-010):** a previous field's `plan-baseline.json` no longer invent-holds a new sibling field with new `docs/plans`; the new field gets its own baseline. Proof: `tests/test_kernel_new.py::NewFieldPlanBaseline`.
- **Release lockstep (SCL-011):** VERSION/CHANGELOG/README/SKILL/`of/SKILL.md`/PUBLISH/architecture/features/roadmap/claims matrix at 0.11.0; before/after evidence in `docs/plans/scale-100x/after.md`; install payload measured at 1,801,544 B / 67 files (`tests/test_packaging.py`, 200 B headroom). Tag/release publication stays with the leader.
- **Proof:** `python3 scripts/run_tests.py` (full suite green, ≤ 60 s); `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/check_agent_lessons.py`; `python3 scripts/check_dead_defs.py`; `python3 scripts/check_unused_imports.py`; `python3 scripts/bench_of.py --scale-gate --json`.
- Packaging: VERSION 0.11.0; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,801,744 B (measured dest 1,801,544 B, ceiling 1,801,744 B, 67 files, cap 80).

## 0.10.0

The 100x quality cuts: local-first doctor, repo-walk-free pulse with bounded wait, lifecycle CLI help, live spawn progress events, opt-in notification hook, incremental WAL blob reuse, a curated fast test tier, closed-field archive hints, a stdlib bench harness, and a read-only HTML dashboard. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved.

- **Doctor is local-first (CUT-001):** `of doctor` skips repo metrics, `gh`, and network calls by default; `--online` adds the repo revert/rewrite/PR block. The local path finishes in under 0.5s on this repo. Proof: `tests/test_hotpath_cuts.py::DoctorLocalOnly`.
- **Pulse does not walk the repo (CUT-002):** child verdicts use spawn metadata and scratch only; no `repo_newest_mtime` / `git ls-files` scan and no shared-repo product line in output. Proof: `tests/test_hotpath_cuts.py::PulseNoRepoWalk`.
- **Bounded pulse wait (CUT-003):** `of pulse --wait [--timeout N]` polls until no children are in flight or the timeout expires; exit 0 on idle/settled, exit 2 on timeout while in flight; not a daemon. Proof: `tests/test_hotpath_cuts.py::PulseWaitBounded`.
- **Live spawn progress events (CUT-004):** `of spawn` emits `spawn_progress` JSON events on stderr under `--json` / `OF_JSON=1` during wait (bounded, redacted milestones), before the existing final events. Proof: `tests/test_notify_cuts.py::SpawnProgressJson`.
- **Opt-in notification hook (CUT-005):** `OF_NOTIFY_CMD` receives one bounded, redacted JSON event on stdin after spawn settle, successful collect, and successful close; `shlex.split` without a shell, 5s timeout, best-effort warning on failure, never runs under `OF_CHILD` / `OF_HANDOFF_CHILD`, secrets redacted. Proof: `tests/test_notify_cuts.py::NotifyDirect` / `NotifyIntegration`.
- **WAL reuses unchanged parent blobs (CUT-006):** a generation hardlinks an unchanged parent blob with `os.link` only after verifying a regular non-symlink file and matching parent manifest digest; otherwise it falls back to write + fsync. Causal chain, HMAC, recovery, materialize, and prune are unchanged. Measured with `scripts/bench_of.py`: baseline mean 19.3 KB written/commit (0 linked) -> after mean 4.2 KB written/commit (15.0 KB reused, 44 linked file entries over 7 commits); steady checkpoint 426 B written / 26.9 KB reused. Proof: `tests/test_wal_incremental.py::WalIncremental`.
- **Lifecycle CLI help and fix-argv errors (CUT-007):** `of --help` groups verbs by lifecycle (start/plan, run/wave, close/verify, admin); an unknown verb suggests the closest verb and `next: of <verb> --help`; rejections keep an actionable next. Proof: `tests/test_hotpath_cuts.py::CliLifecycleHelp`.
- **Fast smoke test tier (CUT-008):** `scripts/run_tests.py --fast` runs the curated 8-module tier (55 tests, ~3.1s); default/full, `--shard`, `--jobs`, `--top`, and module filters are unchanged. Proof: `tests/test_tools_cuts.py::FastTierTests`.
- **Closed unarchived field hint (CUT-009):** `of doctor` and `of fields` report closed fields still under `fields/` with `next: of gc --archive-field <id>`; informational only, no delete or move. Proof: `tests/test_hotpath_cuts.py::ClosedFieldArchiveHint`.
- **Benchmark harness (CUT-011):** `scripts/bench_of.py` measures doctor / pulse / resume `--json` / `--help`, WAL bytes per commit, and optional `--with-repo` / `--with-fast-tier`; stdlib only, outside the kernel. Proof: `tests/test_tools_cuts.py::BenchOfTests`.
- **Read-only HTML dashboard (CUT-012):** `scripts/of_dashboard.py` renders one self-contained HTML file from `of fields --json` + `of status --json` (`--root`, `--out`, `--of`), inline CSS, no JavaScript, `html.escape` on every value; outside the kernel. Proof: `tests/test_tools_cuts.py::DashboardTests`.
- **Tests follow the new defaults (CUT-013):** existing pulse / doctor tests updated for repo-free pulse and `doctor --online` (`PulseActivity`, `DoctorRepoBlock`). Proof: `tests/test_kernel_field.py::PulseActivity`; `tests/test_repo_metrics.py::DoctorRepoBlock`.
- **Proof:** `python3 -m unittest tests.test_hotpath_cuts tests.test_notify_cuts tests.test_tools_cuts tests.test_wal_incremental`; `python3 scripts/run_tests.py --fast` (55 tests, ~3.1s); `bash scripts/validate-skill.sh`; `python3 docs/audit/check-claims.py`; `python3 scripts/check_packaging_bump.py`; `python3 scripts/bench_of.py --quick --json`.
- Packaging: VERSION 0.10.0; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,761,049 B (measured dest 1,760,849 B, 61 files, cap 80).

## 0.9.23
- **Proof:** `AgentBandCli`; `AdapterDetectCli` session cases; full `scripts/run_tests.py` (1,892 tests, 85 modules); `scripts/validate-skill.sh`.

- **The agent-band answer sets the spawn cap.** `1-4` writes `caps.max_children` 4, `5-10` writes 10, `10-50` writes 50. A later `of patch --agent-band` with the same band repairs a field whose cap is still 4. Host RAM only suggests. Pack still refuses above `max_children`. The band does not launch the children.
  **Proof:** `AgentBandCli`.

- **Same harness is this process.** `of detect` prints `session:` from the nearest parent adapter binary, or from `OPENCODE_SESSION_ID` / `CLAUDECODE` when the walk finds none. Two identity vars, or no match, print `session: unknown`. `default:` follows `session:` only when that binary is on PATH. `ORDER.origin` stays provenance. The skill ask names `session:`. It does not copy a claude example, and it does not apply haiku/opus unless `session:` is claude.
  **Proof:** `AdapterDetectCli` session cases.

## 0.9.22
- **Proof:** `python3 scripts/of.py eval --strict --kernel` (62 evals, 416 manifest tests); `scripts/check_dead_defs.py`; `scripts/check_unused_imports.py`; full `scripts/run_tests.py`.


Entropy patch. This cut removes derived state and the import cycle; it does
not change the wire contract.

- **`state.json` has no derived counters.** `children_spawned` and
  `path_index` are gone. The wave cap counts packet files, and prior-wave
  ownership scans packet files at pack time. Removal needs no manual step:
  `load_state` drops both keys from older fields.
  **Proof:** `test_kernel_pack.PackCapsAndBlock`,
  `test_kernel_pack.StalePackets`, `test_field_wal`.
- **One import graph.** `wal.py` no longer imports `field.py`; `field.py`
  imports only L0/L1 helpers and no longer imports `learn`, `retain` or
  `doctor`. New L0 modules:
  `fs`, `home`, `schema`, `events`, `errors`, `timeutil`, `jsonutil`,
  `spawn_registry`; `roster` owns sibling-field presentation and binding.
  Top-level cycles: 6 → 0. Local imports: 287 → 190.
  **Proof:** `python3 scripts/of.py eval --strict --kernel` (62 evals,
  416 manifest tests); import graph check in the PR body.
- **`of/__init__.py` is lazy.** The 201-line, 169-name barrel is a 58-line
  lazy facade. `import of.Name` imports the owning module on first use; the
  eager import path is gone.
  **Proof:** `tests/test_kernel_field`, `tests/test_kernel_spec`,
  `tests/test_properties`.
- **One base field view.** `FieldView` builds the 21 shared status/handoff
  keys once; both projections add only their own keys. `HandoffReport.next_row`
  is gone.
  **Proof:** `test_kernel_field.StatusReportJson`,
  `test_kernel_field.CheckpointHandoffStayOnRun`.
- **One citation resolver.** `CloseProof.cite_file` and `ReviewWitness._sha`
  use `of.citation.resolve/digest`; symlink and containment behavior stays
  one implementation.
  **Proof:** `test_review_witness`, `test_kernel_spec.CloseChecklistProof`.

## 0.9.21

Nine-cut release. This cut removes duplicated execution and duplicated
history. It does not change the contract.

- **`of eval --kernel` resolves, it does not re-run.** The 117 manifest names
  (416 tests) load through `unittest.TestLoader`; the split modules already run
  the behavior. The 61 recovery fixtures run with `--jobs` (default CPU count)
  and a per-step timeout. Local `of eval --strict --kernel`: 754 s → 10 s,
  62 passed, 0 failed. CI runs the eval on one leg per OS.
  **Proof:** `tests/test_kernel_cli.OfEvalRecovery` (manifest + `--jobs`
  equivalence), `of eval --strict --kernel`.
- **The published release gate uses the parallel runner.** `PUBLISH.md` and
  `evals/README.md` call `scripts/run_tests.py` (6.15 min) instead of serial
  discovery (58.8 min). Same 1,888 tests.
  **Proof:** `python3 scripts/run_tests.py --top 20`, full suite green.
- **Release history is archived, not deleted.** 0.9.0 and earlier CHANGELOG sections
  moved to `docs/CHANGELOG-archive.md`; roadmap lines before 0.9.21 moved to
  `docs/roadmap-history.md`. Working docs keep the current line, deferred work,
  and the Grok contrast.
  **Proof:** `validate-skill.sh`, `tests/test_packaging.VersionSync`,
  `tests/test_gb_protocol`.
- **`of doctor` repo metrics are concurrent and cached by HEAD.** Cold 5.74 s
  → 3.25 s; warm 0.82 s. The cache is advisory and expires in 1 h.
  **Proof:** `tests/test_repo_metrics.RepoCache`, two `of doctor` runs with
  identical output.
- **One version stamp.** `scripts/set_version.py` updates the current public
  surfaces; `tests/test_version_stamp.py` proves idempotence and that history
  is untouched.
- **Shared test fixtures.** `tests/_fixtures.py` owns `packet_path`,
  `bound_residual`, `write_bound_residual`, the Draft 2020-12 validator, and
  the Codex strict-schema oracle. Exact copies removed from the split modules.
  **Proof:** full suite.
- **God-function cuts.** `cmd_pack` 377 → 189 lines; `_cmd_spec_locked`
  456 → 377; `cmd_spawn` 537 → 473 with a preflight helper. Reductions are
  behavior-preserving; the remaining spawn launch block stays one state
  machine.
  **Proof:** pack/spawn/spec suites.
- **Opt-in link install.** `install.sh --link` symlinks harness copies to the
  generic copy; the default stays copy for loaders that do not follow symlinks.
  **Proof:** `tests/test_packaging.InstallScript.test_link_mode...`.
- **Local `.orderfield` GC is an operator step.** The audit's ninth item ran
  `of gc` on the ignored local state; it refused `wal-broken` (ORDER rev 14,
  missing `wal/`), so no field was forced. This is not a tracked release
  artifact; the operator decides.
- **Proof:** `of eval --strict --kernel` (62 passed), full
  `scripts/run_tests.py` (1,888 tests), `docs/audit/check-claims.py` (184 claims),
  and `scripts/validate-skill.sh` are green at 0.9.21.

PackagingBump 0.9.21.

## 0.9.20

This cut is an executable-invariant audit. It lands one proven algorithmic
win and the properties the example suite could not state.

- **Redaction closure (3 real leaks fixed).** `Authorization: Basic <base64>`,
  `AWS_SECRET_ACCESS_KEY=…`, and passwords in connection URLs
  (`mysql://root:hunter2@localhost`) survived `redact_text`/`argv_preview`.
  The rules now cover Basic/Digest/NTLM, provider secret assignments, and URL
  userinfo, and stay idempotent. Pinned in `tests/test_redaction.py` and the
  generated property cases.
- **`_apply_hunks` is O(lines log hunks).** Equal hunk boundaries fold into a
  prefix sum and each surviving line locates its shift with `bisect_left`.
  A differential property (`tests/test_properties.py`) proves the rewritten
  count, added count, and mapped origins identical to the old scan; the local
  90-day `rewrite_rate` drops 0.79 s → 0.54 s.
- **One bounded-message owner, not two.** `of.cli.wave._bounded_message` was a
  byte-identical copy of `of.field.bounded_warning_message`; wave now imports the
  owner and its test calls the same function. The install cap ratchets down by
  the measured 509 bytes.
- **Two timing tests are deterministic.** `QuotaExhaustedHold` used a Python
  stub under a 1 s budget; on a loaded runner the interpreter start raced the
  timeout and the test saw plain `timeout`, not `quota_exhausted`. A shell stub
  plus a 3 s budget passes 10/10 under 10-way parallel load.
  `test_timeout_kills_the_whole_process_group` now uses a 5 s packet budget so
  shell startup cannot race the pidfile write (6/6 under parallel load).
- **`test_review_fixes` isolates the spawn registry.** It now sets
  `OF_SPAWN_REGISTRY` inside the test field. The real `~/.cache` registry is
  shared by parallel test processes; a stale pid for the same `child_id`
  could make `--force-spawn` refuse at random. 10/10 under 10-way parallel
  load.
- **`tests/test_properties.py`** states the laws the example suite cannot:
  redaction closure, argv secret closure, owns-path algebra, the phase machine
  (exhaustive), the close checklist conjunction (exhaustive), child-forge
  refusal over every mutating verb, path containment, WAL chain causality,
  append-only head bytes, and one-bit tamper refusal.
- **`docs/audit/invariants.md`** indexes 20 laws with their proof, test, or
  protocol status, the 3 fixed counterexamples, and 2 open ones (case-folded
  path collisions; the check/write TOCTOU under `.orderfield/`). No 50% code
  deletion is claimed: there are no dead definitions, no duplicate bodies, and
  every script is referenced; the safe inventory is evidence artifacts.
- **Proof:** `python3 -m unittest tests.test_properties tests.test_redaction
  tests.test_repo_metrics -v`; `OF_FUZZ_SEED=7,13,42,99 OF_FUZZ_STEPS=120`
  on `tests.test_field_model.FieldModelFuzz`; the full runner (1,880 tests,
  84 modules, green). The formerly flaky quota timeout now passes 10/10 under
  10-way parallel load; the process-group test passes 6/6 under parallel load.
- Packaging: VERSION `0.9.20`; `SKILL.md` + `of/SKILL.md`; `install.sh`
  (`DEFAULT_VERSION="0.9.20"`); `README.md`; `docs/architecture.md`;
  `docs/features/adapters/README.md`; `docs/features/kernel/README.md`;
  `docs/roadmap.md`; `docs/audit/claims-matrix.md`; `docs/audit/invariants.md`.

## 0.9.19

The last three open findings from the arkgate dogfood (#455 F2/F4/F8), each reproduced with a live probe first.

- **F2 — the mid-flight stale note lied; signal deaths are now named.** Probed: `of patch --notes` mid-flight was allowed (notes live outside `order_bind_digest`, so nothing stales — by design) but still printed "this bumps ORDER.rev and stales 1 packet(s)"; a bind-changing patch (`--done-when`) mid-flight was refused (`patch_rev_stale_flying`) — the refusal works. The note now counts only packets the patch actually stales (`PacketRevStale.would_stale`, identity comparison), so a notes patch prints no stale note. And a child that dies by signal (negative returncode or 128+n, e.g. the reported exit 143) is annotated honestly: `meta.signal` + a speak line saying the kernel never signals children and the launching terminal/session likely killed it, with the re-run continuation. The kernel still has no SIGTERM path to children.
- **F4 — harness skill sync no longer looks like a child write.** ScopeWrite snapshots skip the host/agent skill homes inside the repo (`.agents/skills/`, `.claude/skills/`, `.codex/skills/`, `.cursor/skills/`, `.gemini/skills/`, `.gemini/config/skills/`, `.grok/skills/`, `.qwen/skills/`, `.opencode/skills/`, `.orca/skills/`): the skills CLI rewrites them during a child's window and randomly INVALIDed healthy children. Product paths still gate normally; `--revert-out-of-scope` stays for real noise.
- **F8 — externally pruned worktrees are escapable.** `of worktree list` marks a record whose path is gone `stale (path gone; remove --prune-record)`; `of worktree remove --child-id <id>` names the flag when the path is gone, and `--prune-record` drops only the ledger record (never files).
- **Proof:** probes (`patch --notes` mid-flight allowed + 0-stale note; `--done-when` mid-flight refused); `tests/test_kernel_field.py` (`Dogfood455LoopFixes`: would-stale count, signal annotation via a self-SIGTERM child, harness-sync snapshot filter; `WorktreeHelper.test_externally_pruned_worktree_record_needs_prune_record`); full `scripts/run_tests.py`; `docs/audit/check-claims.py`; `scripts/validate-skill.sh`.

## 0.9.18

Dogfood #455 loop fixes, verified against the live arkgate field home (archived `ord_9786285d`, WAL generation rev 20) and its kernel-verify receipts. Three defects reproduced deterministically, then fixed.

- **F1 — the close checklist now carries the review witness (#455).** Reproduced: `of close --checklist` printed `ok:true`, `next: of close`, while `of close` refused with `review-undecided: ... stale` (exit 3) and the contrast next still said "done belongs to the slice; closed belongs to the SPEC (of close)" — a loop with no legal continuation. Now the checklist's `ok` includes `ReviewWitness.undecided`, the stale children are named in `next` with the legal path (re-run each packet — it continues its session — then collect, then close), and the stale case keeps the `review-undecided` exit contract in the checklist too. Verified on the real field: `ok:false`, next names `adversary_9c506f verifier_286cc5`, exit 3. A stale witness is now refreshed only by a NEW spawn attempt whose launch snapshot proves the bytes moved (`_new_attempt` + `_rec_stale`); bare recollect/stamp still keeps it (anti-laundering, existing gate green).
- **F3 — verify commands compose with the shell (#455).** Reproduced from the receipt: `kernel-verify-4.receipt.json` recorded `exit:1` with output `find: |: unknown primary or operator` — `--verify-cmd` was shlex-split with no shell, so `|` reached `find` as a literal argument. `KernelVerify.wants_shell` now scans unquoted shell grammar (pipes, lists, redirects, substitutions; quoted `-c '…'` code stays data) and composed commands run through `/bin/sh -c` with `argv0=/bin/sh` attested and `shell: true` recorded; plain commands keep the hardened direct-argv path (#424 shim protection intact).
- **F7 — root-stub migrate hint names only real fields (#455).** Reproduced shape from the field: `fields/ord_09f0e43f/` with no `ORDER.json` made the hint name an id `of migrate --field` refuses. `RootStub.migrate_hint` now skips partial homes (no ORDER) and prefers an open field.
- **Proof:** real-field replay (`/tmp` copy of WAL gen 126, rev 20): checklist `ok:false` + next names the stale children + exit 3 matching `of close`; `tests/test_review_witness.py` (checklist next + new-attempt refresh), `tests/test_kernel_verify_argv0.py` (composed command via attested `/bin/sh`, plain stays direct), `tests/test_kernel_fields.py` (partial home skipped), `docs/audit/check-claims.py`, `scripts/validate-skill.sh`, full `scripts/run_tests.py`. F2 remains open (kernel has no SIGTERM path; field artifacts requested) and is now escapable via the 0.9.17 session resume on the stale review packets.

## 0.9.17

Timeout keeps the session. Live probes against the installed CLIs (claude 2.1.332, codex 0.172.0, cursor 2026.11.22, grok 1.0.94, opencode 2.4.2) found every headless stream carrying a session id from its first events, so a `budget.seconds` expiry no longer discards the child's work.

- **Timeout harvest.** On expiry the runner scans the captured stdout for the child's session id (`session_id` claude/cursor, `sessionID` opencode, `sessionId` grok, `thread_id` codex — one probe each, tiny prompt) and stamps `session_id` + `session_adapter` into the spawn record (`waves/<n>/spawns/<child>.json`) when the residual did not land. The kill itself is unchanged (SIGKILL group, honest `outcome=timeout`); what changes is that nothing mints a session the kernel then throws away.
- **Resume wiring.** `AdapterResume.argv_flags` now emits documented resume tokens for codex (`exec resume <id>` spliced after `exec` — subcommand shape per its help), grok/qwen (`--resume`), agy (`--conversation`), opencode (`--session`, probe-verified headless continuation); claude/cursor keep their existing `--resume`. Sources in order: `residual.session_id`, then the prior spawn record of the same child when the SAME adapter minted it (the timeout harvest). Cross-adapter mint refuses; fake ids (`-1`/`0`) refuse; never `--continue`. orca/generic stay omitted.
- **Ceiling stays.** This is continuation, not ceiling removal: a hung child still cannot block the wave forever. `timeout_fail_message` names the continuation path ("re-running the same packet continues that session instead of starting over").
- **Dead-surface deletion (minimization pass).** `SensorTrust.SUPPORTED` and `AdapterResume.require` had zero runtime callers (AST sweep + caller grep; the `eval_setup_recovery_*` "zero-use" shapes are dynamic dispatch and stay). Removed with the three tests that exercised only the dead helper (`test_require_dies_on_cold_residual`, `test_require_error_names_session_id`, `test_require_returns_real_id` — removal logged here); the gate behaviors they guarded (cold residual refuses / never invent) stay proven by the `argv_flags` tests. Install cap ratcheted down (1,723,042 → 1,722,653B measured). Considered and rejected: dropping the `~/.opencode/skills` v1 dest (functional for v1 users — not verified dead), cutting claims-gated docs (claims-matrix/appendix are the honesty gates, not slop), structural splits of `field.py`/`pack.py`/`regime.py` (`NoGodSplitFiles` deferral needs a product decision).
- **Dogfood review (#450, #455).** F6 fixed: `plan_fidelity` no longer treats the post-pin Large-init SourcesList (`docs/plans/<owner>/sources.md`, #391 design) as invented drift — exempt by basename, real plan MDs stay guarded (`test_sources_list_after_pin_is_not_invent`). F5 (worktree model pin → free fall) addressed by 0.9.16 (`-m` passthrough + `OPENCODE_DISABLE_FREE_MODELS=1`; no dotfile copying needed). F7 (root-stub hint names a refused id) was fixed in v0.8.31 (`RootStub.migrate_hint` names a live home) — a 0.9.15 copy reproducing it is a stale install (`of doctor` skew check). F2 (patch mid-flight) is refused since v0.8.20 (`PacketRevStale.refuse_patch`, unconditional in `of patch`) and no kernel path sends SIGTERM to children — open pending the field's spawn metas + exact patch argv. F1/F3/F4/F8 stay open with named next: close-convergence repro from the field home, verify-receipt race in fresh worktrees, harness auto-sync untracked surfaces in ScopeWrite, `worktree remove --prune-record`. #450 (E2E live-roster dependency) was already fixed in v0.9.14 (`a62068b`, `OF_FIELD` pin) — closed with evidence.
- **Proof:** live probes (opencode `run --session <id>` continuation exit 0; stream event shapes captured per adapter); `tests/test_adapter_resume.py` (17 tests: per-adapter shapes, prior-record rules, E2E `test_timeout_session_is_kept_and_respawn_resumes` — 5s budget kill → meta stamped → dry-run re-spawn emits `--resume`); `scripts/check_dead_defs.py` + `scripts/check_unused_imports.py`; `docs/audit/check-claims.py` (182 claims, 97.5); `scripts/validate-skill.sh`; full `scripts/run_tests.py`.

## 0.9.16

OpenCode 2 native support. Live probes against `opencode` 2.4.2 found the headless default silently serving the free endpoint (it trains on request data), a v1-era permission env that v2 ignores, and no model discovery. opencode children now default to the user's subscription models and never silently to free.

- **Children never silently train.** Spawn runs `opencode run --standalone --archived`: a fresh server per child so child env and config apply per spawn (the background service bakes both at start), archived so one-shot children stay out of session lists, plus `OPENCODE_DISABLE_FREE_MODELS=1` by default — a free endpoint cannot serve a child; without a configured model the child fails loudly (billing/config error recorded as `MISSING`), never a quiet training fallback. `OF_SPAWN_FREE_MODELS=1` opts in. Probe evidence: service mode ignores the env; standalone honors it; `run` also ignores env/file `permissions` and `policies`, so sensor packs on opencode now record `unconfined` with a WARN and the dead v1 `OPENCODE_PERMISSION` env injection is deleted.
- **Consented named `--model` passthrough.** `AdapterHints.MODEL_FLAG_ADAPTERS` adds opencode (named only, tier-only no-op, flag before the positional prompt); `of doctor` lists it on pass. `of models --adapter opencode` discovers via `opencode models` (headerless `provider/model` rows, 90 live ids, no invented default marker). The `/of` skill flow proposes **subscription ids (`opencode-go/*`)**, never the free `opencode/*` rows; one field consent pins every child (`of patch --model-hints field --model opencode-go/glm-5.3-flash`).
- **CLI audit across all adapters (latest installed versions: claude 2.1.332, codex 0.172.0, cursor 2026.11.22, grok 1.0.94, agy 1.5.19, qwen 0.27.0, orca 1.4.281, opencode 2.4.2).** Zero broken emitted flags. Seven stale claims fixed: resume-by-id now exists upstream on codex (`exec resume`), grok (`-r`), agy (`--conversation`), qwen (`-r`), opencode (`--session`) — `AdapterResume.OMIT` reasons name them and stay unwired; grok now documents `--allow/--deny/--permission-mode` and `--json-schema` (`SensorTrust.NEXT` / `OutputSchema.OMIT` say so); agy/qwen document `stream-json` (kernel keeps their JSON blobs pending a probe).
- **Proof:** probes against opencode 2.4.2 (free-fall 400 privacy error → disable-free loud error; `-m opencode-go/glm-5.3-flash` accepted headless; standalone honors config model); `python3 scripts/of.py models --adapter opencode --json` (90 ids); `tests/test_adapter_hints.py` + `tests/test_spawn_trust.py` + `tests/test_model_discovery.py`; `docs/audit/check-claims.py` (181 claims, 97.5); `scripts/check_agent_lessons.py`; `scripts/validate-skill.sh`; full `scripts/run_tests.py`.

## 0.9.15

Output diet and a faster loop. `of resume` / `of doctor` print less by default (open-fields-only roster, collapsed all-match installs), doctor/models-only imports leave the eager startup path, and the CI test matrix runs size-balanced shards.

- **Roster/doctor output diet.** `of resume` with an unmatched multi-field home prints open fields only — closed fields stay counted in the header, `of fields` still names every home; with no open field the printed `next` is `of new` (no false `PICK`). `SkillVersionSkew.report` collapses all-match installs to one `N/N ok` line; skewed installs keep per-dest rows. A 12-closed-field `of resume` goes 2.1 KB → 0.3 KB; `of doctor` 5.3 KB → 3.6 KB; `AGENTS.md` docs index 7.5 KB → 5.1 KB. Closed-field historical pack rows keep their per-field contract (eval `doctor-closed-historical`; `of gc`/retain is the designed cure for that roster).
- **Startup: doctor/models-only imports leave the eager path.** `repo_metrics` (asyncio) + `model_catalog` load inside `cmd_doctor`; `model_discovery` + `model_enrich` load in the `models` command handler; `AgentBand` loads in the three commands that print it. Warm `of resume` 160 ms → ~55 ms; the resume import chain no longer touches asyncio. `scripts/run_tests.py` drops `PYTHONDONTWRITEBYTECODE` so the ~269 per-test CLI subprocesses reuse compiled bytecode (CI had none — every subprocess recompiled the kernel).
- **CI: size-balanced shards.** `run_tests.py --shard I/N` greedy-balances the 83 modules by bytes (0.71 MB per shard); the `test` job matrix runs 3 shards per os/py, recovery evals run once per os/py (`matrix.shard == '1/3'`), job timeout 45 → 20 min, and `concurrency` cancels superseded head-of-branch runs. Required checks keep the `BranchProtectionJobs` contract: same job names, ubuntu/macos, Python 3.11/3.13.
- **Proof:** full `scripts/run_tests.py` suite (1,845 tests, wall 546.1 s → 332.2 s on the audit machine); blind A/B main-vs-branch (same battery, shuffled labels: 1-field `resume` byte-identical, roster 440 → 299 B, `resume` warm 66 → 40 ms); `docs/audit/check-claims.py` (180 claims, 97.5); `scripts/check_agent_lessons.py`; `scripts/validate-skill.sh`; install-cap re-measured (1,716,643, ceiling +200).

- **CLI registration is data, not ceremony.** The six `_register_*` functions in `of/cli/__init__.py` (~1,060 lines of `add_argument` wrapping) are one ordered `_COMMANDS` table; nested subparsers (`wave`, `worktree`) keep small dedicated builders. Parser tree verified byte-identical (40 command groups, 185 actions, order/dests/help included); `tests.test_kernel_cli` green. 1,316 → 857 lines.
- **Duplicated patterns collapsed in `spawn`/`pack`/`spec`.** One `speak_warning()` helper replaces ten copies of the speak-line advisory block; one `accept_merged()` closure replaces the two merge-validate-dump blocks in `cmd_spawn`; `_cmd_spec_locked`'s byte-identical `--verified`/`--verified-internal` loops and status-only-differing `--failed`/`--supersede` loops are single loops. Behavior preserved; 340 covering tests green.
- **SCOPE-GODSPLIT continues: redaction and migrations leave `of.field`.** `of/redact.py` (secret/approval regexes, `redact_text`, `ArgvRedact` — zero field dependencies) and `of/migrations.py` (catalog, planning, application — imports field helpers; field never imports it). The two read-path cleaners `load_order`/`load_wave_report` call (`strip_retired_runtime_keys`, `migrate_wave_report_artifact`) stay in `field.py`; migrations imports them. `of.field` re-exports the redaction surface; `ops.py`/`pack.py` import migrations directly. `field.py`: 5,561 → 4,820 lines. Locks and schema extraction rejected: `field_lock` needs `die`/kernel-root checks, so the import cycle outweighs the structure.
- **Latent `ChildForge` NameError fixed (found by an AST undefined-name sweep, not by tests).** `of/cli/wave.py` called `set_field_home()` (nested-grant committed-state read) without ever importing it — unreachable-by-tests path that would NameError at runtime. Imported from `of.field` alongside its call sites' existing imports.
- **Hygiene.** `check_dead_defs.py` wired into the static-hygiene CI job (ran by hand only before); stale root `arquitectura-audit-report.{html,json,md}` deleted (superseded by field `ord_e77867cf`). Install-size measurement re-based after the cuts (`tests/test_packaging.py`, ceiling = measured + 200).
- **Proof:** parser-tree diff (pre/post byte-identical), `scripts/check_dead_defs.py`, `scripts/check_unused_imports.py`, `docs/audit/check-claims.py` (180 claims, 97.5), `scripts/validate-skill.sh`, `scripts/check_agent_lessons.py`, full `scripts/run_tests.py` suite.

## 0.9.14

Wave-memory cite advisory and a stale-roster E2E fix. A learning with no evidence cite is problem-only memory: it now prints an advisory note at save and stays stored. The real-repo E2E no longer assumes a one-closed-field roster.

- **Learning cite advisory.** `LearningLint.cite_note` / `advise_cite` in `save_learning()` print a `learning_no_cite` advisory note (stderr, or the `learning_no_cite` warning event under `--json`) when the text names no path, test, fixture, or sha. Still stored, never a refuse; `learning.lines` stays the only hard dump bound. Cherry: the DeepMind SIM paper — a lesson without evidence is the bug list without what was tried. Design: [docs/design/wave-memory.md](docs/design/wave-memory.md).
- **E2E roster pin (#450).** `FirstPrinciplesUpgradesE2E.test_0_real_repo_closed_field_reconciled_across_all_commands` pins `OF_FIELD=ord_0ba66127` for the real-ROOT target and splits the doctor assertions: the synthetic home keeps the `active` line, the live ROOT asserts `active        -  closed` plus the historical pack rows. The live roster outgrew the one-closed-field assumption; the kernel was already right.
- **Proof:** `tests/test_learn_provenance.py` (`LearningCiteAdvisory`), `tests/test_first_principles_upgrades.py`, `tests/test_packaging.py`, `scripts/validate-skill.sh`, `docs/audit/check-claims.py`.
- Packaging: VERSION `0.9.14`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.14"`); `docs/events.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`; `evals/fixtures/skill-half-life.md`.

## 0.9.13

Re-audit hardening and W7b migration coherence. Pre-0.9.12 fields with landed residuals and integrated wave reports stay readable before `of migrate` and migrate cleanly without hash drift. Five residual WAL/lock/child-forge/retention gaps are closed.

- **W7b migration coherence.** Read-side compatibility accepts authentic pre-W7b `packet_hash` (`H_OLD`) in `validate_residual_for_packet()` and `wave_report_covers_packets()`. `of migrate` propagates `H_OLD -> H_NEW` into matching residuals, `prompts/*.RESIDUAL.template.json`, `report.json`, and `waves/NNN/integrations/<hash>.json`, validates migrated wave reports against `wave-report.schema.json`, remaps retired `state.last_regime` (`scale_up`/`scale_across`) to `hold`, and avoids empty `ORDER.enabled_regimes`.
- **WAL & HMAC hardening.** `LeaderKey._manifest_chain_bytes()` binds `legacy_close_sha256` into the HMAC and `_authenticated_manifest()` enforces `CURRENT.json == MANIFEST.json`. `LeaderKey.verify_candidate()` refuses unsigned `v: 1` downgrades whenever `wal/.leader_key` exists on disk (not only when `OF_LEADER_KEY` is set).
- **Lock, child-forge & worktree hardening.** `ensure_committed_field_view()` opens `field.lock` through `_open_lock()` (`O_NOFOLLOW`) and checks thread-local `holds_field_lock()`. `refuse_child_forge()` now guards `of learn --forget` and runs before `field_lock()` in `_dispatch()`. `ChildForge.refuse()` and `_refuse_child_issue_submit()` enforce `OF_HANDOFF_CHILD`. `of worktree remove --force` refuses live `ORDER.json`/`SPEC.md` tamper and materializes `CURRENT` before opening `FieldWal.generation()`.
- **Retention & cleanups.** `_retention_link_targets()` excludes links to `.orderfield` or ancestors (preventing GC DoS) and catches `OSError` on `resolve()`. Removed duplicate entries in `EVAL_UNITTEST_MODULES`, duplicate `STATUS_REFUSE` branch in `EvaluatorPacket.named()`, and the stale `docs/efficiency-signal.md` link in `docs/roadmap.md`.
- **Proof:** `tests/test_audit_v0913.py` (9/9), `tests/test_wal_chain.py`, `tests/test_wal_head.py`, `tests/test_security_run1.py`, `tests/test_field_lock_race.py`, `tests/test_packaging.py`, `scripts/validate-skill.sh`, `scripts/check_unused_imports.py`, `scripts/check_dead_defs.py`, `docs/audit/check-claims.py`.
- Packaging: VERSION `0.9.13`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.13"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`.

## 0.9.12

W7b deletions. The kernel drops the advisory surfaces and the reserved runtime keys. Same contract, smaller surface. `of migrate` cleans old artifacts.

- **Advisory cuts.** `EfficiencySignal`, `AdapterBalance`, and `UpdateAsk` are removed. `of status` / `resume` / `doctor` no longer propose model tiers, print a balance table, or check GitHub for a newer release.
- **Contest cut.** `of contend` / `of crown`, `scripts/of/contest.py`, and `scripts/of/cli/contend_cmd.py` are removed. `ORDER.contest` leaves the schema.
- **Reserved runtime cut.** `scale_up`, `scale_across`, across caps/counters, `budget.tokens`, `local_budget_pct`, and inherited depth are removed from code and the four affected schemas. `of pack --tokens` is gone; only `budget.seconds` remains enforced.
- **Migration.** `of migrate` strips the retired keys from old ORDER, state, packet, and wave-report files. Readers tolerate pre-W7b ORDER, packet, and wave-report artifacts until the leader migrates. MISSING packets are not rewritten on read.
- **Proof:** `tests/test_kernel_field.py::ArtifactMigrations::test_migrate_strips_retired_runtime_keys`, `tests/test_packaging.py`, `of eval --strict` (61/61), `python3 scripts/run_tests.py` (1832 tests).
- Packaging: VERSION `0.9.12`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.12"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`.

## 0.9.11

- **Verifier receipts.** The kernel removes inherited code-loading settings before it resolves and runs the verifier. The signed receipt identifies the executable, hashes project files named in its arguments, and records project-local entries from the lookup path. Implicit imports and transitive dependencies are outside that evidence. Spawn removes the leader key and token even when the operator requests environment inheritance.
- **Legacy collect.** When an older packet omits its wave and its residual is missing, `of collect` uses the current wave or the explicit `--wave N` to find spawn metadata. It reports the missing child and exits 2.
- **Field recovery.** Signed WAL reads require the field’s matching key. Legacy pre-chain reads check the manifest and requested file. Worktree changes take the field lock. Discarding an unlanded worktree withdraws its affected stamps in the WAL. Retention protects symlink targets and commits deletions in the field that owns them.
- **Review and learning.** Spawn records the review checkout and the SHA-256 of each cited input before launch. A later completed read-only review of the same role can cover a changed path when its starting digest matches the current file. Collect and close retain the original witness and findings. Learning checks preserve verified repairs through recomputation and phase changes. A completed phase request stays clear when the field returns to an earlier phase. A new packet can request the same target again.
- **CLI and metrics.** Both `of models --json` and `of --json models` print the discovery report as JSON. The global flag also enables JSON events on stderr. Repo metric capture bounds output size and run time and releases its process and pipe on timeout or overflow. CI includes a native Windows capture job.

- **Quota hold:** `SpawnRecord.outcome_for` stamps `quota_exhausted` for a cited Claude or agy stop phrase when no schema-valid residual landed. `next` is HOLD with an empty target argv. Codex, Cursor, Grok, OpenCode, Orca, Qwen, and generic stay on the old outcome. Proof: `QuotaExhaustedHold`.
- **One effort channel:** `low|medium|high|xhigh|max`. A model id whose last segment is one of those owns effort, and spawn emits `--model` with no `--effort`. A bare id still emits `--effort` (hint, or `medium`). A hint that disagrees with the suffix dies before pack and before spawn. Pack does not stamp `medium` onto a slug that already names an effort.
- **Catalog:** agy rows are `gemini-4-neon`, `gemini-4-carbon`, `gemini-4-argon`, `gemini-4-hydrogen` from the Antigravity docs (2026-11-25). Public $/MTok on those pages is unknown. The `gemini-2.5-flash`, `gemini-3.8-flash`, and `gemini-3.1-pro` rows are gone.
- **ScopeWrite OS junk (#413):** `.DS_Store` is OS metadata, classified once (`ScopeWrite.OS_JUNK`), whether git reports it ignored or untracked. A Finder rewrite during a child run is not a product write. REPAIR drops that path's prior blob, so a re-spawn does not keep a SHA the work tree no longer has. Other `HEAVY` names stay ignored-only; they are tool caches, not OS metadata. `of pack --role verifier` notes `--verify-cmd` when an active requirement is a ContractSurface pair and the packet has no verify command: `of collect` attaches the kernel-attested `evidence_receipt:` that `OutsideVerifier.accepted` requires. Proof: `tests/test_reaudit_gaps.py` (`ScopeWriteOsJunk`, `VerifierPairHint`).
- **Review residue (#426):** unrecognized review evidence is bucket `open` and is printed on `of close` and `of close --checklist`. `dismissed` stays terminal only when the evidence cites a path, a test, or a SHA; otherwise it is printed as `open`. A review child with no open finding gets a `claims` row with its author. The phrase list is gone. `noted` stays terminal. Open findings do not refuse close. A missing witness or an uncovered change refuses `of close` with exit 3 (`review-undecided`). The witness file stays write-once. No new verb.
- **Proof:** `AgyEffortArgv`; `ModelCatalogHonesty`; `tests/test_reaudit_gaps.py`; `tests/test_review_witness.py`; `tests/test_review_attackers.py`.
- **Proof:** `tests/test_kernel_verify_argv0.py::KernelVerifyArgv0::test_verifier_receipt_binds_selected_executable_and_explicit_inputs`, `tests/test_kernel_verify_argv0.py::KernelVerifyArgv0::test_closed_receipt_keeps_argv0_and_env_delta`, and `tests/test_wave_integrity.py::PartialCollect::test_legacy_packet_without_wave_uses_selected_wave_for_missing_residual`.
- **Proof:** `tests/test_spawn_trust.py::SpawnEnvAllowlist::test_leader_credentials_are_excluded_in_every_mode`, `tests/test_wal_chain.py::SignedSnapshot::test_pre_chain_field_remains_readable_after_adoption`, `tests/test_kernel_field.py::RetentionAcrossHomes::test_gc_preserves_links_and_commits_each_homes_deletions`, `tests/test_verify_worktree.py::VerifyWorktree::test_unlanded_worktree_verify_then_close_refuses`, `tests/test_review_witness.py::ReviewWitnessVocabulary::test_later_witness_covers_only_its_role_wave_and_current_paths`, `tests/test_learn_checks.py::GraduatedCheck::test_current_failure_fix_and_new_packet_with_history_intact`, `tests/test_model_discovery.py::LiveModelDiscovery::test_model_output_flag_does_not_enable_error_events`, and `tests/test_repo_metrics.py::BoundedCapture::test_overflow_and_silent_timeout_close_pipe_and_reap_process`.

## 0.9.10

Close binds each done_when to a real run, init writes a feature map, learn proposes a check when the same residual is in two fields, and `of doctor` prints revert and rewrite counts for this checkout. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.9 notes.

- **Evidence close (#438):** `of close` runs each `done_when` through `KernelVerify` and stores `{command, output}` on `CLOSE.json` `done_when`. A missing or failing command refuses close and names `of patch --done-when` or `--done-when-mission`. No new verb.
- **Plan feature map (#439):** `of init` writes `feature-map.md` on the field (first field: `.orderfield/feature-map.md`) with the Feature | Reach | Proof columns. A backtick command the repo can run becomes `done_when`. `cannot run:` names the missing program or script and close stores no receipt for it. A brief with no product command keeps the contrast criterion. No new verb.
- **Learn checks (#440):** `of learn --checks` proposes when the same residual claim is in two fields. The key is canonical status, wants_to_change, requirements_failed, constraints+, and done_when+; evidence text is not compared. Order is redesign, check, run, then prose. Each line names its own action. Redesign is proposed only when the claim has constraints+ or done_when+. `--checks` writes nothing. `of learn --accept ID` writes that artifact. One field prints `none`. No new verb.
- **Repo rates (#441):** No new verb. `repo_report` adds one read-only `repo` block to `of doctor`. Revert rate is commits reachable from HEAD whose subject starts with `Revert "` or whose body contains `This reverts commit <sha>`, over the last 90 committer-date days, as count/total and a percentage. Rewrite rate is one function, `rewrite_rate`: lines a first-parent commit adds that a later first-parent commit deletes or modifies in the same file within 14 days, divided by lines added. The definition is printed beside the number. When `gh` is installed and authenticated, merged PRs later reverted are counted; otherwise the line says PR data was skipped and doctor still exits as before. Not a quality score. Not a doctor gate. The block writes nothing.
- **Proof:** `tests/test_done_when_evidence.py`; `tests/test_plan_feature_map.py`; `tests/test_learn_checks.py`; `tests/test_repo_metrics.py`; `verify-of evidence-close`, `plan-feature-map`, `learn-checks`, `local-metrics`.
- Packaging: VERSION `0.9.10`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.10"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`. `SKILL.md` core stays under 19,000 B (version digits only; 18,991 B). Install-size budget is 1,724,648 B (measured dest 1,724,648 B, 50 files, cap 80) after merging learn checks.

## 0.9.9

Review findings keep the buckets the judge already writes. Close names the open ones, and a sentence that nothing remains is a claim. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.8 notes.

- **Review residue (#426):** `ReviewWitness` projects `act` / `consider` / `noted` / `dismissed` onto `CLOSE.json` `review`. `act` and `consider` stay `open` and are printed on `of close` and `of close --checklist`. `noted` and `dismissed` are the terminal states. Evidence that says `no open findings` (also `nothing left` / `nothing remained`) is a claim with its author, not a proof flag. Collect of `--role adversary` or `--role verifier` writes `waves/NNN/review/<child>.json` once: git head, tree, and sha256 of the `review_scope` cites. A later change to those paths marks the witness stale. A missing witness is stale. Re-collect does not rewrite it. Unpack drops it. Not a close gate. No new verb.
- **Proof:** `tests/test_review_witness.py` (`ReviewWitnessVocabulary`, `ReviewWitnessClose`).
- Packaging: VERSION `0.9.9`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.9"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`. `SKILL.md` core stays under 19,000 B (version digits only). Install-size budget is 1,672,810 B (measured dest 1,672,669 B): main's 1,662,650 after #424 and #427, plus this cut. `evals/fixtures/skill-half-life.md` `bound_bytes` is 116252, the appendix size.

## 0.9.8

A planted symlink on the leader key is refused, and one forged WAL generation is quarantined instead of published. Adapter refusals share the kernel redaction boundary. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.7 notes.

- **Child-writable verifier (#424):** `KernelVerify.resolve_argv0` resolves `verify_cmd` and records `argv0`, `argv0_realpath`, `argv0_sha256`, and `env_delta` under the receipt HMAC. `env_delta` keeps in-project `PATH` entries plus `PYTHONPATH`, `VIRTUAL_ENV`, `NODE_PATH`, `GOFLAGS`, and the same kind of variable. A resolved file, or any symlink hop, under `work/scratch`, a child worktree, or `owns_paths` is `rule=ChildWritableArgv0` and is not attested, so collect does not stamp `verified_contract`. Exit 127 tells the leader to set `verify_cmd` to a program this host has, for example `python3 -m unittest`, with `of patch`, and not to put scratch on `PATH`. A project `.venv` the child does not own still attests. Close keeps the new fields in the archived receipt. Proof: `tests/test_kernel_verify_argv0.py`.
- **Symlinked leader key (#422):** `create_private_nofollow` is the exclusive secret create. The walk starts at the field home, refuses a symlink, opens with `O_CREAT|O_EXCL|O_NOFOLLOW`, mode `0600`, and never truncates. `LeaderKey.ensure` and `LeaderKey.read` use that walk, so a symlink is not treated as a missing key. `of checkpoint` on a planted `.leader_key` symlink exits non-zero and leaves the canary unchanged. A symlink above the field (macOS `/var`) still creates the key.
- **Single forged generation (#422):** recovery publishes a generation only when its parent is CURRENT, `parent_manifest_sha256` matches, seq is CURRENT+1, files hash to the MANIFEST (`_generation_intact`), and `LeaderKey.verify_candidate` accepts the HMAC. One seq+1 generation with a bad parent, a stripped HMAC, or non-intact bytes is quarantined. The three-sibling forge test stays.
- **Adapter die (#422):** `of_adapters.die` calls `of.field.die`. Plain stderr redacts an `sk-` token. `--json` emits one `error` event with `kind=refused`.
- **Publish assets (#422):** `scripts/check_release_assets.py` fails `validate-skill` when PUBLISH.md drops the three-name assertion (`install.sh`, `orderfield-<ver>.tar.gz`, `SHA256SUMS`).
- **Proof:** `tests/test_wal_chain.py::WalChainCli` (`test_checkpoint_refuses_symlinked_leader_key_and_keeps_canary`, `test_single_bad_parent_is_quarantined_not_published`, `test_single_stripped_hmac_is_quarantined_not_published`, `test_single_nonintact_generation_is_quarantined_not_published`); `tests/test_security_run1.py` (`NoFollowWrites`, `AdapterDieBoundary`); `tests/test_release_archive.py::ReleaseAssetAssertion`.
- Packaging: VERSION `0.9.8`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.8"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`. Install-size budget 1,662,650 B (<= 80 files) after #424 `resolve_argv0`. `SKILL.md` core stays under 19,000 B. Appendix half-life `bound_bytes` stays 115800. Those two caps did not move.

## 0.9.7

Per-requirement proof binding closes `--run` false greens, chat ingress matches source-file requirement extraction, and model discovery carries advisory tier/price provenance. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.6 notes.

- **Spec proof binding (#414):** `of spec --run` refuses exit-0 no-ops, requires `--bind-all` to stamp multiple IDs from one receipt, and enforces `OutsideVerifier.run_covers` per requirement (`SpecRunBinding`).
- **Chat ingress fidelity (#415):** `of spec --revise-file` reuses `extract_requirements_from_spec` to match `init --source-file`; `of spec --add --text-file` stores backticks verbatim while `--text` refuses shell-mangled input when `plan_source` is pinned (`ChatIngressPlanFidelity`).
- **Model enrich (#411):** `scripts/of/model_enrich.py` adds `enrich_models` with seed tiers/prices, inference tiers without invented prices, and opt-in `--refresh-prices` from OpenRouter that never fails `of models` (`ModelEnrichProvenance`, `ModelEnrichCli`).
- **Docs & cleanup (#402, #403, #418, #420):** role inventory audit (`docs/audit/roles-and-tools-402.md`) and model-experience CONTEXT (`docs/context-control.md`); fog vs requirement notes on `docs/long-mission.md`; removed legacy TLTFIA config, workflow, and doc references.
- **Proof:** `python3 -m unittest tests/test_packaging.py tests/test_claims_honesty.py tests/test_spec_run_binding.py tests/test_chat_ingress_415.py tests/test_model_discovery.py` and `python3 -m unittest tests/test_release_archive.py` (run locally on Python 3.11+ before release PR).
- Packaging: VERSION `0.9.7`; `SKILL.md` + `of/SKILL.md`; `install.sh` (`DEFAULT_VERSION="0.9.7"`); `README.md`; `docs/architecture.md`; `docs/external-brief.md`; `docs/features/adapters/README.md`; `docs/features/kernel/README.md`; `docs/roadmap.md`; `docs/audit/claims-matrix.md`. Install-size budget 1,647,000 B (<= 80 files).

## 0.9.6

Close needs hard evidence on public surfaces; the outside verifier is the fallback. The human surface leads with `/of` in plain language. The skill appendix carries a half-life gate. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.5 notes.

- #401/#388: close on hard evidence, with the outside verifier only as a fallback
- #405/#389: cheap attackers plus one verifier judge (review_attackers)
- #396/#392: techniques, not personas
- #397/#394: prototype-wave recipe via contend and crown
- #398/#393: skill half-life gate
- #399/#390: measurable outcome in SPEC
- #400/#391: sources.md triage
- #406/#404: single-agent fact-check against a primary source
- #408/#407: README and skill lead with `/of` in natural language
- **Proof:** `tests/test_outside_verifier.py`; `tests/test_review_attackers.py`; `tests/test_kernel_pack.py::PersonaCostumeBan`; `tests/test_contest.py`; `tests/test_skill_half_life.py::SkillHalfLife`; `tests/test_measurable_outcome.py::MeasurableOutcome`; `tests/test_sources_triage.py::SourcesTriagePath`; `tests/test_kernel_spec.py::PrimarySourceGate`; `tests/test_packaging.py::ReadmeProductSurface` / `SkillPrimarySource`. Full suite 1707 tests OK.
- Packaging: VERSION 0.9.6; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,625,000 B (outside-evidence close, review attackers, SourcesList, PrimarySource, half-life fixture, measurable outcome, prototype-wave appendix).

## 0.9.5

The child's checkout is the checkout the kernel judges, and a later wave of the same child keeps the earlier proof. A heading word no longer drops the rest of the brief. A child-reported failure stays failed. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.4 notes.

- **Literal `\n` in `--source` warns (#370):** `of init` notes a one-line brief of backslash-n escapes and names `--chat-capture-file -`. A source with real newlines still extracts as before. The init and ingress rows in SKILL name that flag.
- **A rule heading is its head word (#379):** a heading scopes the requirement lists only when its head word starts a rule key. `## Release`, `## Abandoned ideas`, `## CLI features`, and `## Out of scope` no longer replace the other lists. `## Requirements`, `## Lease`, and `## Idempotency` still scope.
- **The same child continues (#371):** scratch that still matches the packet's `scratch_bind` (sha256 of paths and file bytes at pack) is the prior wave, not a second writer. `of spawn` of that `child_id` does not need `--force-spawn`. Bytes that differ from the bind still refuse.
- **Each wave keeps its receipt (#372):** a later `of collect` in the same scratch does not replace `logs/kernel-verify.receipt.json`. The new run is the next free id (`kernel-verify-2`, …) and re-stamps that packet's `--verify-req` ids. Contrast and `close --checklist` share `CloseProof.proof_problems`, so a cite whose bytes changed since the stamp is blocking and the checklist does not print `next of close`.
- **One checkout (#375, #378):** `proof_checkout` is the linked worktree recorded for the child, else the field. ScopeWrite judges that checkout (a field write in the window is the leader's). `verify_cmd` runs there and the receipt stays on the field. `of worktree remove --force` on an unlanded tree withdraws every `kernel-verify*` stamp for that child, including a later wave's `kernel-verify-2.receipt.json`. A landed tree keeps the stamp.
- **Land does not need a git identity (#380):** when author and committer identity do not resolve, the auto-commit and the cherry-pick pass `-c user.name=orderfield -c user.email=orderfield@localhost` for that invocation only. Nothing is written to git config. A failed land leaves the worktree and names `of worktree land --child-id`.
- **A child-reported failure stays failed (#383):** `requirements_failed` lands on every integrate. There is no flag that drops it. `of spec --verified-contract` refuses while the id is still failed. `--takeover` re-owns it as `leader`, records the reason, and runs `--run` in the field checkout. A stamp that stays the child's runs in `proof_checkout`. Kernel `--verify-req` does not promote an id the same residual lists as failed.
- **Cheap N-adversary plus one judge (#389):** optional `ORDER.review_attackers` (`of patch --review-attackers`) is how many cheap-tier `--role adversary` packets pack beside one `--role verifier` (`ReviewAttackers`, on `EvaluatorPacket` — not a new close gate). Absent defaults to 2 on band `1-4` or unset N≤4, else 3. Ceiling 3. The judge buckets findings `act` / `consider` / `noted` / `dismissed`; only verifier `act` escalates. Attackers spawn with `of spawn --adapter` (claude, codex, cursor, grok, agy) and may be a cheaper harness than the implementer. No new verb. No VERSION bump.
- **Public surface needs outside evidence (#388):** a CLI / HTTP / health / version id an implementer marked done reaches `VERIFIED_CONTRACT` only from a kernel `--run` of that surface (accepted receipt in the proof checkout). `true`, exit-0 no-ops, slogans, and unit cites do not count. A `--role verifier` residual from a different `child_id` is the fallback only when no hard signal is possible (`OutsideVerifier`). Implementer self-judgment never stamps it. Leader-only cites stay. Large missing `evaluator_consent` HOLDs next-wave for the review pack. Small stays unset. No new verb.
- **Proof:** `tests/test_literal_newline_source.py`; `tests/test_requirement_spans.py`; `tests/test_wave_integrity.py` (`HandoffClaim`, `ScopeWriteWorktree`); `tests/test_verify_binding.py::VerifyBinding::test_two_waves_same_child_keeps_receipts_and_closes`; `tests/test_verify_worktree.py` (`test_two_waves_same_child_worktree_verify`); `tests/test_kernel_cli.py::WorktreeLandNoIdentity`; `tests/test_child_failure.py`; `tests/test_outside_verifier.py`; `tests/test_review_attackers.py`. Full suite 1680 tests OK.
- Packaging: VERSION 0.9.5; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget raised to 1,616,000 B (recorded-worktree checkout, per-wave receipts, child-failure stamps, outside-evidence close, review-attacker count).

## 0.9.4

The run-1 security audit's findings on the child→leader boundary are closed at the last trusted decision point. `of` is still a cooperative contract, not an OS jail: a child running as the same OS user that can read `.orderfield/wal/.leader_key` keeps the documented default-mode WAL limit (SECURITY.md, roadmap W9). What changes is that a child can no longer turn an in-scope boundary into leader-side code execution, an out-of-tree write, or a signature the leader did not intend. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.3 notes.

- **Leader git is hardened:** every leader git invocation runs with `core.fsmonitor=false` and `core.hooksPath=/dev/null` (`GIT_HARDEN`), so a child cannot plant a config hook that the leader's next snapshot execs. The native Codex child `--add-dir` grant is narrowed to its own gitdir plus `common/{objects,refs,logs}` and refuses a foreign repo or the main worktree.
- **Leader writes do not follow child symlinks:** writes into child-writable `.orderfield/` go through `write_field_bytes` / `verify_no_symlink_under` (no-follow, atomic replace), and close/gc tree deletes and moves go through `require_physical_under`, so a child-planted symlink cannot redirect a leader write or delete outside the field.
- **Migrate signs nothing it did not migrate:** `of migrate` refuses the refusable `LIVE!=CURRENT` drift — the spawn/execution-bearing set `refused_drift` tracks: ORDER, SPEC, and held packets — that it is not itself rewriting (`_refuse_unmigrated_drift`); a migrated file is expected to differ and is exempt, and a pre-WAL field (no CURRENT) still adopts. Other drift is re-materialized from CURRENT, not signed in. The WAL leader HMAC (v2) binds the generation files map and deletions, and `verify_head` / `verify_candidate` fail closed for a chained (seq-bearing) generation whose signature is stripped.
- **Ids are contained, secrets are not forwarded, grants are committed:** WAL generation ids and ORDER ids are validated as single safe path components; `verify_cmd` runs without `OF_LEADER_KEY` / `OF_LEADER_TOKEN` in its environment; `allow_nested` is read from committed WAL bytes, not the child-writable live packet; CLOSE.json evidence rows, `--revert-out-of-scope` paths and `of worktree` records are contained to the field or a git-registered linked worktree; resume `session_id` is validated to an opaque token so it cannot become a harness option flag after `--resume`, and `gh api` is dropped from the read-only sensor allowlist.
- **Proof:** `tests/test_security_run1.py` (18 attack-reproduction tests, incl. a WAL files-map forge/strip check and a migrate recomputed-hash refusal); regressions hold in `tests/test_wal_chain.py`, `tests/test_kernel_field.py`, `tests/test_wave_integrity.py`, `tests/test_review_fixes.py`, `tests/test_spawn_trust.py`.
- Packaging: VERSION 0.9.4; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget raised to 1,565,000 B (security hardening + the appendix complete-flag-surface section).

## 0.9.3

A receipt stamps only what it was bound to prove, and keeps the files it ran. A plan's list items and acceptance lines are requirements, not prose. The child's residual file is the residual; a CLI's last message is a fallback. ScopeWrite finishes the 0.9.2 review. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.2 notes.

- **A receipt promotes only bound IDs (#356):** `of pack --verify-cmd CMD --verify-req ID` binds the IDs a receipt may stamp. At collect only bound IDs the child also owns become `verified_contract`; every other owned ID prints as unverified, with the receipt named as evidence, not a stamp. Pack refuses an unknown, unowned or PAIR `--verify-req`, and `--verify-req` without `--verify-cmd`. `of spec --run` refuses a PAIR without `--both-sides` before running.
- **A receipt keeps the files it ran (#363):** `of spec --verified-contract ID --run CMD` and packet `verify_cmd` hash each argv file inside the project into `inputs`, under the HMAC. Close copies the ones under scratch into `deliverables/evidence/` before scratch is wiped, and the CLOSE.json receipt row names the copy. `of close --checklist` names a receipt whose scratch input is gone. Unsigned `inputs` are not trusted.
- **List items are requirements (#357):** a numbered or bulleted item owns its wrapped lines and its `a.` / `i.` sub-items, so REQUIREMENTS.json keeps the acceptance rules a step carries. A free plan ID shaped like a requirement ID (`REQ-002`) becomes the requirement ID; other shapes (`W1-R1`) keep a generated ID and are recorded as `source.plan_id`. `SHA-256`, `RFC-…` and the like are not IDs. `of init` / `of doctor` print each list line still in no span as `plan_cover uncovered`.
- **A cited plan is indexed (#362):** `of init --source-file <brief> --cite <plan folder>` runs the same extractor over the cited files, with the plan path and line span. A cite without `--source` / `--source-file` is not indexed and says so. A cite with zero recognised sections warns. A non-blocking fidelity gap reads WARN, never HOLD next to CLOSED.
- **The file is the residual (#361):** Codex `-o` writes its last message to `logs/<child>.last.json`, not over the child's residual. A valid residual file wins. A missing or invalid file is replaced by a valid sidecar, and an invalid file is kept as `logs/<child>.rejected.json`. Both invalid is the new spawn outcome `residual_invalid` (next is REPAIR), not `done_without_residual`. A sidecar from an earlier flight is never promoted.
- **Owned-path warnings name write targets (#364):** `owns_path_incomplete` counts only path-shaped slice tokens. Prose slashes (`and/or`, `a/b/c`) and read-only context (`docs/plans/`, `plan_source`, `pinned_contracts`, `spec_ref`) are not write targets.
- **Quota headroom is opt-in (#365, #366):** `of models --headroom [--json]` adds a smallest-window `headroom` row per harness and one `roster` that ranks harnesses by margin, before fan-out. Plain `of models` never runs a usage probe. The Claude probe runs without MCP servers, settings or a saved session. A missing harness or a parser failure is `sin dato`, which never blocks.
- **ScopeWrite review closure:** reverts use `:(literal)` pathspecs, so a path with `(` or a glob character reverts only itself. A failed checkout is reported, not dropped, and the quarantine patch holds only what was reverted. Every non-benign repo config key is watched (`CONFIG_SCHEME` `repo-v3`); a global or out-of-repo include edit is the operator's, not the child's. `.git/hooks` is watched past the ignored-file cap. An unreadable baseline fails closed and a re-spawn does not launder it. A directory is skipped up front in the revert plan. `of resume` finds a promoted copy in a sibling field and under the residual's child.
- **One field lock per thread:** `field_lock` re-entry belongs to the holding thread, so a second thread in the same process waits instead of entering.
- **Proof:** `tests/test_verify_binding.py::VerifyBinding`; `tests/test_receipt_inputs.py` (`ReceiptInputsE2E`, `ReceiptInputsUnit`); `tests/test_requirement_spans.py` (`ItemBlockSpans`, `PlanItemId`, `UncoveredSpeaks`); `tests/test_plan_cite_extract.py` (`ExtractOnCite`, `ListItemCoverage`, `PartialSpecWithoutCite`); `tests/test_residual_channel.py` (`ResidualChannelUnit`, `ResidualChannelSpawn`); `tests/test_owns_path_coverage.py` (`SlicePaths`, `PackRepro`); `tests/test_model_discovery.py::UsageHeadroom`; `tests/test_reaudit_gaps.py` (`ScopeWriteBlindSpots`, `ScopeWriteBaseline`); `tests/test_campo_picks.py::DeliverableClose`; `tests/test_field_lock_race.py::SpawnLockRace::test_claim_started_second_thread_refuses`; evals `recovery/plan-cite-list-items`, `recovery/residual-channel`.
- Packaging: VERSION 0.9.3; skill/alias previews, release installer pin and current docs in lockstep. Install-size budget 1,560,000 B.

## 0.9.2

Gc says which command deletes and which file survived close. ScopeWrite no longer treats a shared branch-config write, or a path a child only mentioned, as that child's write. The verify timeout is the one clock that already ran the command. Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.1 notes.

- **Gc names the deleter and the survivor (#352):** `of gc --audit` stays a plan. Doctor and close name `of gc` as the verb that deletes. A plan prints `planned_dump=` and `dry-run (no deletes)`. After close, `of resume` keeps the residual `result_ref` and prints `promoted` when that scratch file moved into deliverables, or `(scratch wiped)` when it did not.
- **A shared `[branch]` write is not the child's (#355, closes #354):** ScopeWrite fingerprints the security-relevant git-config keys (`core.hooksPath`, `core.fsmonitor`, `core.sshCommand`, `include.*`, `includeIf.*`). A `[branch]` section never enters the changed set. `hooksPath` is still seen as `.git/config`. An unreadable config stays fail-closed. Common `hooks/**` stays a whole-file watch.
- **Citing a sibling path is not a write:** a concurrent sibling that owns the path keeps it. Mentioning the path does not take it. A series sibling with no overlap is still blamed.
- **One revert plan:** `of collect --revert-out-of-scope` and the leader sentence share one plan (`unlink`, `checkout`, or `skip` plus why). Each `.git/` path and each dirty-baseline path is named as a skip. The sentence cannot ask for a revert the plan will not do.
- **One verify clock:** `of spec --verified-contract ID --run --timeout N` and `of pack --verify-cmd --verify-timeout N` use the existing `KernelVerify.execute` bound (default 120). The receipt signs `timeout_s`. Exit 124 leaves the receipt and does not stamp `verified_contract`. A `status=blocked` residual does not run `verify_cmd`. `of spawn --timeout` stays the budget check.
- **Proof:** `tests/test_kernel_field.py::EpisodicRetention` (`test_gc_audit_is_plan_only`, `test_gc_dry_run_does_not_delete`, `test_gc_dumps_old_logs_drops_inapplicable_learning_keeps_useful`, `test_retain_is_read_only_and_keep_current_residual`); `tests/test_campo_picks.py::DeliverableClose::test_resume_names_promoted_result_ref_after_scratch_wipe`; `tests/test_kernel_cli.py::DoctorAuditPressure`; `tests/test_packaging.py::SkillAuditPressure`; `tests/test_reaudit_gaps.py::ScopeWriteBlindSpots` (`test_other_worktree_branch_section_is_not_scopewrite`, `test_git_hook_and_config_writes_are_seen`, `test_child_that_breaks_git_fails_closed`, `test_revert_names_unrevertible_git_and_dirty_baseline`); `tests/test_wave_integrity.py::ScopeWriteGate::test_naming_a_sibling_path_does_not_take_it`; `tests/test_first_principles_upgrades.py::FirstPrinciplesUpgradesE2E` (`test_spec_run_timeout_records_the_bound_and_does_not_stamp`, `test_pack_verify_timeout_records_exit_124_and_the_bound`, `test_pack_verify_timeout_on_success_records_the_bound`, `test_blocked_residual_does_not_run_verify_cmd`).
- Packaging: VERSION 0.9.2; skill/alias previews, release installer pin and current docs in lockstep.

## 0.9.1

First-principles contract upgrades: kernel-attested verification receipts (`--verify-cmd`, `of spec --run`), Just-In-Time (JIT) protocol compiler (`protocol_hint` in `of resume`), semantic interface pinning (`--pin-contract` / `--unpin-contract`), transactional scope quarantine and auto-revert (`of collect --revert-out-of-scope`), W9 per-field leader authority key (`.leader_key` HMAC on WAL and receipts + `OF_HANDOFF_CHILD` refusal), pre-`0.7.7` closed-field reconciliation (`CloseProof.LEGACY`), and kernel modularity surgery (`of.doctor` + `eval_fixtures`). Same 0.6 line. Not a new regime. `RUNTIME_OWNERSHIP` stays reserved. Do not rewrite v0.9.0 notes.

- **Pre-`0.7.7` closed-field reconciliation (`CloseProof.LEGACY`):** fields closed before `CLOSE.json` existed (`spec_closed: true` without `CLOSE.json` on a pre-chain WAL or pre-`2026-08-30` timestamp with no post-close open requirements) are adopted as `CloseProof.LEGACY` across `of resume`, `of fields`, and `of doctor`, eliminating split-brain (`auto_continue: no`, `action: closed`, `reason_code: close_verified`) while keeping `test_forged_spec_closed_keeps_auto_continue` and `test_unclosed_field_fails_verify` intact.
- **Kernel-attested verification receipts (`KernelVerify`):** `of pack --verify-cmd "<cmd>"` records a mechanical verification command in `packet.json`; at `of collect`, when the child reports `status=done`, the kernel executes `verify_cmd` directly (`PYTHONDONTWRITEBYTECODE=1`), signs `.orderfield/work/scratch/<child_id>/logs/kernel-verify.receipt.json` with `kernel_attested: true` and an HMAC-SHA256 `attestation_hmac`, refuses the residual if `exit != 0`, and auto-promotes `owns_requirements` to `verified_contract`. `of spec --verified-contract ID --run "<cmd>"` runs and attests the command in one step.
- **Just-In-Time (JIT) protocol compiler (`ProtocolCompiler`):** `NextPlan.compute` compiles the exact state-specific protocol rule into `protocol_hint` in `of resume --json` and the `hint` line in `of resume` text output (`pack`, `spawn`, `collect`, `integrate`, `contrast`, `close`, `restore`, `repair`, `closed`).
- **Semantic interface pinning (`pinned_contracts`):** `of patch --pin-contract <path>` / `--unpin-contract <path>` pins read-only contract files in `ORDER.json`; `of pack` embeds their SHA-256 digests in `packet.json` and renders a read-only boundary section in the child prompt; `ScopeWrite` refuses any modification or deletion of a pinned contract at `of collect` even without a git baseline or inside `owns_paths`.
- **Transactional scope quarantine and auto-revert (`--revert-out-of-scope`):** `of collect --revert-out-of-scope` archives out-of-scope tracked diffs and untracked files to `.orderfield/waves/<wave>/scope/<child_id>.quarantine.patch` (mirrored to `.orderfield/work/scratch/<child_id>/quarantine.patch`), restores those paths to the pre-spawn baseline, and allows collection of valid owned writes to proceed without manual git surgery.
- **W9 cryptographic leader authority (`LeaderKey` + `OF_HANDOFF_CHILD`):** `.orderfield/wal/.leader_key` (`0o600`, or `OF_LEADER_KEY`) signs WAL `MANIFEST.json`, `CURRENT.json`, `CLOSE.json`, and kernel-attested receipts with HMAC-SHA256; both readers (`_reader_guard`) and writers (`recover_field_wal`) refuse forged WAL generations (`failed leader HMAC verification`). `refuse_child_forge` also refuses `OF_HANDOFF_CHILD`.
- **Kernel modularity surgery:** extracted `DoctorSkew` into `scripts/of/doctor.py` and the 60 recovery eval fixture builders into `scripts/eval_fixtures.py` while preserving all public re-exports on `of`, `of.field`, and `of.cli.eval_cmd`, reducing the installed skill surface by ~80 KB.
- **Proof:** `tests/test_first_principles_upgrades.py::FirstPrinciplesUpgradesE2E` (`test_0_real_repo_closed_field_reconciled_across_all_commands`, `test_1_kernel_attested_verify_cmd_at_collect_and_spec_run`, `test_2_jit_protocol_compiler_in_resume_text_and_json`, `test_3_semantic_interface_pinning_enforced_at_pack_and_collect`, `test_4b_quarantine_and_revert_out_of_scope_writes_at_collect`, `test_5a_w9_leader_key_detects_forged_wal_and_handoff_child_refused`, `test_5b_modularity_exports_intact`), `python3 scripts/run_tests.py` (1510 tests in 58 modules), `of eval --strict` (60/60 passed).
- Packaging: VERSION 0.9.1; skill/alias previews, release installer pin and current docs in lockstep.

Older releases (0.9.0 and earlier): [docs/CHANGELOG-archive.md](docs/CHANGELOG-archive.md).
