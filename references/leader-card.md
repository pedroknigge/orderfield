# Leader card

Compact leader loop + reading rules. Hosts load [SKILL.md](../SKILL.md); routes in [skill-appendix.md](skill-appendix.md). Not a second contract.

## Loop (every turn)
1. Run `of resume` first (`--brief` for the compact next; `--json` only for machine fields). Execute the printed `next` this turn.
2. One mutating verb per invocation; never chain `pack && spawn`.
3. Read and write disk, not chat memory.
4. Before close: `of contrast --brief` (RESOLVED), then `of close --checklist`.

## Reading rules
- Card -> one verb file (`references/verbs/<verb>.md`) for what you run; never the whole appendix.
- Never re-read raw `ORDER.json/REQUIREMENTS.json`: `of resume` / `of status`, `of contrast --brief`, and the compact `of spec` summary (rev + counts) carry the facts. `of spec --verbose` restores rows; `--quiet` on `of patch` prints only `rev=N`.
- Session cut: context proxy >= 150k, 2 compactions, or 10M input tokens -> `of handoff`; fresh session `of resume`. Recipe: [docs/harness-budget-handoff.md](../docs/harness-budget-handoff.md).
- Waiting: `of spawn` in the background, then one `of progress --follow`; no repeated timeouts; stop a child only with `of stop --child-id`; prefer `notify_on_output` shells; batch read-only calls.
