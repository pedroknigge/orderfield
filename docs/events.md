# Kernel events (`of --json` / `OF_JSON=1`)

> Hub: [architecture.md](architecture.md) · Code: [`emit_event`](../scripts/of/field.py)

When `--json` is passed or `OF_JSON=1` is set, the kernel prints one JSON object per line on **stderr**. These are observe-only hooks for audit, CI, or leader tooling — not instructions to execute.

Every nonempty stderr line is exactly one JSON event object with an `event` key. Consumers and tests must `json.loads` each nonempty line. Filtering lines that merely start with `{` hides prose (`of: note — …`, `spawn exit=…`, `{not json`) and is not the contract. Wave notes that are prose in plain mode (`of: cost:`, `of: note —`, `spawn exit=`) become `warning` events under `--json` / `OF_JSON=1`.

`of models --json` selects the discovery report on stdout and leaves errors in plain text by default. `of --json models` also prints the JSON report and enables JSON events on stderr. `OF_JSON=1` enables stderr events independently.

## Vocabulary

| Event | When | Typical fields |
| --- | --- | --- |
| `pack` | After `of pack` | write path: `child_id`, `wave`, `residual`, `ok`; `adapter_hints` when the packet carries a consented hint. `--explain`: `explain=true`, `written=false`, `ok`, `verdict` (`ok` \| `advisory` \| `refuse`), `kind`, `chars`, `too_long`, `whole_phase` — no `child_id` / `residual` (nothing was packed) |
| `spawn_progress` | During the `of spawn` wait under `--json` / `OF_JSON=1` (stderr), before the final `spawn` event | A `StreamJson.milestone` note (claude/cursor/codex/grok streams plus opencode NDJSON `tool <name> [basename]` / `cmd <command>`): or a supervision line: `child_id`, `wave`, `kind`, `message` (bounded one-line, secrets and home paths redacted), `ok`. `kind` is `milestone`, `heartbeat` (each `OF_PROGRESS_SECONDS`, default 30, 0 = none), or a change of state: `quiet`, `active`, `hung`, `lingering`. `ok` is false only for `hung`. Plain mode emits no `spawn_progress` JSON; it prints readable `spawn progress <child>: ...` lines while running |
| `spawn` | After `of spawn` / generic handoff spawn path | `adapter`, `child_id`, `ok`, `outcome` (`ok` \| `done_without_residual` \| `residual_invalid` \| `nonzero_exit` \| `quota_exhausted` \| `timeout` \| `hung` \| `stopped` \| `missing_binary` \| `error` \| `dry_run`); `ok` is false when a schema-valid residual is missing (`done_without_residual`: no file; `residual_invalid`: a file that fails the gate); `quota_exhausted` is a documented quota or rate-limit stop with no schema-valid residual (HOLD, same packet, no retry); `exit` on ok/nonzero_exit/done_without_residual/residual_invalid/quota_exhausted, `timeout_s` on timeout, `hang_s` on hung (an interrupted spawn records `interrupted` and emits no `spawn` event), `mode: handoff` on the generic path; `operator_actions` (`yolo` and/or `inherit`) when those audited operator actions are set |
| `handoff` | After `of handoff` | Field packet (no `--packet`): same facts as `of handoff --json` (`HandoffReport.event_fields`) — `kind=field`, `next`, `in_flight`, `wave`, `do_not`, `ok`. Child `--packet` path: `kind=child`, `child_id`, `wave`, `ok` |
| `collect` | After `of collect` | `wave`, `ok`, `invalid`, `missing`, `total` |
| `integrate` | After `of integrate` | `wave`, `regime`, `ok` |
| `wave.advanced` | After `of next-wave` | `from_wave`, `to_wave`, `ok` |
| `wave.list` | After `of wave list` | `count`, `live`, `ok` |
| `wave.show` | After `of wave show` | `wave`, `live`, `ok` |
| `resume` | After `of resume` | `wave`, `field`, `in_flight`, `parked`, `next`, `auto_continue`, `ok`, plus the structured next (`NextPlan.machine`): `action`, `reason_code`, `label`, `detail`, `targets` (`[{child_id, packet, argv}]`), `inputs_digest`, `drift`; roster path uses `field=roster` and `next=NEW` when no field is open (`next=PICK` otherwise). `of resume --json` prints the same object on stdout (`v`, `ok`, `id`, …) |
| `patch` | After `of patch --from-current` (other patches emit no event) | `from_current=true`, `restored` (live paths restored from WAL CURRENT), `ok` |
| `bind` | A mutating verb in a tree with 2+ fields | `field`, `bound_by` (`--field` \| `OF_FIELD` \| `session` \| `ACTIVE` \| `unique` \| `unique-open`); plain mode prints `field=<id> bound_by=<how>` on stderr |
| `status` | After `of status` | same facts as `of status --json` (`StatusReport.event_fields`): `kind`, `id`, `wave`, `field`, `in_flight`, `in_flight_detail` (includes `progress`; `outcome` when `quota_exhausted`), `next`, `spawn_blocked`, `signal`, `packed_age`, `spec_hash`, `requirements`, `efficiency` (`propose` / `reason` / `consent` / `scored`; not a token ledger), `ok`; roster/no-ORDER use `kind=roster` / `kind=no_order` |
| `new` | After `of new` | `field`, `ok`; `parent` when `--parent` stamped |
| `fields` | After `of fields` | same facts as `of fields --json` (`PackRoster.event_fields`): `count`, `open`, `closed`, `archived`, `active`, `in_flight`, `packs` (`field`, `child_id`, `wave`, `role`, `residual`, `age_s`, `packet`), `ok` |
| `checkpoint` | After `of checkpoint` | `ok` |
| `contrast` | After `of contrast` | `verdict` (`OPEN` \| `RESOLVED`), `ok`, `gate` (`CLOSE_BLOCKED` \| `RESOLVED` \| `CLOSE_SKIP`), `rows`, `blocking`, `coverage`, `spec` / `spec_hash`, `intent`, `errors`, `next` — same facts as the stdout one-pager / JSON. `--diff` changes the human renderer only (`ContrastDiff`); the event stays `ContrastReport` |
| `close` | After `of close` | write path: `rev`, `spec_hash`, `done_when_closed`, `ok`; `parent` when ACTIVE returned; `written=true`, `residual_empty`; `scratch_wiped` count after the stamp. `--checklist`: `checklist=true`, `written=false`, `ok`, `contrast`, `residual`, `in_flight`, `in_flight_ids`, `evaluator`, `evaluator_ids`, `evaluator_roles`, `next` — no stamp, no wipe. `evaluator` is ask-only status, not a close gate |
| `unpack` | After `of unpack` | `child_id`, `wave`, `ok` |
| `phase_override` | After audited `of phase --force` | override record fields |
| `pulse` | Each in-flight child in `of pulse` | `child_id`, `verdict`, `age_s`, `wave`. Child verdicts use spawn metadata and scratch only — no repo mtime walk. `--wait [--timeout N]` (default 60s) polls bounded until idle or timeout; exit 0 idle/settled, exit 2 timeout while still in flight; not a daemon |
| `child_report` | When a child of `of spawn` ends, for any outcome | `ok`, `child_id`, `wave`, `outcome`, `state`, `reported` (residual status), `elapsed_s`, `cause` (the harness error text of a failed run), `changed` (count), `requirements` (`{id: state}`), `summary` (`total`, `verified`, one count per group) |
| `progress` | After `of progress` | `wave`, `summary`, `children` (`{child_id: state}`) |
| `stop` | After `of stop` | `child_id`, `wave`, `pid`, `reason` |
| `eval.completed` | Each `of eval` case | `id`, `status`, `ok`, optional `error` |
| `gc` | After `of gc` | `dumped`, `ok`; `orphans` count when explicit gc records packed-child receipts; `action` / `field` on `--keep-field` / `--archive-field` / `--drop-field` |
| `doctor` | After `of doctor` | `ok` (field/kernel); `ok_field`; `ok_skills` (skill SKEW is advisory); `leftover_worktrees` (orphaned `of worktree` count vs settled children; advisory WARN, not Orca poll); `audit_over` (tree audit OVER or fat scratch; advisory WARN, not FAIL); optional `ram_total_gb` / `ram_avail_gb` / `suggested_band` (`HostRam`; suggestion; stored band sets max_children); local-only by default: no `gh`, repo metrics, or network — `repo` / `pr` are `skipped`; `--online` runs repo metrics (`repo` / `pr` `measured` or `skipped`); `repo_window_days`; `revert_count` / `revert_total`; `rewrite_count` / `rewrite_total`; `rewrite_definition` or `rewrite_note`; `pr_count` / `pr_total`; `pr_note` (repo counts do not change `ok`). Closed unarchived fields print an informational `unarchived <id> ... next: of gc --archive-field <id>` line; no automatic delete or move |
| `migrate` | After `of migrate` | `applied`, `ok` |
| `learn` | After `of learn` | `action` (`save` \| `list` \| `forget` \| `promote`), `ok`; `kind`/`id` on save/forget/promote |
| `issue` | After `of issue` | `action` (`create` \| `search`), `repo` (`pedroknigge/orderfield`), `ok`; `dry_run` on create and on search preview |
| `warning` | Non-fatal note that would be prose in plain mode | `ok: true`, `kind`, `message` (one bounded line; secrets and home paths stripped). See kinds below. |
| `error` | A deliberate refusal (`die`, `kind: refused` or a named kind) or an unexpected exception at the CLI boundary in `main()` | `ok: false`, `kind` (`refused`, `review-undecided` for `of close` exit 3, `child-forge` for `of learn --protocol/--promote` under `OF_CHILD`, `issue` for `of issue` (HITL missing, gh missing/unauth, OF_CHILD submit, create/list failure), `budget.seconds` when `of pack --seconds`, the packet `budget.seconds`, or `of spawn --timeout` is not a positive integer, `slice.phase` when `of pack --slice` is a whole-phase slogan, `learning.lines` when `of learn` exceeds the hard line dump bound, `wal-broken` when the WAL chain cannot be trusted (missing `wal/` of a field that committed before, at any rev, torn/zeroed CURRENT, rewritten head MANIFEST) until the leader re-runs with `OF_WAL_ADOPT_LIVE=1`, `child-forge` also for `of pack` / `of unpack` / `of spawn` from a child, `wal-crash` test-only, or the exception class), `message` (one sanitized line, secrets and home paths redacted) |

