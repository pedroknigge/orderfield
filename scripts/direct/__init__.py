"""The direct engine: the user's request verbatim, and proof for each line. See core.py."""
import json
import os
from pathlib import Path

HOME = ".orderfield"
DIRECT = {"start", "new", "issue", "amend", "need", "plan", "keep", "split", "prove", "note", "run", "loop", "team", "watch", "hook", "--version"}
SHARED = {"resume", "status", "close", "stop", "", "-h", "--help"}  # the nearest field selects the engine
FIELD_1X = {"init", "fields", "spec", "spec-diff", "phase", "patch", "handoff", "checkpoint", "pack", "unpack", "render",
            "spawn", "progress", "wave", "pulse", "collect", "integrate", "next-wave", "contrast", "gc", "migrate", "retain"}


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
    if verb in SHARED | FIELD_1X:
        if any(os.environ.get(k) for k in ("OF_FIELD_HOME", "OF_FIELD")):  # set only for a 1.x field
            return False
        # A 1.x verb in a direct field gets the usage of the direct engine, not a second field.
        return next((has_direct(h) for h in homes(Path.cwd())), verb in SHARED)
    return verb in DIRECT
