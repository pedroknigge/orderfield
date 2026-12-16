#!/usr/bin/env python3
"""Stdlib parallel test runner. CI script, not a kernel package.

Runs every ``tests/test_*.py`` module in its own ``python -m unittest``
subprocess (cwd = repo root, so ``tests.<mod>`` imports resolve), up to
``--jobs`` at a time with a per-module ``--timeout``. Prints the slowest
modules and every failing test name; exits nonzero on any failure,
error, or timeout. Same tests as ``python3 -m unittest discover -s tests``,
only wall-clock differs: modules are subprocess-bound, not CPU-bound.

``--fast`` runs the curated smoke tier (``FAST_TIER``): a small subset of
low-cost kernel/contract modules for a quick local gate. Full/default
behavior is unchanged; explicit modules, ``--shard``, ``--jobs`` and
``--top`` still apply, with ``--fast`` filtering the selected set first.

    python3 scripts/run_tests.py --fast
"""
from __future__ import annotations

import argparse
import os
import re
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
_FAILED_RE = re.compile(r"^(FAIL|ERROR): (\S+) \(([^)]+)\)", re.M)
_RAN_RE = re.compile(r"^Ran (\d+) tests? in", re.M)
# test_kernel_cli is 131 tests and ~302s alone. Under the parallel runner
# (os.cpu_count() jobs) it exceeded the 900s default (2026-11-16 audit).
# 1800s is 2× that cap and ~6× the standalone time, and it still fits the
# 45-minute CI job: the module is the long pole, not a serial add-on.
MODULE_TIMEOUT_FLOOR = {"test_kernel_cli": 1800.0}

# Curated smoke tier for --fast: existing low-cost modules (each well under
# 2s standalone here) covering CLI parsing, field form, schema, python floor,
# version stamp, claims honesty, file protocol, and sources triage. Keep this
# a subset of existing modules; the full suite stays the default.
FAST_TIER = (
    "test_cli_parser",
    "test_field_form",
    "test_schema_subset",
    "test_python_floor",
    "test_version_stamp",
    "test_claims_honesty",
    "test_gb_protocol",
    "test_sources_triage",
)


def fast_mods(mods: list[str]) -> list[str]:
    """Keep only curated fast-tier modules, preserving ``discover`` order."""
    return [m for m in mods if m in FAST_TIER]


def module_timeout(mod: str, default: float) -> float:
    """Per-module seconds. A floor wins when the default is tighter."""
    floor = MODULE_TIMEOUT_FLOOR.get(mod)
    if floor is None:
        return default
    return max(default, floor)


def discover(names: list[str]) -> list[str]:
    mods = sorted(p.stem for p in TESTS.glob("test_*.py"))
    if names:
        wanted = {n.removeprefix("tests.").removesuffix(".py") for n in names}
        missing = wanted - set(mods)
        if missing:
            raise SystemExit(f"run_tests: no such module(s): {', '.join(sorted(missing))}")
        mods = [m for m in mods if m in wanted]
    # Big files first: a long module started last sets the wall clock.
    return sorted(mods, key=lambda m: -(TESTS / f"{m}.py").stat().st_size)


def shard_mods(mods: list[str], spec: str) -> list[str]:
    """Size-balanced subset for ``--shard I/N`` (1-based).

    ``discover`` hands mods over biggest-first; each lands in the currently
    lightest bucket. Wall clock tracks the heaviest shard, so weight balance
    beats round-robin on a long-pole suite (5 kernel modules are ~40% of the
    serial sum).
    """
    try:
        raw_i, raw_n = spec.split("/", 1)
        i, n = int(raw_i), int(raw_n)
    except ValueError:
        raise SystemExit(f"run_tests: --shard wants I/N, got {spec!r}")
    if n < 2 or not 1 <= i <= n:
        raise SystemExit(f"run_tests: --shard wants 1<=I<=N, N>=2, got {spec!r}")
    shards: list[list[str]] = [[] for _ in range(n)]
    weights = [0] * n
    for mod in mods:
        lightest = weights.index(min(weights))
        shards[lightest].append(mod)
        weights[lightest] += (TESTS / f"{mod}.py").stat().st_size
    return shards[i - 1]


def _is_loader_shim(mod: str) -> bool:
    """A module whose load_tests deliberately runs nothing (name loader only)."""
    return "\ndef load_tests(" in (TESTS / f"{mod}.py").read_text(encoding="utf-8")


