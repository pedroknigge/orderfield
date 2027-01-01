"""Autonomous Haken `of swarm` in one shared workspace: self-claim, rotate, contract, continuous loop."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from direct import board, core
from tests.test_direct_core import OF, Base

FAKE_SWARM = r'''#!{py}
import json, os, re, sys, pathlib
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
text = sys.stdin.read()
say = lambda **k: print(json.dumps(k), flush=True)
if "You did not write this project." in text:
    d = re.search(r"as one file (\S+)/case-1", text)[1]
    mine = re.findall(r"^>> (L[\d.]+) ", text, re.M)
    cnt_file = pathlib.Path("loop-count.txt")
    n = int(cnt_file.read_text()) if cnt_file.exists() else 0
    cnt_file.write_text(str(n + 1))
    mode = os.environ.get("SWARM_MODE", "")
    k = 0
    for line in mine:
        rule = re.search(r"^>> " + re.escape(line) + r" (.+)$", text, re.M)[1]
        k += 1
        if mode == "defect_once" and line == "L1" and not pathlib.Path("repaired.flag").exists():
            body = "test -f repaired.flag"
        else:
            body = "exit 0"
        pathlib.Path(d, f"case-{k}.sh").write_text(f"# LINE: {line}\n# RULE: {rule}\n# WHY: check\n{body}\n")
    say(type="result", is_error=False, result="review done", usage={"input_tokens": 10, "output_tokens": 2})
    raise SystemExit(0)
m = re.search(r"Write only: ([^\n]+?)\. Other agents", text)
files = [x.strip() for x in m[1].split(",")] if m else []
for rel in files:
    p = pathlib.Path(rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("ok\n")
if os.environ.get("SWARM_MODE") == "defect_once" and pathlib.Path(".orderfield/cases/c1.sh").exists():
    pathlib.Path("repaired.flag").write_text("1\n")
tail = "\nRETIRE: more_work=no" if os.environ.get("SWARM_MODE") == "retire_no" else ""
say(type="result", is_error=False, result="FACT: built slice" + tail, total_cost_usd=0.01, usage={"input_tokens": 50, "output_tokens": 10})
'''


@unittest.skipIf(os.name == "nt", "uses POSIX fake harness")
class Swarm(Base):
    def setUp(self):
        super().setUp()
        self.bin = self.d / "bin"
        self.bin.mkdir()
        fake = self.bin / "claude"
        fake.write_text(FAKE_SWARM.replace("{py}", sys.executable), encoding="utf-8")
        fake.chmod(0o755)
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith(("ORCA", "OF_"))},
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "OF_HARNESS": "claude",
            "OF_PREFIX_STAGGER_S": "0",
            "OF_MAX_CHILDREN": "4",
        }

    def run_swarm(self, *args, rc=0, **extra_env):
        r = subprocess.run(
            [sys.executable, OF, "swarm", *args],
            cwd=self.d, env={**self.env, **extra_env},
            capture_output=True, text=True, timeout=90,
        )
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_swarm_claims_disjoint_lines_rotates_and_runs_continuous_loop(self):
        self.of("start", text="build alpha in a.py\nbuild beta in b.py\n")
        check = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if all(pathlib.Path(x).is_file() for x in \'{chr(123)}files{chr(125)}\'.split(\',\')) else 1)"'
        out = self.run_swarm("--workers", "2", "--files", "L1=a.py;L2=b.py", "--check", check, "--retries", "0", OF_GEN_MAX_TASKS="1")
        self.assertIn("2/2 proved", out)
        self.assertIn("next   of close", out)
        self.assertTrue((self.d / "a.py").is_file() and (self.d / "b.py").is_file())
        rows = board.entries(core.Field(self.d / ".orderfield"), include_history=True)
        kinds = {r["kind"] for r in rows}
        self.assertTrue({"ONBOARD", "CLAIM", "RETIRE", "FACT"} <= kinds, kinds)
        self.assertEqual(board.active_claims(core.Field(self.d / ".orderfield")), [])
        self.of("close")

    def test_swarm_continuous_loop_reopens_and_repairs_defect(self):
        self.of("start", text="alpha works in a.py\n")
        check = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'a.py\').is_file() else 1)"'
        out = self.run_swarm("--workers", "1", "--files", "L1=a.py", "--check", check, "--retries", "0", SWARM_MODE="defect_once")
        self.assertIn("1/1 proved", out)
        self.assertIn("1 loop defects", out)
        self.assertTrue((self.d / "repaired.flag").is_file())
        self.of("close")

    def test_swarm_contracts_on_retire_no_and_stops_on_budget(self):
        self.of("start", "--no-loop", text="build alpha in a.py\nbuild beta in b.py\n")
        check = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if all(pathlib.Path(x).is_file() for x in \'{chr(123)}files{chr(125)}\'.split(\',\')) else 1)"'
        out = self.run_swarm("--workers", "2", "--files", "L1=a.py;L2=b.py", "--check", check, "--retries", "0", SWARM_MODE="retire_no")
        self.assertIn("contracted", out)
        self.assertNotIn("0/2", out)
        self.of("close")
        self.of("start", "--no-loop", "--budget-usd", "0.005", text="alpha in a.py\nbeta in b.py\n")
        out_b = self.run_swarm("--workers", "1", "--files", "L1=a.py;L2=b.py", "--check", check, "--retries", "0", rc=1)
        self.assertIn("budget exceeded", out_b)


if __name__ == "__main__":
    unittest.main()
