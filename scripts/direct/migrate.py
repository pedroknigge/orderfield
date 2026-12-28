"""of start --migrate: an open 1.x field continues in the direct engine.

The new home is built beside the old one, and two renames replace it. A cut leaves the old field, or a state that the
next command finishes. Nothing is deleted: the 1.x records are in .orderfield/1x/.
"""
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from calendar import timegm
from pathlib import Path

from direct import has_direct, homes, open_1x
from direct.core import DIR, PART, VERSION, Field, Stop, alive, born, busy, digest, sha, table

OWN = re.compile(r"(plan_source |plan_ingress |slaves do not |one phase at a time|keep .* coverage honest$)")  # the kernel wrote these
PHASE = re.compile(r"\[?(explore|cut|build|verify|deliver)(?:\]|\s*:)", re.I)
SEED = "of contrast RESOLVED then of close"  # the goal that the kernel wrote if the user gave none
HERE = ("ORDER.md", "log.jsonl", "REQUIREMENTS.md", "live", "cases", "trail", "sources", "checks", "requests", "done")  # of the direct engine


def read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Stop(f"cannot read {path}: {e}. Nothing was changed")
    if not isinstance(data, dict):
        raise Stop(f"{path} is not an object. Nothing was changed")
    return data


def ours(rec: dict) -> bool:
    """The process of this child still runs. The system can give its number to a new process."""
    pid = int(rec["pid"])
    if not alive(pid):
        return False
    try:
        now = timegm(time.strptime(born(pid), "%a %b %d %H:%M:%S %Y"))
        if rec.get("start_epoch"):
            return abs(now - float(rec["start_epoch"])) < 5
        return now - timegm(time.strptime(rec["started_at"][:19], "%Y-%m-%dT%H:%M:%S")) < 86400  # a second try keeps the first time
    except (ValueError, KeyError, TypeError):
        return True


def running(old: Path) -> list[str]:
    out = []
    for p in old.glob("waves/*/spawns/*.json"):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
            if rec.get("pid") and not rec.get("ended_at") and ours(rec):
                out.append(f"{p.stem} (process {rec['pid']})")
        except (OSError, ValueError, AttributeError):
            continue
    return out


def product(root: Path, was: dict) -> tuple[str, dict[str, str]]:
    """The hash of 1.x for the files of the child that a proof was about, as they are now, and the hash of each file."""
    r = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "ls-files", "-z"], cwd=root, capture_output=True, stdin=subprocess.DEVNULL)
    fold = str.casefold if (root / DIR.upper()).exists() else str
    owned = [fold(str(p)).rstrip("/") for p in was.get("paths") or []]
    mine = {x for x in r.stdout.decode("utf-8", "surrogateescape").split("\0") if x and not x.startswith(f"{DIR}/")
            and any(fold(x) == p or fold(x).startswith(p + "/") or p.startswith(fold(x) + "/") for p in owned)}
    out, files = hashlib.sha256(), {}
    for x in sorted(mine | set(was.get("untracked") or [])):
        files[x] = sha(root / x)
        out.update(f"{x}\0{files[x] or 'unreadable'}\n".encode("utf-8", "surrogateescape"))
    return out.hexdigest(), files


def verified(r: dict, left: dict[str, str], root: Path) -> dict | None:
    """What 1.x accepted at its close: {proof file: hash}, or {"cmd": the command of its receipt}, which runs again at the
    close. A check inside is not one of the public surface, a pair needs its two sides, and neither the proof nor the files
    that it was about changed. None: open."""
    if r.get("proof_worktree") in left:
        return None
    if "phase" in r or r.get("status") == "verified_internal" and r.get("surface") == "internal":
        return {}
    if r.get("status") == "verified_contract" and not (r.get("pair") and not r.get("pair_checked")):
        with contextlib.suppress(OSError):
            data = (root / str(r.get("proof_cite") or "")).read_bytes()
            text = re.sub(rb"\r\n?", b"\n", data)  # 1.x before 0.8.35 made the hash of this
            if r.get("proof_sha") in (digest(data), digest(text)):
                with contextlib.suppress(ValueError, AttributeError):
                    run = json.loads(data)
                    if run.get("kernel_attested") is True and str(run.get("command") or "").strip():
                        return {"cmd": str(run["command"])}
                files, was = {}, r.get("proof_product")
                if isinstance(was, dict):
                    now, files = product(root, was)
                    if now != was.get("sha256"):
                        return None
                return {r["proof_cite"]: digest(data), **files}
    return None


