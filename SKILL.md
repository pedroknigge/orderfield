---
name: orderfield
description: "v1.15.1. Keeps the user's request on disk, with proof for each line, so that work survives a cut, a compaction, or a change of agent. Runs a swarm of child agents with one check each. Use for a request with many rules, work that can be interrupted, or work with independent parts. Use when .orderfield/ exists. /orderfield or /of."
license: MIT
compatibility: "Requires Python 3.11+. Children need one of these CLIs: claude, codex, grok, agy, opencode. Stdlib only."
allowed-tools: Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/of.py" *)
metadata:
  version: "1.15.1"
  author: Soy Pei / orderfield
  principle: haken-slaving
---
# Orderfield

`of` below means `python3 <directory of this file>/scripts/of.py`. Use the absolute path. Answer in the language of the user.

If `.orderfield/ORDER.json` exists, the field is from 1.14 or earlier. Finish it with [references/kernel-1x.md](references/kernel-1x.md), not with this page.

1. **Start.** If `.orderfield/` exists: `of resume`. It prints the request, the state of each line, and the next step. If not: `of start <<'EOF'` with the complete message of the user, verbatim.
2. **New words from the user.** Before you change code: `of amend --changes L5,L12 <<'EOF'` with the new message, verbatim. `--changes` names the earlier lines that it changes. They open again.
   - Only if one line has steps that wait for each other ("update all, and if all is good, push"): `of split L1 'update all' 'all is good' 'push'`. Prove each step (`L1.2`) before you do the next. Do not split a line that only has many details.
3. **Authority.** The request wins over each other document in the repository. A later line wins over an earlier line.
4. **Work.** Three or more independent parts with different files: use a swarm (rule 7). All other work: do it yourself.
5. **Prove.** Compare each rule of a line with the code and with the test. Then: `of prove L5-L9 'TEST COMMAND'`. One command can prove many lines. Use `of note L1 'why'` only for context, or for a rule that no command can test. If a line is not done: `of note --gap L7 'why'`. If a line is done but an item must stay out of it ("update all", and one package cannot): `of note --except L7 'item: why'`, one for each item.
6. **Finish.** `of close` runs each proof again. Do not say that the work is complete before it prints CLOSED.
7. **Swarm.** Children work at the same time, so eight parts take almost the time of one. Do not write the parts yourself first.
   - Write only the shared base (package files, common types, configuration). Skip this if there is none.
   - Start all children in one shell command, in the background if your harness can wake you when it ends:
     ```sh
     of() { python3 /ABSOLUTE/PATH/scripts/of.py "$@"; }   # a command in a variable fails in zsh
     of run a L5 'Build a and its tests.' --files src/a.py,tests/test_a.py --check 'TEST COMMAND FOR a' &
     of run b L6 'Build b and its tests.' --files src/b.py,tests/test_b.py --check 'TEST COMMAND FOR b' &
     wait
     ```
   - One child for each part. `of run` holds the children for which the machine has no memory. A child sees the complete request, its lines, and its files. It has none of your context, so put a decision that it needs in the task.
   - `--files` must not overlap; `of` refuses a second writer.
   - Do not poll. Each child ends with its report, and `of` runs the check and records the proof. The word of a child is no proof.
   - If a check fails, correct a small defect yourself. Run the child again for a large one.
   - At the end, prove the general lines with one short command that tests all parts, and run the complete test suite. Do not review again what a check proves.
   - Children use your harness and your model. Do not ask the user about this. If `of run` says that the quota is low or empty, run `of team`, ask the user the question that it prints, and use the answer (`--with`, `--model`) for all children. Only the user can select another harness, because it uses a different account. If there is no answer, start no child: do the work yourself.
   - If the user asks for other harnesses or models before that: `of team --all` prints them.

The user sees progress in the output of each background command, or with `of watch` in a terminal.