`warning.kind` values:

| kind | When |
| --- | --- |
| `learning_skipped` | Learnings skipped on load (no provenance / schema failure); once per unchanged skipped-set fingerprint |
| `cost_unmeasured` | Pre-spawn cost disclaimer (`of spawn`) |
| `slice_long` | Pack slice at/over the advisory char threshold, emitted after the packet is written; names split/constraints/`of unpack` fix path. A later refuse (stale packets, owns_path overlap) does not claim write-success. Whole-phase slogans are `error` `slice.phase`, not this warning |
| `learning_long` | Learning text over the advisory char threshold; still stored. Names `work/scratch/leader/<file>.md` plus a short pointer. Chat-dump line count is `error` `learning.lines`, not this warning |
| `learning_no_cite` | Learning text names no path, test, fixture, or sha; still stored. A cite-less lesson is problem-only memory. The cite is advisory like `learning_long`; `error` `learning.lines` stays the only hard refuse |
| `order_rev_stale` | `of spec` identity bump (`--add` / `--amend` / …) will stale N live-wave packets; a child without a residual can no longer be re-spawned |
| `owns_path_prior` | Pack `--owns-path` was owned in a prior wave |
| `owns_path_empty` | Implementer pack omitted `--owns-path`; packet still written. Names unpack + re-pack fix |
| `owns_path_incomplete` | `--owns-path` does not cover a slash-containing path named in `--slice`; packet still written. Names unpack + re-pack fix |
| `requires_tool` | Pack `--requires-tool` will refuse some adapters |
| `trust_conservative` | Conservative print-mode child owns paths / is implementer |
| `write_floor_unsupported` | Write-floor default / `auto-edit`/`auto` on an adapter with no documented non-yolo write mode (named next) |
| `host_allowlist` | Claude `.claude/settings.local.json` deny may block `.orderfield/` (advisory; file not edited) |
| `operator_action` | Spawn selected `OF_TRUST=yolo` and/or `OF_SPAWN_ENV=inherit` (audited operator action; not a silent default) |
| `host_mcp` | Spawn selected `OF_SPAWN_MCP=inherit` so agy/grok load host global MCP (isolate is the default) |
| `spawn_in_flight` | `--force-spawn` overrides a started-only spawn whose recorded pid is not running |
| `spawn_exit` | Child process nonzero exit (`exit` field) |
| `process_kill` | Process-group / child kill hit `OSError` (not already-gone) |
| `cleanup` | Scratch `rmdir` hit `OSError` other than empty/missing |
| `mission_not_applied` | `of integrate --apply` saw a mission residual; mission is not auto-applied |
| `child_lane` | `of integrate` recorded child proposals that did not land in ORDER (`constraints+` / `done_when+` / notes / refused close or stamps / explorer patch) under `waves/<n>/integrations/observations.json`; the leader applies with `of patch` |
| `force_spawn` | `of spawn --force-spawn --reason` past `escalate_up` (`spawn_blocked`); message carries the reason |
| `spawn_claim_override` | `of spawn --force-spawn --reason` overrides a live handoff claim or scratch whose bytes differ from that packet's `scratch_bind` (second writer); message carries why + reason. A matching bind (same child_id, next wave) is not this warning |
| `adapter_pin` | `OF_ADAPTER` disagrees with `ORDER.harness` and was ignored (the pin wins; `--adapter` overrides) |
| `wal_orphan` | A WAL generation that is not the single child of CURRENT (or has a corrupt MANIFEST, or competes as a sibling) was quarantined to `wal/orphans/`, never published |
| `wal_tamper` | Live snapshot-path files not in WAL CURRENT were quarantined to `wal/orphans/` |
| `wal_materialize` | Live cache restored from CURRENT after a crash post-flip (`MATERIALIZED.json` ≠ CURRENT), or a committed generation whose live materialize failed (exit stays 0) |
| `wal_current` | A reader saw a field that committed before (any ORDER rev) with no CURRENT, or a CURRENT generation that does not hash to its MANIFEST |
| `wal_adopt` | The leader adopted live files as the new chain head (`OF_WAL_ADOPT_LIVE=1`, `of init`, or `of migrate` of a pre-WAL field); readers note they show untrusted live files |
| `field_checkout_changed` | The field checkout changed while a child with its own worktree ran; the message names the paths. Another writer can be the cause, so this is a note and not a refusal |
| `notify_failed` | `OF_NOTIFY_CMD` hook could not be parsed, timed out (5s), failed to start, or exited non-zero; best-effort warning only, never changes the command's exit code, and never prints the hook argv or its output | `ok: true`, `kind: notify_failed`, `message` (bounded; hook failure class or exit code, secrets/home paths redacted) |

