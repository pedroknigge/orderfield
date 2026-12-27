"""of start --migrate: an open 1.x field continues in the direct engine.

The new home is built beside the old one, and two renames replace it. A cut leaves the old field, or a state that the
same command finishes. Nothing is deleted: the 1.x records are in .orderfield/1x/.
"""
import json
import os
import re
import shutil
from pathlib import Path

from direct import homes, open_1x
from direct.core import DIR, PART, VERSION, Field, Stop, alive

DONE = ("verified_contract", "verified_internal")
OWN = re.compile(r"(plan_source |plan_ingress |slaves do not |one phase at a time|keep .* coverage honest$)")  # the kernel wrote these
GOAL = re.compile(r"(?!\[?(?:explore|cut|build|verify|deliver)\b\]?\s*:|\[(?:explore|cut|build|verify|deliver)\]|of contrast RESOLVED then of close$).*\S")


def read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Stop(f"cannot read {path}: {e}. Nothing was changed")
    if not isinstance(data, dict):
        raise Stop(f"{path} is not an object. Nothing was changed")
    return data


def running(old: Path) -> list[str]:
    out = []
    for p in old.glob("waves/*/spawns/*.json"):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
            if rec.get("pid") and not rec.get("ended_at") and alive(int(rec["pid"])):
                out.append(f"{p.stem} (process {rec['pid']})")
        except (OSError, ValueError, AttributeError):
            continue
    return out


def build(f: Field, old: Path, kept: str) -> str:
    """Write one 1.x order as a request. A line of the 1.x index stays word for word."""
    data = read(old / "ORDER.json")
    mission = " ".join(str(data.get("mission") or "").split())
    rows = read(old / "REQUIREMENTS.json").get("requirements") if (old / "REQUIREMENTS.json").is_file() else []
    rows = [r for r in rows or [] if isinstance(r, dict) and r.get("status") != "superseded" and str(r.get("text") or "").strip()]
    texts = {" ".join(str(r["text"]).split()) for r in rows}
    rows += [{"text": t} for t in (" ".join(str(x).split()) for x in data.get("done_when") or []) if GOAL.match(t) and t not in texts]
    if not mission:
        raise Stop(f"{old / 'ORDER.json'} has no mission. Nothing was changed")
    f.home.mkdir(parents=True, exist_ok=True)
    f.write_order(mission + "\n", "start", v=VERSION)
    if rows:
        f.add("need", to=1, needs=[" ".join(str(r["text"]).split()) for r in rows], **{"from": "1.x SPEC"})
    for n, r in enumerate(rows, 1):
        if r.get("status") in DONE:
            f.add("note", lines=[PART + n], why=f"verified in the 1.x field: {r.get('proof_cite') or r.get('id')}")
    f.add("keep", text=f"This request comes from the 1.x field {data.get('id')}. Its complete text is {kept}/SPEC.md, and its records "
                       f"are in {kept}/. A path .orderfield/... in those records is now below {DIR}/1x/.", **{"from": "of start --migrate"})
    for c in data.get("constraints") or []:
        if not OWN.match(str(c)):
            f.add("keep", text=" ".join(str(c).split()), **{"from": "1.x constraint"})
    if note := " ".join(str(data.get("notes") or "").split()):
        f.add("keep", text=note, **{"from": "1.x notes"})
    for b in data.get("backlog") or []:
        if isinstance(b, dict) and b.get("text") and not b.get("done"):
            f.add("keep", text=f"a step that is not done: {' '.join(str(b['text']).split())}", **{"from": "1.x backlog"})
    done = sum(r.get("status") in DONE for r in rows)
    return f"request {f.n}: {len(rows)} requirements, {done} verified in 1.x, {len(rows) - done} open. {mission[:80]}"


def migrate() -> None:
    home = next((h for h in homes(Path.cwd()) if open_1x(h)), None)
    new = Path(str(home or Path.cwd() / DIR) + ".new")
    if not home:
        if (new / "1x").is_dir() and not (Path.cwd() / DIR).exists():  # a cut between the two renames
            os.rename(new, Path.cwd() / DIR)
            print("the migration is complete now. next: of resume")
            return
        raise Stop("no open field of version 1 is here. next: of start")
    olds = [p.parent for p in open_1x(home)]
    if link := next((p for p in (home, *olds, *(d / "ORDER.json" for d in olds)) if p.is_symlink()), None):
        raise Stop(f"{link} is a link to another field. Migrate {link.resolve()}, not this one")
    if live := [n for d in olds for n in running(d)]:
        raise Stop(f"a 1.x child still runs: {', '.join(live)}. Wait for it, or end that process")
    if new.exists():
        shutil.rmtree(new)
    new.mkdir(mode=0o700)
    try:
        (new / ".gitignore").write_text("*\n", encoding="utf-8")
        # The latest order is the last one, so that this session continues it.
        said = []
        for n, old in enumerate(sorted(olds, key=lambda d: (d / "ORDER.json").stat().st_mtime), 1):
            f = Field(new) if n == 1 else Field(new / "requests" / str(n), home.parent)
            said.append(build(f, old, (Path(DIR) / "1x" / old.relative_to(home)).as_posix()))
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    os.rename(home, new / "1x")
    os.rename(new, home)
    print("\n".join(said))
    print(f"The 1.x records are in {DIR}/1x/. Nothing was deleted.\nnext: of resume" + (" N (the number of the request)" if len(said) > 1 else ""))
