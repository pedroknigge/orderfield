# 90 seconds: amnesia + threshold residual

Need `of` first? One sitting: [mortal-install.md](mortal-install.md) (`bash docs/demo/mortal-install.sh --global`).

The lead session dies. Fleets recover from logs and teammate messages. Nobody owns who may change the plan.

Disk is the session. A child residual cannot rewrite the mission (a residual `constraints+` escalates; it never lands), and a spawned child (and its descendants, even after unsetting `OF_CHILD`) is refused leader verbs. A handoff child with `OF_HANDOFF_CHILD` set is refused leader verbs too. Naive hand edits of live files are detected (`LIVE!=CURRENT` → `RESTORE`), and a forged WAL generation fails the leader-key HMAC. A same-user process that can read `wal/.leader_key` is outside the kernel. Threshold does not patch ORDER.

`of resume` → residual → `escalate_up` → patch → next-wave. Do not open the child's log.

A cut, a resume, a different model — the plan changes without swallowing transcripts. The results do not have to change.

Orca orchestrates **work**. Orderfield orchestrates **authority over the plan** — a portable contract across coding CLIs on PATH (detect ≠ credentials or session authority). Not a fleet, not an LLM graph, not a vendor primitive.

**The case fleets get wrong.** The lead session dies (compaction, new chat). A child has found the plan insufficient. Workers keep going from logs and teammate messages. The parent swallows transcripts to catch up. Nobody owns who may change the plan.

## Disk is the session

```bash
of resume          # reconstruct; do not re-init; do not dump logs
```

SPEC, packets, and residuals are still on disk. `auto_continue yes` means execute `next` this turn. Chat memory is not the contract.

## The child stops; ORDER does not move

The explorer does not patch the field. It writes a residual and stops:

```json
{
  "status": "threshold",
  "residual": {
    "wants_to_change": ["constraints"],
    "evidence": "Target country requires invoicing fields ORDER never named.",
    "proposed_patch": {
      "constraints+": ["must cover invoicing constraints for the target country"]
    }
  }
}
```

Threshold does not mutate ORDER. `integrate` sees a field key and chooses `escalate_up`. That is not a stop: printed `next` names `of patch --<flag>` (`rev must exceed N`) then `of next-wave`. Spawn in that wave stays forbidden until the legal bump. Proof: `recovery/threshold-stop-spawn` / `EscalateUnblockNext`.

## The plan changes without swallowing transcripts

```bash
of collect --wave 1 && of integrate --wave 1
of patch --constraints-add "must cover invoicing constraints for the target country"
of next-wave
of pack --slice "cover invoicing under the patched constraint" --role implementer
```

Mission is never auto-applied. Children still cannot redefine mission, phase, constraints, or done-when. The leader never opens the child's log.

**Theater:** opening a field so Agent Teams or a Claude↔Codex skill looks like orchestration. Those move work. They do not own who may change the plan.

Public Compared-to: [README.md](../../README.md). Terms: [glossary](../glossary.md).
