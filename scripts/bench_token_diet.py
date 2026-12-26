#!/usr/bin/env python3
"""Blind A/B stdout diet benchmark for Orderfield.

Runs a six-command battery on throwaway temp fields for two checkouts:
``--before-ref`` (default ``main``, extracted with ``git archive``) or
``--before-repo PATH`` against the current checkout (or ``--after-repo``).
The battery exercises ``of spec --add``, ``of spec --from-file`` (30
requirements), ``of spec --verified-contract``, ``of contrast``, ``of resume``
and ``of patch --quiet``; it also checks the read-only ``of spec`` listing for
requirement-row parity between the two checkouts.

Labels A/B are shuffled with ``--seed``; the label-to-side mapping is printed
only with ``--reveal``. The report gives stdout bytes, requirement rows and
exits per step plus the verdict ``after_better`` (exits match, battery exits
as expected, read-only listing parity holds, no step grew, total bytes fell).
JSON is one object on stdout with ``--json``.

Examples::

    python3 scripts/bench_token_diet.py --before-ref main --json
    python3 scripts/bench_token_diet.py --before-ref main --seed 7 --reveal
    python3 scripts/bench_token_diet.py --before-repo /tmp/of-main --json

No third-party modules; no kernel changes. Exit 0 when the battery ran and
``after_better`` is true, 1 when it ran and the after checkout is not better,
2 on setup/measurement failure.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADD_ID = "ADD-001"
ADD_TEXT = "bench widget delta prints compact rows"
FROM_FILE_COUNT = 30
VERIFY_ID = "BENCH-007"
REQ_ROW_RE = re.compile(r"^\s*([A-Z][A-Z0-9]*-\d+)\s+\S", re.M)
ENV_DROP = (
    "OF_CHILD",
    "OF_HANDOFF_CHILD",
    "OF_FIELD",
    "OF_FIELD_STRICT",
    "OF_JSON",
    "OF_SESSION_ID",
    "OF_LEARNINGS",
    "OF_SPAWN_REGISTRY",
)
EXPECTED_EXITS = {
    "spec_add": 0,
    "spec_from_file_30": 0,
    "spec_verified_contract": 0,
    "contrast": 2,
    "resume": 0,
    "patch_quiet": 0,
    "spec_readonly": 0,
}
STEP_ORDER = tuple(EXPECTED_EXITS)


class BenchError(Exception):
    """Setup or materialization failure (exit 2)."""


def clean_env(state_dir: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ENV_DROP}
    env["OF_NO_UPDATE_CHECK"] = "1"
    env["OF_NO_GC_AUTO"] = "1"
    env["OF_LEARNINGS"] = str(state_dir / "learnings.json")
    env["OF_SPAWN_REGISTRY"] = str(state_dir / "spawn-registry.json")
    return env


def run_cmd(
    argv: list[str],
    cwd: Path,
    *,
    env: dict[str, str],
    timeout: float = 120.0,
) -> tuple[int, bytes, bytes]:
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BenchError(f"{' '.join(argv)}: {exc}") from exc
    return int(proc.returncode), proc.stdout or b"", proc.stderr or b""


def materialize_ref(ref: str, dest: Path) -> Path:
    proc = subprocess.run(
        ["git", "archive", "--format=tar", ref],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or b"").decode("utf-8", "replace").strip()
        raise BenchError(f"git archive {ref} failed: {detail}")
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as archive:
            try:
                archive.extractall(dest, filter="data")
            except TypeError:
                archive.extractall(dest)
    except (tarfile.TarError, OSError) as exc:
        raise BenchError(f"git archive {ref} extract failed: {exc}") from exc
    return dest


def requirement_rows(stdout: str) -> list[str]:
    return [line for line in stdout.splitlines() if REQ_ROW_RE.match(line)]


def requirement_ids(stdout: str) -> list[str]:
    return REQ_ROW_RE.findall(stdout)


def battery_requests(workdir: Path) -> dict[str, tuple[list[str], list[str]]]:
    """Logical argv plus a display argv for each measured step."""
    reqs_path = workdir / "bench-requirements.json"
    reqs = [
        {
            "id": f"BENCH-{i:03d}",
            "text": f"bench requirement {i:03d} prints compact summary",
            "binding": True,
        }
        for i in range(1, FROM_FILE_COUNT + 1)
    ]
    reqs_path.write_text(json.dumps(reqs, indent=2), encoding="utf-8")
    return {
        "spec_add": (
            ["spec", "--add", ADD_ID, "--text", ADD_TEXT],
            ["of", "spec", "--add", ADD_ID, "--text", ADD_TEXT],
        ),
        "spec_from_file_30": (
            ["spec", "--from-file", str(reqs_path)],
            ["of", "spec", "--from-file", f"<{FROM_FILE_COUNT} reqs>"],
        ),
        "spec_verified_contract": (
            ["spec", "--verified-contract", VERIFY_ID, "--cite", "evidence.txt"],
            ["of", "spec", "--verified-contract", VERIFY_ID, "--cite", "evidence.txt"],
        ),
        "contrast": (["contrast"], ["of", "contrast"]),
        "resume": (["resume"], ["of", "resume"]),
        "patch_quiet": (
            ["patch", "--notes", "bench quiet patch", "--quiet"],
            ["of", "patch", "--notes", "bench quiet patch", "--quiet"],
        ),
        "spec_readonly": (["spec"], ["of", "spec"]),
    }


def run_battery(checkout: Path, state_dir: Path) -> dict:
    of_py = checkout / "scripts" / "of.py"
    if not of_py.is_file():
        raise BenchError(f"missing {of_py}")
    workdir = Path(tempfile.mkdtemp(prefix="of-token-field-"))
    try:
        rc, _out, err = run_cmd(["git", "init", "-q"], workdir, env=clean_env(state_dir))
        if rc != 0:
            raise BenchError(f"git init failed: {err.decode('utf-8', 'replace').strip()}")
        brief = workdir / "bench-brief.txt"
        brief.write_text(ADD_TEXT + "\n", encoding="utf-8")
        (workdir / "evidence.txt").write_text(
            f"{VERIFY_ID} bench surface evidence\n", encoding="utf-8"
        )
        env = clean_env(state_dir)
        rc, out, err = run_cmd(
            [
                sys.executable,
                str(of_py),
                "init",
                "--mission",
                "token diet bench",
                "--phase",
                "build",
                "--source-file",
                str(brief),
            ],
            workdir,
            env=env,
        )
        if rc != 0:
            detail = (err or out).decode("utf-8", "replace").strip()
            raise BenchError(f"of init failed (exit {rc}): {detail}")
        requests = battery_requests(workdir)
        steps: dict[str, dict] = {}
        for name in STEP_ORDER:
            argv, display = requests[name]
            rc, raw_out, _err = run_cmd(
                [sys.executable, str(of_py), *argv], workdir, env=env
            )
            text = raw_out.decode("utf-8", "replace")
            ids = requirement_ids(text)
            rows = requirement_rows(text)
            steps[name] = {
                "argv": " ".join(display),
                "exit": rc,
                "stdout_bytes": len(raw_out),
                "requirement_rows": len(ids),
                "_row_ids": ids,
                "_row_lines": rows,
            }
        total_bytes = sum(s["stdout_bytes"] for s in steps.values())
        total_rows = sum(s["requirement_rows"] for s in steps.values())
        public_steps = {
            name: {
                k: v for k, v in row.items() if not k.startswith("_")
            }
            for name, row in steps.items()
        }
        return {
            "steps": public_steps,
            "row_ids_readonly": steps["spec_readonly"]["_row_ids"],
            "row_lines_readonly": steps["spec_readonly"]["_row_lines"],
            "readonly_stdout_bytes": steps["spec_readonly"]["stdout_bytes"],
            "total_stdout_bytes": total_bytes,
            "total_requirement_rows": total_rows,
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def compare(before: dict, after: dict) -> dict:
    before_steps = before["steps"]
    after_steps = after["steps"]
    exits_match = all(
        before_steps[name]["exit"] == after_steps[name]["exit"]
        for name in STEP_ORDER
    )
    battery_ok = all(
        before_steps[name]["exit"] == expected
        and after_steps[name]["exit"] == expected
        for name, expected in EXPECTED_EXITS.items()
    )
    rows_before = before_steps["spec_readonly"]["requirement_rows"]
    rows_after = after_steps["spec_readonly"]["requirement_rows"]
    ids_equal = before["row_ids_readonly"] == after["row_ids_readonly"]
    lines_equal = before["row_lines_readonly"] == after["row_lines_readonly"]
    parity_ok = rows_before == rows_after and ids_equal and lines_equal
    no_step_grew = all(
        after_steps[name]["stdout_bytes"] <= before_steps[name]["stdout_bytes"]
        for name in STEP_ORDER
        if name != "spec_readonly"
    )
    total_shrank = before["total_stdout_bytes"] > after["total_stdout_bytes"]
    after_better = bool(
        battery_ok and exits_match and parity_ok and no_step_grew and total_shrank
    )
    return {
        "parity": {
            "ok": parity_ok,
            "spec_readonly_rows_before": rows_before,
            "spec_readonly_rows_after": rows_after,
            "spec_readonly_ids_equal": ids_equal,
            "spec_readonly_row_lines_equal": lines_equal,
            "spec_readonly_bytes_before": before["readonly_stdout_bytes"],
            "spec_readonly_bytes_after": after["readonly_stdout_bytes"],
        },
        "exits_match": exits_match,
        "battery_ok": battery_ok,
        "no_step_grew": no_step_grew,
        "total_shrank": total_shrank,
        "after_better": after_better,
    }


def public_result(result: dict) -> dict:
    return {
        "steps": result["steps"],
        "total_stdout_bytes": result["total_stdout_bytes"],
        "total_requirement_rows": result["total_requirement_rows"],
    }


def render_text(report: dict) -> str:
    lines = [
        f"Orderfield token-diet A/B  seed={report['seed']}  "
        f"before={report['before_source']}",
        "",
        f"{'step':22s} {'A bytes':>8s} {'A rows':>6s} {'A exit':>6s}  "
        f"{'B bytes':>8s} {'B rows':>6s} {'B exit':>6s}",
    ]
    for name in STEP_ORDER:
        a = report["labels"]["A"]["steps"][name]
        b = report["labels"]["B"]["steps"][name]
        lines.append(
            f"{name:22s} {a['stdout_bytes']:8d} {a['requirement_rows']:6d} "
            f"{a['exit']:6d}  {b['stdout_bytes']:8d} {b['requirement_rows']:6d} "
            f"{b['exit']:6d}"
        )
    a_tot = report["labels"]["A"]
    b_tot = report["labels"]["B"]
    lines.append(
        f"{'TOTAL':22s} {a_tot['total_stdout_bytes']:8d} "
        f"{a_tot['total_requirement_rows']:6d} {'':6s}  "
        f"{b_tot['total_stdout_bytes']:8d} {b_tot['total_requirement_rows']:6d}"
    )
    parity = report["parity"]
    lines.append("")
    lines.append(
        "read-only of spec listing parity: "
        f"ok={parity['ok']} rows A={parity['spec_readonly_rows_before']} "
        f"B={parity['spec_readonly_rows_after']} "
        f"ids_equal={parity['spec_readonly_ids_equal']} "
        f"row_lines_equal={parity['spec_readonly_row_lines_equal']}"
    )
    lines.append(
        f"exits_match={report['exits_match']} battery_ok={report['battery_ok']} "
        f"no_step_grew={report['no_step_grew']} total_shrank={report['total_shrank']}"
    )
    lines.append(f"after_better: {str(report['after_better']).lower()}")
    if report.get("mapping"):
        lines.append(
            "mapping: "
            + " ".join(f"{label}={side}" for label, side in report["mapping"].items())
        )
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="bench_token_diet",
        description="Blind A/B stdout-byte battery for the Orderfield token diet.",
    )
    source = ap.add_mutually_exclusive_group()
    source.add_argument(
        "--before-ref",
        default=None,
        help="git ref extracted with git archive as the baseline (default main)",
    )
    source.add_argument(
        "--before-repo",
        default=None,
        help="existing checkout directory to use as the baseline",
    )
    ap.add_argument(
        "--after-repo",
        default=str(ROOT),
        help="checkout directory to use as the current side (default this checkout)",
    )
    ap.add_argument("--seed", type=int, default=0, help="seed for the A/B label shuffle")
    ap.add_argument("--json", action="store_true", help="emit one JSON object on stdout")
    ap.add_argument(
        "--reveal",
        action="store_true",
        help="include the A/B label-to-before/after mapping",
    )
    ap.add_argument("--keep", action="store_true", help="keep temp checkouts and print paths")
    args = ap.parse_args(argv)
    if args.before_ref is None and args.before_repo is None:
        args.before_ref = "main"
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    state_dir = Path(tempfile.mkdtemp(prefix="of-token-state-"))
    temp_dirs: list[Path] = [state_dir]
    try:
        before_dir = (
            Path(args.before_repo).expanduser().resolve()
            if args.before_repo
            else materialize_ref(
                args.before_ref,
                Path(tempfile.mkdtemp(prefix="of-token-before-")),
            )
        )
        if not args.before_repo:
            temp_dirs.append(before_dir)
        after_dir = Path(args.after_repo).expanduser().resolve()
        before_source = (
            str(before_dir) if args.before_repo else f"git:{args.before_ref}"
        )
        rng = random.Random(args.seed)
        sides = ["before", "after"]
        rng.shuffle(sides)
        side_label = {sides[0]: "A", sides[1]: "B"}
        label_side = {"A": sides[0], "B": sides[1]}
        checkouts = {"before": before_dir, "after": after_dir}
        results: dict[str, dict] = {}
        for label in ("A", "B"):
            side = label_side[label]
            results[label] = run_battery(checkouts[side], state_dir)
        before_res = next(
            results[label] for label in ("A", "B") if label_side[label] == "before"
        )
        after_res = next(
            results[label] for label in ("A", "B") if label_side[label] == "after"
        )
        verdict = compare(before_res, after_res)
        report: dict = {
            "v": 1,
            "seed": args.seed,
            "before_source": before_source,
            "labels": {label: public_result(results[label]) for label in ("A", "B")},
            **verdict,
        }
        if args.reveal:
            report["mapping"] = label_side
        if args.keep:
            report["temp_dirs"] = [str(p) for p in temp_dirs]
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print(render_text(report))
        ok = bool(verdict["battery_ok"] and verdict["after_better"])
        return 0 if ok else 1
    except BenchError as exc:
        print(f"bench_token_diet: {exc}", file=sys.stderr)
        return 2
    finally:
        if not args.keep:
            for path in temp_dirs:
                shutil.rmtree(path, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