def run_module(mod: str, timeout: float) -> dict:
    # Bytecode stays writable: each test module is a fresh subprocess, so a
    # read-only cache would recompile the whole kernel ~83× per run (CI has
    # no warm __pycache__). Python writes .pyc atomically; the repo
    # .gitignore already excludes __pycache__.
    env = {**os.environ, "OF_NO_UPDATE_CHECK": "1"}
    start = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, "-m", "unittest", "-v", f"tests.{mod}"],
        cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, start_new_session=True,
    )
    timed_out = False
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # the module's CLI children too
        except ProcessLookupError:
            pass
        out, _ = proc.communicate()
    ran = _RAN_RE.search(out or "")
    failed = [f"{kind}: {where}" for kind, _name, where in _FAILED_RE.findall(out or "")]
    if timed_out:
        failed.append(f"TIMEOUT: tests.{mod} after {timeout:.0f}s")
    elif proc.returncode == 5 and not failed and _is_loader_shim(mod):
        pass  # 3.12+: "NO TESTS RAN" from a load_tests shim (test_kernel) is not a failure
    elif proc.returncode != 0 and not failed:
        failed.append(f"EXIT {proc.returncode}: tests.{mod}")
    return {
        "mod": mod, "secs": time.monotonic() - start, "ok": not failed,
        "ran": int(ran.group(1)) if ran else 0, "failed": failed, "out": out or "",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("modules", nargs="*", help="limit to these modules (test_x or tests.test_x)")
    ap.add_argument("--jobs", "-j", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--timeout", type=float, default=900.0, help="per-module seconds (default 900)")
    ap.add_argument("--shard", metavar="I/N", default=None,
                    help="run size-balanced subset I of N (1-based); CI splits the matrix")
    ap.add_argument("--top", type=int, default=20, help="slowest modules to print (default 20)")
    ap.add_argument("--verbose", "-v", action="store_true", help="print every module's output")
    ap.add_argument("--fast", action="store_true",
                    help="run the curated fast smoke tier (subset of modules; default stays full)")
    args = ap.parse_args(argv)

    mods = discover(args.modules)
    if args.fast:
        mods = fast_mods(mods)
        if not mods:
            raise SystemExit("run_tests: --fast: no selected module is in the fast tier")
        print(f"run_tests: fast tier: {len(mods)} modules", flush=True)
    if args.shard:
        mods = shard_mods(mods, args.shard)
        print(f"run_tests: shard {args.shard}: {len(mods)} modules", flush=True)
    floors = ", ".join(
        f"{name}={module_timeout(name, args.timeout):.0f}s"
        for name in MODULE_TIMEOUT_FLOOR
    )
    print(
        f"run_tests: {len(mods)} modules, jobs={args.jobs}, "
        f"timeout={args.timeout:.0f}s; floors: {floors}",
        flush=True,
    )
    t0 = time.monotonic()
    results = []
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [pool.submit(run_module, m, module_timeout(m, args.timeout)) for m in mods]
        for fut in as_completed(futures):
            r = fut.result()
            results.append(r)
            mark = "ok  " if r["ok"] else "FAIL"
            print(f"{mark} {r['secs']:7.1f}s  {r['ran']:4d} tests  tests.{r['mod']}", flush=True)
            if args.verbose:
                print(r["out"].rstrip() + "\n", flush=True)
            elif not r["ok"]:  # the failure blocks, not every passing test line
                cut = r["out"].find("\n" + "=" * 70)
                print((r["out"][cut:] if cut >= 0 else r["out"][-4000:]).rstrip() + "\n", flush=True)
    wall = time.monotonic() - t0

    print(f"\nslowest {min(args.top, len(results))} modules:")
    for r in sorted(results, key=lambda r: -r["secs"])[: args.top]:
        print(f"  {r['secs']:7.1f}s  tests.{r['mod']}")
    failed = [f for r in results for f in r["failed"]]
    total = sum(r["ran"] for r in results)
    serial = sum(r["secs"] for r in results)
    print(f"\n{total} tests in {len(results)} modules: wall {wall:.1f}s (module sum {serial:.1f}s)")
    if failed:
        print(f"\n{len(failed)} failing:")
        for f in failed:
            print(f"  {f}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
