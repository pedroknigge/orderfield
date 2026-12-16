#!/usr/bin/env python3
"""Stdlib parallel test runner. CI script, not a kernel package.

Runs every ``tests/test_*.py`` module in isolated ``unittest`` worker
subprocesses (cwd = repo root, so ``tests.<mod>`` imports resolve), splitting
slow modules by class/test into parallel units up to ``--jobs`` at a time with
a per-unit ``--timeout``. Prints the slowest modules and every failing test
name; exits nonzero on any failure, error, or timeout. Same tests as
``python3 -m unittest discover -s tests``; wall-clock differs via parallel
workers plus the safe in-process CLI shim.

``--fast`` runs the curated smoke tier (``FAST_TIER``): a small subset of
low-cost kernel/contract modules for a quick local gate. Full/default
behavior is unchanged; explicit modules, ``--shard``, ``--jobs`` and
``--top`` still apply, with ``--fast`` filtering the selected set first.

    python3 scripts/run_tests.py --fast
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tests._harness import discover_command, module_command, module_env  # noqa: E402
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


DISCOVERY_MIN_TESTS = 10


def _static_test_count(mod: str) -> int:
    """Cheap AST count: tiny modules stay one worker, saving probe imports."""
    try:
        tree = ast.parse((TESTS / f"{mod}.py").read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return 0
    return sum(
        1 for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test")
    )


def static_unit_ids(mod: str) -> list[str] | None:
    """Enumerate unittest ids from source classes without spawning a probe."""
    try:
        tree = ast.parse((TESTS / f"{mod}.py").read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    prefix = mod if "." in mod else f"tests.{mod}"
    ids: list[str] = []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        for member in node.body:
            if (
                isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
                and member.name.startswith("test")
            ):
                ids.append(f"{prefix}.{node.name}.{member.name}")
    return ids


def module_test_ids(mod: str, timeout: float) -> list[str]:
    """Static ids first; a dynamic discovery probe is the parse-failure fallback."""
    ids = static_unit_ids(mod)
    if ids is not None:
        return ids
    return discover_unit_ids(mod, timeout) or []


def discover_unit_ids(mod: str, timeout: float) -> list[str] | None:
    """List real unittest ids for a module; None falls back to one whole-module worker."""
    box = Path(tempfile.mkdtemp(prefix=f"of-disc-{mod}-"))
    env = module_env(mod, box)
    try:
        proc = subprocess.run(
            discover_command(mod),
            cwd=str(ROOT), env=env, capture_output=True, text=True,
            timeout=min(max(timeout, 60.0), 300.0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        shutil.rmtree(box, ignore_errors=True)
    if proc.returncode != 0:
        return None
    marker = "OF_TEST_IDS:"
    for line in reversed((proc.stdout or "").splitlines()):
        if line.startswith(marker):
            try:
                ids = json.loads(line[len(marker):])
            except json.JSONDecodeError:
                return None
            if isinstance(ids, list) and all(isinstance(one, str) for one in ids):
                return ids
            return None
    return None


UNIT_CHUNK = 6


def _class_has_fixture(source: str, cls: str) -> bool:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls:
            return any(
                isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                and m.name in ("setUpClass", "tearDownClass")
                for m in node.body
            )
    return False


def plan_module_units(mod: str, ids: list[str] | None, chunk: int = UNIT_CHUNK) -> list[list[str] | None]:
    """Group discovered test ids into balanced workers, preserving class fixtures.

    Empty ids means a module whose loader deliberately yields nothing (or a
    failed probe): keep the legacy whole-module invocation. Blocks stay within
    one class when the class has setUpClass/tearDownClass, so class fixtures run
    once per worker and never get duplicated.
    """
    if not ids:
        return [None]
    classes: list[tuple[str, list[str]]] = []
    for tid in ids:
        cls = tid.rsplit(".", 1)[0]
        if not classes or classes[-1][0] != cls:
            classes.append((cls, [tid]))
        else:
            classes[-1][1].append(tid)
    try:
        source = (TESTS / f"{mod}.py").read_text(encoding="utf-8")
    except OSError:
        source = ""
    blocks: list[list[str]] = []
    for cls, members in classes:
        cls_name = cls.rsplit(".", 1)[-1]
        if len(members) <= chunk or _class_has_fixture(source, cls_name):
            blocks.append(members)
        else:
            parts = math.ceil(len(members) / chunk)
            for i in range(parts):
                blocks.append(members[i * len(members) // parts:(i + 1) * len(members) // parts])
    bins: list[list[str]] = []
    current: list[str] = []
    for block in blocks:
        if current and len(current) + len(block) > chunk:
            bins.append(current)
            current = []
        current = current + block
    if current:
        bins.append(current)
    return bins


def _unit_priority(mod: str, targets: list[str] | None, mod_tests: int) -> tuple[int, int]:
    """Long-pole first: timeout-named units, whole shims, then weighted chunks.

    Chunk cost weights test count, module source size (rich fixtures and long
    timeout sleeps live in big files) and module test count, so slow chunks
    start early instead of stretching the tail.
    """
    if targets is None:
        return (1, -10**6)
    if any("timeout" in one.rsplit(".", 1)[-1].lower() for one in targets):
        return (0, -10**6 - len(targets) * mod_tests)
    try:
        size = (TESTS / f"{mod}.py").stat().st_size
    except OSError:
        size = 1
    weight = len(targets) * (max(1, mod_tests) ** 0.25) * (size ** 0.5)
    return (2, -int(weight * 1000))


def order_units(units: dict[str, list[list[str] | None]]) -> list[tuple[str, list[str] | None]]:
    """Schedule likely-long workers first; small-module tails finish quick."""
    ranked: list[tuple[tuple[int, int], str, list[str] | None]] = []
    for mod, items in units.items():
        mod_tests = sum(len(t) for t in items if t) or 10
        for targets in items:
            ranked.append((_unit_priority(mod, targets, mod_tests), mod, targets))
    ranked.sort(key=lambda row: row[0])
    return [(mod, targets) for _, mod, targets in ranked]


def run_module(mod: str, timeout: float, targets: list[str] | None = None) -> dict:
    # Bytecode stays writable: each worker is a fresh subprocess, so a
    # read-only cache would recompile the whole kernel per run (CI has no
    # warm __pycache__). Python writes .pyc atomically; the repo .gitignore
    # already excludes __pycache__.
    box = Path(tempfile.mkdtemp(prefix=f"of-run-{mod}-"))
    env = module_env(mod, box)
    start = time.monotonic()
    try:
        proc = subprocess.Popen(
            module_command(mod, targets),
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
    finally:
        shutil.rmtree(box, ignore_errors=True)
    ran = _RAN_RE.search(out or "")
    failed = [f"{kind}: {where}" for kind, _name, where in _FAILED_RE.findall(out or "")]
    if timed_out:
        failed.append(f"TIMEOUT: tests.{mod} after {timeout:.0f}s")
    elif proc.returncode == 5 and not failed and targets is None and _is_loader_shim(mod):
        pass  # 3.12+: "NO TESTS RAN" from a load_tests shim (test_kernel) is not a failure
    elif proc.returncode != 0 and not failed:
        failed.append(f"EXIT {proc.returncode}: tests.{mod}")
    return {
        "mod": mod, "secs": time.monotonic() - start, "ok": not failed,
        "ran": int(ran.group(1)) if ran else 0, "failed": failed, "out": out or "",
    }


_RAMDISK_SECTORS = 2 * 1024 * 1024  # 1 GiB ram://, pages allocated on use.
_RAMDISK_TIMEOUT = 20.0


def _run_quiet(argv: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            argv, capture_output=True, text=True, timeout=_RAMDISK_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def create_ram_tempdir() -> tuple[Path | None, str | None]:
    """Mount a RAM-backed APFS volume on macOS for temporary test fields.

    Production durable_fsync uses F_FULLFSYNC on darwin, which flushes the
    physical drive on every WAL publish. A RAM volume exercises that real
    call (no production override) without the physical drive barrier for
    test temp fields. Returns (mountpoint, device); (None, None) falls back
    to the normal temp dir off darwin or when setup is unavailable.
    """
    if sys.platform != "darwin" or os.environ.get("OF_TEST_NO_RAMDISK") == "1":
        return None, None
    inherited = Path(os.environ.get("TMPDIR", ""))
    for part in inherited.parts:
        if part.startswith("OF_TEST_RAM_"):
            if (Path("/Volumes") / part).is_dir():
                return None, None  # nested runner: reuse the outer RAM volume
            break
    attached = _run_quiet(
        ["hdiutil", "attach", "-nomount", f"ram://{_RAMDISK_SECTORS}"]
    )
    if attached is None or attached.returncode != 0:
        return None, None
    tokens = (attached.stdout or "").split()
    device = tokens[0] if tokens else ""
    if not device.startswith("/dev/disk"):
        return None, None
    label = f"OF_TEST_RAM_{os.getpid()}"
    erased = _run_quiet(["diskutil", "erasevolume", "APFS", label, device])
    mountpoint = Path("/Volumes") / label
    if erased is None or erased.returncode != 0 or not mountpoint.is_dir():
        _run_quiet(["diskutil", "unmount", "force", str(mountpoint)])
        _run_quiet(["hdiutil", "detach", device])
        return None, None
    return mountpoint, device


def destroy_ram_tempdir(mountpoint: Path | None, device: str | None) -> None:
    if mountpoint is None or device is None:
        return
    done = _run_quiet(["umount", "-f", str(mountpoint)])
    if done is None or done.returncode != 0:
        _run_quiet(["diskutil", "unmount", "force", str(mountpoint)])
    _run_quiet(["hdiutil", "detach", device])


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
    ram_mount, ram_dev = create_ram_tempdir()
    saved_tempdir = tempfile.tempdir
    saved_tmpdir_env = os.environ.get("TMPDIR")
    if ram_mount is not None:
        os.environ["TMPDIR"] = str(ram_mount)
        tempfile.tempdir = str(ram_mount)
    try:
        if args.fast:
            units = {m: [None] for m in mods}
        else:
            probe = [m for m in mods if _static_test_count(m) >= DISCOVERY_MIN_TESTS]
            found = {
                m: module_test_ids(m, module_timeout(m, args.timeout))
                for m in probe
            }
            units = {
                m: plan_module_units(m, found.get(m)) if m in found else [None]
                for m in mods
            }
        work = order_units(units)
        results = []
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futures = [
                pool.submit(run_module, m, module_timeout(m, args.timeout), targets)
                for m, targets in work
            ]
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

        per_mod: dict[str, dict] = {}
        for r in results:
            agg = per_mod.setdefault(r["mod"], {"mod": r["mod"], "secs": 0.0, "ran": 0})
            agg["secs"] += r["secs"]
            agg["ran"] += r["ran"]
        slowest = sorted(per_mod.values(), key=lambda r: -r["secs"])
        print(f"\nslowest {min(args.top, len(slowest))} modules:")
        for r in slowest[: args.top]:
            print(f"  {r['secs']:7.1f}s  tests.{r['mod']}")
        failed = [f for r in results for f in r["failed"]]
        total = sum(r["ran"] for r in results)
        serial = sum(r["secs"] for r in results)
        print(f"\n{total} tests in {len(mods)} modules: wall {wall:.1f}s (module sum {serial:.1f}s)")
        if failed:
            print(f"\n{len(failed)} failing:")
            for f in failed:
                print(f"  {f}")
            return 1
        print("OK")
        return 0
    finally:
        if ram_mount is not None:
            if saved_tmpdir_env is None:
                os.environ.pop("TMPDIR", None)
            else:
                os.environ["TMPDIR"] = saved_tmpdir_env
            tempfile.tempdir = saved_tempdir
        destroy_ram_tempdir(ram_mount, ram_dev)


if __name__ == "__main__":
    sys.exit(main())
