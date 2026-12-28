---
name: orderfield
description: "v2.0.0. Keeps the user's request on disk, with proof for each line, so that work survives a cut, a compaction, or a change of agent. Runs a swarm of child agents with one check each. Use for a request with many rules, work that can be interrupted, or work with independent parts. Use when .orderfield/ exists. /orderfield or /of."
license: MIT
compatibility: "Requires Python 3.11+. Children need one of these CLIs: claude, codex, grok, agy, opencode. Stdlib only."
allowed-tools: Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/of.py" *)
metadata:
  version: "2.0.0"
  author: Soy Pei / orderfield
  principle: haken-slaving
---
# Orderfield

`of` below means `python3 <directory of this file>/scripts/of.py`. Use the absolute path. Define a function in each shell command, because a command in a variable fails in zsh: `of() { python3 /ABSOLUTE/PATH/scripts/of.py "$@"; }`. Answer in the language of the user.

If `of` says that a field of version 1 is open: `of start --migrate` moves it to this version. Its requirements stay, and its records go to `.orderfield/1x/`. Then: `of resume`. An `ORDER.json` of a closed field needs nothing.

1. **Start.** If `.orderfield/` exists: `of resume`. It prints the request, each requirement and its proof, the decisions, what the earlier sessions of all harnesses found, and the next step. Before you repeat an investigation, search the records that it names. If there is no field, or if the field is closed and this is a new request: `of start <<'EOF'` with the complete message of the user, verbatim. Never change its words or its line breaks. If `of` says that another session has a request here, continue that one with `of resume`, or use `of new` for a different request.
2. **Requirements.** Do this before you build. A line that gives its details needs nothing more. A line that names only a result ("build the complete flat of this page, exact") hides many requirements. Read its sources. Store each thing that a person will check.
   `of need L1 --from 'photo 7' 'The living room has a grey two-seat sofa below the window' 'The floor is white marble'`
   - One fact for each requirement, with its number, name, place or color. Not "the kitchen is detailed". Cover each source and each verb of the line. Add more when you find more. `of close` needs a proof for each one.
   - The user gives a plan (files, a directory, an issue): `of plan docs/plan.md`. Each list item becomes a requirement, word for word, and `of` names the lines that you must read yourself. Save a plan from another place in a file first.
   - The plan is in the talk before the request ("do it", "as we said"): `of start` stores that talk in `.orderfield/sources/chat.md`. Read it, and store each thing that the user asked or accepted with `--from chat`. A later answer of the user wins.
   - `of keep 'decision or finding' --from SOURCE` for each choice that the next agent or a child needs: scale, layout, names, order of the work, what did not work.
   - Wrong requirements: `of need --drop L1.4,L1.7-L1.9 'why'`. The user sees this at the end. A wrong decision: `of keep --drop 'its words'`.
3. **New words from the user.** Before you change code: `of amend --changes L5,L12 <<'EOF'` with the new message, verbatim. `--changes` names the earlier lines that it changes. `L5` opens line 5 and all its requirements again. `L5.3` ends that one requirement: store the new one below the new line. A reply that accepts a proposal ("yes to all") adds work: store each accepted thing below that reply, `of need L5 --from chat 'REQUIREMENT' ...`. A reply that adds nothing ("go on") needs no `of amend`; if you stored it, `of note L5 'confirmation'`.
   - Only if the user cancels the request: `of close --abandon 'the words of the user'`.
   - Only if one line has steps that wait for each other ("update all, and if all is good, push"): `of split L1 'update all' 'all is good' 'push'`. Prove each step (`L1.2`) before you do the next. Do not split a line that only has many details.
