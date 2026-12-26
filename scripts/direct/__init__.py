"""The direct engine: the user's request verbatim, and proof for each line. See core.py."""
import json
import os
from pathlib import Path

HOME = ".orderfield"
DIRECT = {"start", "amend", "prove", "note", "run", "watch", "hook"}
SHARED = {"resume", "close", "stop"}  # the nearest field selects the engine


def homes(cwd: Path):
    """Each .orderfield from here up to the root of the repository."""
    for d in (cwd, *cwd.parents):
        if (d / HOME).is_dir():
            yield d / HOME
        if (d / ".git").exists():
            return


def has_direct(home: Path) -> bool:
    return (home / "log.jsonl").is_file() or (home / "ORDER.md").is_file()


def open_1x(home: Path) -> list[Path]:
    """The 1.x orders in this home that are not closed. A file that is not readable counts as open."""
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


def owns(argv: list[str]) -> bool:
    """True if this command is for the direct engine and not for the 1.x kernel."""
    verb = argv[0] if argv else ""
    if verb in SHARED:
        if any(os.environ.get(k) for k in ("OF_FIELD_HOME", "OF_FIELD")):  # set only for a 1.x field
            return False
        return next((has_direct(h) for h in homes(Path.cwd())), True)
    return verb in DIRECT
