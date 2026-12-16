#!/usr/bin/env python3
"""Stdlib before/after benchmark harness for Orderfield.

Creates a throwaway git repo, initializes a field with ``scripts/of.py``,
packs children (measuring WAL bytes written by each commit), then times N
runs of ``of doctor``, ``of pulse``, ``of resume --json`` and ``of --help``.

Examples::

    python3 scripts/bench_of.py --label before
    python3 scripts/bench_of.py --label after --json
    python3 scripts/bench_of.py --quick --json
    python3 scripts/bench_of.py --runs 50 --packs 50 --label probe50
    python3 scripts/bench_of.py --scale-gate --json
    python3 scripts/bench_of.py --scale-gate --quick --json
    python3 scripts/bench_of.py --with-fast-tier --label after

``--scale-gate`` is opt-in: it forces 50 packed children in the temp field and
fails (exit 1) when the median of ``resume``, ``status`` or ``pulse`` exceeds
0.2s or ``doctor`` exceeds 0.25s. Default and ``--quick`` runs without the
flag keep their existing shape.

``--repo`` selects an Orderfield checkout whose ``scripts/of.py`` is measured.
No third-party modules; no kernel changes. ``--quick`` uses 2 runs and 1 pack.
``wal.commits[].written_bytes`` counts bytes in WAL files with new inodes
(hardlink/dedup reuse is excluded); ``new_generation_bytes`` is the logical
size of the new generation, comparable across baseline and optimized runs.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OF_PY = ROOT / "scripts" / "of.py"
ENV_DROP = (
    "OF_CHILD",
    "OF_HANDOFF_CHILD",
    "OF_FIELD",
    "OF_FIELD_STRICT",
    "OF_JSON",
    "OF_SESSION_ID",
)
COMMAND_NAMES = ("resume", "status", "doctor", "pulse", "resume_json", "help")
INIT_AGENT_BAND = "10-50"
MAX_PACKS = 50
SCALE_GATE_CHILDREN = 50
SCALE_GATE_COMMANDS = ("resume", "status", "doctor", "pulse")
SCALE_GATE_THRESHOLDS = {
    "resume": 0.2,
    "status": 0.2,
    "doctor": 0.25,
    "pulse": 0.2,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ENV_DROP}
    env["OF_NO_UPDATE_CHECK"] = "1"
    return env


def run_cmd(argv: list[str], cwd: Path, *, timeout: float = 180.0) -> tuple[float, int, str, str]:
    start = time.perf_counter()
    proc = subprocess.run(
        argv,
        cwd=str(cwd),
        env=clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )
    secs = time.perf_counter() - start
    return secs, int(proc.returncode), proc.stdout or "", proc.stderr or ""


def must_run(argv: list[str], cwd: Path, *, what: str) -> tuple[float, str]:
    secs, rc, out, err = run_cmd(argv, cwd)
    if rc != 0:
        detail = (err or out).strip().splitlines()
        tail = detail[-1] if detail else f"exit {rc}"
        raise SystemExit(f"bench_of: {what} failed (exit {rc}): {tail}")
    return secs, out


def git_init(repo: Path) -> None:
    for argv in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "bench@example.invalid"],
        ["git", "config", "user.name", "of-bench"],
        ["git", "commit", "-q", "--allow-empty", "-m", "bench baseline"],
    ):
        secs, rc, out, err = run_cmd(argv, repo)
        if rc != 0:
            detail = (err or out).strip() or f"exit {rc}"
            raise SystemExit(f"bench_of: {' '.join(argv)} failed: {detail}")


def wal_snapshot(root: Path) -> dict[tuple[int, int], tuple[int, int]]:
    """Map (dev, ino) -> (size, allocated_blocks*512) for regular WAL files."""
    wal = root / ".orderfield" / "wal"
    found: dict[tuple[int, int], tuple[int, int]] = {}
    if not wal.is_dir():
        return found
    for dirpath, _dirnames, filenames in os.walk(wal):
        for name in filenames:
            path = Path(dirpath) / name
            try:
                st = path.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            blocks = int(getattr(st, "st_blocks", 0)) * 512
            found[(st.st_dev, st.st_ino)] = (int(st.st_size), blocks)
    return found


def wal_generation_bytes(root: Path) -> tuple[str, int]:
    current = root / ".orderfield" / "wal" / "CURRENT.json"
    try:
        gen = str(json.loads(current.read_text(encoding="utf-8")).get("generation") or "")
    except (OSError, ValueError, TypeError):
        gen = ""
    if not gen:
        return "", 0
    gen_dir = root / ".orderfield" / "wal" / gen
    total = 0
    for dirpath, _dirnames, filenames in os.walk(gen_dir):
        for name in filenames:
            try:
                st = (Path(dirpath) / name).lstat()
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                total += int(st.st_size)
    return gen, total


def measure_wal(root: Path, of_py: Path, packs: int) -> dict:
    commits = []
    py = sys.executable
    for i in range(1, packs + 1):
        before = wal_snapshot(root)
        cid = f"bench{i}"
        argv = [
            py, str(of_py), "pack",
            "--slice", f"bench slice {i}",
            "--role", "explorer",
            "--child-id", cid,
        ]
        secs, _out = must_run(argv, root, what=f"pack {cid}")
        after = wal_snapshot(root)
        gen, gen_bytes = wal_generation_bytes(root)
        written = sum(size for key, (size, _blocks) in after.items() if key not in before)
        logical = sum(size for size, _blocks in after.values())
        disk = sum(blocks for _size, blocks in after.values())
        commits.append(
            {
                "pack": i,
                "child_id": cid,
                "generation": gen,
                "written_bytes": int(written),
                "new_generation_bytes": int(gen_bytes),
                "wal_logical_bytes": int(logical),
                "wal_disk_bytes": int(disk),
                "seconds": round(secs, 4),
                "exit_code": 0,
            }
        )
    written_samples = [c["written_bytes"] for c in commits]
    gen_samples = [c["new_generation_bytes"] for c in commits]
    return {
        "packs": packs,
        "commits": commits,
        "median_written_bytes": int(round(statistics.median(written_samples))) if written_samples else 0,
        "median_new_generation_bytes": int(round(statistics.median(gen_samples))) if gen_samples else 0,
        "total_written_bytes": int(sum(written_samples)),
        "median_seconds": round(statistics.median([c["seconds"] for c in commits]), 4) if commits else 0.0,
    }


def time_command(argv: list[str], cwd: Path, runs: int, *, parse_json: bool = False) -> dict:
    samples: list[float] = []
    exit_codes: list[int] = []
    json_ok = True
    for _ in range(runs):
        secs, rc, out, _err = run_cmd(argv, cwd)
        samples.append(round(secs, 4))
        exit_codes.append(rc)
        if parse_json:
            try:
                json.loads(out)
            except ValueError:
                json_ok = False
    ok = all(rc == 0 for rc in exit_codes) and json_ok
    return {
        "n": runs,
        "samples_s": samples,
        "median_s": round(statistics.median(samples), 4) if samples else 0.0,
        "best_s": round(min(samples), 4) if samples else 0.0,
        "worst_s": round(max(samples), 4) if samples else 0.0,
        "ok": bool(ok),
        "exit_codes": exit_codes,
    }


def bench_command_set(root: Path, of_py: Path, runs: int) -> dict[str, dict]:
    py = sys.executable
    specs = {
        "resume": ([py, str(of_py), "resume"], False),
        "status": ([py, str(of_py), "status"], False),
        "doctor": ([py, str(of_py), "doctor"], False),
        "pulse": ([py, str(of_py), "pulse"], False),
        "resume_json": ([py, str(of_py), "resume", "--json"], True),
        "help": ([py, str(of_py), "--help"], False),
    }
    return {
        name: time_command(argv, root, runs, parse_json=parse_json)
        for name, (argv, parse_json) in specs.items()
    }


def evaluate_scale_gate(
    commands: dict[str, dict],
    *,
    runs: int | None = None,
    children: int = SCALE_GATE_CHILDREN,
    thresholds: dict[str, float] | None = None,
) -> dict:
    """Judge the N=50 read-latency gate from measured command rows."""
    limits = dict(SCALE_GATE_THRESHOLDS if thresholds is None else thresholds)
    rows: dict[str, dict] = {}
    failures: list[str] = []
    for name in SCALE_GATE_COMMANDS:
        limit = float(limits[name])
        row = commands.get(name)
        if not isinstance(row, dict):
            rows[name] = {
                "n": 0,
                "median_s": None,
                "best_s": None,
                "worst_s": None,
                "threshold_s": limit,
                "ok": False,
                "pass": False,
            }
            failures.append(f"{name}: missing measurement")
            continue
        median = float(row.get("median_s") or 0.0)
        command_ok = bool(row.get("ok"))
        passed = command_ok and median <= limit
        rows[name] = {
            "n": int(row.get("n") or 0),
            "median_s": round(median, 4),
            "best_s": row.get("best_s"),
            "worst_s": row.get("worst_s"),
            "threshold_s": limit,
            "ok": command_ok,
            "pass": passed,
        }
        if not passed:
            if not command_ok:
                failures.append(f"{name}: command failed")
            else:
                failures.append(
                    f"{name}: median {median:.4f}s > threshold {limit:.4f}s"
                )
    return {
        "children": int(children),
        "runs": int(runs) if runs is not None else int(
            (commands.get("doctor") or {}).get("n") or 0
        ),
        "thresholds": {name: float(limits[name]) for name in SCALE_GATE_COMMANDS},
        "commands": rows,
        "failures": failures,
        "ok": not failures,
    }


def measure_fast_tier(of_py: Path, timeout: float = 180.0) -> dict:
    repo = of_py.resolve().parents[1]
    runner = repo / "scripts" / "run_tests.py"
    argv = [sys.executable, str(runner), "--fast"]
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            argv,
            cwd=str(repo),
            env=clean_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
        secs = time.perf_counter() - start
        lines = (proc.stdout or "").strip().splitlines()
        return {
            "command": " ".join(argv),
            "exit_code": int(proc.returncode),
            "seconds": round(secs, 4),
            "ok": proc.returncode == 0,
            "summary": lines[-1] if lines else "",
        }
    except subprocess.TimeoutExpired:
        return {
            "command": " ".join(argv),
            "exit_code": -1,
            "seconds": round(time.perf_counter() - start, 4),
            "ok": False,
            "summary": f"TIMEOUT after {timeout:.0f}s",
        }


def measure_repo_path(of_py: Path, runs: int) -> dict[str, dict]:
    repo = of_py.resolve().parents[1]
    py = sys.executable
    return {
        "doctor": time_command([py, str(of_py), "doctor"], repo, runs),
        "pulse": time_command([py, str(of_py), "pulse"], repo, runs),
    }


def render_text(report: dict) -> str:
    lines = [
        f"Orderfield benchmark label={report['label']} at={report['timestamp']}",
        f"of: {report['of_py']}",
        f"runs={report['runs']} packs={report['wal']['packs']}",
        "",
        "commands (temp field, N runs):",
    ]
    for name in COMMAND_NAMES:
        row = report["commands"][name]
        lines.append(
            f"  {name:12s} median {row['median_s']:7.3f}s  best {row['best_s']:7.3f}s  "
            f"n={row['n']}  ok={row['ok']}"
        )
    if report.get("repo_path"):
        lines.append("")
        lines.append("repo checkout:")
        for name, row in report["repo_path"].items():
            lines.append(
                f"  {name:12s} median {row['median_s']:7.3f}s  best {row['best_s']:7.3f}s  "
                f"n={row['n']}  ok={row['ok']}"
            )
    wal = report["wal"]
    lines.append("")
    lines.append("WAL per pack commit:")
    for row in wal["commits"]:
        lines.append(
            f"  pack {row['pack']} {row['child_id']}: written {row['written_bytes']} B  "
            f"new_gen {row['new_generation_bytes']} B  wall {row['seconds']:.3f}s"
        )
    lines.append(
        f"  median written {wal['median_written_bytes']} B  "
        f"median new_gen {wal['median_new_generation_bytes']} B  "
        f"total written {wal['total_written_bytes']} B"
    )
    if report.get("fast_tier"):
        tier = report["fast_tier"]
        lines.append("")
        lines.append(
            f"fast tier: exit {tier['exit_code']}  wall {tier['seconds']:.3f}s  "
            f"ok={tier['ok']}  {tier['summary']}"
        )
    gate = report.get("scale_gate")
    if gate is not None:
        lines.append("")
        lines.append(
            f"scale gate N={gate['children']} children runs={gate['runs']} "
            f"ok={gate['ok']}:"
        )
        for name in SCALE_GATE_COMMANDS:
            row = gate["commands"][name]
            median = "n/a" if row["median_s"] is None else f"{row['median_s']:.3f}"
            lines.append(
                f"  {name:12s} median {median}s  "
                f"threshold {row['threshold_s']:.2f}s  pass={row['pass']}"
            )
        if gate["failures"]:
            lines.append("  failures: " + "; ".join(gate["failures"]))
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="bench_of",
        description="Benchmark Orderfield doctor/pulse/resume, WAL bytes per pack commit and fast tier.",
    )
    ap.add_argument("--repo", default=str(ROOT), help="checkout whose scripts/of.py is measured")
    ap.add_argument("--label", default="current", help="label for this run (before|after|...)")
    ap.add_argument("--runs", type=int, default=None, help="timed runs per command (default 9; 2 with --quick)")
    ap.add_argument("--packs", type=int, default=None, help="pack commits for WAL bytes (default 3; 1 with --quick)")
    ap.add_argument("--quick", action="store_true", help="short run: 2 command runs, 1 pack")
    ap.add_argument("--json", action="store_true", help="emit one JSON object on stdout")
    ap.add_argument("--with-repo", action="store_true", help="also time doctor/pulse on the measured checkout")
    ap.add_argument("--with-fast-tier", action="store_true", help="also time scripts/run_tests.py --fast")
    ap.add_argument(
        "--scale-gate",
        action="store_true",
        help="opt-in N=50 scale gate: 50 packed children; fail above the read thresholds",
    )
    ap.add_argument("--keep", action="store_true", help="print temp field path and keep it")
    args = ap.parse_args(argv)
    if args.scale_gate and args.packs is not None and args.packs != SCALE_GATE_CHILDREN:
        ap.error(f"--scale-gate requires --packs {SCALE_GATE_CHILDREN}")
    if args.runs is None:
        args.runs = 2 if args.quick else 9
    if args.scale_gate:
        args.packs = SCALE_GATE_CHILDREN
    elif args.packs is None:
        args.packs = 1 if args.quick else 3
    if args.runs < 1:
        ap.error("--runs must be >= 1")
    if args.packs < 1:
        ap.error("--packs must be >= 1")
    if args.packs > MAX_PACKS:
        ap.error(f"--packs must be <= {MAX_PACKS} (init --agent-band {INIT_AGENT_BAND} cap)")
    return args


def init_argv(of_py: Path) -> list[str]:
    return [
        sys.executable, str(of_py), "init",
        "--mission", "bench field",
        "--phase", "explore",
        "--agent-band", INIT_AGENT_BAND,
    ]


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    of_py = (Path(args.repo).resolve() / "scripts" / "of.py")
    if not of_py.is_file():
        print(f"bench_of: missing {of_py}", file=sys.stderr)
        return 2
    timestamp = utc_now()
    tmp_ctx = None
    if args.keep:
        root = Path(tempfile.mkdtemp(prefix="of_bench_"))
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="of_bench_")
        root = Path(tmp_ctx.name)
    try:
        git_init(root)
        must_run(init_argv(of_py), root, what="init")
        wal = measure_wal(root, of_py, args.packs)
        commands = bench_command_set(root, of_py, args.runs)
        scale_gate = (
            evaluate_scale_gate(commands, runs=args.runs, children=args.packs)
            if args.scale_gate
            else None
        )
        report = {
            "v": 1,
            "label": str(args.label),
            "timestamp": timestamp,
            "of_py": str(of_py),
            "repo": str(Path(args.repo).resolve()),
            "runs": args.runs,
            "quick": bool(args.quick),
            "host": {
                "platform": platform.platform(),
                "python": platform.python_version(),
            },
            "commands": commands,
            "wal": wal,
            "scale_gate": scale_gate,
            "repo_path": measure_repo_path(of_py, args.runs) if args.with_repo else None,
            "fast_tier": measure_fast_tier(of_py) if args.with_fast_tier else None,
        }
        if args.keep:
            report["temp_dir"] = str(root)
            print(f"bench_of: kept temp field at {root}", file=sys.stderr)
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_text(report))
    ok = all(row["ok"] for row in commands.values())
    if report.get("repo_path"):
        ok = ok and all(row["ok"] for row in report["repo_path"].values())
    if report.get("fast_tier") is not None:
        ok = ok and bool(report["fast_tier"]["ok"])
    if report.get("scale_gate") is not None:
        ok = ok and bool(report["scale_gate"]["ok"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