4. **Authority.** The request wins over each other document in the repository. A later line wins over an earlier line.
5. **Work.** Three or more independent parts with different files: use a swarm (rule 8). All other work: do it yourself.
6. **Prove.** Compare each rule of a line with the code and with the test. Then: `of prove L5-L9 'TEST COMMAND'`. One command can prove many lines. Use `of note L1 'why'` only for a line of the user that is context, or that no command can test. A requirement from `of need` or `of plan` (`L1.2`) always needs `of prove`, or a note with `--evidence FILE`. Save a report or a comparison in a file, and give that file. Do not prove it with a command that tests something else, or that cannot fail (`true`, `| tail`, `; echo done`). Read a secret from the environment, because the command is stored. If only the eye can judge a requirement (an image, a design), look at the result and at the source together: `of note L1.2 'what you see, and what the source shows' --evidence render.png`. If they differ, repair it. If a line is not done: `of note --gap L7 'why'`. If a line is done but an item must stay out of it ("update all", and one package cannot): `of note --except L7 'item: why'`, one for each item.
7. **Finish.** `of close` runs each proof again. Do not say that the work is complete before it prints CLOSED.
8. **Swarm.** Children work at the same time, so eight parts take almost the time of one. Do not write the parts yourself first.
   - Write only the shared base (package files, common types, configuration). Skip this if there is none.
   - Start all children in one shell command, in the background if your harness can wake you when it ends:
     ```sh
     of() { python3 /ABSOLUTE/PATH/scripts/of.py "$@"; }
     of run a L5 'Build a and its tests.' --files src/a.py,tests/test_a.py --check 'TEST COMMAND FOR a' &
     of run b L6 'Build b and its tests.' --files src/b.py,tests/test_b.py --check 'TEST COMMAND FOR b' &
     wait
     ```
   - One child for each part. `of run` holds the children for which the machine has no memory. A child sees the complete request, its lines, and its files. It has none of your context, so put a decision that it needs in the task.
   - `--files` must not overlap; `of` refuses a second writer. Give each child its requirements (`of run living L1.4-L1.19 ...`). Many children can also have the same line: then write in the task which part is for each one.
   - Only Claude and OpenCode stop a write outside `--files`. For codex, grok and agy, `of` prints WROTE OUTSIDE ITS FILES after an edit tool did it. It does not see a write from a shell command.
   - Look one time, 10 seconds after the start, that no child was refused. Then do not poll. Each child ends with its report, and `of` runs the check and records the proof. The word of a child is no proof.
   - If a check fails, correct a small defect yourself. Run the child again for a large one.
   - At the end, prove the general lines with one short command that tests all parts, and run the complete test suite. Do not review again what a check proves.
   - Children use your harness and your model. Do not ask the user about this. If `of run` says that the quota is low or empty, run `of team`, ask the user the question that it prints, and use the answer (`--with`, `--model`) for all children. Only the user can select another harness, because it uses a different account. If there is no answer, start no child: do the work yourself.
   - If the user asks for other harnesses or models before that: `of team --all` prints them.
9. **Loop.** Only if the user asks for a loop: `of start --loop`. When the lines have proof, run `of loop` (in the background, as a swarm). New reviewers that do not know your work try to break each line. A defect is a case: a command that fails now, with the words of the request that it breaks.
   - Find the cause of each defect and repair it, also in the other places where it can occur. Add a test to the project. `of prove` the line again: this also runs its cases. Then `of loop` again.
   - A line with no defect leaves the loop. There is no fixed number of passes: continue until it prints LOOP CLEAN. If it prints NO PROGRESS, ask the user.
   - If a case reads the request wrong: `of loop --reject c3 'why'`. The user sees this at the end. If the user stops the loop: `of loop --off 'the words of the user'`.
   - Do a step that nobody can undo (push, release, send) only after LOOP CLEAN.
   - At the end, tell the user the passes and the defects. Propose at most three improvements with a number that you measured; do not do them.

10. **A defect of `of`.** A traceback, lost data, or a message that contradicts this file. Finish the user's work first if you can. Then show the user the report and ask: `of issue 'TITLE' <<'EOF'` with the command, the result, and the wanted result. It posts nothing: it prints the text, similar open issues and a code. If one is the same, stop. Only after the user says yes: the same command with `--yes CODE`. The repository is public, so use no name, path or data of the user's project. A child never posts; it writes the defect in its report. A security defect goes to `SECURITY.md`, not here.

The user sees progress in the output of each background command, or with `of watch` in a terminal.
