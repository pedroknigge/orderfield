"""The kernel refuses what it cannot prove: broken product, unrelated
evidence, a removed WAL, a harness nobody named, and a child outside its
worktree."""
from __future__ import annotations

INPROCESS_OPT_OUT = True

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OF_PY = ROOT / "scripts" / "of.py"
sys.path.insert(0, str(ROOT / "scripts"))

PRICE = "import sys\nprint('price table 42')\n"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.box = Path(tempfile.mkdtemp(prefix="of-guarantee-")).resolve()
        self.addCleanup(shutil.rmtree, self.box, True)
        self.tmp = self.box / "repo"
        self.tmp.mkdir()
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("OF_", "CLAUDE", "CODEX"))}
        self.env.update(OF_NO_UPDATE_CHECK="1", OF_LEARNINGS=str(self.box / "learn.json"),
                        OF_SPAWN_REGISTRY=str(self.box / "registry.json"), HOME=str(self.box))
        (self.tmp / "price.py").write_text(PRICE)
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       cwd=self.tmp, check=True, capture_output=True)

    def of(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(OF_PY), *args], cwd=self.tmp,
                              env={**self.env, **env}, capture_output=True, text=True, timeout=90)

    def ok(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        r = self.of(*args, **env)
        self.assertEqual(r.returncode, 0, f"{args}\n{r.stdout}\n{r.stderr}")
        return r

    def refused(self, *args: str, **env: str) -> str:
        r = self.of(*args, **env)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        return r.stderr


class CloseRunsTheProofAgain(Case):
    def setUp(self) -> None:
        super().setUp()
        self.ok("init", "--mission", "ship price", "--phase", "build")
        self.ok("spec", "--add", "CLI-001", "--text", "the price command prints the price table")

    def test_product_broken_after_the_stamp_refuses_close(self) -> None:
        self.ok("spec", "--verified-contract", "CLI-001", "--run", f"{sys.executable} price.py")
        (self.tmp / "price.py").write_text("raise SystemExit('boom')\n")
        self.assertIn("RESOLVED", self.ok("contrast").stdout)
        err = self.refused("close")
        self.assertIn("CLI-001 proof command", err)
        self.assertIn("boom", err)
        self.assertFalse((self.tmp / ".orderfield/CLOSE.json").exists())
        (self.tmp / "price.py").write_text(PRICE)
        closed = self.ok("close")
        self.assertIn("recheck     CLI-001", closed.stdout)
        doc = json.loads((self.tmp / ".orderfield/CLOSE.json").read_text())
        self.assertEqual(doc["recheck"]["runs"][0]["requirements"], ["CLI-001"])
        self.assertEqual(doc["recheck"]["not_run"], [])

    def test_owned_product_changed_after_a_cited_proof_refuses_close(self) -> None:
        self.ok("pack", "--slice", "price", "--role", "implementer", "--child-id", "imp",
                "--owns-requirement", "CLI-001", "--owns-path", "price.py")
        (self.tmp / "run.log").write_text("CLI-001 $ price\nprice table 42\n")
        self.ok("spec", "--verified-contract", "CLI-001", "--cite", "run.log", "--both-sides")
        import of
        from of.cli.spec_cmd import CloseRecheck

        order = of.load_order(self.tmp)
        self.assertEqual(CloseRecheck.run(self.tmp, order), ([], [], []))
        (self.tmp / "price.py").write_text("print('no')\n")
        _runs, _unchecked, problems = CloseRecheck.run(self.tmp, order)
        self.assertEqual(len(problems), 1)
        self.assertIn("CLI-001 product files changed after its cited proof run.log", problems[0])

    def test_cited_proof_without_owner_is_named_not_hidden(self) -> None:
        (self.tmp / "run.log").write_text("CLI-001 $ price\nprice table 42\n")
        self.ok("spec", "--verified-contract", "CLI-001", "--cite", "run.log")
        self.assertIn("no command to run again: CLI-001", self.ok("close").stderr)


class CiteNamesTheRequirement(Case):
    def test_unrelated_file_brief_and_empty_file_are_refused(self) -> None:
        self.ok("init", "--mission", "m", "--phase", "build")
        self.ok("spec", "--add", "CLI-001", "--text", "the export command writes a parquet archive")

        def cite(name: str, body: str | None = None) -> str:
            if body is not None:
                (self.tmp / name).write_text(body)
            return self.refused("spec", "--verified-contract", "CLI-001", "--cite", name)

        self.assertIn("does not name this requirement", cite("price.py"))
        self.assertIn("is empty", cite("CLI-001.log", " \n"))
        self.assertIn("only the text of the requirement",
                      cite("CLI-001.txt", "the export command writes\na parquet archive\n"))
        self.assertIn("field record", cite(".orderfield/REQUIREMENTS.json"))
        self.assertIn("field record", cite(".orderfield/SPEC.md"))
        (self.tmp / "ok.log").write_text("$ tool export\nwrote parquet archive\n")
        self.ok("spec", "--verified-contract", "CLI-001", "--cite", "ok.log")

    def test_a_kernel_receipt_speaks_with_its_output(self) -> None:
        (self.tmp / "charge.py").write_text(
            "print('provider charge call aborted after deadline seconds bounded')\n")
        self.ok("init", "--mission", "m", "--phase", "build")
        self.ok("spec", "--add", "TIMEOUT-001", "--text",
                "provider charge call aborted after deadline seconds bounded")
        self.ok("spec", "--add", "CLI-002", "--text", "prints a colour palette")
        self.ok("spec", "--verified-contract", "TIMEOUT-001", "--run",
                f"{sys.executable} charge.py")
        data = json.loads((self.tmp / ".orderfield/REQUIREMENTS.json").read_text())
        cite = data["requirements"][0]["proof_cite"]
        self.ok("spec", "--verified-contract", "TIMEOUT-001", "--cite", cite)
        self.assertIn("does not name", self.refused("spec", "--verified-contract", "CLI-002", "--cite", cite))

    def test_words_of_a_pair_do_not_make_an_internal_check_public(self) -> None:
        self.ok("init", "--mission", "m", "--phase", "build")
        self.ok("spec", "--add", "INT-007", "--surface", "internal", "--text",
                "the cache helper validates the key before it stores the row and logs after")
        row = json.loads((self.tmp / ".orderfield/REQUIREMENTS.json").read_text())["requirements"][0]
        self.assertEqual(row["surface"], "internal")
        r = self.ok("spec", "--add", "CLI-009", "--surface", "internal", "--text", "prints a table")
        self.assertIn("id prefix CLI", r.stderr)
        rows = json.loads((self.tmp / ".orderfield/REQUIREMENTS.json").read_text())["requirements"]
        self.assertEqual(rows[1]["surface"], "contract")

    def test_internal_surface_cannot_hide_a_public_id(self) -> None:
        self.ok("init", "--mission", "m", "--phase", "build")
        self.ok("spec", "--add", "CLI-001", "--text", "the export command writes a file")
        self.assertIn("id prefix CLI", self.refused("spec", "--surface", "internal", "CLI-001"))


class InternalRequirementIsGreenEverywhere(Case):
    def test_resume_agrees_with_contrast(self) -> None:
        self.ok("init", "--mission", "m", "--phase", "build")
        self.ok("spec", "--add", "INT-001", "--text", "the cache module keeps one lock",
                "--surface", "internal")
        self.ok("spec", "--verified-internal", "INT-001")
        self.assertIn("RESOLVED", self.ok("contrast").stdout)
        from of.replay import DiscoveryReplay

        self.assertEqual(DiscoveryReplay._green(self.tmp), {"INT-001"})
        doc = json.loads(self.ok("progress", "--json").stdout)
        self.assertEqual(doc["summary"]["verified"], 1)


class RemovedWal(Case):
    def test_mission_cannot_change_by_removing_the_wal(self) -> None:
        self.ok("init", "--mission", "the real mission", "--phase", "build")
        self.ok("spec", "--add", "CLI-001", "--text", "prints a table")
        home = self.tmp / ".orderfield"
        shutil.rmtree(home / "wal")
        order = json.loads((home / "ORDER.json").read_text())
        order.update(rev=1, mission="another mission")
        (home / "ORDER.json").write_text(json.dumps(order))
        self.assertIn("(untrusted)", self.ok("resume").stderr)
        for verb in (("checkpoint", "--summary", "x"), ("close",), ("next-wave",)):
            self.assertIn("WAL refused", self.refused(*verb))
        # Explicit leader adoption stays possible.
        self.ok("checkpoint", "--summary", "x", OF_WAL_ADOPT_LIVE="1")

    def test_also_right_after_a_plain_init(self) -> None:
        self.ok("init", "--mission", "the real mission", "--phase", "build")
        home = self.tmp / ".orderfield"
        shutil.rmtree(home / "wal")
        order = json.loads((home / "ORDER.json").read_text())
        order["mission"] = "another"
        (home / "ORDER.json").write_text(json.dumps(order))
        self.assertIn("WAL refused", self.refused("checkpoint", "--summary", "x"))

    def test_also_in_a_new_sibling_field(self) -> None:
        self.ok("init", "--mission", "first", "--phase", "build")
        self.ok("new", "--mission", "second", "--phase", "build")
        homes = sorted((self.tmp / ".orderfield" / "fields").iterdir())
        self.assertEqual(len(homes), 2)
        # `of new` moved the first field: its WAL is still at the top level,
        # and the next write adopts it. That is not a removed history.
        new, moved = sorted(homes, key=lambda home: not (home / "wal").is_dir())
        shutil.rmtree(new / "wal")
        self.assertIn("WAL refused", self.refused(
            "--field", new.name, "patch", "--constraints-add", "x"))
        self.ok("--field", moved.name, "patch", "--constraints-add", "x")


class SessionWalk(unittest.TestCase):
    def test_the_walk_ends_at_a_process_of_another_user(self) -> None:
        import of_adapters
        from of import process_origin as po
        from unittest.mock import patch

        table = {50: ("zsh", 40), 40: ("node", 30), 30: ("login", 1)}
        with patch.object(of_adapters.os, "getppid", return_value=50), \
             patch.object(po, "foreign_process", side_effect=lambda pid: pid == 30), \
             patch.object(po, "_proc_comm", side_effect=lambda pid: table[pid][0]), \
             patch.object(po, "_proc_ppid", side_effect=lambda pid: table[pid][1]):
            self.assertEqual(list(of_adapters.parent_comms()), ["zsh", "node"])


@unittest.skipUnless(os.name == "posix", "shell stubs")
class Harness(Case):
    """Fake harness binaries on PATH. No real CLI starts."""

    def setUp(self) -> None:
        super().setUp()
        self.bin = self.box / "bin"
        self.bin.mkdir()
        self.seen = self.box / "seen.json"
        for name in ("claude", "grok"):
            stub = self.bin / name
            stub.write_text(
                f"#!{sys.executable}\nimport json, os, pathlib, sys\n"
                f"pathlib.Path({str(self.seen)!r}).write_text(json.dumps("
                "{'cwd': os.getcwd(), 'argv': sys.argv, 'field': os.environ.get('OF_FIELD_HOME')}))\n"
                "pathlib.Path('landed.py').write_text('ok')\n"
                f"stray = pathlib.Path({str(self.tmp)!r}) / 'stray.txt'\n"
                "stray.write_text('outside')\n"
            )
            stub.chmod(0o755)
        self.env["PATH"] = f"{self.bin}:/usr/bin:/bin"
        self.ok("init", "--mission", "m", "--phase", "build")
        self.ok("pack", "--slice", "price", "--role", "implementer", "--child-id", "imp",
                "--owns-path", "price.py")
        self.packet = ".orderfield/waves/001/packets/imp.json"

    def test_nobody_named_a_harness(self) -> None:
        err = self.refused("spawn", "--packet", self.packet)
        self.assertIn("no harness is named", err)
        self.assertIn("claude", err)
        self.assertFalse(self.seen.exists(), "a harness was launched without consent")
        self.assertIn("No harness is named", self.ok("resume").stdout)
        self.ok("patch", "--harness", "grok")
        self.of("spawn", "--packet", self.packet)
        self.assertTrue(self.seen.exists())
        self.assertNotIn("No harness is named", self.ok("resume").stdout)

    def test_every_adapter_starts_in_the_recorded_worktree(self) -> None:
        tree = self.box / "tree"
        self.ok("worktree", "add", "--child-id", "imp", "--path", str(tree))
        for adapter in ("claude", "grok"):
            with self.subTest(adapter):
                (self.tmp / "stray.txt").unlink(missing_ok=True)
                r = self.of("spawn", "--adapter", adapter, "--packet", self.packet)
                seen = json.loads(self.seen.read_text())
                self.assertEqual(Path(seen["cwd"]).resolve(), tree)
                self.assertEqual(seen["field"], str(self.tmp / ".orderfield"))
                # grok refuses to start with a folder outside its trust list.
                self.assertEqual("--add-dir" in seen["argv"], adapter == "claude")
                self.assertIn(str(tree), " ".join(seen["argv"]))
                self.assertTrue((tree / "landed.py").exists())
                self.assertFalse((self.tmp / "landed.py").exists())
                self.assertIn("of the field checkout changed", r.stderr)
                self.assertIn("stray.txt", r.stderr)

    def test_a_worktree_that_is_gone_refuses_before_launch(self) -> None:
        tree = self.box / "tree"
        self.ok("worktree", "add", "--child-id", "imp", "--path", str(tree))
        shutil.rmtree(tree)
        err = self.refused("spawn", "--adapter", "claude", "--packet", self.packet)
        self.assertIn("cannot be honored", err)
        self.assertFalse(self.seen.exists())


if __name__ == "__main__":
    unittest.main()
