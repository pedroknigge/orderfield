#!/usr/bin/env python3
"""Run each test in its own process, some at the same time. Stdlib only.

    python3 scripts/run_tests.py [MODULE ...] [--jobs N] [--shard 1/3] [--top N]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT_S = 300


def names(modules: list[str]) -> list[str]:
    sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
    found = modules or sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))
    out: list[str] = []

    def walk(suite) -> None:
        for t in suite:
            walk(t) if isinstance(t, unittest.TestSuite) else out.append(t.id())
    walk(unittest.defaultTestLoader.loadTestsFromNames([f"tests.{m.removeprefix('tests.').removesuffix('.py')}" for m in found]))
    return out


def one(name: str) -> tuple[float, str, int, str]:
    t = time.monotonic()
    try:
        r = subprocess.run([sys.executable, "-m", "unittest", name], cwd=ROOT, capture_output=True, text=True, errors="replace", timeout=LIMIT_S)
        code, out = r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        code, out = 1, f"no result after {LIMIT_S} s"
    return time.monotonic() - t, name, code, out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("modules", nargs="*")
    p.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 2))
    p.add_argument("--shard", default="1/1", metavar="K/N")
    p.add_argument("--top", type=int, default=5, help="print the slowest tests")
    o = p.parse_args()
    k, n = map(int, o.shard.split("/"))
    if not 1 <= k <= n:
        p.error("--shard is K/N with K from 1 to N")
    todo, t = names(o.modules)[k - 1::n], time.monotonic()
    if not todo:
        p.error("no test")
    with ThreadPoolExecutor(o.jobs) as x:
        rows = list(x.map(one, todo))
    bad = [r for r in rows if r[2]]
    for _, name, _, out in bad:
        print(f"\nFAIL {name}\n{out[-4000:]}")
    for s, name, *_ in sorted(rows, reverse=True)[:o.top]:
        print(f"{s:6.1f}s {name}")
    print(f"{len(rows) - len(bad)}/{len(rows)} tests passed in {time.monotonic() - t:.0f}s")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
