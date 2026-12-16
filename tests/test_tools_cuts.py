#!/usr/bin/env python3
"""CUT-008 fast test tier, CUT-011 bench harness, CUT-012 read-only dashboard."""
from __future__ import annotations

import contextlib
import html
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
OF_PY = SCRIPTS / "of.py"
RUN_TESTS = SCRIPTS / "run_tests.py"
BENCH = SCRIPTS / "bench_of.py"
DASHBOARD = SCRIPTS / "of_dashboard.py"
ENV_DROP = ("OF_CHILD", "OF_HANDOFF_CHILD", "OF_FIELD", "OF_FIELD_STRICT", "OF_JSON", "OF_SESSION_ID")


def clean_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ENV_DROP}
    env["OF_NO_UPDATE_CHECK"] = "1"
    return env


def load_script(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(argv: list[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv, cwd=str(cwd), env=clean_env(), capture_output=True, text=True, timeout=timeout
    )


class FastTierTests(unittest.TestCase):
    def test_fast_tier_is_nonempty_subset_of_discover(self) -> None:
        rt = load_script("run_tests_cut008", RUN_TESTS)
        discovered = rt.discover([])
        tier = list(rt.FAST_TIER)
        self.assertTrue(tier, "FAST_TIER must not be empty")
        self.assertEqual(len(tier), len(set(tier)), "FAST_TIER duplicates")
        self.assertTrue(set(tier) <= set(discovered), "FAST_TIER must name existing modules")
        self.assertEqual(set(rt.fast_mods(discovered)), set(tier))
        self.assertEqual(
            set(rt.fast_mods(["test_field_form", "test_schema_subset"])),
            {"test_field_form", "test_schema_subset"},
        )
        self.assertEqual(rt.fast_mods(["test_kernel_cli"]), [])
        # discover still returns the full set when --fast is absent
        self.assertGreater(len(discovered), len(tier))

    def test_fast_flag_small_invocation_and_help(self) -> None:
        proc = run(
            [sys.executable, str(RUN_TESTS), "--fast", "test_field_form", "--jobs", "1", "--top", "1"],
            ROOT, 90,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("fast tier: 1 modules", proc.stdout)
        self.assertIn("tests.test_field_form", proc.stdout)
        self.assertIn("OK", proc.stdout)
        help_proc = run([sys.executable, str(RUN_TESTS), "--help"], ROOT, 30)
        self.assertEqual(help_proc.returncode, 0, help_proc.stderr)
        self.assertIn("--fast", help_proc.stdout)
        self.assertIn("fast smoke tier", help_proc.stdout)


class BenchOfTests(unittest.TestCase):
    def test_quick_json_schema_and_timings(self) -> None:
        proc = run(
            [sys.executable, str(BENCH), "--quick", "--json", "--label", "unit",
             "--runs", "1", "--packs", "1"],
            ROOT, 180,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:] + proc.stderr[-2000:])
        report = json.loads(proc.stdout)
        self.assertEqual(report["v"], 1)
        self.assertEqual(report["label"], "unit")
        self.assertTrue(report["timestamp"].endswith("Z"))
        self.assertEqual(report["runs"], 1)
        self.assertTrue(report["quick"])
        self.assertTrue(report["of_py"].endswith("scripts/of.py"))
        self.assertIn("python", report["host"])
        commands = report["commands"]
        for name in ("doctor", "pulse", "resume_json", "help"):
            self.assertIn(name, commands)
            row = commands[name]
            for key in ("n", "samples_s", "median_s", "best_s", "worst_s", "ok", "exit_codes"):
                self.assertIn(key, row)
            self.assertEqual(row["n"], 1)
            self.assertEqual(len(row["samples_s"]), 1)
            self.assertEqual(row["exit_codes"], [0])
            self.assertTrue(row["ok"], name)
            self.assertAlmostEqual(row["median_s"], row["best_s"], places=3)
            self.assertGreater(row["median_s"], 0.0)
        wal = report["wal"]
        self.assertEqual(wal["packs"], 1)
        self.assertEqual(len(wal["commits"]), 1)
        commit = wal["commits"][0]
        for key in ("pack", "child_id", "generation", "written_bytes",
                    "new_generation_bytes", "wal_logical_bytes", "wal_disk_bytes",
                    "seconds", "exit_code"):
            self.assertIn(key, commit)
        self.assertGreater(commit["written_bytes"], 0)
        self.assertGreater(commit["new_generation_bytes"], 0)
        self.assertTrue(commit["generation"])
        self.assertEqual(commit["exit_code"], 0)
        self.assertEqual(wal["median_written_bytes"], commit["written_bytes"])
        self.assertEqual(wal["median_new_generation_bytes"], commit["new_generation_bytes"])
        self.assertIsNone(report["repo_path"])
        self.assertIsNone(report["fast_tier"])

        bench = load_script("bench_of_cut011", BENCH)
        text = bench.render_text(report)
        self.assertIn("label=unit", text)
        self.assertIn("WAL per pack commit", text)
        self.assertIn("bench1", text)
        args = bench.parse_args(["--quick"])
        self.assertEqual((args.runs, args.packs), (2, 1))
        args = bench.parse_args(["--runs", "50", "--packs", "50"])
        self.assertEqual((args.runs, args.packs), (50, 50))
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                bench.parse_args(["--runs", "0"])
            with self.assertRaises(SystemExit):
                bench.parse_args(["--packs", "51"])

    def test_packs_above_default_cap_uses_scale_band(self) -> None:
        bench = load_script("bench_of_cut015", BENCH)
        init = bench.init_argv(OF_PY)
        band = init.index("--agent-band")
        self.assertEqual(init[band + 1], "10-50")
        proc = run(
            [sys.executable, str(BENCH), "--json", "--runs", "1", "--packs", "5"],
            ROOT, 180,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:] + proc.stderr[-2000:])
        report = json.loads(proc.stdout)
        self.assertEqual(report["wal"]["packs"], 5)
        self.assertEqual(len(report["wal"]["commits"]), 5)
        self.assertTrue(all(c["exit_code"] == 0 for c in report["wal"]["commits"]))


class DashboardTests(unittest.TestCase):
    def _init_field(self, tmp: Path, mission: str) -> str:
        proc = run(["git", "init", "-q"], tmp, 30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = run(
            [sys.executable, str(OF_PY), "init", "--mission", mission, "--phase", "build"],
            tmp, 60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        order = json.loads((tmp / ".orderfield" / "ORDER.json").read_text(encoding="utf-8"))
        return str(order["id"])

    def test_dashboard_single_file_escaped_and_read_only(self) -> None:
        mission = 'Mission <script>alert("x")</script> & <b>bold</b>'
        with tempfile.TemporaryDirectory(prefix="of_dash_") as raw:
            tmp = Path(raw)
            field_id = self._init_field(tmp, mission)
            pack = run(
                [sys.executable, str(OF_PY), "pack", "--slice", "dash slice",
                 "--role", "explorer", "--child-id", "c1"],
                tmp, 60,
            )
            self.assertEqual(pack.returncode, 0, pack.stdout + pack.stderr)
            out_path = tmp / "out" / "dashboard.html"
            proc = run(
                [sys.executable, str(DASHBOARD), "--root", str(tmp), "--out", str(out_path)],
                ROOT, 120,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(out_path.is_file())
            markup = out_path.read_text(encoding="utf-8")
            self.assertTrue(markup.startswith("<!doctype html>"))
            self.assertIn("<style>", markup)
            self.assertNotIn("<script", markup.lower())
            self.assertNotIn("<script>alert", markup)
            self.assertIn(html.escape(mission, quote=True), markup)
            self.assertIn(field_id, markup)
            self.assertIn("Orderfield dashboard", markup)
            self.assertIn("Fields roster", markup)
            self.assertIn("Recent packs", markup)
            self.assertIn("In-flight children", markup)
            self.assertIn("Next action:", markup)
            self.assertIn("c1", markup)
            self.assertRegex(markup, r'Generated <time datetime="\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z">')
            # write did not touch the field tree beyond the requested output path
            self.assertFalse((tmp / ".orderfield" / "dashboard.html").exists())

    def test_dashboard_stdout_and_html_renderer_escape(self) -> None:
        dash = load_script("of_dashboard_cut012", DASHBOARD)
        fields = {
            "v": 1, "ok": True, "kind": "fields", "count": 1, "open": 1,
            "closed": 0, "archived": 0, "active": "ord_x", "in_flight": 1,
            "packs": [{
                "field": "ord_x", "active": True, "child_id": "c<1>",
                "wave": 1, "role": "explorer", "residual": "MISSING",
                "age_s": 2, "packet": ".orderfield/waves/001/packets/c<1>.json",
            }],
        }
        status = {
            "v": 1, "ok": True, "kind": "status", "id": "ord_x", "rev": 1,
            "phase": "build", "mission": "</title><script>bad()</script>",
            "wave": 1, "field": "open", "next": "pack", "next_label": "PACK",
            "next_detail": "no packets", "in_flight": 1, "in_flight_ids": ["c<1>"],
            "in_flight_detail": [{
                "child_id": "c<1>", "pulse": "running", "residual": "MISSING",
                "scratch": "s", "parked_reason": "", "progress": ["<img src=x>"],
            }],
            "requirements": {"total": 1},
        }
        markup = dash.render_html(fields, status, generated_at="2026-01-02T03:04:05Z")
        self.assertIn("&lt;/title&gt;&lt;script&gt;bad()&lt;/script&gt;", markup)
        self.assertNotIn("<script>bad()", markup)
        self.assertNotIn("<img src=x>", markup)
        self.assertIn("c&lt;1&gt;", markup)
        self.assertIn("2026-01-02T03:04:05Z", markup)
        # roster-kind status renders a notice instead of failing
        roster = dash.render_html(fields, {"v": 1, "ok": False, "kind": "roster", "next": "PICK"})
        self.assertIn("Status notice", roster)
        self.assertIn("PICK", roster)
        # main() stdout path
        with tempfile.TemporaryDirectory(prefix="of_dash_out_") as raw:
            tmp = Path(raw)
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                rc = dash.main(["--root", str(tmp), "--of", str(OF_PY)])
            # a repo without a field is not an error if both docs parse; if the
            # kernel rejects the missing root the script must exit cleanly (2)
            if rc == 0:
                self.assertIn("<!doctype html>", buf.getvalue())
            else:
                self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
