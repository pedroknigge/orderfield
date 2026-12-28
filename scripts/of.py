#!/usr/bin/env python3
"""Orderfield: the user's request on disk, with proof for each line. Stdlib only. The engine is in scripts/direct/."""
import sys

FLOOR = (3, 11)

if sys.version_info[:2] < FLOOR:  # before any import, so that an old interpreter gives one line and not a traceback
    if sys.argv[1:2] == ["hook"]:  # a hook runs in each project; it must not disturb one with no field
        sys.exit(0)
    sys.stderr.write("of: Orderfield needs Python %d.%d+ (found %d.%d)\n" % (FLOOR + tuple(sys.version_info[:2])))
    sys.exit(1)

from direct.core import main  # noqa: E402

if __name__ == "__main__":
    main()
