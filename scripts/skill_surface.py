#!/usr/bin/env python3
"""Skill core vs appendix surface. Hosts load SKILL.md; procedure lives next door.

Reuse: validate-skill.sh + claims honesty already treat SKILL.md / /of as the
published skill. This class names the always-loaded core, the split appendix
index plus one file per verb (each verb reads <=30KB), and the combined leader
contract so tests do not invent a second source of truth.

No new CLI verb. No new schema. Stdlib only.

Half-life (#393): ``evals/fixtures/skill-half-life.md`` is the paired fixture.
The total appendix surface (index + verb files) must match ``bound_bytes``. The
volatile section there is the subtracted appendix closer ``## It's working if``.
Putting that paragraph back, or growing the appendix without updating the
fixture, fails this gate. ``of doctor`` warns on a size mismatch when this file
sits beside the kernel. Installed dests omit this file, so the warn is
repo-local.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SkillSurface:
    """Always-loaded core + progressive-disclosure appendix. Static methods only."""

    CORE = "references/kernel-1x.md"  # the 1.x contract; SKILL.md is the short protocol
    APPENDIX = "references/skill-appendix.md"
    CARD = "references/leader-card.md"
    CARD_MAX_BYTES = 2_048
    APPENDIX_MAX_BYTES = 30_000
    VERBS_DIR = "references/verbs"
    APPENDIX_PAGES = (
        "references/skill-appendix.md",
        "references/leader-card.md",
        "references/verbs/close.md",
        "references/verbs/pack.md",
        "references/verbs/spawn.md",
        "references/verbs/resume.md",
        "references/verbs/collect.md",
        "references/verbs/reference.md",
    )
    VERB_FILES = {
        "resume": "references/verbs/resume.md",
        "pack": "references/verbs/pack.md",
        "spawn": "references/verbs/spawn.md",
        "collect": "references/verbs/collect.md",
        "close": "references/verbs/close.md",
        "reference": "references/verbs/reference.md",
    }
    VERB_ROUTES = {
        "resume": "resume",
        "status": "resume",
        "init": "resume",
        "new": "resume",
        "spec": "resume",
        "spec-diff": "resume",
        "doctor": "resume",
        "fields": "resume",
        "handoff": "resume",
        "learn": "resume",
        "gc": "resume",
        "migrate": "resume",
        "worktree": "resume",
        "checkpoint": "resume",
        "validate": "resume",
        "models": "resume",
        "eval": "resume",
        "pack": "pack",
        "spawn": "spawn",
        "pulse": "spawn",
        "progress": "spawn",
        "stop": "spawn",
        "collect": "collect",
        "integrate": "collect",
        "contrast": "collect",
        "patch": "collect",
        "phase": "collect",
        "next-wave": "collect",
        "close": "close",
        "issue": "close",
        "reference": "reference",
    }
    ALIAS = "references/kernel-1x-alias.md"
    CHILD = "CHILD.md"
    # Hosts inject SKILL.md. 0.7.65 was 62477 bytes. Cap is the cut.
    CORE_MAX_BYTES = 20_000
    # Product target: a cut, not a file hugging the cap. #287.
    # Morning cut composes seven Ready intents into the same core; 19KB
    # keeps the cut vs the 20KB hard cap and the 62KB monolith.
    CORE_TARGET_BYTES = 19_000
    DESC_MAX_CHARS = 1024
    CORE_POINTERS = (
        "references/skill-appendix.md",
        "references/leader-card.md",
        "## What to type next",
        "Load by verb",
        "Never chain pack|spawn|next-wave",
        "in_flight=0",
        "HITL only",
        "bare ok/dale",
        "plan_cover",
        "high effort on ORDER",
        "InitAskSkip",
    )
    ALIAS_POINTERS = (
        "Load the sibling",
        "not a second contract",
        "../SKILL.md",
        "references/skill-appendix.md",
        "Load by verb",
        "Do not trigger for a harness name alone",
    )
    APPENDIX_MARKERS = (
        "## Mandatory leader process",
        "## Forbidden",
        "## Roles (identities, not job titles)",
        "#### When orderfield pays vs theater",
        "#### Init ask skip",
        "#### Wave-end review scope",
        "#### Production mode",
        "**Gate A before features.**",
        "#### Multi-harness mix",
        "checklist → of contrast",
        "fresh-context review packet",
        "worker-stop",
        "worker-release",
        "orca worktree rm",
        "**Stay-on-the-run.**",
        "throughput checkpoint",
        "published artifact",
        "GOAL",
        "Files · Build · You see",
        "`act` / `consider` / `noted` / `dismissed`",
        "Mode A default",
        "Wave-end / pre-close surplus",
        "not auto-promote",
        "One mutating verb per invocation",
        "HITL only",
        "bare ok/dale",
        "learnings after close",
        "## Lab / eval",
        "of eval --strict --kernel",
        "recovery/adversarial-dual-truth",
        "recovery/multi-wave-close-checklist",
        "plan_cover orphan",
        "high effort on ORDER",
    )
    # Paired coverage for appendix growth. Not installed (evals/ stays off dest).
    HALF_LIFE = "evals/fixtures/skill-half-life.md"
    VOLATILE = "half-life"
    VOLATILE_CLOSE = "<!-- /of:volatile -->"

    @staticmethod
    def path(root: Path, rel: str) -> Path:
        return Path(root) / rel

    @staticmethod
    def text(root: Path, rel: str) -> str:
        return SkillSurface.path(root, rel).read_text(encoding="utf-8")

    @staticmethod
    def core(root: Path) -> str:
        return SkillSurface.text(root, SkillSurface.CORE)

    @staticmethod
    def appendix_pages(root: Path) -> list[str]:
        """Combined leader surface order: section headings stay adjacent to their bodies."""
        return list(SkillSurface.APPENDIX_PAGES)

    @staticmethod
    def appendix(root: Path) -> str:
        """Full on-disk leader procedure: index plus every verb file."""
        parts = []
        for rel in SkillSurface.appendix_pages(root):
            path = SkillSurface.path(root, rel)
            if path.is_file():
                parts.append(path.read_text(encoding="utf-8"))
        return "\n".join(parts)

    @staticmethod
    def appendix_bytes(root: Path) -> int:
        """Total appendix surface bytes: index plus every verb file."""
        total = 0
        for rel in SkillSurface.appendix_pages(root):
            path = SkillSurface.path(root, rel)
            if path.is_file():
                total += path.stat().st_size
        return total

    @staticmethod
    def verb_text(root: Path, verb: str) -> str:
        rel = SkillSurface.VERB_FILES.get(verb)
        if rel is None or not SkillSurface.path(root, rel).is_file():
            return ""
        return SkillSurface.text(root, rel)

    @staticmethod
    def verb_bytes(root: Path) -> dict[str, int]:
        found: dict[str, int] = {}
        for name, rel in SkillSurface.VERB_FILES.items():
            path = SkillSurface.path(root, rel)
            found[name] = path.stat().st_size if path.is_file() else 0
        return found

    @staticmethod
    def verb_load_bytes(root: Path, verb: str) -> int:
        """Bytes one verb reads: the index plus its routed verb file."""
        group = SkillSurface.VERB_ROUTES.get(verb, "reference")
        index = SkillSurface.path(root, SkillSurface.APPENDIX)
        body = SkillSurface.path(root, SkillSurface.VERB_FILES[group])
        size = 0
        if index.is_file():
            size += index.stat().st_size
        if body.is_file() and body != index:
            size += body.stat().st_size
        return size

    @staticmethod
    def verb_errors(root: Path) -> list[str]:
        path = Path(root)
        errors: list[str] = []
        index = SkillSurface.path(path, SkillSurface.APPENDIX)
        if index.is_file() and index.stat().st_size > SkillSurface.APPENDIX_MAX_BYTES:
            errors.append(
                f"{SkillSurface.APPENDIX} {index.stat().st_size} bytes > "
                f"{SkillSurface.APPENDIX_MAX_BYTES} (appendix index must stay a route)"
            )
        index_text = index.read_text(encoding="utf-8") if index.is_file() else ""
        for name, rel in SkillSurface.VERB_FILES.items():
            file = SkillSurface.path(path, rel)
            if not file.is_file():
                errors.append(f"missing {rel}")
                continue
            size = file.stat().st_size
            if size > SkillSurface.APPENDIX_MAX_BYTES:
                errors.append(
                    f"{rel} {size} bytes > {SkillSurface.APPENDIX_MAX_BYTES} "
                    f"(verb {name} read budget)"
                )
            if f"verbs/{name}.md" not in index_text:
                errors.append(
                    f"{SkillSurface.APPENDIX} missing route to verbs/{name}.md"
                )
        for verb in SkillSurface.VERB_ROUTES:
            size = SkillSurface.verb_load_bytes(path, verb)
            if size > SkillSurface.APPENDIX_MAX_BYTES:
                errors.append(
                    f"verb {verb} reads {size} bytes > "
                    f"{SkillSurface.APPENDIX_MAX_BYTES} "
                    "(index + verb file budget)"
                )
        return errors

    @staticmethod
    def alias(root: Path) -> str:
        return SkillSurface.text(root, SkillSurface.ALIAS)

    @staticmethod
    def leader(root: Path) -> str:
        """Combined contract: always-loaded core plus the on-disk appendix."""
        return SkillSurface.core(root) + "\n" + SkillSurface.appendix(root)

    @staticmethod
    def core_bytes(root: Path) -> int:
        return SkillSurface.path(root, SkillSurface.CORE).stat().st_size

    @staticmethod
    def alias_bytes(root: Path) -> int:
        return SkillSurface.path(root, SkillSurface.ALIAS).stat().st_size

    @staticmethod
    def quoted_description(text: str) -> str:
        marker = 'description: "'
        start = text.find(marker)
        if start < 0:
            return ""
        start += len(marker)
        end = text.find('"', start)
        if end < 0:
            return ""
        return text[start:end]

    @staticmethod
    def errors(root: Path) -> list[str]:
        path = Path(root)
        errors: list[str] = []
        for rel in (
            SkillSurface.CORE,
            SkillSurface.APPENDIX,
            SkillSurface.CARD,
            *SkillSurface.VERB_FILES.values(),
            SkillSurface.ALIAS,
            SkillSurface.CHILD,
        ):
            if not SkillSurface.path(path, rel).is_file():
                errors.append(f"missing {rel}")
        if errors:
            return errors
        card_size = SkillSurface.path(path, SkillSurface.CARD).stat().st_size
        if card_size > SkillSurface.CARD_MAX_BYTES:
            errors.append(
                f"{SkillSurface.CARD} {card_size} bytes > "
                f"{SkillSurface.CARD_MAX_BYTES} (compact leader card)"
            )
        size = SkillSurface.core_bytes(path)
        if size > SkillSurface.CORE_MAX_BYTES:
            errors.append(
                f"{SkillSurface.CORE} {size} bytes > {SkillSurface.CORE_MAX_BYTES} "
                "(always-loaded core tax)"
            )
        if size >= SkillSurface.CORE_TARGET_BYTES:
            errors.append(
                f"{SkillSurface.CORE} {size} bytes not ≪ "
                f"{SkillSurface.CORE_TARGET_BYTES} (core must stay a cut)"
            )
        alias_size = SkillSurface.alias_bytes(path)
        if alias_size > SkillSurface.CORE_MAX_BYTES:
            errors.append(
                f"{SkillSurface.ALIAS} {alias_size} bytes > "
                f"{SkillSurface.CORE_MAX_BYTES} (alias is a pointer, not a "
                "second contract)"
            )
        core = SkillSurface.core(path)
        for needle in SkillSurface.CORE_POINTERS:
            if needle not in core:
                errors.append(f"{SkillSurface.CORE} missing {needle!r}")
        alias = SkillSurface.alias(path)
        for needle in SkillSurface.ALIAS_POINTERS:
            if needle not in alias:
                errors.append(f"{SkillSurface.ALIAS} missing {needle!r}")
        for rel in ("SKILL.md", "of/SKILL.md"):
            text = SkillSurface.text(path, rel) if SkillSurface.path(path, rel).is_file() else ""
            desc = SkillSurface.quoted_description(text)
            if not desc:
                errors.append(f"{rel} missing quoted description")
            elif len(desc) > SkillSurface.DESC_MAX_CHARS:
                errors.append(
                    f"{rel} description {len(desc)} chars > "
                    f"{SkillSurface.DESC_MAX_CHARS}"
                )
        appendix = SkillSurface.appendix(path)
        if "leader-card.md" not in SkillSurface.text(path, SkillSurface.APPENDIX):
            errors.append(
                f"{SkillSurface.APPENDIX} missing route to {SkillSurface.CARD}"
            )
        for needle in SkillSurface.APPENDIX_MARKERS:
            if needle not in appendix:
                errors.append(f"{SkillSurface.APPENDIX} surface missing {needle!r}")
        if "not a second contract" not in appendix.casefold():
            errors.append(
                f"{SkillSurface.APPENDIX} surface missing 'not a second contract'"
            )
        if SkillSurface.APPENDIX not in alias:
            errors.append(f"{SkillSurface.ALIAS} missing appendix pointer")
        if "read the whole appendix" in alias.casefold():
            errors.append(f"{SkillSurface.ALIAS} still dumps the appendix")
        if "read the appendix before pack" in core.casefold():
            errors.append(
                f"{SkillSurface.CORE} still says read the whole appendix before pack"
            )
        errors.extend(SkillSurface.verb_errors(path))
        errors.extend(SkillSurface.half_life_errors(path))
        return errors

    @staticmethod
    def volatile_open(name: str) -> str:
        return f"<!-- of:volatile {name} -->"

    @staticmethod
    def labeled_int(text: str, key: str) -> int | None:
        prefix = key + ":"
        for line in text.splitlines():
            if not line.startswith(prefix):
                continue
            raw = line[len(prefix) :].strip()
            if raw.isdigit():
                return int(raw)
            return None
        return None

    @staticmethod
    def volatile_body(text: str, name: str | None = None) -> str | None:
        """Inner text of one volatile block. None when the mark is absent."""
        label = SkillSurface.VOLATILE if name is None else name
        open_tag = SkillSurface.volatile_open(label)
        start = text.find(open_tag)
        if start < 0:
            return None
        start += len(open_tag)
        end = text.find(SkillSurface.VOLATILE_CLOSE, start)
        if end < 0:
            return None
        return text[start:end].strip("\n")

    @staticmethod
    def marker_count(text: str) -> int:
        return sum(1 for needle in SkillSurface.APPENDIX_MARKERS if needle in text)

    @staticmethod
    def fixture_text(root: Path) -> str | None:
        path = SkillSurface.path(root, SkillSurface.HALF_LIFE)
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8")

    @staticmethod
    def growth_warning(root: Path) -> str | None:
        """Appendix surface grew, or the fixture allows growth, without a matched bound."""
        path = Path(root)
        appendix = SkillSurface.path(path, SkillSurface.APPENDIX)
        if not appendix.is_file():
            return f"missing {SkillSurface.APPENDIX}"
        size = SkillSurface.appendix_bytes(path)
        fixture = SkillSurface.fixture_text(path)
        if fixture is None:
            return f"no paired fixture {SkillSurface.HALF_LIFE}"
        bound = SkillSurface.labeled_int(fixture, "bound_bytes")
        if bound is None:
            return f"paired fixture {SkillSurface.HALF_LIFE} missing bound_bytes"
        if size > bound:
            return (
                f"{SkillSurface.APPENDIX} surface {size}B > bound {bound}B "
                f"without a fixture update ({SkillSurface.HALF_LIFE})"
            )
        if size < bound:
            return (
                f"{SkillSurface.HALF_LIFE} bound {bound}B > "
                f"{SkillSurface.APPENDIX} surface {size}B (fixture allows growth)"
            )
        return None

    @staticmethod
    def subtract_errors(root: Path) -> list[str]:
        """The recorded volatile paragraph must not hold a marker, and must stay off the appendix."""
        path = Path(root)
        if not SkillSurface.path(path, SkillSurface.APPENDIX).is_file():
            return []
        fixture = SkillSurface.fixture_text(path)
        if fixture is None:
            return []
        body = SkillSurface.volatile_body(fixture)
        if body is None:
            return [
                f"paired fixture {SkillSurface.HALF_LIFE} missing volatile "
                f"{SkillSurface.VOLATILE}"
            ]
        errors: list[str] = []
        lost = [
            needle
            for needle in SkillSurface.APPENDIX_MARKERS
            if needle in body
        ]
        if lost:
            errors.append(
                f"volatile {SkillSurface.VOLATILE} holds appendix markers {lost}"
            )
        appendix = SkillSurface.appendix(path)
        if body in appendix:
            errors.append(
                f"volatile {SkillSurface.VOLATILE} is still in "
                f"{SkillSurface.APPENDIX} surface"
            )
        bed = SkillSurface.labeled_int(fixture, "bed_markers")
        after = SkillSurface.marker_count(appendix)
        if bed is None:
            errors.append(
                f"paired fixture {SkillSurface.HALF_LIFE} missing bed_markers"
            )
        elif after < bed:
            errors.append(
                f"appendix markers {after} < fixture bed_markers {bed}"
            )
        return errors

    @staticmethod
    def half_life_errors(root: Path) -> list[str]:
        found: list[str] = []
        growth = SkillSurface.growth_warning(root)
        if growth:
            found.append(growth)
        found.extend(SkillSurface.subtract_errors(root))
        return found

    @staticmethod
    def doctor_lines(root: Path) -> tuple[list[str], bool]:
        """Advisory warn when the appendix and its fixture disagree. Not a field FAIL."""
        message = SkillSurface.growth_warning(root)
        if not message:
            return [], False
        return [f"  appendix     WARN  {message}"], True


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in {"-h", "--help"}:
        print("Usage: python3 scripts/skill_surface.py [ROOT]")
        return 0
    root = Path(args[0]) if args else ROOT
    errors = SkillSurface.errors(root)
    if errors:
        print("FAIL: " + "; ".join(errors), file=sys.stderr)
        return 1
    size = SkillSurface.core_bytes(root)
    alias_size = SkillSurface.alias_bytes(root)
    appendix_size = SkillSurface.appendix_bytes(root)
    verb_sizes = SkillSurface.verb_bytes(root)
    max_verb = max(verb_sizes.values()) if verb_sizes else 0
    print(
        f"OK skill surface core={size}B "
        f"alias={alias_size}B "
        f"appendix={appendix_size}B "
        f"verbs={len(verb_sizes)} max_verb={max_verb}B "
        f"verb_budget={SkillSurface.APPENDIX_MAX_BYTES}B "
        f"bound={appendix_size} "
        f"cap={SkillSurface.CORE_MAX_BYTES} "
        f"target={SkillSurface.CORE_TARGET_BYTES}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