## Notification hook (`OF_NOTIFY_CMD`)

`OF_NOTIFY_CMD` is opt-in. Set it to a shell-quoted argv; Orderfield splits it with `shlex.split` and runs it **without a shell**, with a 5s timeout. The hook receives one bounded, redacted JSON object on stdin after a spawn settles, after a successful `of collect`, and after a successful `of close` (refused collect / close does not fire it).

The event payload reuses the kernel event names and names the outcome: `spawn` (`kind: spawn_settle`, `child_id`, `field` / `order_id`, `wave`, `adapter`, `outcome`, `ok`, `exit`, `residual_present`, optional `timeout_s`), `collect` (`kind: collect_ok`, `field` / `order_id`, `wave`, `child_id` / `child_ids`, `collected`, `invalid`, `missing`, `total`, `ok`), `spawn_quiet` (a live child with no sign of life for the quiet window: 5 minutes, or half of `--hang-seconds` when that is less), and `close` (`kind: close_ok`, `field` / `order_id`, `rev`, `spec_hash` prefix, `ok`, `done_when_closed`, `checklist: false`, `written`, `parent`, `scratch_wiped`). Values are bounded in depth/items/length and redacted (secrets and home paths stripped).

The hook is best-effort: a parse error, missing binary, non-zero exit, or timeout emits a `notify_failed` `warning` (plain prose `of: warning: ...` outside JSON mode) and the command keeps its own exit code. Children never trigger it: under `OF_CHILD` or `OF_HANDOFF_CHILD`, and for hooks spawned by a hook, the call is skipped; the hook's environment also drops `OF_NOTIFY_CMD` and the child markers so it cannot recursively trigger itself. It never receives the hook argv or its output in warnings.

