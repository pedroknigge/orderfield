"""Project root, active field home, and canonical artifact paths (L0)."""
from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from of.errors import die
from of.fs import safe_relative_path


FIELD_ID_RE = re.compile(r"^ord_[0-9a-f]{8}$")
FIELD_SPEC_MD = ".orderfield/SPEC.md"


_active_field_home: ContextVar[Path | None] = ContextVar(
    "of_field_home", default=None
)


def skill_root() -> Path:
    return Path(__file__).resolve().parents[2]


def kernel_repo_root() -> Path:
    return skill_root()


def _field_tree_at(path: Path) -> bool:
    """True when this directory holds a legacy ORDER or a nested field home."""
    of = path / ".orderfield"
    if (of / "ORDER.json").is_file():
        return True
    fields = of / "fields"
    if not fields.is_dir():
        return False
    try:
        children = fields.iterdir()
    except OSError:
        return False
    return any(
        child.is_dir() and (child / "ORDER.json").is_file() for child in children
    )


def find_root(start: Path | None = None) -> Path:
    cur = (start or Path.cwd()).resolve()
    for p in [cur, *cur.parents]:
        if _field_tree_at(p):
            parent = next((q for q in p.parents if _field_tree_at(q)), None)
            if parent is not None:
                die(
                    f"ambiguous root: {p / '.orderfield'} is inside "
                    f"{parent / '.orderfield'}; cd to the project root "
                    "or of migrate",
                    kind="root-stub",
                )
            return p
        if (p / ".git").exists():
            return p
    return cur


def of_dir(root: Path | None = None) -> Path:
    return (root or find_root()) / ".orderfield"


def fields_dir(root: Path | None = None) -> Path:
    return of_dir(root) / "fields"


def bound_field_home() -> Path | None:
    """Context-bound field home, or None when bind did not select one."""
    return _active_field_home.get()


def field_home(root: Path | None = None) -> Path:
    """Active field directory: legacy `.orderfield/` or `.orderfield/fields/<id>/`."""
    override = _active_field_home.get()
    if override is not None:
        return override
    return of_dir(root)


def set_field_home(path: Path) -> None:
    _active_field_home.set(path)


@contextmanager
def using_field_home(path: Path) -> Any:
    token = _active_field_home.set(path)
    try:
        yield
    finally:
        _active_field_home.reset(token)


def clear_field_home() -> None:
    _active_field_home.set(None)


def require_field_id(text: str) -> str:
    fid = str(text or "").strip()
    if not FIELD_ID_RE.match(fid):
        die(f"invalid field id {text!r}; expected ord_<8 hex>")
    return fid


def field_is_open(order: dict[str, Any]) -> bool:
    return not bool(order.get("spec_closed"))


def origin_session_id(order: dict[str, Any]) -> str:
    origin = order.get("origin")
    if not isinstance(origin, dict):
        return ""
    return str(origin.get("session_id") or "").strip()


def physical_field_rel(root: Path, canonical: str) -> str:
    """Map a `.orderfield/...` contract path onto the active field home."""
    prefix = ".orderfield/"
    text = str(canonical or "")
    if not text.startswith(prefix) or text.startswith(".orderfield/fields/"):
        return text  # not a contract path, or already physical (idempotent)
    home = field_home(root).resolve()
    of = of_dir(root).resolve()
    rest = text[len(prefix) :]
    if home == of:
        return text
    try:
        rel = home.relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return text
    return f"{rel}/{rest}"


def physical_artifact_path(
    root: Path, canonical: str, label: str, *, reject_symlinks: bool = False
) -> Path:
    """Canonical `.orderfield/...` artifact -> absolute path at the physical
    field home, containment-checked. The one composition every reader uses."""
    return safe_relative_path(
        root, physical_field_rel(root, canonical), label, reject_symlinks=reject_symlinks
    )


def order_path(root: Path | None = None) -> Path:
    return field_home(root) / "ORDER.json"


def state_path(root: Path | None = None) -> Path:
    return field_home(root) / "state.json"


def session_path(root: Path | None = None) -> Path:
    return field_home(root) / "session.json"


def field_lock_path(root: Path | None = None) -> Path:
    return of_dir(root) / "field.lock"


def spec_path(root: Path | None = None) -> Path:
    return field_home(root) / "SPEC.md"


def spec_log_dir(root: Path | None = None) -> Path:
    return field_home(root) / "spec-log"


def requirements_path(root: Path | None = None) -> Path:
    return field_home(root) / "REQUIREMENTS.json"


def worktrees_path(root: Path | None = None) -> Path:
    return field_home(root) / "work" / "worktrees.json"


def wave_dir(wave: int, root: Path | None = None) -> Path:
    return field_home(root) / "waves" / f"{wave:03d}"


def wave_numbers(root: Path) -> list[int]:
    wroot = field_home(root) / "waves"
    if not wroot.is_dir():
        return []
    nums: list[int] = []
    for path in wroot.iterdir():
        if path.is_dir() and path.name.isdigit():
            nums.append(int(path.name))
    return sorted(nums)


def field_rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()