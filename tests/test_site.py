#!/usr/bin/env python3
"""site/ is a static page: its version, links and local files must be true."""
from __future__ import annotations

import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
REPO = "https://github.com/pedroknigge/orderfield"
CANONICAL = "https://pedroknigge.github.io/orderfield/"
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from direct.harness import HARNESS  # noqa: E402

REQUIRED_META = {
    "description": None,
    "robots": "index, follow, max-image-preview:large",
    "og:type": "website",
    "og:site_name": "Orderfield",
    "og:locale": "en_US",
    "og:url": CANONICAL,
    "og:image": f"{CANONICAL}assets/og.png",
    "og:image:width": "1200",
    "og:image:height": "630",
    "og:image:alt": None,
    "twitter:card": "summary_large_image",
    "twitter:image": f"{CANONICAL}assets/og.png",
    "twitter:image:alt": None,
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.links: list[str] = []
        self.images: list[dict[str, str]] = []
        self.headings: list[tuple[str, str]] = []
        self.metas: dict[str, str] = {}
        self.links_rel: list[dict[str, str]] = []
        self.json_ld: list[str] = []
        self.faq: list[tuple[str, str]] = []
        self.tags: set[str] = set()
        self.scripts: list[dict[str, str]] = []
        self._capture: str | None = None
        self._buf: list[str] = []
        self._in_json = False
        self._json_buf: list[str] = []
        self._in_faq = False
        self._faq_q: list[str] = []
        self._faq_a: list[str] = []
        self._in_summary = False
        self._in_faq_p = False
        self._heading: str | None = None
        self._heading_buf: list[str] = []
        self.html_lang = ""
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = {key: (value or "") for key, value in attrs}
        self.tags.add(tag)
        if tag == "html":
            self.html_lang = data.get("lang", "")
        if tag == "title":
            self._in_title = True
            self._buf = []
        if "id" in data:
            self.ids.append(data["id"])
        for key in ("href", "src"):
            if key in data:
                self.links.append(data[key])
        if tag == "img":
            self.images.append(data)
        if tag in {"h1", "h2", "h3"}:
            self._heading = tag
            self._heading_buf = []
        if tag == "meta":
            key = data.get("name") or data.get("property")
            if key:
                self.metas[key] = data.get("content", "")
        if tag == "link":
            self.links_rel.append(data)
        if tag == "script":
            self.scripts.append(data)
            if data.get("type") == "application/ld+json":
                self._in_json = True
                self._json_buf = []
        if tag == "details" and "faq__item" in data.get("class", ""):
            self._in_faq = True
            self._faq_q = []
            self._faq_a = []
        if self._in_faq and tag == "summary":
            self._in_summary = True
        if self._in_faq and tag == "p":
            self._in_faq_p = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._in_title:
            self.title = _norm("".join(self._buf))
            self._in_title = False
        if tag in {"h1", "h2", "h3"} and self._heading == tag:
            self.headings.append((tag, _norm("".join(self._heading_buf))))
            self._heading = None
        if tag == "script" and self._in_json:
            self.json_ld.append("".join(self._json_buf))
            self._in_json = False
        if tag == "summary":
            self._in_summary = False
        if tag == "p":
            self._in_faq_p = False
        if tag == "details" and self._in_faq:
            self.faq.append((_norm("".join(self._faq_q)), _norm("".join(self._faq_a))))
            self._in_faq = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._buf.append(data)
        if self._heading:
            self._heading_buf.append(data)
        if self._in_json:
            self._json_buf.append(data)
        if self._in_summary:
            self._faq_q.append(data)
        if self._in_faq_p:
            self._faq_a.append(data)


class Site(unittest.TestCase):
    def setUp(self) -> None:
        self.version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.html = (SITE / "index.html").read_text(encoding="utf-8")
        self.llms = (SITE / "llms.txt").read_text(encoding="utf-8")
        self.llms_full = (SITE / "llms-full.txt").read_text(encoding="utf-8")
        self.page = Page()
        self.page.feed(self.html)

    def test_version_is_the_release_version(self) -> None:
        for name, text in (
            ("index.html", self.html),
            ("llms.txt", self.llms),
            ("llms-full.txt", self.llms_full),
        ):
            named = set(re.findall(r"\b\d+\.\d+\.\d+\b", text))
            self.assertEqual(named, {self.version}, f"update the version in site/{name}")
        self.assertIn(f'"softwareVersion": "{self.version}"', self.html)

    def test_links_and_ids_resolve(self) -> None:
        self.assertEqual(len(self.page.ids), len(set(self.page.ids)), "duplicate id")
        links = (
            self.page.links
            + re.findall(r"\]\((\S+?)\)", self.llms)
            + re.findall(r"\]\((\S+?)\)", self.llms_full)
        )
        for link in links:
            if link.startswith("#"):
                self.assertIn(link[1:], self.page.ids, link)
            elif link.startswith(f"{REPO}/blob/main/"):
                self.assertTrue((ROOT / link.split("/blob/main/")[1]).is_file(), link)
            elif not link.startswith("https://"):
                self.assertFalse(link.startswith("/"), f"root-relative path: {link}")
                target = link.split("#", 1)[0]
                if target:
                    self.assertTrue((SITE / target).is_file(), link)
                fragment = link.split("#", 1)[1] if "#" in link else ""
                if fragment and (not target or target in {"", "index.html"}):
                    self.assertIn(fragment, self.page.ids, link)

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
            ("llms-full.txt", self.llms_full),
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
        self.assertIn(prompt, self.llms_full)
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

    def test_head_metadata_and_landmarks(self) -> None:
        self.assertEqual(self.page.html_lang, "en")
        self.assertIn('charset="utf-8"', self.html)
        self.assertIn('name="viewport"', self.html)
        self.assertIn("Multi-agent orchestration with proof of completion", self.page.title)
        desc = self.page.metas.get("description", "")
        self.assertGreaterEqual(len(desc), 120)
        self.assertLessEqual(len(desc), 160)
        for key, expected in REQUIRED_META.items():
            self.assertIn(key, self.page.metas, key)
            if expected is not None:
                self.assertEqual(self.page.metas[key], expected, key)
            else:
                self.assertTrue(self.page.metas[key], key)
        canon = [item for item in self.page.links_rel if item.get("rel") == "canonical"]
        self.assertEqual(canon[0].get("href"), CANONICAL)
        icon = [item for item in self.page.links_rel if item.get("rel") == "icon"]
        self.assertEqual(icon[0].get("href"), "assets/favicon.svg")
        llms = [item for item in self.page.links_rel if item.get("href") == "llms.txt"]
        self.assertTrue(llms)
        sitemap = [item for item in self.page.links_rel if item.get("rel") == "sitemap"]
        self.assertEqual(sitemap[0].get("href"), f"{CANONICAL}sitemap.xml")
        self.assertEqual(sum(1 for tag, _ in self.page.headings if tag == "h1"), 1)
        self.assertIn("Think bigger than one chat.", self.page.headings[0][1])
        ranks = [{"h1": 1, "h2": 2, "h3": 3}[tag] for tag, _ in self.page.headings]
        for prev, cur in zip(ranks, ranks[1:]):
            self.assertLessEqual(cur, prev + 1, self.page.headings)
        for landmark in ("header", "nav", "main", "footer"):
            self.assertIn(landmark, self.page.tags)
        self.assertIn('href="#main"', self.html)
        self.assertIn('class="skip"', self.html)
        for image in self.page.images:
            self.assertTrue(image.get("alt"), image)
            self.assertTrue(image.get("width"), image)
            self.assertTrue(image.get("height"), image)
        for script in self.page.scripts:
            if script.get("src"):
                self.assertIn("defer", script)
        html_css_js = sum(
            (SITE / name).stat().st_size
            for name in ("index.html", "assets/styles.css", "assets/main.js")
        )
        self.assertLess(html_css_js, 300_000)

    def test_json_ld_matches_visible_faq(self) -> None:
        self.assertEqual(len(self.page.json_ld), 1)
        data = json.loads(self.page.json_ld[0])
        graph = data["@graph"]
        types = []
        faq = None
        software = None
        for node in graph:
            kind = node.get("@type")
            types.extend(kind if isinstance(kind, list) else [kind])
            if kind == "FAQPage" or (isinstance(kind, list) and "FAQPage" in kind):
                faq = node
            if kind == ["SoftwareApplication", "SoftwareSourceCode"] or (
                isinstance(kind, list) and "SoftwareApplication" in kind and "SoftwareSourceCode" in kind
            ):
                software = node
        self.assertIn("WebSite", types)
        self.assertIn("WebPage", types)
        self.assertIn("FAQPage", types)
        self.assertIsNotNone(software)
        self.assertEqual(software["softwareVersion"], self.version)
        self.assertEqual(software["operatingSystem"], "macOS, Linux, Windows")
        self.assertIsNotNone(faq)
        structured = [
            (_norm(item["name"]), _norm(item["acceptedAnswer"]["text"]))
            for item in faq["mainEntity"]
        ]
        self.assertEqual(structured, self.page.faq)
        self.assertGreaterEqual(len(self.page.faq), 11)
        questions = [q for q, _ in self.page.faq]
        for needed in (
            "What do I type?",
            "What happens when the chat is compacted?",
            "Which systems does it need?",
            "When should I not use it?",
        ):
            self.assertIn(needed, questions)

    def test_crawl_files_and_llms(self) -> None:
        sitemap = ET.parse(SITE / "sitemap.xml")
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [node.text for node in sitemap.findall("sm:url/sm:loc", ns)]
        self.assertEqual(locs, [CANONICAL])
        lastmods = [node.text for node in sitemap.findall("sm:url/sm:lastmod", ns)]
        self.assertTrue(all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", item or "") for item in lastmods))
        self.assertTrue((SITE / "index.html").is_file())
        robots = (SITE / "robots.txt").read_text(encoding="utf-8")
        self.assertIn(f"Sitemap: {CANONICAL}sitemap.xml", robots)
        self.assertNotRegex(robots, r"(?im)^Disallow:\s*/\s*$")
        self.assertIn("User-agent: *", robots)
        self.assertIn("Allow: /", robots)
        for agent in (
            "OAI-SearchBot",
            "ChatGPT-User",
            "PerplexityBot",
            "Claude-SearchBot",
            "ClaudeBot",
            "GPTBot",
            "Google-Extended",
        ):
            self.assertIn(f"User-agent: {agent}", robots)
        self.assertTrue(self.llms.startswith("# Orderfield\n"))
        self.assertRegex(self.llms, r"(?m)^# Orderfield\n\n> ")
        self.assertTrue((SITE / "llms-full.txt").is_file())
        self.assertIn("https://pedroknigge.github.io/orderfield/llms-full.txt", self.llms)
        self.assertIn(self.version, self.llms)
        self.assertIn(self.version, self.llms_full)
        llms_plain = self.llms.replace("`", "")
        full_plain = self.llms_full.replace("`", "")
        for question, answer in self.page.faq:
            self.assertIn(question, llms_plain)
            self.assertIn(question, full_plain)
            self.assertIn(answer, llms_plain)
            self.assertIn(answer, full_plain)

    def test_og_image_is_1200_by_630_png(self) -> None:
        data = (SITE / "assets" / "og.png").read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        self.assertEqual((width, height), (1200, 630))

    def test_page_shows_install_definition_and_date(self) -> None:
        self.assertIn("Orderfield is an Agent Skill and a Python CLI", self.html)
        self.assertIn(
            "curl -fsSL https://github.com/pedroknigge/orderfield/releases/latest/download/install.sh | bash -s -- --global --from-release",
            self.html.split('id="top"', 1)[1].split('id="why"', 1)[0],
        )
        self.assertIn("https://github.com/pedroknigge/orderfield", self.html.split('id="top"', 1)[1].split('id="why"', 1)[0])
        self.assertIn('datetime="2027-01-02"', self.html)
        self.assertIn("2027-01-02", self.llms)
        self.assertIn("2027-01-02", (SITE / "sitemap.xml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
