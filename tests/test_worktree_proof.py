"""Work of a child in its own worktree: proved, landed, or refused."""
from __future__ import annotations

INPROCESS_OPT_OUT = True

import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import of  # noqa: E402
from of.cli.spec_cmd import CloseRecheck  # noqa: E402
from tests import test_guarantees as base  # noqa: E402

PACKET = ".orderfield/waves/{:03d}/packets/{}.json"

# Writes TEXT to price.py in its checkout and publishes a bound residual.
AGENT = r'''
import hashlib, json, os, pathlib, subprocess, sys
home, kid = pathlib.Path(os.environ["OF_FIELD_HOME"] if "OF_FIELD_HOME" in os.environ else ".orderfield").resolve(), os.environ["OF_CHILD"]
wave = int(os.environ.get("WAVE", "1"))
path = home / f"waves/{wave:03d}/packets/{kid}.json"
packet = json.loads(path.read_text())
product = pathlib.Path("price.py")
if os.environ.get("TEXT"):
    product.write_text(os.environ["TEXT"])
ref = "price.py"
if os.environ.get("NOTES"):
    notes = home / "work/scratch" / kid / "notes.md"
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("mapped")
    ref, product = str(notes), notes
sha = hashlib.sha256(product.read_bytes()).hexdigest()
residual = {
    "status": "done", "result_ref": ref,
    "residual": {"wants_to_change": [], "proposed_patch": None,
                 "evidence": f"artifact_sha: {ref} sha256={sha}\nrollback: git checkout -- price.py"},
    "metrics": {"uncertainty": 0.2, "divergence": 0.0, "tool_failures": 0, "novelty": False},
}
for key in __IDENTITY__:
    residual[key] = packet[key]
dest = home.parent / packet["residual_path"]
dest.parent.mkdir(parents=True, exist_ok=True)
dest.write_text(json.dumps(residual))
check = subprocess.run([sys.executable, __OF__, "validate", "--packet", str(path), str(dest)],
                       capture_output=True, text=True)
pathlib.Path(__SEEN__).write_text(f"{check.returncode}\n{check.stdout}{check.stderr}")
'''


class Scene(base.Case):
    def setUp(self) -> None:
        super().setUp()
        self.seen = self.box / "validate.txt"
        agent = self.box / "agent.py"
        agent.write_text(
            AGENT.replace("__IDENTITY__", repr(tuple(of.PACKET_IDENTITY_FIELDS)))
            .replace("__OF__", repr(str(base.OF_PY))).replace("__SEEN__", repr(str(self.seen))))
        self.env["OF_AGENT"] = f"{sys.executable} {agent}"
        self.env["OF_SPAWN_ENV"] = "TEXT,NOTES,WAVE"
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        self.tree = self.box / "tree"
        self.ok("init", "--mission", "ship price", "--phase", "build")
        self.ok("spec", "--add", "API-001", "--text", "the price module prints the price table")

    def pack(self, role: str = "implementer", *extra: str) -> None:
        owns = ("--owns-path", "price.py") if role == "implementer" else ()
        self.ok("pack", "--slice", "price", "--role", role, "--child-id", "imp",
                "--owns-requirement", "API-001", *owns, *extra)

    def spawn(self, wave: int = 1, **env: str):
        return self.of("spawn", "--adapter", "generic", "--packet", PACKET.format(wave, "imp"),
                       WAVE=str(wave), **env)

    def built(self, text: str = "print('price table 43')\n") -> None:
        self.pack()
        self.ok("worktree", "add", "--child-id", "imp", "--path", str(self.tree))
        r = self.spawn(TEXT=text)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = self.ok("collect").stdout
        self.assertLess(0, out.find("worktree land --child-id imp"))
        self.assertLess(out.find("worktree land"), out.find("worktree remove"))
        self.ok("integrate")

    def item(self) -> dict:
        return json.loads((self.tmp / ".orderfield/REQUIREMENTS.json").read_text())["requirements"][0]

    def recheck(self):
        return CloseRecheck.run(self.tmp, of.load_order(self.tmp))


