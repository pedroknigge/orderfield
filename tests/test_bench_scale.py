#!/usr/bin/env python3
"""SCL-002: N=50 scale gate contract in scripts/bench_of.py."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "scripts" / "bench_of.py"

FAKE_OF = '''#!/usr/bin/env python3
import pathlib
import sys

cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "init":
    field = pathlib.Path(".orderfield")
    field.mkdir(exist_ok=True)
    (field / "wal").mkdir(exist_ok=True)
elif cmd == "pack":
    wal = pathlib.Path(".orderfield") / "wal"
    wal.mkdir(parents=True, exist_ok=True)
    (wal / "pack.txt").write_text("packed\\n", encoding="utf-8")
elif cmd == "resume" and "--json" in sys.argv:
    print("{}")
elif cmd == "--help":
    print("usage")
sys.exit(0)
'''


def load_bench(name: str = "bench_of_scale"):
    spec = importlib.util.spec_from_file_location(name, BENCH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def row(median: float, ok: bool = True) -> dict:
    return {
        "n": 1,
        "samples_s": [median],
        "median_s": median,
        "best_s": median,
        "worst_s": median,
        "ok": ok,
        "exit_codes": [0 if ok else 1],
    }


class ScaleGateContractTests(unittest.TestCase):
    def test_gate_constants_match_spec(self) -> None:
        bench = load_bench("bench_of_scale_const")
        self.assertEqual(bench.SCALE_GATE_CHILDREN, 50)
        self.assertEqual(
            tuple(bench.SCALE_GATE_COMMANDS), ("resume", "status", "doctor", "pulse")
        )
        self.assertEqual(
            bench.SCALE_GATE_THRESHOLDS,
            {"resume": 0.2, "status": 0.2, "doctor": 0.25, "pulse": 0.2},
        )

    def test_parse_args_default_quick_and_gate(self) -> None:
        bench = load_bench("bench_of_scale_args")
        default = bench.parse_args([])
        self.assertFalse(default.scale_gate)
        self.assertEqual((default.runs, default.packs), (9, 3))
        quick = bench.parse_args(["--quick"])
        self.assertFalse(quick.scale_gate)
        self.assertEqual((quick.runs, quick.packs), (2, 1))
        gate = bench.parse_args(["--scale-gate"])
        self.assertTrue(gate.scale_gate)
        self.assertEqual((gate.runs, gate.packs), (9, 50))
        gate_quick = bench.parse_args(["--scale-gate", "--quick"])
        self.assertTrue(gate_quick.scale_gate)
        self.assertEqual((gate_quick.runs, gate_quick.packs), (2, 50))
        gate_full = bench.parse_args(["--scale-gate", "--packs", "50", "--runs", "3"])
        self.assertEqual((gate_full.runs, gate_full.packs), (3, 50))
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                bench.parse_args(["--scale-gate", "--packs", "10"])

    def test_command_set_includes_scale_surface(self) -> None:
        bench = load_bench("bench_of_scale_cmds")
        of_py = ROOT / "scripts" / "of.py"
        specs = {}
        original = bench.time_command
        bench.time_command = lambda argv, cwd, runs, parse_json=False: specs.setdefault(
            argv[2], {"argv": argv, "parse_json": parse_json}
        )
        try:
            rows = bench.bench_command_set(ROOT, of_py, 1)
        finally:
            bench.time_command = original
        for name in ("resume", "status", "doctor", "pulse", "resume_json", "help"):
            self.assertIn(name, rows)
        for name in ("resume", "status", "doctor", "pulse"):
            self.assertIn(name, specs)
            self.assertIn(of_py.name, specs[name]["argv"][1])

    def test_evaluate_scale_gate_boundaries(self) -> None:
        bench = load_bench("bench_of_scale_eval")
        at_limit = {
            "resume": row(0.2),
            "status": row(0.2),
            "doctor": row(0.25),
            "pulse": row(0.2),
        }
        gate = bench.evaluate_scale_gate(at_limit, runs=5, children=50)
        self.assertTrue(gate["ok"])
        self.assertEqual(gate["failures"], [])
        self.assertEqual(gate["children"], 50)
        self.assertEqual(gate["runs"], 5)
        self.assertEqual(gate["thresholds"]["doctor"], 0.25)
        for name in ("resume", "status", "doctor", "pulse"):
            self.assertTrue(gate["commands"][name]["pass"], name)

        over = {
            "resume": row(0.2001),
            "status": row(0.2001),
            "doctor": row(0.2501),
            "pulse": row(0.2001),
        }
        bad = bench.evaluate_scale_gate(over, runs=1)
        self.assertFalse(bad["ok"])
        self.assertEqual(len(bad["failures"]), 4)
        for name in ("resume", "status", "doctor", "pulse"):
            self.assertFalse(bad["commands"][name]["pass"], name)
            self.assertTrue(
                any(f.startswith(name + ":") for f in bad["failures"]), name
            )

        failed = {name: row(0.01) for name in bench.SCALE_GATE_COMMANDS}
        failed["doctor"] = row(0.01, ok=False)
        gate_failed = bench.evaluate_scale_gate(failed, runs=1)
        self.assertFalse(gate_failed["ok"])
        self.assertIn("doctor: command failed", gate_failed["failures"])

        missing = {name: row(0.01) for name in bench.SCALE_GATE_COMMANDS if name != "pulse"}
        gate_missing = bench.evaluate_scale_gate(missing, runs=1)
        self.assertFalse(gate_missing["ok"])
        self.assertIn("pulse: missing measurement", gate_missing["failures"])

    def test_render_text_prints_gate_rows_and_failures(self) -> None:
        bench = load_bench("bench_of_scale_text")
        row_ok = row(0.05)
        report = {
            "label": "unit",
            "timestamp": "2026-12-16T00:00:00Z",
            "of_py": str(ROOT / "scripts" / "of.py"),
            "runs": 1,
            "wal": {
                "packs": 50,
                "commits": [],
                "median_written_bytes": 0,
                "median_new_generation_bytes": 0,
                "total_written_bytes": 0,
            },
            "commands": {name: row_ok for name in bench.COMMAND_NAMES},
            "scale_gate": bench.evaluate_scale_gate(
                {name: row_ok for name in bench.SCALE_GATE_COMMANDS},
                runs=1,
                children=50,
            ),
        }
        text = bench.render_text(report)
        self.assertIn("scale gate N=50 children", text)
        self.assertIn("resume", text)
        self.assertIn("threshold 0.25s", text)
        self.assertIn("ok=True", text)

    def _fake_repo(self, base: Path) -> Path:
        repo = base / "repo"
        (repo / "scripts").mkdir(parents=True)
        (repo / "scripts" / "of.py").write_text(FAKE_OF, encoding="utf-8")
        return repo

    def test_gate_json_exit_codes_via_fake_of(self) -> None:
        with tempfile.TemporaryDirectory(prefix="of-bench-scale-") as raw:
            repo = self._fake_repo(Path(raw))

            bench = load_bench("bench_of_scale_e2e_pass")
            bench.SCALE_GATE_THRESHOLDS.update(
                {"resume": 5.0, "status": 5.0, "doctor": 5.0, "pulse": 5.0}
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = bench.main(
                    ["--repo", str(repo), "--scale-gate", "--json", "--quick",
                     "--runs", "1", "--label", "unit-pass"]
                )
            self.assertEqual(rc, 0)
            report = json.loads(out.getvalue())
            gate = report["scale_gate"]
            self.assertIsNotNone(gate)
            self.assertTrue(gate["ok"])
            self.assertEqual(gate["children"], 50)
            self.assertEqual(gate["runs"], 1)
            self.assertEqual(report["wal"]["packs"], 50)
            for name in ("resume", "status", "doctor", "pulse"):
                self.assertIn(name, report["commands"])
                self.assertIn(name, gate["commands"])
                self.assertTrue(gate["commands"][name]["pass"], name)
                self.assertEqual(gate["commands"][name]["threshold_s"], 5.0)

            bench = load_bench("bench_of_scale_e2e_fail")
            bench.SCALE_GATE_THRESHOLDS.update(
                {"resume": 0.000001, "status": 0.000001,
                 "doctor": 0.000001, "pulse": 0.000001}
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = bench.main(
                    ["--repo", str(repo), "--scale-gate", "--json", "--quick",
                     "--runs", "1", "--label", "unit-fail"]
                )
            self.assertEqual(rc, 1)
            report = json.loads(out.getvalue())
            gate = report["scale_gate"]
            self.assertFalse(gate["ok"])
            self.assertEqual(len(gate["failures"]), 4)
            self.assertEqual(report["wal"]["packs"], 50)

    def test_default_quick_json_has_null_gate(self) -> None:
        with tempfile.TemporaryDirectory(prefix="of-bench-scale-default-") as raw:
            repo = self._fake_repo(Path(raw))
            bench = load_bench("bench_of_scale_e2e_default")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = bench.main(
                    ["--repo", str(repo), "--quick", "--json", "--runs", "1",
                     "--packs", "1", "--label", "unit-default"]
                )
            self.assertEqual(rc, 0)
            report = json.loads(out.getvalue())
            self.assertIsNone(report["scale_gate"])
            self.assertEqual(report["wal"]["packs"], 1)
            self.assertEqual(len(report["wal"]["commits"]), 1)


if __name__ == "__main__":
    unittest.main()
