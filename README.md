# Orderfield

**How you use it:** `/of` (or `/orderfield`) + your goal in plain language. The skill leads; you never type kernel commands.

**Three ideas:** (1) Plan on disk — `/of` resumes from `.orderfield/` after compaction or restart. (2) Leader decides; children report — `/of` may ask you. (3) Close needs proof — evidence or harness consent.

**When you step in:** harness mix/change, `done_when`, contract patch, or when `/of` stops (plain why).

---

*Below: agent reference and kernel audit trail.*

Anyone can persist a plan. Only the leader may change it.

<p align="center">
  <strong>v1.15.3</strong> · contract kernel · MIT · Python 3.11+ stdlib · <a href="https://agentskills.io">Agent Skill</a> interface
</p>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/install-SHA--256%20pin-111827?style=for-the-badge" alt="Install SHA-256 pin" /></a>
  <a href="./SKILL.md"><img src="https://img.shields.io/badge/skill-1.15.3-0ea5e9?style=for-the-badge" alt="Skill version" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-10b981?style=for-the-badge" alt="License" /></a>
</p>

Trusted path is tag-pinned **v1.15.3**, SHA-256 verified. Do not pipe unsigned `main`. From a checkout or a verified `install.sh`:

```bash
ORDERFIELD_REF=v1.15.3 bash install.sh --global --from-release
# ensure ~/.local/bin is on PATH
of doctor    # must print ok
```

`install.sh --link` symlinks the harness copies to `.agents/skills/orderfield` (one source, less disk). The default stays a copy for loaders that do not follow symlinks.

**New in 1.15.** Your request stays on disk word for word. Each line of it needs proof, or a note with a reason.

```bash
of start <<'EOF'      # the message of the user, verbatim
EOF
of need L1 --from 'photo 7' 'The sofa is grey'   # what a short line demands; each needs a proof
of resume             # each requirement, its proof, what earlier sessions found, and the next step
of amend --changes L5 # later words win; the changed lines open again
of prove L5-L9 'python3 -m unittest tests.test_a'
of run a L5 'Build a and its tests.' --files src/a.py --check 'python3 -m unittest tests.test_a' &
of close              # runs each proof again; refuses while a line is open
```

`.orderfield/REQUIREMENTS.md` shows the list to people: each requirement, its source, its state and its evidence.

For a swarm, start one `of run` for each part at the same time. Children run in claude, codex, grok, agy or opencode (codex: one short real run). The 1.15 test has 8 modules and 60 hidden checks, with 2 runs for each arm. A leader with 8 children used 78 and 87 s. One agent without Orderfield used 138 and 152 s. Four earlier runs, before two changes to the skill, used 86 to 150 s. All runs passed 60 of 60. The swarm cost about 1.7 times more.

A field from 1.14 or earlier (`.orderfield/ORDER.json`) moves to this engine with `of start --migrate`, or continues with the 1.x kernel. The text below describes that kernel: [its contract](references/kernel-1x.md).

The brief lives on disk as SPEC. Packets bind each step. `of resume` / `of handoff` continue from `.orderfield/` instead of chat memory. Close is proof (`of contrast` / `CLOSE.json`). A child residual cannot replace the mission, the phase, or the constraint list.

Python 3.11+ stdlib. Public JSON schemas. A lock. Tests. No pip. Same ORDER if you switch harness.

# Typical problems → what Orderfield does

| You hit this | Orderfield does this |
|---|---|
| A long prompt with steps that must survive the next chat | The brief lives on disk as SPEC. Packs bind each step. |
| An error or gap mid-run | Amend, patch, or residual. The next packet already carries it. |
| Tokens run out, or you switch model or CLI | `of resume` / `of handoff` continue from ORDER on disk. |
| A session nears its context budget, or an autonomous loop stalls | A harness hook cuts the session and runs `of handoff`; a fresh session runs `of resume`. Orderfield does not meter tokens or run hooks ([recipe](docs/harness-budget-handoff.md)). |
| Two writers on one tree | Exclusive ownership of a requirement or a path. |
| The harness says done; the public surface is unproven | Close is proof (`of contrast` / `CLOSE.json`). Tests alone are not enough. |
| Chat compacted, or the session died | The contract remains under `.orderfield/`. |
| A markdown plan anyone can edit after `/clear` | Persistence is not authority. Only the leader / `of patch` may change ORDER. Children write residuals. |

Reach for `/orderfield` or `/of` when work will not survive one chat. Examples: long steps, a mid-run gap, a model switch, colliding writers, or a public claim that must be proven.

## When NOT to use OF

Stay on this session.

- One ordinary subagent or skill already covers the work.
- A VERSION bump plus one obvious feature, or a 1–2 file change with known owners (`InitAskSkip` Small).
- You mentioned a harness name. That is not a trigger.
- Dual-harness or Agent Teams ceremony that moves work but does not own who may change the plan.

