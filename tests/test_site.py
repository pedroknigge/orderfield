#!/usr/bin/env python3
"""site/ is a static page: its version, links and local files must be true."""
from __future__ import annotations

import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
REPO = "https://github.com/pedroknigge/orderfield"
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from direct.harness import HARNESS  # noqa: E402


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for key, value in attrs:
            if key == "id":
                self.ids.append(value or "")
            elif key in ("href", "src"):
                self.links.append(value or "")


class Site(unittest.TestCase):
    def setUp(self) -> None:
        self.version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.html = (SITE / "index.html").read_text(encoding="utf-8")
        self.llms = (SITE / "llms.txt").read_text(encoding="utf-8")
        self.page = Page()
        self.page.feed(self.html)

    def test_version_is_the_release_version(self) -> None:
        for name, text in (("index.html", self.html), ("llms.txt", self.llms)):
            named = set(re.findall(r"\b\d+\.\d+\.\d+\b", text))
            self.assertEqual(named, {self.version}, f"update the version in site/{name}")
        self.assertIn(f'"softwareVersion": "{self.version}"', self.html)

    def test_links_and_ids_resolve(self) -> None:
        self.assertEqual(len(self.page.ids), len(set(self.page.ids)), "duplicate id")
        links = self.page.links + re.findall(r"\]\((\S+?)\)", self.llms)
        for link in links:
            if link.startswith("#"):
                self.assertIn(link[1:], self.page.ids, link)
            elif link.startswith(f"{REPO}/blob/main/"):
                self.assertTrue((ROOT / link.split("/blob/main/")[1]).is_file(), link)
            elif not link.startswith("https://"):
                self.assertTrue((SITE / link).is_file(), link)

    def test_the_number_of_tests_is_true(self) -> None:
        from run_tests import names
        count = len(names([]))
        self.assertIn(f'<span class="stat__value">{count}</span><span class="stat__label">tests in ', self.html, f"{count} tests")

    def test_adapter_count_matches_the_code(self) -> None:
        self.assertIn(
            f'<span class="stat__value">{len(HARNESS)}</span>'
            '<span class="stat__label">agent CLIs', self.html)

    def test_install_is_one_line_and_an_agent_prompt(self) -> None:
        one = (
            "curl -fsSL https://github.com/pedroknigge/orderfield/"
            "releases/latest/download/install.sh | bash -s -- --global --from-release"
        )
        windows = (
            "powershell -NoProfile -ExecutionPolicy Bypass -Command "
            "\"irm https://github.com/pedroknigge/orderfield/releases/latest/download/install.ps1 | iex\""
        )
        prompt = "Paste this in Claude Code, Codex, Grok, Antigravity, OpenCode, or fx"
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        publish = (ROOT / "PUBLISH.md").read_text(encoding="utf-8")
        for name, text in (
            ("index.html", self.html),
            ("llms.txt", self.llms),
            ("README.md", readme),
            ("PUBLISH.md", publish),
        ):
            self.assertIn(one, text, name)
            self.assertIn(windows, text, name)
            self.assertIn("On Windows, run:", text, name)
            self.assertIn("Install Orderfield globally.", text, name)
        self.assertIn(prompt, self.html)
        self.assertIn(prompt, readme)
        self.assertIn(prompt, self.llms)
        self.assertIn("<details class=\"install-more\">", self.html)
        self.assertIn("<details>", readme)
        start = self.html.split('id="start"', 1)[1].split('id="faq"', 1)[0]
        self.assertLess(start.find("Agent install prompt"), start.find("Install by hand"))
        self.assertLess(start.find("Install by hand"), start.find("install-more"))
        readme_install = readme.split("## Install", 1)[1].split("## Commands", 1)[0]
        self.assertLess(readme_install.find("Paste this in Claude Code"), readme_install.find("Install by hand"))
        self.assertIn("fx", prompt)
        self.assertNotIn("SHA-256 pin", readme)

    def test_install_button_switches_platforms_and_agent_prompt(self) -> None:
        self.assertNotIn("popovertarget", self.html)
        self.assertIn('"operatingSystem": "macOS, Linux, Windows"', self.html)
        for prefix in ("hero", "cta"):
            trigger = f"{prefix}-install-trigger"
            menu = f"{prefix}-install-menu"
            self.assertIn(f'id="{trigger}"', self.html)
            self.assertIn(f'commandfor="{menu}"', self.html)
            self.assertIn('command="toggle-popover"', self.html)
            self.assertIn(f'id="{menu}" class="install-menu" popover="auto"', self.html)
            self.assertIn(f'<div focusgroup="menu nomemory" aria-labelledby="{trigger}">', self.html)
            menu_block = self.html.split(f'id="{menu}"', 1)[1].split("</div>\n              </div>", 1)[0]
            for opt in ("unix", "windows", "agent"):
                self.assertIn(f'data-install-option="{opt}"', menu_block)
        for cid in ("unix-install-cmd", "windows-install-cmd", "agent-install-prompt"):
            self.assertIn(f'id="{cid}"', self.html)
        js = (SITE / "assets" / "main.js").read_text(encoding="utf-8")
        for hook in ("data-install-picker", "data-install-option", "userAgentData?.platform", "/win/i.test"):
            self.assertIn(hook, js)


if __name__ == "__main__":
    unittest.main()
