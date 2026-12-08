"""Orderfield kernel internals — lazy compatibility surface.

The CLI entry is ``scripts/of.py``. Tests and external code may read
``of.Name``; this module resolves that name from its owning module on first
use. No eager import, no second copy of the kernel surface.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

_OWNERS = (
    "of.field",
    "of.spec",
    "of.pack",
    "of.regime",
    "of.wal",
    "of.receipt",
    "of.retain",
    "of.learn",
    "of.doctor",
    "of.roster",
    "of.replay",
    "of.residual_pin",
    "of.model_catalog",
    "of.model_discovery",
    "of.model_enrich",
    "of.learn_checks",
    "of.repo_metrics",
    "of_adapters",
    "of.host_ram",
    "of.cli",
)


def __getattr__(name: str):
    if name.startswith("__"):
        raise AttributeError(name)
    try:
        module = importlib.import_module(f"of.{name}")
    except ModuleNotFoundError:
        module = None
    if module is not None:
        globals()[name] = module
        return module
    for module_name in _OWNERS:
        module = importlib.import_module(module_name)
        if hasattr(module, name):
            value = getattr(module, name)
            globals()[name] = value
            return value
    raise AttributeError(f"module 'of' has no attribute {name!r}")


def __dir__() -> list[str]:
    names = set(globals())
    for module_name in _OWNERS:
        module = importlib.import_module(module_name)
        names.update(dir(module))
    return sorted(names)
