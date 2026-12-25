"""Shared factory for module-level lazy compatibility `__getattr__`."""
from __future__ import annotations

import importlib
from typing import Any, Iterable, MutableMapping


def module_getattr(
    module_name: str,
    namespace: MutableMapping[str, Any],
    owners: Iterable[str],
    *,
    blocked: Iterable[str] = (),
):
    owner_list = tuple(owners)
    blocked_set = frozenset(blocked)

    def lazy(name: str):
        if name.startswith("__") or name in blocked_set:
            raise AttributeError(name)
        for owner in owner_list:
            module = importlib.import_module(owner)
            if hasattr(module, name):
                value = getattr(module, name)
                namespace[name] = value
                return value
        raise AttributeError(f"module {module_name!r} has no attribute {name!r}")

    return lazy
