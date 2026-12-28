"""The engine: the user's request verbatim, and proof for each line. See core.py."""
import contextlib
import json
import os
from pathlib import Path

HOME = ".orderfield"


def homes(cwd: Path):
    """Each .orderfield from here up to the root of the repository."""
    for d in (cwd, *cwd.parents):
        if any((d / f"{HOME}.new").glob("1x*")) and not (d / HOME).exists():  # a cut between the two renames of --migrate
            with contextlib.suppress(OSError):  # another command finished it at the same moment
                os.rename(d / f"{HOME}.new", d / HOME)
        if (d / HOME).is_dir():
            yield d / HOME
        if (d / ".git").exists():
            return


def has_direct(home: Path) -> bool:
    """Also if a cut came between the end of request 1 and the next one, and only request 2 is here."""
    return (home / "log.jsonl").is_file() or (home / "ORDER.md").is_file() or any(home.glob("requests/*/log.jsonl"))


def nearest(cwd: Path) -> Path | None:
    """The home that each command uses: a closed field of version 1 does not hide a request above it."""
    found = list(homes(cwd))
    return next((h for h in found if has_direct(h) or open_1x(h)), found[0] if found else None)


def open_1x(home: Path) -> list[Path]:
    """The orders of version 1 in this home that are not closed. A file that is not readable counts as open."""
    out, fields = [], sorted(home.glob("fields/*/ORDER.json"))
    for p in (home / "ORDER.json", *fields):
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                closed = data.get("spec_closed") is True or p.parent == home and data.get("id") in {x.parent.name for x in fields}  # an old copy
            except (ValueError, AttributeError, OSError, TypeError):
                closed = False
            if not closed:
                out.append(p)
    return out