class Worktree(Scene):
    def test_child_can_run_its_gate_from_the_worktree(self) -> None:
        self.built()
        self.assertTrue(self.seen.read_text().startswith("0\n"), self.seen.read_text())

    def test_close_refuses_work_that_is_not_landed(self) -> None:
        self.built()
        self.ok("spec", "--verified-contract", "API-001", "--run", f"{sys.executable} price.py")
        self.assertIn("worktree land --child-id imp", self.refused("close"))
        self.ok("worktree", "land", "--child-id", "imp")
        self.assertIn("CLOSED", self.ok("close").stdout)

    def test_discarded_work_takes_its_proof_with_it(self) -> None:
        self.built()
        self.ok("spec", "--verified-contract", "API-001", "--run", f"{sys.executable} price.py")
        self.assertIn("unlanded", self.refused("worktree", "remove", "--child-id", "imp"))
        self.assertIn("unstamped    API-001",
                      self.ok("worktree", "remove", "--child-id", "imp", "--force").stdout)
        self.assertNotEqual(self.item()["status"], "verified_contract")
        self.refused("close")

    def test_a_new_cite_after_land_proves_the_field_checkout(self) -> None:
        self.built()
        (self.tmp / "run.log").write_text("API-001 price table 43\n")
        self.ok("spec", "--verified-contract", "API-001", "--cite", "run.log")
        self.ok("worktree", "land", "--child-id", "imp")
        self.assertEqual(self.recheck()[2], [])
        (self.tmp / "price.py").write_text("print('price table 44')\n")
        self.assertIn("API-001 product files changed", self.recheck()[2][0])
        self.ok("spec", "--verified-contract", "API-001", "--cite", "run.log")
        self.assertEqual(self.recheck()[2], [])

    def test_second_wave_in_the_same_worktree_lands_and_is_not_lost(self) -> None:
        self.built()
        self.ok("worktree", "land", "--child-id", "imp")
        self.ok("next-wave")
        self.pack()
        r = self.spawn(2, TEXT="print('price table 45')\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("unlanded", self.refused("worktree", "remove", "--child-id", "imp"))
        self.ok("worktree", "land", "--child-id", "imp")
        self.assertIn("45", (self.tmp / "price.py").read_text())
        self.ok("worktree", "remove", "--child-id", "imp")

    def test_absolute_result_ref_inside_the_field_is_accepted(self) -> None:
        self.pack("explorer")
        self.ok("worktree", "add", "--child-id", "imp", "--path", str(self.tree))
        r = self.spawn(NOTES="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_baseline_of_the_field_checkout_does_not_count_as_work(self) -> None:
        self.pack()
        self.ok("spawn", "--dry-run", "--adapter", "generic", "--packet", PACKET.format(1, "imp"))
        self.ok("worktree", "add", "--child-id", "imp", "--path", str(self.tree))
        r = self.spawn()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("wrote 0 files", r.stdout + r.stderr)

    def test_relative_agent_script_is_the_one_of_the_leader(self) -> None:
        self.pack()
        self.ok("worktree", "add", "--child-id", "imp", "--path", str(self.tree))
        (self.tmp / "local_agent.py").write_text((self.box / "agent.py").read_text())
        r = self.spawn(TEXT="print('x')\n", OF_AGENT=f"{sys.executable} ./local_agent.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_reviewer_in_a_worktree_gets_absolute_residual_paths(self) -> None:
        self.built()
        self.ok("pack", "--slice", "check price", "--role", "verifier", "--child-id", "ver")
        self.ok("worktree", "add", "--child-id", "ver", "--path", str(self.box / "ver"))
        prompt = self.ok("render", "--packet", PACKET.format(1, "ver")).stdout
        self.assertIn(f"Published: {self.tmp}/.orderfield/", prompt)


class CitedProduct(Scene):
    """What counts as a product change after a cited proof."""

    def cite(self, *paths: str) -> None:
        self.ok("pack", "--slice", "price", "--role", "implementer", "--child-id", "imp",
                "--owns-requirement", "API-001", *(x for p in paths for x in ("--owns-path", p)))
        (self.tmp / "run.log").write_text("API-001 price table 42\n")
        self.ok("spec", "--verified-contract", "API-001", "--cite", "run.log")
        self.assertEqual(self.recheck(), ([], [], []))

    def test_a_packet_change_is_not_a_product_change(self) -> None:
        self.cite("price.py")
        self.ok("unpack", "--child-id", "imp", "--force")
        self.assertEqual(self.recheck(), ([], [], []))

    def test_files_a_run_leaves_behind_are_not_the_product(self) -> None:
        src = self.tmp / "src"
        src.mkdir()
        (src / "a.py").write_text("a = 1\n")
        (src / "caf\u00e9.py").write_text("b = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "src")
        self.cite("src")
        (src / "__pycache__").mkdir()
        (src / "__pycache__/a.pyc").write_text("x")
        (src / "out.log").write_text("x")
        self.assertEqual(self.recheck(), ([], [], []))
        (src / "caf\u00e9.py").write_text("raise SystemExit(1)\n")
        self.assertIn("API-001 product files changed", self.recheck()[2][0])


if __name__ == "__main__":
    unittest.main()