def worktrees(old: Path, root: Path) -> dict[str, str]:
    """{child: worktree} with work that the project does not have."""
    def git(*a) -> str:  # with no hook and no program from the configuration of that worktree
        r = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *a], capture_output=True, text=True, errors="replace")
        return r.stdout.strip()
    try:
        trees = json.loads((old / "work/worktrees.json").read_text(encoding="utf-8"))["trees"]
        out = {}
        for name, t in trees.items():
            if t.get("path") and os.path.isdir(t["path"]):
                dirty = [x for x in git("-C", t["path"], "status", "--porcelain").splitlines() if "__pycache__" not in x and DIR not in x]
                head = git("-C", t["path"], "rev-parse", "HEAD")
                if dirty or head and any(x.startswith("+") for x in git("-C", str(root), "cherry", "HEAD", head).splitlines()):
                    out[name] = t["path"]
        return out
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def build(f: Field, old: Path, kept: str) -> str:
    """Write one 1.x order as a request. A line of the 1.x index stays word for word."""
    data = read(old / "ORDER.json")
    mission = " ".join(str(data.get("mission") or "").split())
    rows = read(old / "REQUIREMENTS.json").get("requirements") if (old / "REQUIREMENTS.json").is_file() else []
    rows = [r for r in rows or [] if isinstance(r, dict) and r.get("status") != "superseded" and str(r.get("text") or "").strip()]
    soft = [r for r in rows if r.get("binding") is False]  # these never stopped the close of 1.x
    rows, left = [r for r in rows if r.get("binding") is not False], worktrees(old, f.root)
    texts = {" ".join(str(r["text"]).split()) for r in rows}
    ended = data.get("done_when_closed_phases") or []
    for t in (" ".join(str(x).split()) for x in data.get("done_when") or []):
        if t and t != SEED and t not in texts:
            phase = m[1].lower() if (m := PHASE.match(t)) else ""
            rows.append({"text": t, **({"phase": phase, "proof_cite": f"the phase {phase} was closed"} if phase in ended else {})})
    if not mission:
        raise Stop(f"{old / 'ORDER.json'} has no mission. Nothing was changed")
    f.home.mkdir(parents=True, exist_ok=True)
    f.write_order(mission + "\n", "start", v=VERSION)
    if rows:
        f.add("need", to=1, needs=[" ".join(str(r["text"]).split()) for r in rows], **{"from": "1.x SPEC"})
    away = kept.split("/fields/")[0]
    proofs = [verified(r, left, f.root) for r in rows]
    for n, (r, proof) in enumerate(zip(rows, proofs), 1):
        if proof and "cmd" in proof:
            f.add("proof", lines=[PART + n], cmd=re.sub(rf"(?<![\w.-]){re.escape(DIR)}(?![\w.-])", away, proof["cmd"]), ok=True)
        elif proof is not None:
            seen = {f"{away}/{p.removeprefix(DIR + '/')}" if p.startswith(DIR + "/") else p: sha for p, sha in proof.items()}
            f.add("note", lines=[PART + n], why=f"verified in the 1.x field: {r.get('proof_cite') or r.get('id')}", **({"seen": seen} if seen else {}))
    f.add("keep", text=f"This request comes from the 1.x field {data.get('id')}. Its complete text is {kept}/SPEC.md, and its records "
                       f"are in {kept}/. A path .orderfield/... in those records is now below {away}/.", **{"from": "of start --migrate"})
    for c in data.get("constraints") or []:
        if not OWN.match(str(c)):
            f.add("keep", text=" ".join(str(c).split()), **{"from": "1.x constraint"})
    for c in data.get("pinned_contracts") or []:
        f.add("keep", text=f"no child changes {c}", **{"from": "1.x pinned contract"})
    if note := " ".join(str(data.get("notes") or "").split()):
        f.add("keep", text=note, **{"from": "1.x notes"})
    for b in data.get("backlog") or []:
        if isinstance(b, dict) and b.get("text") and not b.get("done"):
            f.add("keep", text=f"a step that is not done: {' '.join(str(b['text']).split())}", **{"from": "1.x backlog"})
    more = [f"{len(soft)} advisory (not binding) requirements of 1.x are not in the list. They are in {kept}/REQUIREMENTS.json; the user decides"] if soft else []
    more += [f"the worktree {p} of the 1.x child {n} has work that is not in the project" for n, p in left.items()]
    for text in more:
        f.add("keep", text=text, **{"from": "of start --migrate"})
    table(f)
    done = sum(p is not None for p in proofs)
    return "\n  ".join([f"request {f.n}: {len(rows)} requirements, {done} verified in 1.x, {len(rows) - done} open. {mission[:80]}", *more])


