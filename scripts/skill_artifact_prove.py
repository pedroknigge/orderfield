#!/usr/bin/env python3
"""Refuse FACTIBLE / CUMPLE when the published schedule overlaps.

Blind-test debt: D prose said CUMPLE while RESULT B double-booked a bed.
This is a rerunnable check on artifact bytes — not `of prove`, not memory.

Stdlib only. No new CLI verb. No hospital solver.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
# Installed dests copy this oracle without scripts/skill_surface.py. Keep the
# canonical order in sync with SkillSurface.APPENDIX_PAGES; import lazily.
APPENDIX_FALLBACK_PAGES = (
    "references/skill-appendix.md",
    "references/leader-card.md",
    "references/verbs/close.md",
    "references/verbs/pack.md",
    "references/verbs/spawn.md",
    "references/verbs/resume.md",
    "references/verbs/collect.md",
    "references/verbs/reference.md",
)

FIXTURE = Path("evals/fixtures/skill-artifact-prove-bed-overlap.md")

ROW_RE = re.compile(
    r"^\|\s*([A-Za-z0-9_.-]+)\s*\|\s*([A-Za-z0-9_.-]+)\s*\|\s*"
    r"(\d{1,2}:\d{2})\s*\|\s*(\d{1,2}:\d{2})"
)
WINDOW_RE = re.compile(
    r"required_window:\s*(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})",
    re.I,
)
TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
HEADER_IDS = frozenset({"id", "case", "row"})


def _minutes(stamp: str) -> int:
    match = TIME_RE.match(stamp.strip())
    if not match:
        raise ValueError(f"bad time {stamp!r}")
    return int(match.group(1)) * 60 + int(match.group(2))


class SkillArtifactProve:
    """Published-artifact duty. Collect/close fail-closed hook.

    Named residual field is ``published_artifact: <relpath>`` in
    ``residual.evidence``. FACTIBLE/CUMPLE without product bytes dies.
    Not ``of prove``. Static methods only.
    """

    FIXTURE = FIXTURE
    KIND = "published_artifact_missing"
    SCRATCH_PREFIX = ".orderfield/work/scratch/"
    PUBLISHED_RE = re.compile(r"(?im)^published_artifact:\s*(\S.*)$")
    TEACH_CORE = (
        "published_artifact",
        "not `of prove`",
    )
    TEACH_APPENDIX = TEACH_CORE + ("collect", "product bytes")
    APPENDIX = "references/skill-appendix.md"

    @staticmethod
    def _appendix_pages() -> tuple[str, ...]:
        scripts = str(Path(__file__).resolve().parent)
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        try:
            from skill_surface import SkillSurface  # noqa: PLC0415
        except ImportError:
            return APPENDIX_FALLBACK_PAGES
        return tuple(SkillSurface.APPENDIX_PAGES)

    @staticmethod
    def appendix_text(root: Path) -> str:
        """Combined split appendix surface: index plus verb files."""
        path = Path(root)
        parts = []
        for rel in SkillArtifactProve._appendix_pages():
            item = path / rel
            if item.is_file():
                parts.append(item.read_text(encoding="utf-8"))
        return "\n".join(parts)

    @staticmethod
    def parse_rows(text: str) -> list[tuple[str, str, int, int]]:
        rows: list[tuple[str, str, int, int]] = []
        for line in text.splitlines():
            match = ROW_RE.match(line.strip())
            if not match:
                continue
            case_id, bed, start, end = match.groups()
            if case_id.casefold() in HEADER_IDS or set(case_id) <= {"-"}:
                continue
            start_m, end_m = _minutes(start), _minutes(end)
            if end_m <= start_m:
                continue
            rows.append((case_id, bed, start_m, end_m))
        return rows

    @staticmethod
    def overlaps(
        rows: list[tuple[str, str, int, int]],
    ) -> list[tuple[str, str, str]]:
        hits: list[tuple[str, str, str]] = []
        for i, (left_id, left_bed, left_start, left_end) in enumerate(rows):
            for right_id, right_bed, right_start, right_end in rows[i + 1 :]:
                if left_bed != right_bed:
                    continue
                if left_start < right_end and right_start < left_end:
                    hits.append((left_id, right_id, left_bed))
        return hits

    @staticmethod
    def required_window(text: str) -> tuple[int, int] | None:
        match = WINDOW_RE.search(text)
        if not match:
            return None
        return _minutes(match.group(1)), _minutes(match.group(2))

    @staticmethod
    def occupancy_covered(claim: str, window: tuple[int, int] | None) -> bool:
        folded = claim.casefold()
        if "occupancy" not in folded:
            return False
        if window is None:
            return True
        start, end = window
        start_s = f"{start // 60:02d}:{start % 60:02d}"
        end_s = f"{end // 60:02d}:{end % 60:02d}"
        return start_s in claim and end_s in claim

    @staticmethod
    def _says_ok(claim: str) -> bool:
        folded = claim.casefold()
        factible = bool(re.search(r"(?<!in)factible", folded))
        return factible or "cumple" in folded

    @staticmethod
    def _says_fail(claim: str) -> bool:
        folded = claim.casefold()
        return "infactible" in folded or "rompe" in folded

    @staticmethod
    def claim_errors(artifact: str, claim: str | None = None) -> list[str]:
        """Refuse CUMPLE/FACTIBLE on overlap; refuse a 2-line 'no conflict' F."""
        body = artifact if claim is None else claim
        errors: list[str] = []
        hits = SkillArtifactProve.overlaps(SkillArtifactProve.parse_rows(artifact))
        if (
            hits
            and SkillArtifactProve._says_ok(body)
            and not SkillArtifactProve._says_fail(body)
        ):
            pair = ", ".join(f"{a}|{b} on {bed}" for a, b, bed in hits)
            errors.append(f"CUMPLE/FACTIBLE while published beds overlap ({pair})")
        window = SkillArtifactProve.required_window(artifact)
        if window is not None and not SkillArtifactProve.occupancy_covered(
            body, window
        ):
            errors.append("F/self-attack missing occupancy window")
        return errors

    @staticmethod
    def parse_published(evidence: str) -> str | None:
        match = SkillArtifactProve.PUBLISHED_RE.search(str(evidence or ""))
        if not match:
            return None
        rel = match.group(1).strip()
        return rel or None

    @staticmethod
    def is_scratch(rel: str) -> bool:
        return str(rel or "").replace("\\", "/").startswith(
            SkillArtifactProve.SCRATCH_PREFIX
        )

    @staticmethod
    def applies(res: Any) -> bool:
        if not isinstance(res, dict) or res.get("status") != "done":
            return False
        rem = res.get("residual") if isinstance(res.get("residual"), dict) else {}
        evidence = str(rem.get("evidence") or "")
        if SkillArtifactProve.parse_published(evidence):
            return True
        return SkillArtifactProve._says_ok(evidence) and not SkillArtifactProve._says_fail(
            evidence
        )

    @staticmethod
    def published_rel(res: dict[str, Any]) -> str | None:
        rem = res.get("residual") if isinstance(res.get("residual"), dict) else {}
        named = SkillArtifactProve.parse_published(str(rem.get("evidence") or ""))
        if named:
            return named
        result_ref = str(res.get("result_ref") or "").strip()
        if result_ref and not SkillArtifactProve.is_scratch(result_ref):
            return result_ref
        return None

    @staticmethod
    def errors(res: Any, root: Path) -> list[str]:
        """Collect/close fail-closed: FACTIBLE needs product bytes."""
        if not SkillArtifactProve.applies(res):
            return []
        rel = SkillArtifactProve.published_rel(res) if isinstance(res, dict) else None
        missing = "published artifact missing (FACTIBLE/CUMPLE requires product bytes)"
        if not rel:
            return [missing]
        if SkillArtifactProve.is_scratch(rel):
            return ["published artifact must be product bytes, not scratch"]
        from of.field import safe_relative_path

        try:
            path = safe_relative_path(
                root, rel, "published_artifact", must_exist=False
            )
        except SystemExit:
            return [missing]
        if not path.is_file():
            return [missing]
        text = path.read_text(encoding="utf-8")
        rem = res.get("residual") if isinstance(res.get("residual"), dict) else {}
        evidence = str(rem.get("evidence") or "")
        return SkillArtifactProve.claim_errors(text, evidence + "\n" + text)

    @staticmethod
    def teaching_errors(core: str, alias: str, appendix: str) -> list[str]:
        errors: list[str] = []
        table = core.split("## What to type next", 1)
        if len(table) < 2:
            return ["SKILL.md missing What to type next"]
        hot = table[1].split("## When to use", 1)[0]
        for needle in SkillArtifactProve.TEACH_CORE:
            if needle.casefold() not in hot.casefold() and needle not in hot:
                errors.append(f"SKILL.md table missing {needle!r}")
        if "not a second contract" not in alias.casefold():
            errors.append("of/SKILL.md missing 'not a second contract'")
        for rel, text, needles in (
            (
                SkillArtifactProve.APPENDIX + " surface",
                appendix,
                SkillArtifactProve.TEACH_APPENDIX,
            ),
        ):
            folded = text.casefold()
            for needle in needles:
                if needle.casefold() not in folded and needle not in text:
                    errors.append(f"{rel} missing {needle!r}")
        return errors


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in {"-h", "--help"}:
        print("Usage: python3 scripts/skill_artifact_prove.py <published.md>")
        return 0
    path = Path(args[0]) if args else ROOT / FIXTURE
    text = path.read_text(encoding="utf-8")
    errors = SkillArtifactProve.claim_errors(text)
    if errors:
        print("FAIL: " + "; ".join(errors), file=sys.stderr)
        return 1
    print(f"OK published artifact {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
