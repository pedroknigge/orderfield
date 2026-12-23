#!/usr/bin/env python3
"""TOKEN-001: compact output diet (spec mutation, contrast --brief, resume --brief)."""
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
sys.path.insert(0, str(SCRIPTS))
import of  # noqa: E402

OF_PY = SCRIPTS / "of.py"


def run_of(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"OF_CHILD", "OF_FIELD", "OF_JSON", "OF_HANDOFF_CHILD", "OF_SESSION_ID"}
    }
    env["OF_NO_UPDATE_CHECK"] = "1"
    env.setdefault(
        "OF_LEARNINGS",
        str(Path(tempfile.gettempdir()) / "of-hermetic-learnings.json"),
    )
    return subprocess.run(
        [sys.executable, str(OF_PY), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=env,
    )


class TokenDiet(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-token-diet-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        subprocess.run(["git", "init", "-q", str(self.tmp)], check=True)
        self.ok("init", "--mission", "token diet", "--phase", "build")

    def ok(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        r = run_of(cwd or self.tmp, *args)
        self.assertEqual(r.returncode, 0, f"of {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def _add(self, rid: str, text: str, *extra: str) -> subprocess.CompletedProcess[str]:
        # Keep the requirement text verbatim in SPEC.md so --add may bind it.
        spec = self.tmp / ".orderfield" / "SPEC.md"
        if not spec.is_file() or text not in spec.read_text(encoding="utf-8"):
            self.ok("spec", "--amend", text)
        return self.ok("spec", "--add", rid, "--text", text, *extra)

    def test_spec_mutating_default_compact_read_only_and_verbose(self) -> None:
        r = self._add("TOKEN-001", "widget prints hello")
        self.assertIn("rev=", r.stdout)
        self.assertIn("requirements  1 total", r.stdout)
        self.assertNotIn("  TOKEN-001", r.stdout)
        self.assertNotIn("widget prints hello", r.stdout)

        plain = self.ok("spec")
        self.assertIn("  TOKEN-001", plain.stdout)
        self.assertIn("widget prints hello", plain.stdout)

        verbose = self._add("TOKEN-002", "widget lists rows", "--verbose")
        self.assertIn("rev=", verbose.stdout)
        self.assertIn("requirements  2 total", verbose.stdout)
        self.assertIn("  TOKEN-001", verbose.stdout)
        self.assertIn("  TOKEN-002", verbose.stdout)
        self.assertIn("widget lists rows", verbose.stdout)

        stamp = self.ok("spec", "--verified-internal", "TOKEN-001")
        self.assertIn("rev=", stamp.stdout)
        self.assertIn("requirements  2 total", stamp.stdout)
        self.assertIn("verified_internal 1", stamp.stdout)
        self.assertNotIn("  TOKEN-001", stamp.stdout)
        self.assertNotIn("widget prints hello", stamp.stdout)

        stamp_verbose = self.ok(
            "spec", "--verified-internal", "TOKEN-002", "--verbose"
        )
        self.assertIn("  TOKEN-002", stamp_verbose.stdout)
        self.assertIn("widget lists rows", stamp_verbose.stdout)

    def test_contrast_brief_blocked_compact_default_unchanged(self) -> None:
        self._add("TOKEN-001", "widget prints hello")
        default = run_of(self.tmp, "contrast")
        self.assertEqual(default.returncode, 2)
        self.assertIn("MISSING", default.stdout)
        self.assertIn("widget prints hello", default.stdout)
        self.assertIn('"rows":', default.stdout)

        brief = run_of(self.tmp, "contrast", "--brief")
        self.assertEqual(brief.returncode, 2)
        self.assertIn("Intent vs Delivered", brief.stdout)
        self.assertIn("gate        CLOSE BLOCKED", brief.stdout)
        self.assertIn("blocking    TOKEN-001", brief.stdout)
        self.assertIn("coverage:", brief.stdout)
        self.assertIn("next:", brief.stdout)
        self.assertIn("error       ", brief.stdout)
        self.assertNotIn("widget prints hello", brief.stdout)
        self.assertNotIn('"rows":', brief.stdout)
        self.assertLess(len(brief.stdout), len(default.stdout))

        both = run_of(self.tmp, "contrast", "--brief", "--diff")
        self.assertNotEqual(both.returncode, 0)
        self.assertIn("pass only one of --diff / --brief", both.stderr)

    def test_contrast_brief_skip_and_resolved_branches(self) -> None:
        skip = of.ContrastReport.document(self.tmp, of.load_order(self.tmp))
        self.assertEqual(skip["gate"], "CLOSE_SKIP")
        skip_brief = of.ContrastReport.brief(skip)
        self.assertIn("gate        CLOSE SKIP", skip_brief)
        self.assertIn("coverage:", skip_brief)
        self.assertIn(of.ContrastReport.SKIP_LINE, skip_brief)
        self.assertNotIn("rows", skip_brief.lower())

        resolved = {
            **skip,
            "gate": "RESOLVED",
            "verdict": "RESOLVED",
            "ok": True,
            "next": of.ContrastReport.NEXT_RESOLVED,
            "rows": [{"id": "R-001", "verdict": "VERIFIED_CONTRACT", "blocking": False, "text": "row text"}],
        }
        resolved_brief = of.ContrastReport.brief(resolved)
        self.assertIn("gate        RESOLVED", resolved_brief)
        self.assertIn("blocking    none", resolved_brief)
        self.assertIn(of.ContrastReport.NEXT_RESOLVED, resolved_brief)
        self.assertNotIn("row text", resolved_brief)

    def test_resume_brief_next_only_default_and_json_unchanged(self) -> None:
        default = self.ok("resume")
        self.assertIn("id            ", default.stdout)
        self.assertIn("mission       token diet", default.stdout)
        self.assertIn("in_flight     ", default.stdout)
        self.assertIn("next\n", default.stdout)

        brief = self.ok("resume", "--brief")
        self.assertTrue(brief.stdout.startswith("next\n"), brief.stdout)
        self.assertIn("reason      ", brief.stdout)
        self.assertIn("digest      ", brief.stdout)
        self.assertNotIn("id            ", brief.stdout)
        self.assertNotIn("mission", brief.stdout)
        self.assertNotIn("in_flight", brief.stdout)
        self.assertNotIn("audit", brief.stdout)
        self.assertLess(len(brief.stdout), len(default.stdout))

        as_json = self.ok("resume", "--json")
        doc = json.loads(as_json.stdout)
        self.assertEqual(doc.get("v"), 1)
        self.assertTrue(doc.get("ok"))
        self.assertIn("action", doc)
        self.assertIn("targets", doc)


if __name__ == "__main__":
    unittest.main()
