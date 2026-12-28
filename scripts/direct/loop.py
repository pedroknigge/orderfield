"""`of loop`: new reviewers try to break each line, for as many passes as the line needs.

A pass starts reviewers that know the request and the code, but not the work of the leader or the number of the
pass. A defect counts only as a case: a command that fails now, with words copied from the request. The line then
opens until the case passes. A line with a pass and no defect leaves the loop. The leader repairs between passes.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys

from direct import core as of

WORK = ".orderfield-loop"  # in the project, because a child cannot write in .orderfield
GROUP = 600  # characters of the request for one reviewer
CASE_S = int(os.environ.get("OF_CASE_S") or 60)
STALL = 3  # passes with defects that do not get fewer
RUNNER = '''cd "$(dirname "$0")/../.." || exit 2
for c in {d}/case-*.sh; do
  [ -f "$c" ] || {{ echo "no case yet"; exit 0; }}
  out=$(sh "$c" 2>&1 </dev/null); r=$?
  case $r in 0) s=obeys ;; 1) s=DEFECT ;; *) s="broken case, exit $r" ;; esac
  echo "== $c: $s"; [ $r = 0 ] || printf '%s\\n' "$out" | tail -n 15
done
exit 0
'''


def status(f: of.Field) -> tuple[bool, list[int], int]:
    """(on, lines with proof and no clean pass, passes).

    Each requirement needs its own clean pass. For the steps of a split line one is sufficient: a pass for the first
    step counts for a step that no reviewer looked at.
    """
    on, clean, seen, passes = False, set(), set(), 0
    for e in f.events():
        on = bool(e.get("loop", on))
        gone = {*e.get("changes", []), *e.get("ends", [])}
        clean, seen = ({i for i in x if not {i, of.base(i)} & gone} for x in (clean, seen))
        if "case" in e and e.get("ok") is False:
            clean -= set(e.get("lines", []))
        if e["k"] == "pass":
            passes += 1
            clean |= set(e["clean"])
            seen |= set(e["looked"])
    steps = {of.base(i) for i in clean} - {i for i, p in f.parts().items() if any("from" in x for x in p)}
    return on, [i for i in f.lines() if i not in clean and (i in seen or of.base(i) not in steps)], passes


def command(f: of.Field, case: str) -> str:
    return f"sh {(f.home / 'cases').relative_to(f.root).as_posix()}/{case}.sh"


def restore(f: of.Field) -> None:
    """The log holds the text of each case, so nobody can make it weaker."""
    for _, e in f.cases():
        (f.home / "cases").mkdir(exist_ok=True)
        (f.home / "cases" / f"{e['case']}.sh").write_text(e["text"], encoding="utf-8")


def again(f: of.Field, ids: list[int]) -> str:
    """Run the cases of these lines after a new proof. Returns the output of those that fail."""
    restore(f)
    bad = []
    for i, e in f.cases():
        if i in ids:
            code, out = of.execute(e["cmd"], f.root, CASE_S)
            with f.lock():
                if (i, e["case"]) not in [(j, x["case"]) for j, x in f.cases()]:
                    continue  # the user changed the line, or the leader rejected the case, while it ran
                f.add("proof", lines=[i], case=e["case"], cmd=e["cmd"], ok=code == 0)
            if code:
                bad.append(f"{e['case']} still fails: {e['rule']}\n{out[-600:]}")
    return "\n".join(bad)


def groups(f: of.Field, ids: list[int]) -> list[list[int]]:
    out, size, text = [], GROUP, f.lines()
    for i in ids:
        if not out or size + len(text[i]) > GROUP:
            out.append([])
            size = 0
        out[-1].append(i)
        size += len(text[i])
    return out


def read(f: of.Field, text: str) -> tuple[int, str, str] | None:
    """(line, rule, why) of a case, if its rule is in the words of the user."""
    top = re.match(r"(?:[ \t]*(?:#.*)?\n)*", text + "\n")[0]  # a case can hold a file with other lines of this form
    head = dict(reversed(re.findall(r"^#\s*(LINE|RULE|WHY):\s*(.+?)\s*$", top, re.M)))
    flat = lambda s: " ".join(s.split()).strip("\"'“”`").casefold()  # noqa: E731
    try:
        ids = f.pick(head["LINE"])
    except (KeyError, SystemExit):
        return None
    rows = {i: s for i, s, _ in f.rows()}
    rule = flat(head.get("RULE", ""))
    hit = next((i for i in ids if rule and rule in flat(f"{rows[i]} {rows[of.base(i)]}")), None)
    return (hit, " ".join(head["RULE"].split()), head.get("WHY", "")) if hit else None


def loop(o) -> None:
    f = of.Field.find().sound()
    if os.name != "posix":
        raise of.Stop("the loop needs a POSIX shell")
    if o.reject:
        case, why = o.reject[0], " ".join(o.reject[1:]).strip()
        if case not in {e["case"] for _, e in f.cases()} or not why:
            raise of.Stop("give a case and the reason: of loop --reject c3 'why'")
        rule = next(e["rule"] for _, e in f.cases() if e["case"] == case)
        with f.lock():
            f.add("reject", case=case, rule=rule, why=why)
        return of.show(f)
    if o.off is not None:
        if not o.off.strip():
            raise of.Stop("only the user can stop the loop: of loop --off 'the words of the user'")
        with f.lock():
            f.add("loop", loop=False, why=" ".join(o.off.split()))
        return of.show(f)
    import fcntl
    with open(f.home / "loop.lock", "a") as lock:  # the system releases it when this process ends
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise of.Stop("a loop runs here now. Wait for it")
        begin(f, o)


def begin(f: of.Field, o) -> None:
    if left := of.busy(f):
        raise of.Stop(f"{', '.join(left)} still runs. Wait, or: of stop {left[0]}", 1)
    code, _, _ = of.view(f)
    if bad := [i for i, v in code.items() if v in ("fail", "gap", "run")]:
        raise of.Stop(f"{of.spans(bad)} is not ready. Repair it and prove it; then: of loop", 1)
    on, dirty, n = status(f)
    ids = [i for i in dirty if code[i] in ("ok", "note")]
    if not ids and not any(v in ("ok", "note") for v in code.values()):
        raise of.Stop("no line has proof; the loop comes after the work", 1)
    if not on:
        with f.lock():
            f.add("loop", loop=True)
    if ids:
        one_pass(f, o, ids, n + 1)
    finish(f)


def one_pass(f: of.Field, o, ids: list[int], n: int) -> None:
    place = WORK + (f"-{f.n}" if f.n > 1 else "")
    work = f.root / place
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    (work / ".gitignore").write_text("*\n", encoding="utf-8")
    teams = {f"p{n}-r{k}": g for k, g in enumerate(groups(f, ids), 1)}
    print(f"pass {n}: {len(teams)} reviewers for {of.spans(ids)}", flush=True)
    extra = [x for k in ("harness", "model", "effort") if (v := getattr(o, k)) for x in ({"harness": "--with"}.get(k, f"--{k}"), v)]
    procs, before = {}, f.mark()
    try:
        for name, g in teams.items():
            d = f"{place}/{name}"
            (f.root / d).mkdir()
            (f.root / d / "run.sh").write_text(RUNNER.format(d=d), encoding="utf-8")
            procs[name] = subprocess.Popen([sys.executable, of.ENTRY, "run", name, of.spans(g), "review", "--review",
                                            "--files", d, "--check", f"sh {d}/run.sh", *extra], cwd=f.root, stdin=subprocess.DEVNULL)
        codes = {name: p.wait() for name, p in procs.items()}
    except KeyboardInterrupt:
        for p in procs.values():
            p.terminate()
        for p in procs.values():
            p.wait()
        shutil.rmtree(work, ignore_errors=True)
        raise
    if all(c == 2 for c in codes.values()):  # refused before the start, for example with a low quota
        shutil.rmtree(work, ignore_errors=True)
        raise of.Stop("no reviewer started", 2)
    reports = {c["name"]: c.get("report", "") for c in f.children()}
    texts = [(name, p.read_text(encoding="utf-8", errors="replace")) for name in teams for p in sorted((work / name).glob("case-*.sh"))]
    shutil.rmtree(work, ignore_errors=True)  # a case must be complete in its file
    first = max([int(e["case"][1:]) for e in f.events() if "case" in e] or [0]) + 1
    (f.home / "cases").mkdir(exist_ok=True)

    def judge(item) -> tuple:
        k, (name, text) = item
        found = read(f, text)
        if not found:
            return name, None, "not in the words of the request", "", text, ""
        case = f"c{first + k}"
        path = f.home / "cases" / f"{case}.sh"
        path.write_text(text, encoding="utf-8")
        code, out = of.execute(command(f, case), f.root, CASE_S)
        what = {0: "obeys", 1: "defect", of.LATE: "hangs"}.get(code, "broken")
        if code == 1:  # two times, because a result that changes is no sure defect
            code, out = of.execute(command(f, case), f.root, CASE_S)
            what = what if code == 1 else "changes"
        if what in ("obeys", "broken"):
            path.unlink()
        return name, found, what, case, text, out

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as x:
        try:
            rows = list(x.map(judge, enumerate(texts)))
        except KeyboardInterrupt:
            x.shutdown(wait=False, cancel_futures=True)
            of.abort()
            raise
    defects = [r for r in rows if r[2] == "defect"]
    tested = {(name, found[0]) for name, found, what, *_ in rows if what in ("obeys", "defect")}
    unsure = [r for r in rows if r[2] in ("hangs", "changes")]  # an endless loop or a race in the project looks like this
    broken = {found[0] for _, found, *_ in defects + unsure}
    clean = [i for name, g in teams.items() if codes[name] == 0 for i in g if i not in broken and (
        (name, i) in tested or re.search(rf"^\W*{re.escape(of.label(i))}\W+not testable", reports.get(name, ""), re.M | re.I))]
    with f.lock():
        if f.ended(before):
            raise of.Stop("the request ended during the pass, so nothing was stored", 1)
        moved = f.moved(before, ids)  # the reviewers did not read the new words of the user
        clean, defects = [i for i in clean if i not in moved], [r for r in defects if r[1][0] not in moved]
        for _, (i, rule, why), _, case, text, _ in defects:
            f.add("proof", lines=[i], ok=False, case=case, cmd=command(f, case), rule=rule, why=why, text=text)
        f.add("pass", clean=clean, looked=ids, defects=len(defects), tried=len(rows))
    of.table(f)
    print(f"\npass {n}: {len(rows)} cases, {len(defects)} defects, {sum(r[2] not in ('obeys', 'defect') for r in rows)} not valid")
    for _, (i, rule, why), _, case, _, out in defects:
        print(f"\n{case}  {of.label(i)}  {rule}\n    {why}\n    {command(f, case)}\n    " + "\n    ".join(out[-500:].splitlines()))
    for _, (i, rule, why), what, case, *_ in unsure:
        print(f"\n{of.label(i)}  {rule}\n    {why}\n    {'no result after ' + str(CASE_S) + ' s' if what == 'hangs' else 'the result changes from run to run'}: "
              f"{command(f, case)}\n    Read the case. If the project is the cause, repair it; the next pass looks again")
    if moved:
        print(f"\n{of.spans(moved)} changed while the reviewers worked; the next pass looks at the new words")
    if unread := [i for i in ids if i not in clean and i not in broken]:
        print(f"\nno valid result for {of.spans(unread)}; the next pass looks again")


def finish(f: of.Field) -> None:
    _, dirty, n = status(f)
    code, _, _ = of.view(f)
    bad = [i for i, v in code.items() if v == "fail"]
    done = [e for e in f.events() if e["k"] == "pass"]
    counts = [e["defects"] for e in done]
    of.tell_host(f)
    if bad:
        print(f"\nnext   repair {of.spans(bad)}, add a test to the project, prove the lines again, then: of loop"
              "\n       a case that reads the request wrong: of loop --reject CASE 'why'")
        if len(counts) >= STALL and counts[-1] >= counts[-STALL] > 0:
            print("NO PROGRESS: the number of defects does not go down. Tell the user what fails and ask how to continue.")
        raise SystemExit(1)
    if left := [i for i in dirty if code[i] in ("ok", "note")]:
        print(f"\nnext   of loop (no clean pass yet: {of.spans(left)})")
        if len(done) >= STALL and not any(e["clean"] for e in done[-STALL:]):
            print("NO PROGRESS: the last passes made no line clean. Tell the user why and ask how to continue.")
        raise SystemExit(1)
    wait = [i for i, v in code.items() if v not in ("ok", "note")]
    then = f"{of.spans(wait)} has no proof yet; prove it, then: of {'loop' if set(wait) & set(dirty) else 'close'}" if wait else "of close"
    print(f"\nLOOP CLEAN after {n} passes, {sum(counts)} defects found. next: {then}")


RULES = """rules of the loop:
- Run it in the background, as a swarm. New reviewers that do not know your work try to break each line that has proof.
- A defect is a case: a command that fails now, with the words of the request that it breaks.
- Find the cause of each defect and repair it, also in the other places where it can occur. Add a test to the project.
  `of prove` the line again: this also runs its cases. Then `of loop` again.
- A line with no defect leaves the loop. There is no fixed number of passes: continue until it prints LOOP CLEAN.
  If it prints NO PROGRESS, ask the user.
- If a case reads the request wrong: of loop --reject c3 'why'. The user sees this at the end.
- If the user stops the loop: of loop --off 'the words of the user'
- Do a step that nobody can undo (push, release, send) only after LOOP CLEAN.
- At the end, tell the user the passes and the defects. Propose at most three improvements with a number that you measured; do not do them."""


def register(verb) -> None:
    a = verb("loop", loop, "one pass: new reviewers try to break each line that has no clean pass yet", RULES)
    a.add_argument("--reject", nargs="+", metavar=("CASE", "WHY"), help="a case that reads the request wrong; close prints it")
    a.add_argument("--off", metavar="WHY", help="only if the user stops the loop: close needs no clean pass; close prints it")
    a.add_argument("--with", dest="harness", metavar="HARNESS", help="only if the user selected it")
    a.add_argument("--model")
    a.add_argument("--effort")
