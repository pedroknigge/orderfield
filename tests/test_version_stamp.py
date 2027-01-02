"""The release stamp updates current surfaces and never historical lines."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import set_version  # noqa: E402


class VersionStamp(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="of-version-stamp-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        files = {
            "VERSION": "0.1.0\n",
            "SKILL.md": (
                '---\nname: orderfield\ndescription: "v0.1.0. Use when."\n'
                'metadata:\n  version: "0.1.0"\n---\n'
            ),
            "of/SKILL.md": (
                '---\nname: of\ndescription: "v0.1.0. Alias."\n'
                "metadata:\n  version: \"0.1.0\"\n---\n"
            ),
            ".claude-plugin/plugin.json": '{"version": "0.1.0"}\n',
            "README.md": (
                "<strong>v0.1.0</strong> skill-0.1.0- badge\n"
                "release_tag=v0.1.0\n"
            ),
            "docs/architecture.md": "**Version:** `0.1.0`\n",
            "docs/roadmap.md": (
                "The current line is 0.1.0.\n"
                "Shipped lines before 0.1.0 stay archived.\n"
            ),
            "site/index.html": "Orderfield 0.1.0 is out /v0.1.0/ width 1.0\n",
            "site/llms.txt": "Version: 0.1.0. License\n",
            "site/llms-full.txt": "Version: 0.1.0. License\n",
            "install.sh": 'DEFAULT_VERSION="0.1.0"\n',
            "install.py": 'DEFAULT_VERSION = "0.1.0"\n',
            "CHANGELOG.md": (
                "# Changelog\n\n## 0.1.1\n\n- new cut\n\n"
                "## 0.1.0\n\n- old cut\n"
            ),
        }
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_stamp_updates_current_surfaces_and_keeps_history(self) -> None:
        changed = set_version.stamp(self.root, "0.1.1")
        self.assertIn("VERSION", changed)
        self.assertIn("SKILL.md", changed)
        self.assertIn("docs/roadmap.md", changed)
        set_version.check(self.root, "0.1.1")
        self.assertEqual((self.root / "VERSION").read_text(), "0.1.1\n")
        roadmap = (self.root / "docs" / "roadmap.md").read_text()
        self.assertIn("The current line is 0.1.1.", roadmap)
        self.assertEqual((self.root / "site/index.html").read_text(), "Orderfield 0.1.1 is out /v0.1.1/ width 1.0\n")
        self.assertIn("Shipped lines before 0.1.0 stay archived.", roadmap)
        changelog = (self.root / "CHANGELOG.md").read_text()
        self.assertIn("## 0.1.1", changelog)
        self.assertIn("## 0.1.0", changelog)

    def test_stamp_is_idempotent(self) -> None:
        set_version.stamp(self.root, "0.1.1")
        self.assertEqual(set_version.stamp(self.root, "0.1.1"), [])

    def test_check_rejects_a_mixed_tree(self) -> None:
        (self.root / "VERSION").write_text("0.1.1\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            set_version.check(self.root, "0.1.0")

    def test_stamp_needs_the_changelog_heading(self) -> None:
        with self.assertRaises(SystemExit):
            set_version.stamp(self.root, "0.1.2")


if __name__ == "__main__":
    unittest.main()