def migrate() -> None:
    home = next((h for h in homes(Path.cwd()) if open_1x(h)), None)
    if home and home.is_symlink():
        raise Stop(f"{home} is a link to another field. Migrate {home.resolve()}, not this one")
    with contextlib.ExitStack() as held:
        if home:  # no session can write in a request between its copy and the renames
            held.enter_context(Field(home).lock())
            for x in Field.all(home):
                if x.n > 1:
                    held.enter_context(x.lock())
        move(home if home and open_1x(home) else None, held)


def move(home: Path | None, held: contextlib.ExitStack) -> None:
    new = Path(str(home or Path.cwd() / DIR) + ".new")
    if not home:
        if any((h / "1x").is_dir() and has_direct(h) for h in homes(Path.cwd())):
            return print("the migration is complete. next: of resume")
        here = any(has_direct(h) for h in homes(Path.cwd()))
        raise Stop(f"no open field of version 1 is here. next: of {'resume' if here else 'start'}")
    olds = [p.parent for p in open_1x(home)]
    if link := next((p for p in (*olds, *(d / "ORDER.json" for d in olds)) if p.is_symlink()), None):
        raise Stop(f"{link} is a link to another field. Migrate {link.resolve()}, not this one")
    if live := [n for d in olds for n in running(d)]:
        raise Stop(f"a 1.x child still runs: {', '.join(live)}. Wait for it, or end that process")
    direct = Field.all(home) if has_direct(home) else []
    if left := [n for x in direct for n in busy(x)]:
        raise Stop(f"{left[0]} still runs. Wait for it, or: of stop {left[0]}")
    if new.exists():
        shutil.rmtree(new)
    new.mkdir(mode=0o700)
    name = f"1x-{len(before) + 1}" if (before := [p.name for p in home.glob("1x*") if p.is_dir()]) else "1x"
    try:
        (new / ".gitignore").write_text("*\n", encoding="utf-8")
        for p in (home / x for x in (*HERE, *before)) if direct else ():  # the requests of this engine that are here also continue
            if p.is_dir():
                shutil.copytree(p, new / p.name, symlinks=True)
            elif p.is_file():
                shutil.copy2(p, new / p.name)
        # The latest order is the last one, so that this session continues it.
        said = []
        for n, old in enumerate(sorted(olds, key=lambda d: (d / "ORDER.json").stat().st_mtime), 1 + max((x.n for x in direct), default=0)):
            f = Field(new) if n == 1 else Field(new / "requests" / str(n), home.parent)
            said.append(build(f, old, (Path(DIR) / name / old.relative_to(home)).as_posix()))
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    if os.name == "nt":  # it does not rename a directory with an open file
        held.close()
    os.rename(home, new / name)
    with contextlib.suppress(FileNotFoundError):  # another command of `of` finished it: see homes()
        os.rename(new, home)
    print("\n".join(said))
    print(f"The 1.x records are in {DIR}/{name}/. Nothing was deleted.\nnext: of resume" + (" N (the number of the request)" if len(said) + len(direct) > 1 else ""))
