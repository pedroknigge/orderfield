#!/usr/bin/env python3
"""TOKEN-002/TOKEN-003: compact leader card, read diet, Grok cut + polling rules."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from skill_artifact_prove import APPENDIX_FALLBACK_PAGES, SkillArtifactProve  # noqa: E402
from skill_surface import SkillSurface  # noqa: E402

VERBS = ("resume", "spawn", "collect", "pack")


class LeaderCard(unittest.TestCase):
    def copy_surface(self, tmp: Path) -> None:
        for rel in (
            SkillSurface.CORE,
            SkillSurface.ALIAS,
            SkillSurface.CHILD,
            SkillSurface.HALF_LIFE,
            *SkillSurface.appendix_pages(ROOT),
        ):
            dest = tmp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, dest)

    def test_card_size_and_link_on_skill_surface(self) -> None:
        card = ROOT / SkillSurface.CARD
        self.assertTrue(card.is_file(), SkillSurface.CARD)
        size = card.stat().st_size
        self.assertLessEqual(size, SkillSurface.CARD_MAX_BYTES)
        self.assertLessEqual(size, 2048)
        core = SkillSurface.core(ROOT)
        self.assertIn("references/leader-card.md", core)
        index = SkillSurface.text(ROOT, SkillSurface.APPENDIX)
        self.assertIn("leader-card.md", index)
        self.assertIn("one verb file", index)
        self.assertIn(SkillSurface.CARD, SkillSurface.APPENDIX_PAGES)
        self.assertEqual(tuple(SkillSurface.APPENDIX_PAGES), APPENDIX_FALLBACK_PAGES)
        self.assertEqual(
            tuple(SkillSurface.APPENDIX_PAGES), SkillArtifactProve._appendix_pages()
        )
        self.assertEqual(SkillSurface.errors(ROOT), [])
        self.assertLess(SkillSurface.core_bytes(ROOT), SkillSurface.CORE_TARGET_BYTES)
        body = card.read_text(encoding="utf-8")
        for needle in ("of resume", "--brief", "--quiet", "ORDER.json/REQUIREMENTS.json"):
            self.assertIn(needle, body)

    def test_oversized_or_unlinked_card_fails_the_surface_gate(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-leader-card-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.copy_surface(tmp)
        card = tmp / SkillSurface.CARD
        card.write_text("x" * (SkillSurface.CARD_MAX_BYTES + 1), encoding="utf-8")
        errors = SkillSurface.errors(tmp)
        self.assertTrue(any("compact leader card" in item for item in errors), errors)

        tmp2 = Path(tempfile.mkdtemp(prefix="of-leader-card-link-"))
        self.addCleanup(shutil.rmtree, tmp2, True)
        self.copy_surface(tmp2)
        skill = tmp2 / SkillSurface.CORE
        skill.write_text(
            skill.read_text(encoding="utf-8").replace("references/leader-card.md", "references/card.md"),
            encoding="utf-8",
        )
        errors = SkillSurface.errors(tmp2)
        self.assertTrue(
            any("missing 'references/leader-card.md'" in item for item in errors), errors
        )

    def test_half_life_bound_includes_the_card(self) -> None:
        fixture = SkillSurface.text(ROOT, SkillSurface.HALF_LIFE)
        self.assertEqual(
            SkillSurface.labeled_int(fixture, "bound_bytes"),
            SkillSurface.appendix_bytes(ROOT),
        )
        self.assertIsNone(SkillSurface.growth_warning(ROOT))
        appendix = SkillSurface.appendix(ROOT)
        self.assertIn("Leader card", appendix)
        self.assertIn("Leader card", SkillArtifactProve.appendix_text(ROOT))

    def test_docs_teach_card_one_verb_brief_quiet_and_no_raw_reread(self) -> None:
        ctx = (ROOT / "docs" / "context-control.md").read_text(encoding="utf-8")
        self.assertIn("leader-card.md", ctx)
        self.assertIn("one verb file", ctx)
        self.assertIn("--brief", ctx)
        self.assertIn("--quiet", ctx)
        self.assertIn("ORDER.json/REQUIREMENTS.json", ctx)
        self.assertIn("never re-read raw", ctx.casefold())
        for verb in VERBS:
            text = SkillSurface.verb_text(ROOT, verb)
            with self.subTest(verb=verb):
                self.assertIn("leader-card.md", text)
                self.assertIn("--brief", text)
                self.assertIn("--quiet", text)
                self.assertIn("ORDER.json/REQUIREMENTS.json", text)

    def test_grok_cut_recipe_and_polling_rules_documented(self) -> None:
        doc = (ROOT / "docs" / "harness-budget-handoff.md").read_text(encoding="utf-8")
        folded = " ".join(doc.casefold().split())
        for needle in (
            "usage.json",
            "grok-session-tally",
            "150_000",
            "10_000_000",
            "compactions",
            "context >= 150k",
            "of handoff",
            "of resume",
            "one bounded wait",
            "90 s timeouts",
            "notify_on_output",
            "batch read-only calls",
        ):
            self.assertIn(needle, folded, needle)
        self.assertIn("2 compactions", folded)
        for verb in ("resume", "spawn"):
            text = " ".join(SkillSurface.verb_text(ROOT, verb).casefold().split())
            with self.subTest(verb=verb):
                self.assertIn("one bounded wait", text)
                self.assertIn("90 s timeouts", text)
                self.assertIn("notify_on_output", text)
                self.assertIn("batch independent read-only calls", text)
                self.assertIn("of handoff", text)
                self.assertIn("of resume", text)


if __name__ == "__main__":
    unittest.main()
