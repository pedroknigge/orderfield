#!/usr/bin/env python3
"""TOKEN-004: bench_token_diet.py blind A/B battery and session_budget.py guard."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
BENCH = SCRIPTS / "bench_token_diet.py"
BUDGET = SCRIPTS / "session_budget.py"


def clean_env() -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("OF_")
    }
    env["OF_NO_UPDATE_CHECK"] = "1"
    env["OF_LEARNINGS"] = str(Path(tempfile.gettempdir()) / "of-token-tools-learnings.json")
    env["OF_SPAWN_REGISTRY"] = str(Path(tempfile.gettempdir()) / "of-token-tools-registry.json")
    return env


def run_script(script: Path, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        env=clean_env(),
    )


def write_usage(session: Path, *, turns: list[dict], total: int, compactions: int | None) -> None:
    session.mkdir(parents=True, exist_ok=True)
    usage = {
        "session": {
            "inputTokens": total,
            "modelCalls": sum(int(t.get("modelCalls") or 0) for t in turns),
            "turnCount": len(turns),
        },
        "turns": turns,
    }
    (session / "usage.json").write_text(json.dumps(usage), encoding="utf-8")
    if compactions is not None:
        (session / "grok-session-tally").write_text(
            json.dumps({"toolCalls": 3, "compactions": compactions}) + "\n",
            encoding="utf-8",
        )


STUB_TEMPLATE = r'''#!/usr/bin/env python3
import sys
MODE = {mode!r}
ROWS = {rows!r}
args = sys.argv[1:]
if args and args[0] == "init":
    print("initialized .orderfield/ORDER.json")
    sys.exit(0)
if args and args[0] == "spec":
    mutating = any(
        f in args
        for f in ("--add", "--from-file", "--verified-contract", "--verified-internal")
    )
    if mutating:
        print("rev=3")
        print("requirements  31 total  owned 1  verified 1")
        if MODE == "verbose":
            name = "ADD-001" if "--add" in args else "BENCH-001"
            print("  %-12s %-20s %s" % (name, "unowned", "bench requirement text"))
            for i in range(1, 31):
                print("  BENCH-%03d    unowned              bench requirement text" % i)
        sys.exit(0)
    print("requirements  31 total  owned 1  verified 1")
    for line in ROWS:
        print(line)
    sys.exit(0)
if args and args[0] == "contrast":
    print("Intent vs Delivered")
    print("gate        CLOSE BLOCKED")
    sys.exit(2)
if args and args[0] == "resume":
    print("next\\nreason      open field\\n")
    sys.exit(0)
if args and args[0] == "patch":
    print("rev=4")
    sys.exit(0)
print("unknown")
sys.exit(1)
'''


def make_checkout(root: Path, *, mode: str, rows: int = 31) -> Path:
    scripts = root / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    row_lines = [
        "  %s    unowned              bench requirement text"
        % ("ADD-001" if i == 0 else f"BENCH-{i:03d}")
        for i in range(rows)
    ]
    (scripts / "of.py").write_text(
        STUB_TEMPLATE.format(mode=mode, rows=row_lines), encoding="utf-8"
    )
    return root


class BenchTokenDiet(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-token-bench-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.before = make_checkout(self.tmp / "before", mode="verbose")
        self.after = make_checkout(self.tmp / "after", mode="compact")
        self.empty = self.tmp / "empty"
        self.empty.mkdir()

    def bench(self, *args: str) -> tuple[int, dict]:
        r = run_script(
            BENCH,
            "--before-repo",
            str(self.before),
            "--after-repo",
            str(self.after),
            "--json",
            *args,
            cwd=self.empty,
        )
        self.assertEqual(r.stderr, "", r.stderr)
        return r.returncode, json.loads(r.stdout)

    def test_blind_labels_after_better_and_reveal(self) -> None:
        rc, doc = self.bench("--seed", "5")
        self.assertEqual(rc, 0)
        self.assertTrue(doc["after_better"])
        self.assertTrue(doc["battery_ok"])
        self.assertTrue(doc["exits_match"])
        self.assertTrue(doc["parity"]["ok"])
        self.assertEqual(doc["parity"]["spec_readonly_rows_before"], 31)
        self.assertEqual(doc["parity"]["spec_readonly_rows_after"], 31)
        self.assertTrue(doc["parity"]["spec_readonly_ids_equal"])
        self.assertNotIn("mapping", doc)
        for label in ("A", "B"):
            steps = doc["labels"][label]["steps"]
            self.assertEqual(
                set(steps),
                {
                    "spec_add",
                    "spec_from_file_30",
                    "spec_verified_contract",
                    "contrast",
                    "resume",
                    "patch_quiet",
                    "spec_readonly",
                },
            )
            self.assertEqual(steps["contrast"]["exit"], 2)
            self.assertEqual(steps["resume"]["exit"], 0)
            self.assertEqual(steps["patch_quiet"]["exit"], 0)
        before_label = max(
            ("A", "B"),
            key=lambda l: doc["labels"][l]["steps"]["spec_from_file_30"]["stdout_bytes"],
        )
        after_label = "A" if before_label == "B" else "B"
        self.assertGreater(
            doc["labels"][before_label]["total_stdout_bytes"],
            doc["labels"][after_label]["total_stdout_bytes"],
        )
        self.assertEqual(
            doc["labels"][after_label]["steps"]["spec_from_file_30"]["requirement_rows"],
            0,
        )
        self.assertGreater(
            doc["labels"][before_label]["steps"]["spec_add"]["requirement_rows"], 0
        )

        rc2, revealed = self.bench("--seed", "5", "--reveal")
        self.assertEqual(rc2, 0)
        self.assertEqual(revealed["mapping"][before_label], "before")
        self.assertEqual(revealed["mapping"][after_label], "after")

    def test_not_better_and_parity_failure_exit_1(self) -> None:
        r = run_script(
            BENCH,
            "--before-repo",
            str(self.after),
            "--after-repo",
            str(self.before),
            "--json",
            cwd=self.empty,
        )
        self.assertEqual(r.returncode, 1)
        doc = json.loads(r.stdout)
        self.assertFalse(doc["after_better"])
        self.assertTrue(doc["battery_ok"])

        bad_after = make_checkout(self.tmp / "bad", mode="compact", rows=30)
        r2 = run_script(
            BENCH,
            "--before-repo",
            str(self.before),
            "--after-repo",
            str(bad_after),
            "--json",
            cwd=self.empty,
        )
        self.assertEqual(r2.returncode, 1)
        doc2 = json.loads(r2.stdout)
        self.assertFalse(doc2["parity"]["ok"])
        self.assertFalse(doc2["after_better"])
        self.assertTrue(doc2["parity"]["spec_readonly_rows_before"] == 31)
        self.assertTrue(doc2["parity"]["spec_readonly_rows_after"] == 30)

    def test_text_output_and_missing_checkout_exit_2(self) -> None:
        r = run_script(
            BENCH,
            "--before-repo",
            str(self.before),
            "--after-repo",
            str(self.after),
            "--seed",
            "2",
            cwd=self.empty,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("after_better: true", r.stdout)
        self.assertIn("read-only of spec listing parity: ok=True", r.stdout)
        self.assertNotIn("mapping:", r.stdout)
        missing = run_script(
            BENCH,
            "--before-repo",
            str(self.tmp / "missing"),
            "--after-repo",
            str(self.after),
            "--json",
            cwd=self.empty,
        )
        self.assertEqual(missing.returncode, 2)
        self.assertIn("missing", missing.stderr)

    def test_real_checkout_battery_structure(self) -> None:
        if not (ROOT / ".git").exists():
            self.skipTest("not a git checkout")
        r = run_script(BENCH, "--before-ref", "HEAD", "--json", "--seed", "1")
        self.assertIn(r.returncode, (0, 1), r.stderr)
        doc = json.loads(r.stdout)
        self.assertTrue(doc["battery_ok"], doc)
        self.assertTrue(doc["exits_match"], doc)
        self.assertTrue(doc["parity"]["ok"], doc)
        self.assertEqual(doc["parity"]["spec_readonly_rows_before"], 31)
        self.assertEqual(doc["parity"]["spec_readonly_rows_after"], 31)
        self.assertNotIn("mapping", doc)
        self.assertEqual(r.returncode, 0 if doc["after_better"] else 1)


class SessionBudget(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-session-budget-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_continue_below_thresholds_exit_0(self) -> None:
        session = self.tmp / "s-continue"
        write_usage(
            session,
            turns=[
                {"inputTokens": 100_000, "modelCalls": 2},
                {"inputTokens": 20_000, "modelCalls": 1},
            ],
            total=5_000_000,
            compactions=1,
        )
        r = run_script(BUDGET, str(session))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("verdict     CONTINUE", r.stdout)
        self.assertNotIn("of handoff", r.stdout)
        as_json = run_script(BUDGET, str(session), "--json")
        self.assertEqual(as_json.returncode, 0)
        doc = json.loads(as_json.stdout)
        self.assertFalse(doc["cut"])
        self.assertEqual(doc["context_proxy"], 50_000)
        self.assertEqual(doc["compactions"], 1)
        self.assertEqual(doc["input_tokens"], 5_000_000)
        self.assertIsNone(doc["next"])

    def test_cut_by_context_peak_uses_max_turn(self) -> None:
        session = self.tmp / "s-context"
        write_usage(
            session,
            turns=[
                {"inputTokens": 300_000, "modelCalls": 2},
                {"inputTokens": 1_000, "modelCalls": 1},
            ],
            total=1_000_000,
            compactions=0,
        )
        r = run_script(BUDGET, str(session))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("context~150000", r.stdout)
        self.assertIn("CUT", r.stdout)
        self.assertIn("of handoff", r.stdout)
        doc = json.loads(run_script(BUDGET, str(session), "--json").stdout)
        self.assertTrue(doc["cut"])
        self.assertEqual(doc["reasons"], ["context"])
        self.assertEqual(doc["next"], "of handoff")

    def test_cut_by_compactions_and_by_input_tokens(self) -> None:
        comp = self.tmp / "s-comp"
        write_usage(
            comp,
            turns=[{"inputTokens": 10_000, "modelCalls": 1}],
            total=10_000,
            compactions=2,
        )
        r = run_script(BUDGET, "--session-dir", str(comp), "--json")
        self.assertEqual(r.returncode, 2)
        doc = json.loads(r.stdout)
        self.assertEqual(doc["reasons"], ["compactions"])
        self.assertTrue(doc["cut"])

        inp = self.tmp / "s-input"
        write_usage(
            inp,
            turns=[{"inputTokens": 1_000, "modelCalls": 1}],
            total=10_000_000,
            compactions=0,
        )
        r2 = run_script(BUDGET, "--usage-json", str(inp / "usage.json"), "--json")
        self.assertEqual(r2.returncode, 2)
        doc2 = json.loads(r2.stdout)
        self.assertEqual(doc2["reasons"], ["input_tokens"])
        self.assertEqual(doc2["input_tokens"], 10_000_000)
        self.assertIn("of handoff", run_script(BUDGET, str(inp)).stdout)

    def test_explicit_tally_and_missing_tally_and_errors(self) -> None:
        session = self.tmp / "s-explicit"
        write_usage(
            session,
            turns=[{"inputTokens": 50_000, "modelCalls": 1}],
            total=50_000,
            compactions=0,
        )
        tally = self.tmp / "tally.json"
        tally.write_text('{"toolCalls": 9, "compactions": 7}\n', encoding="utf-8")
        r = run_script(
            BUDGET,
            "--usage-json",
            str(session / "usage.json"),
            "--tally",
            str(tally),
            "--json",
        )
        self.assertEqual(r.returncode, 2)
        self.assertEqual(json.loads(r.stdout)["compactions"], 7)

        no_tally = self.tmp / "s-notally"
        write_usage(
            no_tally,
            turns=[{"inputTokens": 50_000, "modelCalls": 1}],
            total=50_000,
            compactions=None,
        )
        r2 = run_script(BUDGET, str(no_tally), "--json")
        self.assertEqual(r2.returncode, 0)
        self.assertEqual(json.loads(r2.stdout)["compactions"], 0)

        bad = run_script(BUDGET, str(self.tmp / "missing"))
        self.assertEqual(bad.returncode, 1)
        self.assertIn("session_budget:", bad.stderr)


if __name__ == "__main__":
    unittest.main()