**InitAskSkip Small** (1–2 exclusive slices; bump / obvious; owners known): skip catalog, cheap vs frontier, mix, evaluator, and the outcome ask. Stay session. `of detect` present or HOLD. Contrast → `of close --checklist`. Never silent mix. No silent reviewers.

If `.orderfield/` already exists (nested fields too), `of resume` — do not re-init.

## It's working if

- The brief is still on disk after a compacted chat, a token cut, or a model switch.
- A budget cut hands off on disk: `of handoff` writes the packet, `of resume` continues from `.orderfield/`, and the old chat is not replayed.
- A mid-run error becomes an amend, a patch, or a residual, and the next packet already carries it.
- Close is proof: `of close --checklist` (contrast + residual empty), then `of close` writes `spec_closed`, `done_when_closed`, and `CLOSE.json` together. Flying (residual MISSING) is not closed. Tests passing is not the close. Production checklist language is those verbs (`checklist → of contrast` / `of close` / residual). Not a second checklist. RFC: [docs/close-is-proof.md](docs/close-is-proof.md).
- A child residual cannot replace the mission, the phase, or the constraint list. It cannot append to them either. A residual `constraints+` / `done_when+` is a field residual (`escalate_up`, spawn blocked) that only the leader's `of patch` applies.
- Two writers on one mission have exclusive owners (requirement or path).