## Example

```bash
OF_JSON=1 of resume 2>/tmp/of-events.ndjson
of --json pack --slice "…" --role explorer --child-id e1
```

Each nonempty stderr line is a standalone JSON object with an `event` key plus command-specific fields. There is no mixed prose on stderr in this mode.

## Errors

`of` never prints a Python traceback by default. Any exception that escapes a
command exits `1`; in plain mode the only output is one stderr line

```
of: error: <kind>: <message>
```

and under `--json` / `OF_JSON=1` the same failure is the `error` event instead:

```json
{"event": "error", "kind": "UnicodeDecodeError", "message": "'utf-8' codec can't decode byte 0xff in position 0: invalid start byte", "ok": false}
```

Under `--json` a deliberate refusal (`die`) is the `error` event with `kind: refused` and prints no prose line, so stderr stays one JSON object per line; in plain mode it is the redacted `of: <message>` line. argparse usage errors are unchanged. `KeyboardInterrupt` exits `130`. `of close` exits `3` with `kind: review-undecided` when a review witness is missing or a stale path lacks valid later coverage by the same role. Open findings do not. A field with no review child does not. `--checklist` prints, then uses that same exit. Exit `2` stays a blocked checklist (contrast or residual). Exit `1` stays other refusals. `OF_DEBUG=1` re-raises
with the full traceback for debugging.

Process-kill and scratch-cleanup `OSError` in `scripts/of/cli/wave.py` are `warning` events (`kind: process_kill` / `cleanup`) instead of a silent swallow. The message is bounded, redacted, and does not include home paths. `ProcessLookupError` (already gone) and expected empty-scratch `ENOTEMPTY`/`ENOENT` stay silent.

## Not covered

Product-file writes, harness transcripts, and child obedience are **not** kernel events. Slaves that bypass `of` leave no event trail by design.
