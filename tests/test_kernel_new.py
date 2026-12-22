#!/usr/bin/env python3
"""FLD-002 — of new/of init validate the brief before touching the tree.
DUP-001 — no def name repeats across scripts/of/cli/*.py.
Sibling-field render points the child at physical SPEC/residual paths."""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
OF_PY = SCRIPTS / "of.py"


def run_of(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "OF_NO_UPDATE_CHECK": "1"}
    env.setdefault("OF_LEARNINGS", str(Path(tempfile.gettempdir()) / "of-hermetic-learnings.json"))
    return subprocess.run(
        [sys.executable, str(OF_PY), *args],
        cwd=str(cwd), capture_output=True, text=True, env=env,
    )


def tree_snapshot(root: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for p in sorted(root.rglob("*")):
        if p.name == "field.lock":
            continue
        rel = p.relative_to(root).as_posix()
        out[rel] = p.read_bytes() if p.is_file() else b"<dir>"
    return out


class NewValidatesSourceFirst(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-new-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = run_of(self.tmp, "init", "--mission", "legacy field")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.legacy_order = self.tmp / ".orderfield" / "ORDER.json"
        self.assertTrue(self.legacy_order.is_file())
        # a disposable ingest file that a successful of new would swallow
        (self.tmp / "prompt.md").write_text("# brief\n\nBuild Y.\n", encoding="utf-8")
        self.before = tree_snapshot(self.tmp)

    def _assert_unchanged(self, r: subprocess.CompletedProcess[str]) -> None:
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)
        self.assertTrue(self.legacy_order.is_file(), "legacy field must not be promoted")
        self.assertFalse((self.tmp / ".orderfield" / "fields").exists(), "no fields/<id>/ may appear")
        self.assertTrue((self.tmp / "prompt.md").is_file(), "ingest file must not be swallowed")
        self.assertEqual(tree_snapshot(self.tmp), self.before)

    def test_new_with_missing_source_file_leaves_tree_unchanged(self) -> None:
        r = run_of(self.tmp, "new", "--mission", "sibling", "--source-file", "does-not-exist.md")
        self._assert_unchanged(r)
        self.assertIn("not found", r.stderr)

    def test_new_with_non_utf8_source_file_leaves_tree_unchanged(self) -> None:
        bad = self.tmp / "bad.md"
        bad.write_bytes(b"\xff\xfe\x00")
        self.before = tree_snapshot(self.tmp)
        r = run_of(self.tmp, "new", "--mission", "sibling", "--source-file", str(bad))
        self._assert_unchanged(r)

    def test_new_with_both_source_flags_leaves_tree_unchanged(self) -> None:
        r = run_of(self.tmp, "new", "--mission", "sibling", "--source", "x", "--source-file", "prompt.md")
        self._assert_unchanged(r)

    def test_new_with_valid_source_still_promotes_and_ingests(self) -> None:
        r = run_of(self.tmp, "new", "--mission", "sibling", "--source-file", "prompt.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.legacy_order.exists())
        homes = sorted((self.tmp / ".orderfield" / "fields").iterdir())
        self.assertEqual(len(homes), 2)
        self.assertFalse((self.tmp / "prompt.md").exists())


class InitValidatesSourceFirst(unittest.TestCase):
    def test_init_with_missing_source_file_creates_no_field(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-init-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        r = run_of(tmp, "init", "--mission", "m", "--source-file", "nope.md")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((tmp / ".orderfield" / "ORDER.json").exists())
        self.assertFalse((tmp / ".orderfield" / "SPEC.md").exists())
        self.assertFalse((tmp / ".orderfield" / "fields").exists())

    def test_init_force_with_non_utf8_source_keeps_previous_field(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-init-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        r = run_of(tmp, "init", "--mission", "first")
        self.assertEqual(r.returncode, 0, r.stderr)
        before = (tmp / ".orderfield" / "ORDER.json").read_bytes()
        bad = tmp / "bad.md"
        bad.write_bytes(b"\xff")
        r = run_of(tmp, "init", "--force", "--mission", "second", "--source-file", str(bad))
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((tmp / ".orderfield" / "ORDER.json").read_bytes(), before)
        self.assertFalse((tmp / ".orderfield" / "archive").exists())


class SiblingFieldRenderPaths(unittest.TestCase):
    def test_render_points_child_at_physical_spec_and_residual(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-sibling-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        brief = tmp / "brief.md"
        brief.write_text("# brief\n\nBuild Z.\n", encoding="utf-8")
        r = run_of(tmp, "init", "--mission", "first", "--source-file", str(brief))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_of(tmp, "--json", "new", "--mission", "second", "--source-file", str(brief))
        self.assertEqual(r.returncode, 0, r.stderr)
        new_id = [json.loads(l) for l in r.stderr.splitlines() if l.startswith("{")][-1]["field"]
        r = run_of(tmp, "--field", new_id, "pack", "--slice", "map", "--role", "explorer", "--child-id", "e1")
        self.assertEqual(r.returncode, 0, r.stderr)
        packet_rel = f".orderfield/fields/{new_id}/waves/001/packets/e1.json"
        packet = json.loads((tmp / packet_rel).read_text(encoding="utf-8"))
        self.assertEqual(packet["residual_path"], ".orderfield/waves/001/residuals/e1.json")
        r = run_of(tmp, "--field", new_id, "render", "--packet", packet_rel)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"    .orderfield/fields/{new_id}/SPEC.md\n", r.stdout)
        self.assertIn(
            f"Write the residual to `.orderfield/fields/{new_id}/waves/001/residuals/e1.json`",
            r.stdout,
        )
        # disk packet stays canonical; the prompt JSON is the physical field home (#48)
        self.assertIn(
            f'"residual_path": ".orderfield/fields/{new_id}/waves/001/residuals/e1.json"',
            r.stdout,
        )
        self.assertNotIn(
            '"residual_path": ".orderfield/waves/001/residuals/e1.json"',
            r.stdout,
        )


class NoDuplicateCliDefs(unittest.TestCase):
    def test_no_function_name_defined_in_more_than_one_cli_module(self) -> None:
        owners: dict[str, list[str]] = {}
        for path in sorted((SCRIPTS / "of" / "cli").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    owners.setdefault(node.name, []).append(path.name)
        dups = {name: mods for name, mods in owners.items() if len(mods) > 1}
        self.assertEqual(dups, {}, f"duplicate handlers across cli modules: {dups}")

    def test_ops_imports_only_what_it_uses(self) -> None:
        src = (SCRIPTS / "of" / "cli" / "ops.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        imported: Counter[str] = Counter()
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module != "__future__":
                for alias in node.names:
                    imported[alias.asname or alias.name] += 1
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    imported[(alias.asname or alias.name).split(".")[0]] += 1
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        unused = sorted(name for name in imported if name not in used)
        self.assertEqual(unused, [], f"ops.py imports it never uses: {unused}")

    def test_ops_has_no_leftover_issue_defs(self) -> None:
        """C-055: issue HITL lives in issue_cmd; ops must not keep a copy."""
        ops = (SCRIPTS / "of" / "cli" / "ops.py").read_text(encoding="utf-8")
        issue = (SCRIPTS / "of" / "cli" / "issue_cmd.py").read_text(encoding="utf-8")
        for needle in (
            "def cmd_issue",
            "class IssueConfirm:",
            "class IssueList:",
            "ISSUE_FEEDBACK_REPO",
        ):
            self.assertNotIn(needle, ops, needle)
            self.assertIn(needle, issue, needle)


class NewFieldPlanBaseline(unittest.TestCase):
    """SCL-010: a stale previous field plan-baseline does not invent-hold of new."""

    def test_new_field_with_new_plan_docs_is_not_plan_fidelity_invent(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-new-baseline-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        plans = tmp / "docs" / "plans"
        plans.mkdir(parents=True)
        (plans / "old.md").write_text("# Old\n\n## OLD-001 Slice\n", encoding="utf-8")
        first = run_of(
            tmp, "init", "--mission", "first", "--phase", "build",
            "--source", "Follow docs/plans/old.md",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        legacy_order = json.loads(
            (tmp / ".orderfield" / "ORDER.json").read_text(encoding="utf-8")
        )
        old_id = legacy_order["id"]
        self.assertTrue((tmp / ".orderfield" / "plan-baseline.json").is_file())
        (plans / "new-plan.md").write_text(
            "# New plan\n\n## NEW-001 Slice\n", encoding="utf-8"
        )
        created = run_of(
            tmp, "new", "--mission", "second", "--phase", "build",
            "--source", "Follow docs/plans/new-plan.md",
        )
        self.assertEqual(created.returncode, 0, created.stderr)
        self.assertNotIn("plan_fidelity invent", created.stdout + created.stderr)
        old_home = tmp / ".orderfield" / "fields" / old_id
        self.assertTrue((old_home / "plan-baseline.json").is_file())
        new_id = (tmp / ".orderfield" / "ACTIVE").read_text(encoding="utf-8").strip()
        self.assertNotEqual(new_id, old_id)
        packed = run_of(
            tmp, "--field", new_id, "pack", "--slice", "follow NEW-001",
            "--role", "explorer", "--child-id", "e1",
        )
        self.assertEqual(packed.returncode, 0, packed.stdout + packed.stderr)
        self.assertNotIn("plan_fidelity invent", packed.stdout + packed.stderr)
        self.assertTrue(
            (tmp / ".orderfield" / "fields" / new_id / "plan-baseline.json").is_file()
        )

    def test_init_force_archives_baseline_and_refreshes_snapshot(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-force-baseline-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        plans = tmp / "docs" / "plans"
        plans.mkdir(parents=True)
        (plans / "old.md").write_text("# Old\n\n## OLD-001 Slice\n", encoding="utf-8")
        first = run_of(
            tmp, "init", "--mission", "first", "--phase", "build",
            "--source", "Follow docs/plans/old.md",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        old_id = json.loads(
            (tmp / ".orderfield" / "ORDER.json").read_text(encoding="utf-8")
        )["id"]
        (plans / "new.md").write_text("# New\n\n## NEW-001 Slice\n", encoding="utf-8")
        (tmp / ".orderfield" / "plan-source.md").write_text(
            "# stale source\n", encoding="utf-8"
        )
        forced = run_of(
            tmp, "init", "--force", "--mission", "second", "--phase", "build",
            "--source", "Follow docs/plans/new.md",
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)
        archive = tmp / ".orderfield" / f"waves-archived-{old_id}"
        self.assertTrue((archive / "plan-baseline.json").is_file())
        self.assertTrue((archive / "plan-source.md").is_file())
        archived_rels = json.loads(
            (archive / "plan-baseline.json").read_text(encoding="utf-8")
        )["rels"]
        self.assertIn("docs/plans/old.md", archived_rels)
        self.assertNotIn("docs/plans/new.md", archived_rels)
        self.assertFalse((tmp / ".orderfield" / "plan-source.md").exists())
        current_rels = json.loads(
            (tmp / ".orderfield" / "plan-baseline.json").read_text(encoding="utf-8")
        )["rels"]
        self.assertIn("docs/plans/new.md", current_rels)
        self.assertNotIn(".orderfield/plan-source.md", current_rels)
        packed = run_of(
            tmp, "pack", "--slice", "follow NEW-001",
            "--role", "explorer", "--child-id", "e1",
        )
        self.assertEqual(packed.returncode, 0, packed.stdout + packed.stderr)
        self.assertNotIn("plan_fidelity invent", packed.stdout + packed.stderr)

    def test_nested_init_force_archives_baseline_and_refreshes_snapshot(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-force-nested-baseline-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        plans = tmp / "docs" / "plans"
        plans.mkdir(parents=True)
        (plans / "old.md").write_text("# Old\n\n## OLD-001 Slice\n", encoding="utf-8")
        first = run_of(
            tmp, "init", "--mission", "first", "--phase", "build",
            "--source", "Follow docs/plans/old.md",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        old_id = json.loads(
            (tmp / ".orderfield" / "ORDER.json").read_text(encoding="utf-8")
        )["id"]
        (plans / "new.md").write_text("# New\n\n## NEW-001 Slice\n", encoding="utf-8")
        sibling = run_of(
            tmp, "new", "--mission", "second", "--phase", "build",
            "--source", "Follow docs/plans/new.md",
        )
        self.assertEqual(sibling.returncode, 0, sibling.stderr)
        old_home = tmp / ".orderfield" / "fields" / old_id
        (plans / "third.md").write_text(
            "# Third\n\n## THIRD-001 Slice\n", encoding="utf-8"
        )
        (tmp / ".orderfield" / "plan-source.md").write_text(
            "# stale source\n", encoding="utf-8"
        )
        forced = run_of(
            tmp, "--field", old_id, "init", "--force", "--mission", "third",
            "--phase", "build", "--source", "Follow docs/plans/third.md",
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)
        archive = old_home / f"waves-archived-{old_id}"
        self.assertTrue((archive / "plan-baseline.json").is_file())
        self.assertTrue((archive / "plan-source.md").is_file())
        archived_rels = json.loads(
            (archive / "plan-baseline.json").read_text(encoding="utf-8")
        )["rels"]
        self.assertNotIn("docs/plans/third.md", archived_rels)
        self.assertFalse((tmp / ".orderfield" / "plan-source.md").exists())
        current_rels = json.loads(
            (old_home / "plan-baseline.json").read_text(encoding="utf-8")
        )["rels"]
        self.assertIn("docs/plans/third.md", current_rels)
        new_id = json.loads(
            (old_home / "ORDER.json").read_text(encoding="utf-8")
        )["id"]
        packed = run_of(
            tmp, "--field", new_id, "pack", "--slice", "follow THIRD-001",
            "--role", "explorer", "--child-id", "e1",
        )
        self.assertEqual(packed.returncode, 0, packed.stdout + packed.stderr)
        self.assertNotIn("plan_fidelity invent", packed.stdout + packed.stderr)


MIDFLIGHT_AGENT = r"""#!{python}
import hashlib, json, os, pathlib, time
root = pathlib.Path.cwd()
kid = os.environ["OF_CHILD"]
pkt = json.loads((root / ".orderfield/waves/001/packets" / (kid + ".json")).read_text())
signal = pathlib.Path(os.environ["FAKE_SIGNAL"])
release = pathlib.Path(os.environ["FAKE_RELEASE"])
phase = os.environ.get("FAKE_PHASE", "before")

def land():
    result = root / pkt["scratch_dir"] / "notes.md"
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text("mapped " + kid + "\n", encoding="utf-8")
    sha = hashlib.sha256(result.read_bytes()).hexdigest()
    evidence = "mapped scratch " + kid + "\nartifact_sha: " + sha
    res = {k: pkt[k] for k in (
        "packet_id", "packet_hash", "order_id", "order_rev", "wave", "child_id", "role"
    )}
    res.update({
        "status": "done",
        "result_ref": str(result.relative_to(root)),
        "residual": {"wants_to_change": [], "evidence": evidence, "proposed_patch": None},
        "metrics": {"uncertainty": 0.1, "divergence": 0.0, "tool_failures": 0, "novelty": False},
    })
    out = root / pkt["residual_path"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res), encoding="utf-8")

if phase == "before":
    land()
signal.write_text("ready\n", encoding="utf-8")
while not release.exists():
    time.sleep(0.05)
if phase == "after":
    land()
"""


class NewMidFlightFinisher(unittest.TestCase):
    """SCL-007 #464: of new mid-flight keeps the finisher home and one residual."""

    def _run(self, phase: str) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-new-flight-"))
        aux = Path(tempfile.mkdtemp(prefix="of-new-flight-aux-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(shutil.rmtree, aux, True)
        (tmp / "README.md").write_text("readme\n", encoding="utf-8")
        git = ["git", "-c", "user.email=a@b.invalid", "-c", "user.name=t",
               "-c", "commit.gpgsign=false"]
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
            subprocess.run(git + args, cwd=tmp, check=True, capture_output=True)
        env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("OF_")},
            "OF_NO_UPDATE_CHECK": "1",
            "OF_LEARNINGS": str(aux / "learn.json"),
            "OF_SPAWN_REGISTRY": str(aux / "registry.json"),
        }
        init = subprocess.run(
            [sys.executable, str(OF_PY), "init", "--mission", "legacy",
             "--phase", "build", "--agent-band", "10-50"],
            cwd=tmp, capture_output=True, text=True, env=env,
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        old_id = json.loads(
            (tmp / ".orderfield" / "ORDER.json").read_text(encoding="utf-8")
        )["id"]
        packed = subprocess.run(
            [sys.executable, str(OF_PY), "pack", "--slice", "probe",
             "--role", "explorer", "--child-id", "e1"],
            cwd=tmp, capture_output=True, text=True, env=env,
        )
        self.assertEqual(packed.returncode, 0, packed.stderr)
        agent = aux / "agent.py"
        agent.write_text(MIDFLIGHT_AGENT.replace("{python}", sys.executable), encoding="utf-8")
        agent.chmod(0o755)
        signal = aux / "ready"
        release = aux / "release"
        spawn_env = {
            **env,
            "OF_AGENT": str(agent),
            "OF_SPAWN_ENV": "FAKE_SIGNAL,FAKE_RELEASE,FAKE_PHASE",
            "FAKE_SIGNAL": str(signal),
            "FAKE_RELEASE": str(release),
            "FAKE_PHASE": phase,
        }
        spawn = subprocess.Popen(
            [sys.executable, str(OF_PY), "spawn", "--adapter", "generic",
             "--packet", ".orderfield/waves/001/packets/e1.json"],
            cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env=spawn_env,
        )
        try:
            deadline = time.time() + 15
            while not signal.exists() and time.time() < deadline:
                self.assertIsNone(spawn.poll(), "fake child exited before signaling")
                time.sleep(0.02)
            self.assertTrue(signal.exists(), "fake child did not start")
            created = subprocess.run(
                [sys.executable, str(OF_PY), "new", "--mission", "sibling",
                 "--phase", "explore"],
                cwd=tmp, capture_output=True, text=True, env=env,
            )
            self.assertEqual(created.returncode, 0, created.stderr)
            release.write_text("go\n", encoding="utf-8")
            out, err = spawn.communicate(timeout=30)
            self.assertEqual(spawn.returncode, 0, out + err)
            self.assertNotIn("no ORDER", err)
            self.assertNotIn("no ORDER", out)
            self.assertIn("outcome=ok", out)
        finally:
            if spawn.poll() is None:
                release.write_text("go\n", encoding="utf-8")
                spawn.kill()
                spawn.communicate()
        residual = (
            tmp / ".orderfield" / "fields" / old_id / "waves" / "001"
            / "residuals" / "e1.json"
        )
        self.assertTrue(residual.is_file())
        self.assertFalse((tmp / ".orderfield" / "waves" / "001" / "residuals" / "e1.json").exists())
        self.assertFalse((tmp / ".orderfield" / "waves").exists())
        collected = subprocess.run(
            [sys.executable, str(OF_PY), "--field", old_id, "collect", "--wave", "1"],
            cwd=tmp, capture_output=True, text=True, env=env,
        )
        self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
        self.assertIn("ok=1 invalid=0", collected.stdout)

    def test_of_new_after_child_wrote_residual(self) -> None:
        self._run("before")

    def test_of_new_before_child_wrote_residual(self) -> None:
        self._run("after")


if __name__ == "__main__":
    unittest.main()
