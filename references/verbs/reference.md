# Leader procedure — reference, flags, paths

Product surface: [README.md](../../README.md) (planning-with-files contrast, first close). Haken analogy is slaving-by-contract through `of`, not a jail. Child contract: [CHILD.md](../../CHILD.md). Invariants: [principles.md](../principles.md). Adapters: [adapters.md](../adapters.md).

In-repo lab proof is re-runnable (`of eval --strict --kernel`). External dogfood stays Partial (C-153). Do not invent case studies. Reviewer path: [docs/external-brief.md](../../docs/external-brief.md#how-a-reviewer-re-runs-the-proof).

## Where things live

| Thing | Path |
|---|---|
| Canonical field | `.orderfield/ORDER.json` (legacy single field) or `.orderfield/fields/<id>/ORDER.json` |
| Binding specification | `SPEC.md` in the field home (original + amendments). Never `PROMPT.md` at the project root. |
| Spec history | `.orderfield/spec-log/` (previous SPEC snapshots; dumped after 7 days) |
| Wave / cap state | `.orderfield/state.json` |
| Session snapshot | `.orderfield/session.json` (facts: wave, last_cmd, in_flight, updated_at; optional `summary` from `of checkpoint --summary`). Forbidden to slaves like `state.json`. |
| Wave packets | `.orderfield/waves/NNN/packets/` |
| Residuals | `.orderfield/waves/NNN/residuals/` |
| Slave scratch | `.orderfield/work/scratch/<child_id>/` |
| Plan-doc sync dump | `.orderfield/work/scratch/leader/DOCS_SYNC.md` — Mode B ledger; ask to promote. `PlanDocSync` |
| Protocol learnings | `~/.cache/orderfield/learnings.json` (`OF_LEARNINGS`); field pin `.orderfield/learnings/*.json` with `kind=protocol`. Not SPEC. |
| Field learnings | `.orderfield/learnings/*.json` with `kind=field` — this ORDER only; `gc` drops when inapplicable |
| Child contract | `.orderfield/SLAVE.md` — frozen protocol path; a field copy kept in sync from this skill's `CHILD.md` at init/pack/handoff/spawn. Prompts reference it **repo-relative** (portable across containers/hosts); a child with a recorded `of worktree` gets absolute field paths instead, on every adapter (the worktree has no `.orderfield/`). The skill's absolute path is only the fallback; `--inline` pastes it. |
| Invariants | `references/principles.md` |
| Glossary | [docs/glossary.md](../../docs/glossary.md) |
| Context control | `docs/context-control.md` |
| Kernel events | `docs/events.md` (`of --json` / `OF_JSON=1`) |
| Evals | `evals/` — `of eval --strict` |
| Agent discovery | `docs/agent-discovery.md` |
| Adapters / headless | `references/adapters.md` |
| Schemas | `schemas/` |
| Leader HMAC key | `.orderfield/wal/.leader_key` (`0600`, or `OF_LEADER_KEY`) — HMAC-SHA256 on WAL `MANIFEST.json`/`CURRENT.json`/`CLOSE.json` and kernel-attested receipts |
| Quarantine patch | `.orderfield/waves/<n>/scope/<child_id>.quarantine.patch` (mirrored to `.orderfield/work/scratch/<child_id>/quarantine.patch`) from `of collect --revert-out-of-scope` |

### 0.10.0 quality cuts

- `of spawn --json` / `OF_JSON=1` emits bounded, redacted `spawn_progress` stderr events during wait, before the final `spawn` event. `OF_NOTIFY_CMD` is an opt-in hook (`shlex.split`, no shell, 5s timeout) receiving one bounded, redacted JSON event on stdin. It runs after spawn settle, successful collect, or successful close. Failures warn `notify_failed` without changing exit. It is skipped under `OF_CHILD` / `OF_HANDOFF_CHILD`.
- WAL unchanged parent blobs hardlink (`os.link`) after a regular non-symlink file check and a matching manifest digest; write + fsync fallback. Chain, HMAC, recovery, materialize, prune unchanged; inode-sharing limits in `docs/audit/invariants.md`.
- `python3 scripts/run_tests.py --fast` runs the curated 8-module smoke tier (~55 tests, ~3s; default/full unchanged). `scripts/bench_of.py` is the stdlib before/after harness (`--json`, `--quick`, `--runs N`, `--packs N`, `--scale-gate [--quick]`, `--label`, `--repo`, `--with-repo`, `--with-fast-tier`). `scripts/of_dashboard.py --root . --out dashboard.html` renders read-only single-file HTML from `of fields --json` + `of status --json` (inline CSS, no JS, escaped values).

### 0.9.1 mechanical contract flags

- **Kernel-attested verification (`KernelVerify`):** `of pack --verify-cmd "<cmd>"` (`--verify-timeout N`, default 120) runs `<cmd>` inside the kernel at `of collect` when the child reports `status=done`. It writes `.orderfield/work/scratch/<child_id>/logs/kernel-verify.receipt.json` with `kernel_attested: true`, `attestation_hmac`, and signed `timeout_s`. It refuses non-zero exits. It promotes to `verified_contract` only the IDs pack bound with `--verify-req ID`. That flag is repeatable, must be this pack's `--owns-requirement`, and is never a PAIR. An implementer packet without `--verify-cmd` prints an advisory `implementer_verify_cmd` note at pack (the packet is still written). No `--verify-req`: the receipt is evidence and nothing is promoted; collect prints `receipt_only <child>: <IDs>`. A PAIR never gets `pair_checked` from a receipt: `of spec --verified-contract ID --both-sides`. The promotion writes the same `checks/<id>.json` `of spec` writes, so integrate's `next`, contrast and `close --checklist` agree. `status=blocked` does not run it. `of spec --verified-contract ID --run "<cmd>" --timeout N` runs and attests directly (same default); a PAIR without `--both-sides` is refused before the command runs. Every kernel receipt hashes each argv file inside the project before it runs (`inputs` `{path, sha256}` under the HMAC; the path is also in `paths`). `of close` copies the ones under the field's `work/scratch` into `deliverables/evidence/` and the CLOSE.json receipt row names them (`inputs[].evidence`) before scratch is wiped; tracked repo files are hashed, not copied. `of close --checklist` names `inputs LOST <receipt>:<path>` when a scratch input is gone and was not preserved; a gate receipt's lost input refuses close (re-run `of spec --verified-contract ID --run`). Not `budget.seconds`. Not `of spawn --timeout`. A recorded linked worktree is that command's checkout (cwd and the argv files it hashes); no such record keeps the field checkout. `of spec --run` uses the owner's recorded worktree while it holds work that is not landed; after `of worktree land` it runs in the field checkout. `--takeover` re-owns a failed requirement as `leader`, records the reason, and runs in the field checkout. A residual `requirements_failed` id is not promoted. `of worktree remove --force` on an unlanded worktree withdraws the `verified_contract` stamps that child's kernel receipt proved; landing first keeps them.
- **Semantic interface pinning (`pinned_contracts`):** `of patch --pin-contract <path>` / `--unpin-contract <path>` pins read-only contract files in `ORDER.json`; `of pack` hashes them into `packet.json` and renders `## Pinned contracts (read-only for children)` in the prompt; `of collect` refuses any mutation.
- **Transactional scope quarantine (`--revert-out-of-scope`):** `of collect --revert-out-of-scope` archives revertible out-of-scope edits to `quarantine.patch` and restores the pre-spawn baseline so valid owned writes collect cleanly. The leader sentence and the flag share one plan. `.git/` and a path that was already dirty at baseline print as skips (`nothing to revert` when that is the whole set). The command does not check them out. A `[branch]` section is not `.git/config`. A path a concurrent sibling owns stays that sibling's, including when this residual names the file.
- **JIT protocol compiler (`ProtocolCompiler`):** `of resume` prints a `hint` line and `of resume --json` includes `protocol_hint` with the exact rule for the current `next` action.
- **Same-child receipt (`KernelVerify`):** a later `of collect` in that child's scratch does not replace `logs/kernel-verify.receipt.json`. The new run is the next free id (`kernel-verify-2`, …). `--verify-req` ids already `verified_contract` are re-stamped from that receipt, so collect does not call a bound id `not --verify-req`. A cite whose bytes no longer match `proof_sha` is contrast CLOSE BLOCKED — the same `changed since stamped` sentence `of close` refuses with — so `of close --checklist` does not print `next of close`.

### Complete flag surface (less-common)

Reference, not a second contract — the verbs above are the path. The remaining user-facing flags the kernel registers, so the appendix names every capability:

- `of spec --add ID --text-file PATH` (or `-` stdin) for requirement text with backticks or `$`; shell `--text` is unsafe once `plan_source` is pinned. `--paraphrase-ok --why` only when the span is not verbatim in SPEC or a pin. `--non-binding` (advisory, not binding); `--verified ID` / `--verified-internal ID` stamp `VERIFIED_INTERNAL` (repeatable; a public claim still needs `--verified-contract` + evidence); `--failed ID` marks it failed. `--verified-contract --takeover` re-owns a failed requirement as leader.
- `of collect --accept-unclaimed CHILD_ID` (repeatable): accept a residual from an unclaimed child — an explicit override of the collect gate.
- `of spawn --force-tool`: acknowledge and bypass a `requires_tool` mismatch (otherwise refused).
- `of patch --notes "<text>"`: attach operator notes to the ORDER patch.
- `of gc --keep-field ID`: HITL keep — silence the audit nag for an open field (7d or until size doubles). Pairs with `--drop-field` / `--archive-field`.
- `of worktree add --child-id <id> --path <dir>`: `--path` sets the worktree dest (default sibling `<repo>-of-<child_id>`).
- `of validate --kind auto|order|packet|residual` (default `auto`; `--packet` is the shorthand).
- `of pulse --watch --interval N`: seconds between refreshes (default 30); pair with `--stale-min`.
- `of close --abandoned --reason "<why>"`: stamp `CLOSE.json` verdict `ABANDONED` without contrast — the close path for a field given up rather than delivered.