Documented first close (CI extracts the block): [First close](#first-close). One sitting wrapper: [docs/demo/mortal-install.md](docs/demo/mortal-install.md).

Orderfield auto-reports defects in itself to `pedroknigge/orderfield` after HITL confirm via `of issue` — never consumer origin. Report only kernel failure (invalid schema / WAL incoherent / child-forge / lock invariant / contrast contradicting itself). Do not report child did not finish, SPEC incomplete, or “user is stuck.” Undisclosed vulnerabilities: [SECURITY.md](SECURITY.md).

<details>
<summary><strong>Large-path asks (InitAskSkip)</strong></summary>

<br>

**InitAskSkip** Large (multi-slice / multi-role; once per field at init / first wave):

- Query `of models --adapter HARNESS --json` before any model recommendation. Codex and Claude expose protocol metadata; Grok, Cursor, agy and opencode use CLI list commands. Missing/unsupported/error stays explicit. Consult the [model catalog](docs/model-catalog.md) for supplemental prices with `last_checked` (new prices unknown), then propose a cheap vs frontier split in chat. You confirm. Then it writes hints. It does not switch a model on its own. Before fan-out on a big task, read `headroom` and `roster` on `of models --headroom --json` (opt-in: a probe may spend a turn; smallest-window margin, then earliest reset). `sin dato` never blocks. The leader reads it; the user does not run it.
- Ask same-harness vs multi-harness mix. You confirm. The same-harness name is the `session:` line from `of detect` (this chat’s CLI). `session: unknown` asks which CLI this chat is. It does not copy an example name. Same-harness roles stay on `of patch --harness` that name. Mix uses `of doctor` + `of detect` (present / missing / PATH≠auth), then `of pack` / `of spawn`. It does not invent a mix or a login.
- **Must ask** once: "At the end, run fresh-context adversary + verifier (both)?" Default both. Store `of patch --evaluator-consent yes|no` (`ORDER.evaluator_consent`). Do not pack/spawn. Stored yes → after each wave settle pack+spawn both `--role adversary` and `--role verifier` on that wave residual before next-wave. Use a fresh-context review packet: two packs, two children, and neither wrote the slice. Never silent. Stored no → skip review; contrast → `of close --checklist`. Missing key → evaluator unset on Small. A ContractSurface field (Large) with missing consent HOLDs next-wave for the review pack. After close, ask `of learn` (project + OF), not the review-role ask. Self-praise is not review. Not a new close gate.
- Same beat: **must ask** once for agent-band `1-4` / `5-10` / `10-50` + optional multi-model; store `of patch --agent-band` / `--multi-model`. That store sets `caps.max_children` to 4, 10, or 50. Children default medium. Do not re-ask each wave. Host RAM suggests a band (`of doctor` `ram_total_gb`); the suggestion is not the cap until stored.
- **Must ask** once: "What measurable outcome closes this, beyond the ticket?" `outcome: main CI green and install.sh --from-release verifies` — not "merge the PR". Children never rewrite it. Not a close gate. Not a new ORDER key.
- Write `docs/plans/<owner>/sources.md` (SourcesList: tool + path or command) and pack one explorer first. The explorer proposes packs. You do not route tickets. Small fields skip this. Walk: [docs/demo/sources-triage.md](docs/demo/sources-triage.md).
- Prefer documenting tools (SourcesList, harness skills, CONTEXT paths) over new `--role` values; roles stay write/review partitions ([role audit](docs/audit/roles-and-tools-402.md)).

Code is a liability. Think DELETE, not add. Same capability with less code. No new verb.

</details>

---

## Mid-flight, the plan can change without dying

The plan absorbs three kinds of change and keeps its shape:

- **You intervene.** `of spec --amend` dates the new ask into SPEC.md; the original stays. `of patch` rewrites constraints or done-when. The next packet already carries the new field.
- **A child reports the field is wrong.** `status=threshold` plus evidence stops spawn in that wave. The leader patches ORDER. The child does not widen the mission on its own.
- **A child finds something the plan missed.** Its `constraints+` / `done_when+` escalate (spawn blocked); child notes land in `waves/<n>/integrations/observations.json`, not ORDER. The leader reads them, runs `of patch`, and `of next-wave` is born from the residual, not from a fresh brief.

Children propose. Only the leader writes mission. Amendments are dated and auditable.

Two unrelated missions in the same working tree are sibling fields. `of new` opens another field (an unrelated epic). `of new --parent` opens a phase of the bound epic; `of close` returns ACTIVE (not `of merge`). Same product on this ORDER: `of patch` / `of spec --amend`. `of fields` marks `.orderfield/ACTIVE` with `*` (`of fields --json` is the dashboard object). `of resume` with multiple unmatched open fields prints a roster (exit 2) — pick `--field` / `OF_FIELD`. The kernel does not prompt. It does not lock product files.

---

## Install

For manual SHA-256 verification, fetch the archive and `SHA256SUMS` from `releases/download`, then set `ORDERFIELD_ARCHIVE` and `ORDERFIELD_SHA256SUMS` as shown in [PUBLISH.md](PUBLISH.md). Unpinned `npx skills add` is outside the trusted install path.

That lands `~/.local/bin/of` and the skill copies. First close is [below](#first-close): `init` → pack → residual → `of contrast` → `of close --checklist` → `of close`. One sitting wrapper: [docs/demo/mortal-install.md](docs/demo/mortal-install.md).

From a checkout you already trust (local tree, not a remote pin):

```bash
./install.sh
# ensure ~/.local/bin is on PATH
of doctor    # must print ok
```

<details>
<summary><strong>More install options</strong></summary>

<br>

```bash
# generic path only — Windsurf, Cline, Aider, a custom TUI, tomorrow's CLI
ORDERFIELD_REF=v1.15.3 bash install.sh --global --from-release --generic

# this repo only
./install.sh --project
```

Literal project install is safe from the checkout root. The installer canonicalizes the base and snapshots the source outside the destination. It avoids recursive `.agents` copies and creates an absolute project-local `.local/bin/of` target.

`install.sh --global` also installs `~/.local/bin/of` → the **installed** skill copy (`~/.agents/skills/orderfield/scripts/of.py`). Check that `~/.local/bin` is on your `PATH`. Do not point `of` at a disposable checkout; that breaks reference-load for `CHILD.md`.

Python 3.11+ (3.9 and 3.10 are end-of-life; `scripts/of.py` refuses older interpreters with one line). No pip packages.

</details>

Host skill discovery only — unpinned; **not the trusted** path; does **not** create the `of` CLI:

```bash
npx skills add pedroknigge/orderfield -g -y --full-depth -s '*' -a '*'
```

This source package exposes both `orderfield` and the shorter `of` alias. `--full-depth -s '*'` is required because the primary skill is at the repository root and the alias is nested; the release gate verifies that discovery finds both.

Where it lands:

| Agent | Skill path |
|---|---|
| Any / unknown | `~/.agents/skills/orderfield` **(generic)** |
| Claude Code | `~/.claude/skills/orderfield` |
| Codex | `~/.agents/skills/orderfield` + pointer in `~/.codex/AGENTS.md` |
| Cursor | `~/.cursor/skills/orderfield` |
| OpenCode 2 | `~/.agents/skills/orderfield` (v2 global compatibility source; `~/.config/opencode/skills` also works). The `~/.opencode/skills` copy serves v1 |
| Orca | `~/.orca/skills/orderfield` |
| Grok | `~/.grok/skills/orderfield` |
| Qwen | `~/.qwen/skills/orderfield` |
| Antigravity (`agy`) | Global `~/.gemini/antigravity-cli/skills/orderfield`; Shared `~/.gemini/skills/orderfield`; `~/.gemini/config/skills/orderfield` optional legacy |

Those HOME dest copies load in every working tree. A clone or checkout that already has an open `.orderfield/` still auto-continues (rule 0). Operator risk, not a feature to gut. Pause/stop/close only.

Then invoke `/orderfield` or `/of` in the host. A harness name by itself is not a trigger.

---

## First close

First close, from the **project you want to orchestrate**. The user's brief is the contract — pass it with `--source` / `--source-file` (never write `PROMPT.md` at the project root). If the user said only `dale` / `do it` pointing at prior chat, `--source` is that prior request, not the go-ahead. Do not implement in the leader tree. A human sitting is minutes, not a stopwatch claim.

```bash
of init --mission "decidable architecture for a pricing tool" --phase explore \
  --source "the pricing tool must print a price table from the CLI"
# binding requirement IDs come from the brief; extract finds LEASE-/AUDIT-/HTTP-/CLI- prefixes, misses go to --add
# --add leaves the ID visible in SPEC.md (dated binding line if missing; original brief stays)
of spec --add CLI-001 --surface contract --text "the CLI prints a price table"
of pack --slice "map pricing models, do not choose the phase" --role explorer \
  --child-id explorer --owns-requirement CLI-001
# second implementer: disjoint --owns-path is not enough (one HEAD/index)
# of pack --role implementer --owns-path src/http.py --owns-requirement HTTP-001
# of worktree add --child-id <id> for each, or run them in series
of spawn --adapter generic --packet .orderfield/waves/001/packets/explorer.json
# no OF_AGENT set -> handoff mode: paste .orderfield/waves/001/prompts/explorer.md into any agent.
# The child writes the residual, echoing the packet identity. Simulated here:
python3 - <<'EOF'
import hashlib, json, os
p = json.load(open(".orderfield/waves/001/packets/explorer.json"))
ref = ".orderfield/work/scratch/explorer/notes.md"
os.makedirs(os.path.dirname(ref), exist_ok=True)
open(ref, "w").write("CLI-001 pricing models mapped\n")
digest = hashlib.sha256(open(ref, "rb").read()).hexdigest()
r = {k: p[k] for k in ("packet_id", "packet_hash", "order_id", "order_rev", "wave", "child_id", "role")}
r.update(status="done", result_ref=ref,
         residual={"wants_to_change": [], "evidence": "CLI-001: pricing models mapped\nartifact_sha: "+digest+"\nrollback: git checkout -- "+ref, "proposed_patch": None},
         metrics={"uncertainty": 0.1, "divergence": 0.0, "tool_failures": 0, "novelty": False})
json.dump(r, open(".orderfield/waves/001/residuals/explorer.json", "w"), indent=2)
EOF
of collect --wave 1
of integrate --wave 1
# CLI-001 is a public surface. The explorer cannot stamp it. The kernel runs
# the surface outside that child; true / a unit cite do not count.
printf '%s\n' 'print("price table")' > price_cli.py
of spec --verified-contract CLI-001 --run "python3 price_cli.py"
of contrast    # one-pager + JSON; CLOSE BLOCKED while MISSING / VERIFIED_INTERNAL / PAIR; RESOLVED here
of close --checklist  # contrast + residual empty; does not stamp
of close       # refused until contrast is RESOLVED and residual is empty
of status
```

`tests/test_quickstart.py` extracts this block from the README and runs it from a fresh temp directory. Every command must exit 0, so the loop cannot drift from the kernel.

90-second demo of the amnesia + threshold residual case: [docs/demo/README.md](docs/demo/README.md).

Returning session: `of resume` first (ORDER exists → continue in-flight; do **not** re-init). The live wave is reconstructed from `state.wave` plus packets/residuals — stale `session.json` does not win. A unique open field prints `auto_continue yes` even when `OF_SESSION_ID` differs from `ORDER.origin.session_id` (origin is provenance, not authority). A clone or checkout of an open `.orderfield/` plus those HOME dest skill copies is the same auto-continue — operator risk, not an escape. Optional `of checkpoint --summary "…"` stores a one-screen leader note. Resume does not auto-spawn or dump logs. `of init` without `--force` dies while a field exists.

`of resume` prints `next`. With binding requirements, a red check (`.orderfield/checks/<id>.json` with `"pass": true`) stays on the same child until that file is green. Two red waves on that id escalate (`spawn_blocked`) instead of opening a sibling. After `of patch` bumps the rev, the same child is retried. Every active requirement green prints `STOP`. No requirements: the legal next stands.

While a wave flies: `of progress` prints one row per requirement (verified, in progress, needs proof, unassigned, needs attention) and one per child. `of progress --follow` prints each change. It has no time limit: it ends when every child ended, or at once with exit 2 when one needs the leader. `of spawn` watches signs of life (output, scratch writes, CPU), not a time budget. It prints a report the moment the child ends, and exits 1 when the child failed. It stops a child that shows no sign for 30 minutes (`--hang-seconds`). `of stop --child-id ID` ends exactly one child.

When a child ends, `of spawn` prints the state of each requirement that the child owns. `of stop --child-id ID` ends one child.

`of pulse` (or `of pulse --watch`) is a read-only activity heuristic. `of pulse --wait [--timeout N]` polls bounded until no children are in flight or the timeout expires. Defaults: 60s; exit 0 idle/settled; exit 2 timeout while in flight. It is not a daemon. `--watch` exits when idle (prints next; do not sleep). Exit 2 on STALE so scripts can alert. Pulse does not walk the repo for verdicts (spawn metadata + scratch only) and does not mutate ORDER, state, session, or wave artifacts.

Opt-in notifications: set `OF_NOTIFY_CMD` to a shell-quoted argv. It runs without a shell (`shlex.split`, 5s timeout). It receives one bounded, redacted JSON event on stdin after a spawn settles, a successful collect, or a successful close. Failures are a best-effort warning, never change the command exit, and children never trigger the hook (`OF_CHILD` / `OF_HANDOFF_CHILD`). `of spawn --json` / `OF_JSON=1` also emits `spawn_progress` events on stderr during the wait. See [docs/events.md](docs/events.md).


---

## Uninstall

Remove both package skill names when they were installed with `npx skills`:

```bash
npx skills remove orderfield -g -y
npx skills remove of -g -y
```

Or the classic uninstaller (removes skill copies, the `/of` alias dirs, the Codex pointer block, and `~/.local/bin/of`). Download and SHA-256-verify `install.sh` from the same release assets (see Install / [PUBLISH.md](PUBLISH.md)), then:

```bash
bash "$verify_root/install.sh" --uninstall
```

From a checkout: `./install.sh --uninstall` (or `--project` / `--root PATH` to match how you installed).

Project-local ORDER state (`.orderfield/` in a working repo) is left alone — uninstall only removes the skill install.

---

## What the kernel enforces — and what it does not

Named adapters and generic mode transport the same disk protocol. The Haken “slow field constrains the fast” picture is an analogy, not a science claim — slaving-by-contract through `of`, not a jail. See [references/principles.md](references/principles.md).

**Enforced when work goes through `of`:** public JSON schemas, atomic writes, a lock for CLI field mutations, and pack caps. It also enforces packet identity, residual binding, guarded transitions, and idempotent integration replay. It enforces spawn blocking and the closed regime menu. Since 0.9.0 it enforces a causal WAL (no mtime ordering; clone/copy safe; fails closed as `wal-broken`). It adds a closed child lane (residual `constraints+` / `done_when+` escalate, never land), a collect gate (`ScopeWrite`, receipts, pins, one writer per packet), and `CLOSE.json` bound by sha256.

**Cooperative, not prevented:** roles, same-harness choice, truthful metrics, and writes outside the CLI remain protocol. A same-OS-user process can hand-edit `.orderfield/`. The WAL makes it visible (`LIVE!=CURRENT`, quarantine, refusal). By default, the WAL authenticates it with the per-field leader-key HMAC (shipped 0.9.1; v2 binds file contents in 0.9.4). The standing limit is that a same-user child can read the on-disk key in default mode. A correctly chained generation it signs is not detected unless the host sandbox hides the key. These stay deferred in [roadmap](docs/roadmap.md): external key, epoch/takeover and `--if-rev` CAS. `refuse_child_forge` covers the spawn ancestry, not a handoff child or unrelated process: a guard, not auth. Threat model: [external-brief](docs/external-brief.md#threat-model). Detect/doctor PATH is inventory, not credentials or session authority. It does not lock product files, auto-create worktrees, attest metrics, or police a disobedient child. `of worktree` is an opt-in helper — a worktree/process bound is an honesty surface, not a security guarantee or a jail.

Token accounting and the reserved `scale_up` / `scale_across` enums were removed in 0.9.12 (W7b). `budget.seconds` is an estimate for `of status` and never stops a child; `of spawn --timeout` is the optional hard limit. The kernel does not score residuals or vendor spend, and it does not switch a model.

Orca (and every other harness) starts and stops processes. It must not choose the phase, patch the mission, or invent a regime.

```
  escalate_up   of patch --<flag> (rev must exceed N), then next-wave — not a stop
  scale_out     same role, more copies
  hold          wait (closed wave with done_when open — of phase stays explicit)
  phase         only when done_when is closed. still `of phase`
  human         3 waves asking to change the mission, or cap exhausted while the wave is not all_done
```

The kernel owns that menu. Tests prove it: `python3 -m unittest discover -s tests -v`

Not [FredinaLuokose/orderfield](https://github.com/FredinaLuokose/orderfield). Unrelated 10 KB dump — this is `pedroknigge/orderfield`.

---

## Generic mode

Named adapters: `claude`, `codex`, `cursor`, `opencode`, `orca`, `grok`, `agy`, `qwen`.

Everything else is generic.

```bash
# you have a CLI
export OF_AGENT="my-agent --headless"
# quote paths with spaces: OF_AGENT='my-agent --add-dir "/path/with spaces/.git"'
of spawn --adapter generic --packet PACKET.json

# you do not — handoff
of spawn --adapter generic --packet PACKET.json
# writes .orderfield/waves/NNN/prompts/<id>.md
# paste it into any agent; the child writes the residual JSON
```

If `of detect` finds nothing (`present: none`), implicit spawn **refuses** and a second pack WARNs (`SpawnAdapterMissing` / HOLD). It also refuses when CLIs are on PATH but nobody named one: use `--adapter`, `of patch --harness`, `OF_ADAPTER` or `OF_AGENT`. A detected session harness also counts. Explicit `--adapter generic` without `OF_AGENT` stays the paste-handoff path. That is same-session, not a spawned child wave. Cloud hosts with no CLI are single-session only.

Every adapter (generic included) honours `OF_TRUST` — residual packs default to the write-floor (`auto-edit`). Explicit `OF_TRUST=conservative` is the opt-out. `yolo` is the only bypass and is never implied. `OF_TRUST=yolo` and `OF_SPAWN_ENV=inherit` are audited operator actions (`OperatorAction`), not silent defaults. Spawned children get an environment allowlist, not the parent environment. agy/grok spawn isolate host global MCP by default (`HostMcp`); `OF_SPAWN_MCP=inherit` opts in (ask). opencode children run `--standalone --archived` (fresh server per child, out of session lists) and default to `OPENCODE_DISABLE_FREE_MODELS=1`. Free endpoints may train on request data, so an unconsented spawn fails loudly instead of silently training on your repo. `OF_SPAWN_FREE_MODELS=1` opts in. Every kernel failure is one line — `of: error: <kind>: <message>`, exit 1; `OF_DEBUG=1` shows the traceback, Ctrl-C exits 130.

---

## Compared-to

Same category as [planning-with-files](https://github.com/OthmanAdi/planning-with-files): a disk plan that survives `/clear`. Different product: an authority kernel through `of` (cooperative CLI, not a jail), not three markdown files plus hooks.

| | planning-with-files | Orderfield |
|---|---|---|
| Punch | Context dies; the plan does not | Anyone can persist a plan; only the leader may change it |
| Surface | `task_plan.md` / `findings.md` / `progress.md` + hooks | `.orderfield/` ORDER + SPEC; packets; residuals |
| Who may change the plan | Agent + hooks (optional attest) | Leader / `of patch` |
| Enforcement | Convention + Stop hook | Schema + causal WAL + lock + collect gate through `of`; `refuse_child_forge` is a cooperative guard, not a sandbox |
| Close | Checkboxes / Stop gate | Contrast + empty residual + `CLOSE.json` |
| Harness | 60+ via Agent Skills + hooks | Native adapters + generic (not convention alone) |

Do not "catch up" by becoming markdown+hooks, a jail, a token budget, a process supervisor, a bot org, an invented runtime-ownership layer, or `of merge`.

| | Orchestrates | Orderfield is instead |
|---|---|---|
| **planning-with-files** | Disk markdown + hooks that re-inject a plan after `/clear` | Who may change the plan. Persistence is not authority. |
| **Orca** | Work: process bus, workers, gates, DAGs | Authority over the plan. Orca may transport a packet; it must not choose the phase, patch the mission, or invent a regime. |
| **AWS CAO** | A supervisor plus specialized workers | Not a vendor primitive. Uses CLIs already on PATH (detect ≠ credentials or session authority). |
| **Claude Agent Teams** | A vendor fleet inside one harness | Portable across PATH-present CLIs. Default is same-harness. The ORDER remains if you turn Claude off. |
| **CrewAI / LangGraph** | An LLM graph: nodes, edges, tools, memory | Not an LLM graph. Children are coding CLIs with packets. |
| **Dual-harness skills** | Which runtime does the work | Who may change the plan. Multi-harness only if the user asks. |
| **Grok Bot** | Persistent domain bots, shared Notion, auto-merge | Stay-on-the-run + written contrast. Not a bot org. [external-brief.md](docs/external-brief.md) |

---

## Commands

The loop you type: `init` → `pack` → `spawn` → `collect` → `integrate` → `contrast` → `close`. Returning: `of resume` (prints `next`). Health: `of doctor`. Doctor is local-only by default (no `gh`, repo metrics, or network). `of doctor --online` adds the repo block (revert and rewrite counts for this checkout). That block is not a score and does not change ok, WARN, or FAIL. Closed unarchived fields print an informational `next: of gc --archive-field <id>`. Full flag list: `of --help` (verbs grouped by lifecycle; an unknown verb suggests the closest verb and its help). Leader procedure: [SKILL.md](SKILL.md).

| Command | Purpose |
|---|---|
| `init` | create `.orderfield/ORDER.json`; `--source` / `--source-file` copies the brief to `SPEC.md` (never `PROMPT.md` at the project root) |
| `resume` | one-screen continuation from disk; prints `next`. Does not auto-spawn |
| `status` | field, wave, caps, in-flight; `--json` is the dashboard object |
| `detect` | harness CLIs on PATH (present/missing; PATH≠auth) |
| `doctor` | local prereqs; PATH ≠ auth/ready; local-only by default; `--online` adds repo revert and rewrite counts (not a gate) |
| `pack` | build a slaving packet (`--owns-requirement` / `--owns-path`). `--explain` dry-runs, does not write |
| `spawn` | launch a child, or generic handoff |
| `collect` | validate residuals for a wave; `MISSING` per absent child, exit 2 |
| `integrate` | reduce residuals and choose a regime |
| `contrast` | review gate: one-pager + JSON. CLOSE BLOCKED while open |
| `close` | stamp SPEC closed; refused until contrast is RESOLVED and residual is empty. `--checklist` prints that proof and does not stamp. Exit 2 when that checklist is blocked. Exit 3 when a review witness is missing or a changed path lacks later review coverage |
| `new` / `fields` | sibling fields in this working tree; `--json` dashboard |
| `patch` | explicit ORDER patch (`--done-when` = current phase; `--done-when-mission` = stable mission list; `--evaluator-consent yes\|no`; `--harness`) |
| `spec` | list/add/extract/verify/amend; `--verified-contract` closes a public surface |
| `handoff` | write the prompt file; without `--packet` is the mid-epic field packet |
| `issue` | auto-report of kernel defects to `pedroknigge/orderfield` after HITL confirm (`--dry-run` is not HITL) |

Other verbs (`progress`, `stop`, `models`, `unpack`, `render`, `phase`, `next-wave`, `pulse`, `checkpoint`, `learn`, `wave`, `validate`, `retain`, `gc`, `migrate`, `worktree`, `spec-diff`, `eval`) stay in `of --help` and [SKILL.md](SKILL.md). `of learn --checks` proposes actions when a claim recurs in two fields. Claims with a measurable repair can generate a check. `of learn --accept ID` writes the selected proposal.

Outside the kernel (stdlib, optional): `python3 scripts/bench_of.py --quick --json` (doctor/pulse/resume/help timings + WAL bytes per commit; `--runs 50 --packs 50` for the scale probe; `--scale-gate` enforces the N=50 read thresholds). Also: `python3 scripts/bench_token_diet.py --before-ref main --json` (blind A/B stdout diet vs a checkout: bytes, requirement rows, parity, `after_better`). Run `python3 scripts/session_budget.py <grok-session-dir>` for the cut verdict from `usage.json` + `grok-session-tally`. Use `python3 scripts/of_dashboard.py --root . --out dashboard.html` for a read-only single-file HTML from `of fields --json` + `of status --json`; inline CSS, no JavaScript, escaped values. Release 1.14.0 is documented in [CHANGELOG.md](CHANGELOG.md). It adds supervision by signs of life, `of progress` and `of stop`, and runs proof commands again at close; it contains behavior changes. Release 1.13.3 is documented in [CHANGELOG.md](CHANGELOG.md). It ships the capability docs and skill reference sync with no kernel behavior change. Release 1.13.2 is documented in [CHANGELOG.md](CHANGELOG.md). It accelerates the CLI read/write path, process identity, and doctor with no new verb, schema, or regime. Release 1.13.1 is documented in [CHANGELOG.md](CHANGELOG.md). It adopts the ASD-STE100-aligned writing standard for internal docs and `of` human text. `docs/design/writing-standard.md` defines the rules, `docs/glossary.md` holds approved terms and the avoid list, and `scripts/check_writing.py` lints prose and human string literals. The gate runs in `scripts/validate-skill.sh`; machine output is unchanged (`docs/plans/ste100-standard/after.md`). Release 0.13.0 is documented in [CHANGELOG.md](CHANGELOG.md). The token-diet cut adds compact mutating `of spec` (`--verbose` restores rows), `of contrast --brief` / `of resume --brief`, and the ≤2 KB `references/leader-card.md` + one-verb read diet. It also adds the measured Grok session-budget recipe + polling rules. It ships the blind A/B bench/guard tools (22,832 → 15,620 stdout bytes, 95 → 32 rows, `after_better: true`; `docs/plans/token-diet-1223/after.md`). Release 0.12.4 is documented in [CHANGELOG.md](CHANGELOG.md). It covers #476 replay ESCALATE and empty-wave next-wave repair. `DiscoveryReplay` counts every `escalate_up` wave report for the wave's requirements even when the reason names a field residual. `of next-wave` accepts an empty unintegrated wave while still refusing a wave with packets. Release 0.12.0 is documented in [CHANGELOG.md](CHANGELOG.md). Implementer packets without `--verify-cmd` print an advisory `implementer_verify_cmd` note. Native Codex worktree spawns point the child at the absolute field contract. `of status --json` copies optional `residual.usage` as `reported_usage` provenance only. [docs/harness-budget-handoff.md](docs/harness-budget-handoff.md) is the harness session-budget → handoff recipe. The 0.11.1 audit closure and the 0.11.0 scale line stay. #464 covers unchanged tracked, untracked, and ignored dirty-baseline collect with churn refusal. #459 covers case-folded owns-path dedupe and collect matching on Darwin/Windows. #460 covers dir_fd pinned leader-key plus WAL synced/blob/hardlink writes. The 0.11.0 scale line adds one authenticated WAL snapshot per command (50 children: `resume` 1.14 s → 0.087 s, `status` 2.18 s → 0.093 s, `doctor` 0.79 s → 0.136 s). It also adds compact `of resume` at scale (2,613 B, full detail in `--json`), one-batch child-forge ancestry guard, fast in-process CLI test runner, and verb-split skill appendix. Before/after measurements are in [docs/plans/scale-100x/after.md](docs/plans/scale-100x/after.md); the WAL hardlink-reuse limits are in [docs/architecture.md](docs/architecture.md) and [docs/audit/invariants.md](docs/audit/invariants.md).

CLI mutations in `MUTATING_COMMANDS` (`init`, `new`, `pack`, `unpack`, `collect`, `integrate`, `phase`, `patch`, `next-wave`, `migrate`, `spec`, `checkpoint`, `close`, `gc`) hold `.orderfield/field.lock`. Read-only `of spec` is a view read: it skips the lock and child-forge refusal, and binds the shared verified view. `spawn` / `handoff` / `learn` / `worktree` write artifacts without that wrapper. A field residual (`mission` / `phase` / `constraints` / `done_when` / `workspace`) → `escalate_up`. Spawn of that wave is forbidden until you patch and `of next-wave`.

---

## Docs

Hub for agents: [AGENTS.md](AGENTS.md). Code wins over narrative.

| Start here | Role |
|-----|------|
| [SKILL.md](SKILL.md) | Leader procedure (`/orderfield`, `/of`) |
| [CHILD.md](CHILD.md) | Child contract |
| [docs/external-brief.md](docs/external-brief.md) | One-pager + threat model |
| [docs/architecture.md](docs/architecture.md) | Kernel shape; `MUTATING_COMMANDS` lock set |
| [docs/troubleshooting.md](docs/troubleshooting.md) | Field failure recovery |
| [docs/audit/claims-matrix.md](docs/audit/claims-matrix.md) | Docs vs code audit |
| [docs/roadmap.md](docs/roadmap.md) | Current line + deferred work |
| [docs/roadmap-history.md](docs/roadmap-history.md) | Shipped roadmap lines before the current line |
| [PUBLISH.md](PUBLISH.md) | SHA-256 pin / release gate |
| [CHANGELOG.md](CHANGELOG.md) | Release notes |
| [docs/CHANGELOG-archive.md](docs/CHANGELOG-archive.md) | Release log 0.9.0 and earlier |

Full index: [AGENTS.md](AGENTS.md). Vocabulary: [docs/glossary.md](docs/glossary.md). Compared-to: [above](#compared-to). Haken analogy (slaving-by-contract through `of`, not a science claim, not a jail): [references/principles.md](references/principles.md).

Portability test: turn the current harness off. Install the same skill in another one. The ORDER that remains keeps the same shape.

---

## Tests

CI runs the suite (including the README quickstart from a fresh temp dir) + `of eval --strict --kernel` + `validate-skill.sh` on ubuntu/macos × Python 3.11/3.13, plus a gitleaks scan (`.github/workflows/test.yml`). Actions are pinned to full commit SHAs with a `# vX.Y.Z` comment, the workflow runs with `permissions: contents: read`, and Dependabot bumps the pins weekly. Locally:

```bash
python3 scripts/run_tests.py --fast        # curated 8-module smoke tier (55 tests, ~3.1s)
python3 -m unittest discover -s tests -v   # full suite
./scripts/validate-skill.sh
of eval --strict --kernel
# validate-skill runs python3 docs/audit/check-claims.py (≤98% truth score; no theater on SKILL / /of / README)
```

That suite is **in-repo lab proof** (recovery evals, unittest, mortal-install C-127, claims-matrix). External dogfood stays Partial (C-153). Do not invent case studies. Reviewer path: [docs/external-brief.md](docs/external-brief.md#how-a-reviewer-re-runs-the-proof).
