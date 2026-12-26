#!/usr/bin/env python3
"""Orderfield kernel — Haken slaving orchestration. Stdlib only.

Public CLI entry. The direct engine (`scripts/direct/`) owns new fields. The 1.x
kernel owns a field that has ORDER.json. Kernel internals live in the `scripts/of/` package
(field, spec, pack, regime, cli package). Adapters stay in of_adapters.py.
"""
from __future__ import annotations

import sys

# Compatibility floor (SKILL.md `compatibility:`). Checked before any package
# import so an old interpreter gets one line, not a SyntaxError traceback.
PYTHON_FLOOR = (3, 11)

if sys.version_info[:2] < PYTHON_FLOOR:
    if sys.argv[1:2] == ["hook"]:  # a hook runs in each project; it must not disturb one with no field
        sys.exit(0)
    sys.stderr.write(
        "of: error: python: Orderfield requires Python %d.%d+ (found %d.%d)\n"
        % (PYTHON_FLOOR + tuple(sys.version_info[:2]))
    )
    sys.exit(1)

from direct import owns  # noqa: E402

if owns(sys.argv[1:]):
    from direct.core import main
else:
    from of.cli import main


if __name__ == "__main__":
    main()
