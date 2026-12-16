#!/usr/bin/env python3
"""verify-of: project-local skill, stdlib helper, evidence survives cleanup."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".cursor" / "skills" / "verify-of" / "SKILL.md"
FEATURES = ROOT / ".cursor" / "skills" / "verify-of" / "features"
HELPER = ROOT / "scripts" / "verify_of.py"
TEMPLATE = ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"
CORE_MAX = 19_000
H2S = (
    "## Sub-features",
    "## How to get to it (user POV)",
    "## Driving it with the of CLI",
    "## Gotchas",
)


class VerifyOfSkill(unittest.TestCase):
    def test_skill_is_a_named_core_under_the_cap(self) -> None:
        text = SKILL.read_text(encoding="utf-8")
        self.assertLessEqual(SKILL.stat().st_size, CORE_MAX, SKILL.stat().st_size)
        self.assertTrue(text.startswith("---\n"))
        self.assertIn("name: verify-of\n", text)
        self.assertIn("description:", text)
        for heading in ("## Launch", "## Doctor", "## Drive", "## Evidence", "## Cleanup"):
            self.assertIn(heading, text)
        self.assertIn("python3 scripts/verify_of.py --feature close-field", text)
        launch = text.split("## Launch", 1)[1].split("## Doctor", 1)[0]
        self.assertIn("install.sh --root", launch)
        self.assertIn("`--from-release` is not passed", launch)

    def test_feature_map_has_three_to_five_files(self) -> None:
        names = sorted(p.name for p in FEATURES.glob("*.md") if p.name != "README.md")
        self.assertGreaterEqual(len(names), 3, names)
        self.assertLessEqual(len(names), 5, names)
        index = (FEATURES / "README.md").read_text(encoding="utf-8")
        for name in names:
            self.assertIn(name, index)
            body = (FEATURES / name).read_text(encoding="utf-8")
            positions = [body.index(heading) for heading in H2S]
            self.assertEqual(positions, sorted(positions), name)

    def test_helper_is_executable_stdlib(self) -> None:
        mode = HELPER.stat().st_mode
        self.assertTrue(mode & stat.S_IXUSR, mode)
        text = HELPER.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env python3\n"))
        self.assertNotIn("import requests", text)
        self.assertNotIn("pip ", text)

    def test_pr_template_asks_and_does_not_gate(self) -> None:
        text = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn("## Evidence (real run)", text)
        self.assertIn("verify-of", text)
        self.assertIn("CI does not fail", text)
        workflow = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
        self.assertNotIn("verify_of", workflow)
        self.assertNotIn("Evidence (real run)", workflow)

    def test_artifact_prove_oracle_runs_without_skill_surface(self) -> None:
        with tempfile.TemporaryDirectory(prefix="verify-of-oracle-") as tmp:
            lone = Path(tmp) / "skill_artifact_prove.py"
            shutil.copy2(ROOT / "scripts" / "skill_artifact_prove.py", lone)
            proc = subprocess.run(
                [sys.executable, str(lone), "--help"],
                cwd=tmp,
                text=True,
                capture_output=True,
                timeout=30,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Usage:", proc.stdout)
            body = (
                "import importlib.util, pathlib, sys\n"
                "spec = importlib.util.spec_from_file_location('oracle', sys.argv[1])\n"
                "mod = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(mod)\n"
                "text = mod.SkillArtifactProve.appendix_text(pathlib.Path(sys.argv[2]))\n"
                "assert 'checklist → of contrast' in text\n"
            )
            imported = subprocess.run(
                [sys.executable, "-c", body, str(lone), str(ROOT)],
                cwd=tmp,
                text=True,
                capture_output=True,
                timeout=30,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(imported.returncode, 0, imported.stderr)

    def test_close_field_evidence_survives_cleanup(self) -> None:
        with tempfile.TemporaryDirectory(prefix="verify-of-evidence-") as tmp:
            dest = Path(tmp) / "run"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(HELPER),
                    "--feature",
                    "close-field",
                    "--evidence-dir",
                    str(dest),
                ],
                cwd=str(ROOT),
                text=True,
                capture_output=True,
                timeout=180,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
            )
            self.assertIn(f"evidence {dest.resolve()}", proc.stdout)
            transcript = (dest / "transcript.txt").read_text(encoding="utf-8")
            self.assertIn("doctor        ok", transcript)
            self.assertIn("of close", transcript)
            self.assertIn("CLOSED", transcript)
            proof = json.loads((dest / "CLOSE.json").read_text(encoding="utf-8"))
            self.assertIn("requirements", proof)
            manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["evidence_survived_cleanup"])
            self.assertEqual(manifest["feature"], "close-field")

    def test_wal_resume_repairs_live_from_current(self) -> None:
        with tempfile.TemporaryDirectory(prefix="verify-of-evidence-") as tmp:
            dest = Path(tmp) / "run"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(HELPER),
                    "--feature",
                    "wal-resume",
                    "--evidence-dir",
                    str(dest),
                ],
                cwd=str(ROOT),
                text=True,
                capture_output=True,
                timeout=180,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
            )
            transcript = (dest / "transcript.txt").read_text(encoding="utf-8")
            self.assertIn("OF_WAL_CRASH=after-current", transcript)
            self.assertIn("repaired live from CURRENT", transcript)
            manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["feature"], "wal-resume")
            self.assertTrue(manifest["evidence_survived_cleanup"])
            self.assertEqual(manifest["current_generation"], manifest["materialized_generation"])
            self.assertEqual(manifest["live_mission_after_crash"], "written mission")
            self.assertEqual(manifest["live_mission_after_resume"], "crashed mission")
            self.assertFalse((dest / "CLOSE.json").exists())

    def test_evidence_close_refuses_then_binds_the_run(self) -> None:
        with tempfile.TemporaryDirectory(prefix="verify-of-evidence-") as tmp:
            dest = Path(tmp) / "run"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(HELPER),
                    "--feature",
                    "evidence-close",
                    "--evidence-dir",
                    str(dest),
                ],
                cwd=str(ROOT),
                text=True,
                capture_output=True,
                timeout=180,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
            )
            transcript = (dest / "transcript.txt").read_text(encoding="utf-8")
            self.assertIn("names no command", transcript)
            self.assertIn("of patch --done-when-mission", transcript)
            self.assertIn("CLOSED", transcript)
            proof = json.loads((dest / "CLOSE.json").read_text(encoding="utf-8"))
            row = proof["done_when"][0]
            self.assertEqual(row["command"], "python3 price_cli.py")
            self.assertIn("price table", row["output"])
            manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["feature"], "evidence-close")
            self.assertTrue(manifest["evidence_survived_cleanup"])

    def test_plan_feature_map_names_the_gap(self) -> None:
        with tempfile.TemporaryDirectory(prefix="verify-of-evidence-") as tmp:
            dest = Path(tmp) / "run"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(HELPER),
                    "--feature",
                    "plan-feature-map",
                    "--evidence-dir",
                    str(dest),
                ],
                cwd=str(ROOT),
                text=True,
                capture_output=True,
                timeout=180,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
            )
            transcript = (dest / "transcript.txt").read_text(encoding="utf-8")
            self.assertIn("feature-map  .orderfield/feature-map.md", transcript)
            self.assertIn("cannot run: gone.js is missing", transcript)
            mapped = (dest / "feature-map.md").read_text(encoding="utf-8")
            self.assertIn("`python3 price_cli.py`", mapped)
            self.assertIn("cannot run: gone.js is missing", mapped)
            order = json.loads((dest / "ORDER.json").read_text(encoding="utf-8"))
            self.assertEqual(
                order["done_when"],
                ["`python3 price_cli.py`", "cannot run: gone.js is missing"],
            )
            self.assertFalse((dest / "CLOSE.json").exists())
            manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["feature"], "plan-feature-map")
            self.assertTrue(manifest["evidence_survived_cleanup"])


if __name__ == "__main__":
    unittest.main()
