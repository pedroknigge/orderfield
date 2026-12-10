"""One resolver for proof citations: a real file, inside the project."""
from __future__ import annotations

import hashlib
from pathlib import Path


def resolve(root: Path, value: object) -> Path | None:
    text = str(value or "").strip()
    if not text:
        return None
    project = root.resolve()
    candidate = Path(text) if Path(text).is_absolute() else project / text
    try:
        if candidate.is_symlink():
            return None
        resolved = candidate.resolve()
        resolved.relative_to(project)
    except (OSError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
