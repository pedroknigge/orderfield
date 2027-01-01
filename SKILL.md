---
name: orderfield
description: "v2.0.9. Keeps the user's request on disk, with proof for each line, so that work survives a cut, a compaction, or a change of agent. Runs a swarm of child agents with one check each. Use for a request with many rules, work that can be interrupted, or work with independent parts. Use when .orderfield/ exists. /orderfield or /of."
license: MIT
compatibility: "Requires Python 3.11+. Children need one of these CLIs: claude 2.1.333+, codex 0.180.0+, grok 2.0.6+, agy 1.5.22+, opencode 2.4.4+, fx 0.0.21+. Stdlib only."
allowed-tools: Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/of.py" *)
metadata:
  version: "2.0.9"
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
   - For a plan or a long list of requirements, run `of loop --plan` before you build. A fresh reviewer checks the stored requirements against `ORDER.md` and the sources. Batch all blocking ambiguities into one question for the user, then store the answer with `of amend`.
3. **New words from the user.** Before you change code: `of amend --changes L5,L12 <<'EOF'` with the new message, verbatim. `--changes` names the earlier lines that it changes. `L5` opens line 5 and all its requirements again. `of amend --changes all` reopens a closed request and opens every line again. `L5.3` ends that one requirement: store the new one below the new line. A reply that accepts a proposal ("yes to all") adds work: store each accepted thing below that reply, `of need L5 --from chat 'REQUIREMENT' ...`. A reply that adds nothing ("go on") needs no `of amend`; if you stored it, `of note L5 'confirmation'`.
   - Only if the user cancels the request: `of close --abandon 'the words of the user'`.
   - Only if one line has steps that wait for each other ("update all, and if all is good, push"): `of split L1 'update all' 'all is good' 'push'`. Prove each step (`L1.2`) before you do the next. Do not split a line that only has many details.
4. **Authority.** The request wins over each other document in the repository. A later line wins over an earlier line.
5. **Work.** Three or more independent parts with different files: use a swarm (rule 8). All other work: do it yourself.
6. **Prove.** Compare each rule of a line with the code and with the test. Then: `of prove L5-L9 'TEST COMMAND'`. One command can prove many lines. Use `of note L1 'why'` only for a line of the user that is context, or that no command can test. A requirement from `of need` or `of plan` (`L1.2`) always needs `of prove`, or a note with `--evidence FILE`. Save a report or a comparison in a file, and give that file. Do not prove it with a command that tests something else, or that cannot fail (`true`, `| tail`, `; echo done`). Read a secret from the environment, because the command is stored. If only the eye can judge a requirement (an image, a design), look at the result and at the source together: `of note L1.2 'what you see, and what the source shows' --evidence render.png`. If they differ, repair it. If a line is not done: `of note --gap L7 'why'`. If a line is done but an item must stay out of it ("update all", and one package cannot): `of note --except L7 'item: why'`, one for each item.
7. **Finish.** `of close` runs each proof again. Do not say that the work is complete before it prints CLOSED. If `of close` lists repaired loop defects, ask the user before adding a missing project test or repository rule. Verify any accepted check before commit.
8. **Swarm.** Children work at the same time, so eight parts take almost the time of one. Do not write the parts yourself first. Before the first child, read `of run --help`: it has the command for all children, and the rules for files, quota and a check that fails.
9. **Loop.** On POSIX, `of start` turns the loop on by default. When the lines have proof, read `of loop --help`, and run `of loop` until it prints LOOP CLEAN. On Windows a case runs in `cmd.exe`. Write a portable command, for example `py -3 -c "import pathlib,sys; sys.exit(0 if pathlib.Path('x').is_file() else 1)"`. Turn it off with `of start --no-loop` or `of loop --off 'the words of the user'` only if the user asks. Do a step that nobody can undo (push, release, send) only after LOOP CLEAN, or after the user turned the loop off.
10. **A defect of `of`.** A traceback, lost data, or a message that contradicts this file or a `--help`. Finish the user's work first if you can. Then read `of issue --help`. The report goes to a public repository, so it needs the yes of the user. A child never posts; it writes the defect in its report.

The user sees progress in the output of each background command, or with `of watch` in a terminal.
