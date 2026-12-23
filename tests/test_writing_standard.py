#!/usr/bin/env python3
"""ASD-STE100-aligned writing standard and linter tests."""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_writing.py"
ROOT_DIR = ROOT


def _load_writing():
    spec = importlib.util.spec_from_file_location("of_check_writing", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


W = _load_writing()


class WritingStandardFiles(unittest.TestCase):
    def test_standard_scope_and_language(self) -> None:
        text = (ROOT / "docs" / "design" / "writing-standard.md").read_text(
            encoding="utf-8"
        )
        for needle in (
            "Internal docs",
            "of` human text",
            "25 words or fewer",
            "Avoid list",
            "Machine-contract exemptions",
            "Input language",
            "Spanish",
        ):
            self.assertIn(needle, text, needle)
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("docs/design/writing-standard.md", agents)
        self.assertIn("docs/glossary.md", agents)
        self.assertIn("input-language", agents.casefold())
        self.assertIn("Spanish", agents)
        self.assertIn("check_writing.py", agents)

    def test_glossary_approved_terms_and_avoid_list_match_linter(self) -> None:
        glossary = (ROOT / "docs" / "glossary.md").read_text(encoding="utf-8")
        self.assertIn("## Approved terms", glossary)
        self.assertIn("## Avoid list", glossary)
        start = glossary.index("## Avoid list")
        end = glossary.index("\n## ", start + 1)
        rows = []
        for line in glossary[start:end].splitlines():
            if not line.startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if not cells or cells[0] in ("Term", "---"):
                continue
            if set(cells[0]) <= {"-", " "}:
                continue
            rows.append(cells[0])
        self.assertEqual(set(rows), set(W.AVOID))
        standard = (
            ROOT / "docs" / "design" / "writing-standard.md"
        ).read_text(encoding="utf-8")
        block = standard[standard.index("## Avoid list") : standard.index("## Machine-contract")]
        terms = []
        for line in block.splitlines():
            if not line.startswith("|"):
                continue
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if not cells or cells[0] in ("Term", "---"):
                continue
            if set(cells[0]) <= {"-", " "}:
                continue
            terms.append(cells[0])
        self.assertEqual(set(terms), set(W.AVOID))

    def test_validate_skill_runs_linter(self) -> None:
        script = (ROOT / "scripts" / "validate-skill.sh").read_text(encoding="utf-8")
        self.assertIn('scripts/check_writing.py', script)
        self.assertIn("writing standard", script)


class WritingLinterMarkdown(unittest.TestCase):
    def test_word_limit_boundary(self) -> None:
        words = " ".join(["word"] * 25)
        self.assertEqual(W.markdown_violations("x.md", words + ".\n"), [])
        hits = W.markdown_violations("x.md", words + " word.\n")
        self.assertTrue(any(v.rule == "long-sentence" for v in hits), hits)

    def test_avoid_words_detected(self) -> None:
        for text in (
            "This is mission complete.\n",
            "This is robust.\n",
            "Do not just wait.\n",
            "Use and/or here.\n",
            "Use e.g. here.\n",
        ):
            with self.subTest(text=text):
                hits = W.markdown_violations("x.md", text)
                self.assertTrue(any(v.rule == "avoid-word" for v in hits), hits)

    def test_ignores_code_tables_urls_and_ids(self) -> None:
        text = (
            "```text\nmission complete robust just " + ("word " * 30) + "\n```\n\n"
            "| mission complete | robust |\n| --- | --- |\n\n"
            "Use `mission complete` and `robust` and https://example.com/robust.\n\n"
            "IDs: STE-001, C-150, #476, ord_d1831bec, pkt_abc, v0.13.0, "
            "scripts/of/spec.py.\n"
        )
        self.assertEqual(W.markdown_violations("x.md", text), [])

    def test_markdown_reports_line(self) -> None:
        text = "Short line.\n\nThis is mission complete.\n"
        hits = W.markdown_violations("x.md", text)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].line, 3)
        self.assertEqual(hits[0].rule, "avoid-word")


class WritingLinterPython(unittest.TestCase):
    def test_detects_human_literal_and_ignores_machine_text(self) -> None:
        words = " ".join(["word"] * 26)
        source = (
            '"""mission complete docstring """\n'
            "import re\n"
            'PATTERN = re.compile("mission complete")\n'
            'KEY = "mission_complete"\n'
            'THEATER = ("mission complete", "robust")\n'
            'MSG = "This is mission complete."\n'
            f'LONG = "{words}."\n'
        )
        hits = W.python_violations("x.py", source)
        self.assertTrue(any(v.line == 6 and v.rule == "avoid-word" for v in hits), hits)
        self.assertTrue(any(v.line == 7 and v.rule == "long-sentence" for v in hits), hits)
        self.assertFalse(any(v.line <= 5 for v in hits), hits)

    def test_fstring_human_literal(self) -> None:
        source = 'MSG = f"This is mission complete for {name}."\n'
        hits = W.python_violations("x.py", source)
        self.assertTrue(any(v.rule == "avoid-word" for v in hits), hits)

    def test_implicit_concat_checked_and_multiline_ignored(self) -> None:
        words = " ".join(["word"] * 26)
        source = f'MSG = (\n    "{words} "\n    "word."\n)\n'
        hits = W.python_violations("x.py", source)
        self.assertTrue(any(v.rule == "long-sentence" for v in hits), hits)
        multiline = f'MSG = """\n{words} word.\n"""\n'
        self.assertEqual(W.python_violations("x.py", multiline), [])


class WritingLinterRepo(unittest.TestCase):
    def test_repo_is_clean(self) -> None:
        self.assertEqual(W.scan_repo(ROOT_DIR), [])

    def test_cli_self_test(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--self-test"],
            cwd=str(ROOT_DIR),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK writing self-test", proc.stdout)

    def test_cli_repo_root_and_failure(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(ROOT_DIR)],
            cwd=str(ROOT_DIR),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK writing", proc.stdout)
        with tempfile.TemporaryDirectory(prefix="of-writing-") as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("This is mission complete.\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root)],
                cwd=str(ROOT_DIR),
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("avoid-word", proc.stdout)


if __name__ == "__main__":
    unittest.main()
