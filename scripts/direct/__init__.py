"""The engine: the user's request verbatim, and proof for each line. See core.py."""
import json
import os
from pathlib import Path

HOME = ".orderfield"


def homes(cwd: Path):
    """Each .orderfield from here up to the root of the repository."""
    for d in (cwd, *cwd.parents):
        if (d / f"{HOME}.new/1x").is_dir() and not (d / HOME).exists():  # a cut between the two renames of --migrate
            os.rename(d / f"{HOME}.new", d / HOME)
        if (d / HOME).is_dir():
            yield d / HOME
        if (d / ".git").exists():
            return


def has_direct(home: Path) -> bool:
    return (home / "log.jsonl").is_file() or (home / "ORDER.md").is_file()


def open_1x(home: Path) -> list[Path]:
    """The orders of version 1 in this home that are not closed. A file that is not readable counts as open."""
    out = []
    for p in (home / "ORDER.json", *sorted(home.glob("fields/*/ORDER.json"))):
        if p.is_file():
            try:
                closed = json.loads(p.read_text(encoding="utf-8")).get("spec_closed") is True
            except (ValueError, AttributeError, OSError):
                closed = False
            if not closed:
                out.append(p)
    return out
