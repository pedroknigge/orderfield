#!/usr/bin/env python3
"""Stamp the current release version on every public surface.

One command replaces the manual edit of VERSION, both skill frontmatters,
README, the architecture/claims/feature docs, roadmap, invariants, and
install.sh. Historical sections stay untouched: patterns anchor the current
line, not every occurrence of an old version.

Usage:
    python3 scripts/set_version.py 0.9.21
    python3 scripts/set_version.py --check
    python3 scripts/set_version.py --dry-run 0.9.21
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Rule:
    path: str
    pattern: re.Pattern[str]
    label: str
    all_matches: bool = False
    optional: bool = False


RULES: tuple[Rule, ...] = (
    Rule(
        "VERSION",
        re.compile(r"(?s)\A(?P<v>.*?)(\n?)\Z"),
        "VERSION",
        True,
    ),
    Rule(
        "SKILL.md",
        re.compile(r'(?m)^(\s*version:\s*")(?P<v>[^"]+)(")'),
        "SKILL.md frontmatter version",
    ),
    Rule(
        "SKILL.md",
        re.compile(r'(?m)^(description:\s*"v)(?P<v>\d+\.\d+\.\d+)(\.)'),
        "SKILL.md description leading version",
    ),
    Rule(
        "of/SKILL.md",
        re.compile(r'(?m)^(\s*version:\s*")(?P<v>[^"]+)(")'),
        "of/SKILL.md frontmatter version",
    ),
    Rule(
        "of/SKILL.md",
        re.compile(r'(?m)^(description:\s*"v)(?P<v>\d+\.\d+\.\d+)(\.)'),
        "of/SKILL.md description leading version",
    ),
    Rule(
        ".claude-plugin/plugin.json",
        re.compile(r'("version": ")(?P<v>[^"]+)(")'),
        "Claude Code plugin version",
    ),
    Rule(
        "README.md",
        re.compile(r"(<strong>v)(?P<v>\d+\.\d+\.\d+)(</strong>)"),
        "README strong version",
    ),
    Rule(
        "README.md",
        re.compile(r"(skill-)(?P<v>\d+\.\d+\.\d+)(-)"),
        "README badge version",
    ),
    Rule(
        "README.md",
        re.compile(r"(tag-pinned \*\*v)(?P<v>\d+\.\d+\.\d+)(\*\*)"),
        "README trusted path version",
    ),
    Rule(
        "README.md",
        re.compile(r"(ORDERFIELD_REF=v)(?P<v>\d+\.\d+\.\d+)( )"),
        "README install pin",
        True,
    ),
    Rule(
        "docs/architecture.md",
        re.compile(r"(Version:\*\* `)(?P<v>[^`]+)(`)"),
        "architecture version",
    ),
    Rule(
        "docs/audit/claims-matrix.md",
        re.compile(r"(Code rev:\*\* VERSION `)(?P<v>[^`]+)(`)"),
        "claims matrix code revision",
    ),
    Rule(
        "docs/features/kernel/README.md",
        re.compile(r"(current in `)(?P<v>[^`]+)(`)"),
        "kernel feature current version",
    ),
    Rule(
        "docs/features/kernel/README.md",
        re.compile(r"(grew from 0\.3\.2 through )(?P<v>\d+\.\d+\.\d+)"),
        "kernel feature growth line",
    ),
    Rule(
        "docs/features/adapters/README.md",
        re.compile(r"(current in `)(?P<v>[^`]+)(`)"),
        "adapters feature current version",
    ),
    Rule(
        "docs/roadmap.md",
        re.compile(r"(The current line is )(?P<v>\d+\.\d+\.\d+)"),
        "roadmap current line",
    ),
    Rule(
        "docs/roadmap.md",
        re.compile(r"(Current release line:\*\* `)(?P<v>[^`]+)(`)"),
        "roadmap release line",
    ),
    Rule(
        "docs/external-brief.md",
        re.compile(r"(\*\*Status:\*\* Current line `)(?P<v>\d+\.\d+\.\d+)(`)"),
        "external brief current line",
        optional=True,
    ),
    Rule(
        "install.sh",
        re.compile(r'(DEFAULT_VERSION=")(?P<v>[^"]+)(")'),
        "install.sh DEFAULT_VERSION",
    ),
)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"set_version: cannot read {path}: {exc}") from None


def _render(match: re.Match[str], version: str) -> str:
    start, end = match.span("v")
    base = match.group(0)
    return base[: start - match.start()] + version + base[end - match.start() :]


def _rule_matches(rule: Rule, root: Path, version: str) -> list[re.Match[str]]:
    path = root / rule.path
    if rule.optional and not path.is_file():
        return []
    text = _read(path)
    matches = list(rule.pattern.finditer(text))
    if not matches:
        raise SystemExit(
            f"set_version: {rule.path}: no match for {rule.label}"
        )
    wrong = [m.group("v") for m in matches if m.group("v") != version]
    if wrong:
        raise SystemExit(
            f"set_version: {rule.path}: {rule.label} is {wrong[0]!r}, "
            f"not {version!r}"
        )
    return matches


def check(root: Path, version: str) -> None:
    for rule in RULES:
        _rule_matches(rule, root, version)
    changelog = _read(root / "CHANGELOG.md")
    if not re.search(rf"(?m)^## {re.escape(version)}\b", changelog):
        raise SystemExit(
            f"set_version: CHANGELOG.md has no '## {version}' heading; "
            "add the release section first"
        )


def stamp(root: Path, version: str, *, dry_run: bool = False) -> list[str]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"set_version: wanted X.Y.Z, got {version!r}")
    if not _changelog_has(root, version):
        raise SystemExit(
            f"set_version: CHANGELOG.md has no '## {version}' heading; "
            "add the release section first"
        )
    changed: list[str] = []
    for rule in RULES:
        path = root / rule.path
        if rule.optional and not path.is_file():
            continue
        text = _read(path)
        matches = list(rule.pattern.finditer(text))
        if not matches:
            raise SystemExit(
                f"set_version: {rule.path}: no match for {rule.label}"
            )
        new_text = rule.pattern.sub(
            lambda match: _render(match, version), text, count=0
        )
        if new_text != text:
            changed.append(rule.path)
            if not dry_run:
                path.write_text(new_text, encoding="utf-8")
    if not dry_run:
        check(root, version)
    return changed


def _changelog_has(root: Path, version: str) -> bool:
    try:
        text = _read(root / "CHANGELOG.md")
    except SystemExit:
        return False
    return bool(re.search(rf"(?m)^## {re.escape(version)}\b", text))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stamp the release version")
    parser.add_argument("version", nargs="?", help="X.Y.Z (default: VERSION)")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--root", default=str(Path(__file__).resolve().parents[1])
    )
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    version = args.version or _read(root / "VERSION").strip()
    if args.check:
        check(root, version)
        print(f"set_version: OK {version}")
        return 0
    changed = stamp(root, version, dry_run=args.dry_run)
    prefix = "would change" if args.dry_run else "stamped"
    print(f"set_version: {prefix} {len(changed)} file(s) at {version}")
    for rel in changed:
        print(f"  {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
