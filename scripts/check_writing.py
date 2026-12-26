#!/usr/bin/env python3
"""ASD-STE100-aligned writing linter for Orderfield internal text.

Checks normative markdown prose and single-line human string literals in the
`of` package. Ignores code, tables, URLs, and IDs. Stdlib only.
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
MAX_WORDS = 25

AVOID = (
    "mission complete",
    "all delivered",
    "ready to ship",
    "100% honest",
    "100% of claims",
    "all claims verified",
    "fully delivered",
    "production ready",
    "all features delivered",
    "100% coverage",
    "world-class",
    "best-in-class",
    "cutting-edge",
    "state-of-the-art",
    "revolutionary",
    "game-changing",
    "robust",
    "seamless",
    "powerful",
    "comprehensive",
    "effortless",
    "frictionless",
    "simply",
    "just",
    "clearly",
    "obviously",
    "easily",
    "quickly",
    "appropriately",
    "various",
    "several",
    "etc.",
    "and/or",
    "should",
    "ensure",
    "utilize",
    "leverage",
    "e.g.",
    "i.e.",
    "very",
    "really",
)

NORMATIVE_MARKDOWN = (
    "AGENTS.md",
    "SKILL.md",
    "of/SKILL.md",
    "references/kernel-1x.md",
    "CHILD.md",
    "README.md",
    "references/skill-appendix.md",
    "references/adapters.md",
    "docs/context-control.md",
    "docs/harness-budget-handoff.md",
    "docs/glossary.md",
    "docs/design/writing-standard.md",
)
NORMATIVE_GLOBS = ("references/verbs/*.md",)
PYTHON_GLOBS = ("scripts/of/**/*.py", "scripts/direct/*.py", "scripts/of.py")

_AVOID_RES = tuple(
    (
        term,
        re.compile(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", re.I),
    )
    for term in AVOID
)
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['\u2019.-][A-Za-z0-9]+)*")
_ABBR_RE = re.compile(r"(?i)\b(?:e\.g|i\.e|etc|vs|cf|fig|approx|no)\.$")
_REGEX_FUNCS = frozenset(
    {
        "compile",
        "match",
        "search",
        "fullmatch",
        "findall",
        "finditer",
        "sub",
        "subn",
        "split",
    }
)
_LIST_MARK = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_HEADING_MARK = re.compile(r"^\s{0,3}#{1,6}\s+")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")


class Violation(NamedTuple):
    path: str
    line: int
    rule: str
    message: str


def word_count(text: str) -> int:
    return len(_WORD_RE.findall(text))


def _mask_periods(text: str) -> str:
    masked = re.sub(
        r"(?i)\b(e\.g|i\.e|etc|vs|cf|fig|approx|no)\.",
        lambda m: m.group(0).replace(".", "\x00"),
        text,
    )
    masked = re.sub(r"(\d)\.(\d)", lambda m: m.group(1) + "\x00" + m.group(2), masked)
    masked = masked.replace("...", "\x00\x00\x00")
    return masked


def _sentences(text: str) -> list[tuple[int, str]]:
    """Return (start_offset, sentence) pairs on the original text."""
    masked = _mask_periods(text)
    spans: list[tuple[int, int]] = []
    start = 0
    for match in re.finditer(r"[.!?]+(?=[\"'”’)\]]*(?:\s|$))", masked):
        spans.append((start, match.end()))
        start = match.end()
    if start < len(masked):
        spans.append((start, len(masked)))
    out: list[tuple[int, str]] = []
    for begin, end in spans:
        raw = text[begin:end]
        stripped = raw.strip()
        if not stripped:
            continue
        lead = len(raw) - len(raw.lstrip())
        out.append((begin + lead, stripped))
    return out


def _strip_inline(line: str) -> str:
    line = re.sub(r"<!--.*?-->", " ", line)
    line = re.sub(r"`+[^`]*`+", " ", line)
    line = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", line)
    line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
    line = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", line)
    line = re.sub(r"https?://\S+", " ", line)
    line = re.sub(r"<[^>]+>", " ", line)
    line = re.sub(r"\b[A-Z]{2,}[A-Z0-9]*-\d+\b", " ", line)
    line = re.sub(r"\b(?:ord|pkt|ses)_[A-Za-z0-9]+\b", " ", line)
    line = re.sub(r"\bOF_[A-Z0-9_]+\b", " ", line)
    line = re.sub(r"\b[0-9a-f]{7,64}\b", " ", line)
    line = re.sub(r"#\d+\b", " ", line)
    line = re.sub(r"\bv?\d+\.\d+\.\d+(?:[-+][\w.-]+)?\b", " ", line)
    line = re.sub(r"\b[\w.-]+\.(?:py|md|json|sh|txt|yml|yaml)\b", " ", line)
    line = re.sub(
        r"\b(?:docs|scripts|tests|references|evals|schemas|of|\.orderfield)/[\w./<>*-]+",
        " ",
        line,
    )
    line = re.sub(r"--[a-z][\w-]*", " ", line)
    line = line.replace("**", "").replace("__", "")
    line = re.sub(r"(?<!\w)[*_]|[*_](?!\w)", "", line)
    line = re.sub(r"\s+", " ", line)
    return line.strip()


def _clean_block_markers(line: str) -> str:
    line = _HEADING_MARK.sub("", line)
    line = _LIST_MARK.sub("", line)
    line = re.sub(r"^\s*(?:>\s*)+", "", line)
    return line


def markdown_violations(rel: str, text: str) -> list[Violation]:
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    violations: list[Violation] = []
    block: list[tuple[int, str]] = []
    in_fence = False
    fence_char = ""

    def flush() -> None:
        if not block:
            return
        parts: list[str] = []
        starts: list[tuple[int, int]] = []
        offset = 0
        for lineno, text_line in block:
            if parts:
                offset += 1
                parts.append(" ")
            starts.append((offset, lineno))
            parts.append(text_line)
            offset += len(text_line)
        joined = "".join(parts)
        for pos, sentence in _sentences(joined):
            if not re.search(r"[A-Za-z]", sentence):
                continue
            count = word_count(sentence)
            if count > MAX_WORDS:
                lineno = _line_at(starts, pos)
                snippet = sentence if len(sentence) <= 80 else sentence[:77] + "..."
                violations.append(
                    Violation(rel, lineno, "long-sentence", f"{count} words: {snippet}")
                )
        block.clear()

    for idx in range(start, len(lines)):
        lineno = idx + 1
        raw = lines[idx]
        stripped = raw.strip()
        fence = _FENCE_RE.match(raw)
        if fence:
            flush()
            marker = fence.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker
            elif marker == fence_char:
                in_fence = False
            continue
        if in_fence:
            continue
        if stripped.startswith("|") or re.fullmatch(r"[-:| ]+", stripped or "x"):
            flush()
            continue
        if not stripped:
            flush()
            continue
        if _HEADING_MARK.match(raw):
            flush()
            block.append((lineno, _clean_block_markers(_strip_inline(raw))))
            flush()
            continue
        if _LIST_MARK.match(raw):
            flush()
        cleaned = _clean_block_markers(_strip_inline(raw))
        if cleaned:
            block.append((lineno, cleaned))
    flush()

    banned_fence = False
    banned_marker = ""
    for lineno, raw in enumerate(lines, 1):
        if lineno <= start:
            continue
        stripped = raw.strip()
        fence = _FENCE_RE.match(raw)
        if fence:
            marker = fence.group(1)
            if not banned_fence:
                banned_fence = True
                banned_marker = marker
            elif marker == banned_marker:
                banned_fence = False
            continue
        if banned_fence:
            continue
        if stripped.startswith("|") or not stripped:
            continue
        cleaned = _clean_block_markers(_strip_inline(raw))
        for term, pattern in _AVOID_RES:
            if pattern.search(cleaned):
                violations.append(
                    Violation(rel, lineno, "avoid-word", f"{term!r} in: {cleaned[:80]}")
                )
    return violations


def _line_at(starts: list[tuple[int, int]], pos: int) -> int:
    line = starts[0][1] if starts else 1
    for offset, lineno in starts:
        if offset <= pos:
            line = lineno
        else:
            break
    return line


_DATA_NAME_RE = re.compile(
    r"(?:THEATER|CUES|PLACEHOLDERS?|GENERIC|TOKENS|MARKERS|STOP_WORDS|SUFFIXES|KEYWORDS|BLOCKED)"
)


def _data_ids(tree: ast.AST) -> set[int]:
    """Word lists and match tables are code data, not human sentences."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names: list[str] = []
        for target in targets:
            if isinstance(target, ast.Name):
                names.append(target.id)
            elif isinstance(target, ast.Attribute):
                names.append(target.attr)
        if not any(_DATA_NAME_RE.search(name) for name in names):
            continue
        value = getattr(node, "value", None)
        if value is None:
            continue
        for inner in ast.walk(value):
            if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                found.add(id(inner))
    return found


def _docstring_ids(tree: ast.AST) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        if (
            node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            found.add(id(node.body[0].value))
    return found


def _regex_arg_ids(tree: ast.AST) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else (
            func.id if isinstance(func, ast.Name) else ""
        )
        if name not in _REGEX_FUNCS:
            continue
        for arg in list(node.args) + [kw.value for kw in node.keywords]:
            for inner in ast.walk(arg):
                if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                    found.add(id(inner))
    return found


def _joined_text(node: ast.JoinedStr) -> str:
    out: list[str] = []
    for value in node.values:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            out.append(value.value)
        else:
            out.append(" X ")
    return "".join(out)


def _looks_human(value: str) -> bool:
    if "\n" in value or "\r" in value:
        return False
    stripped = value.strip()
    if not stripped or " " not in stripped:
        return False
    if not re.search(r"[a-z]{2}", stripped):
        return False
    if re.fullmatch(r"[\[\{].*[\]\}]", stripped, flags=re.S):
        return False
    if stripped.startswith("(") and stripped.endswith(")") and "|" in stripped:
        return False
    return True


def _clean_python_text(value: str) -> str:
    value = re.sub(r"`[^`]*`", " ", value)
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"\b[A-Z]{2,}[A-Z0-9]*-\d+\b", " ", value)
    value = re.sub(r"\b(?:ord|pkt|ses)_[A-Za-z0-9]+\b", " ", value)
    value = re.sub(r"\b[0-9a-f]{7,64}\b", " ", value)
    value = re.sub(r"\{[^{}]*\}", " X ", value)
    value = re.sub(r"%\([^)]+\)[sdrf]|%[sdrf]", " X ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def python_violations(rel: str, source: str) -> list[Violation]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [Violation(rel, exc.lineno or 1, "parse", str(exc))]
    docs = _docstring_ids(tree)
    data = _data_ids(tree)
    regex_args = _regex_arg_ids(tree)
    violations: list[Violation] = []
    seen: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docs or id(node) in data or id(node) in regex_args:
                continue
            value = node.value
            if "\n" in value or "\r" in value:
                continue
            lineno = node.lineno
        elif isinstance(node, ast.JoinedStr):
            if id(node) in regex_args:
                continue
            if getattr(node, "end_lineno", node.lineno) != node.lineno:
                continue
            value = _joined_text(node)
            if "\n" in value or "\r" in value:
                continue
            lineno = node.lineno
        else:
            continue
        if not _looks_human(value):
            continue
        cleaned = _clean_python_text(value)
        for pos, sentence in _sentences(cleaned):
            count = word_count(sentence)
            if count > MAX_WORDS and (lineno, "long") not in seen:
                seen.add((lineno, "long"))
                snippet = sentence if len(sentence) <= 80 else sentence[:77] + "..."
                violations.append(
                    Violation(rel, lineno, "long-sentence", f"{count} words: {snippet}")
                )
        for term, pattern in _AVOID_RES:
            if pattern.search(cleaned) and (lineno, term) not in seen:
                seen.add((lineno, term))
                violations.append(
                    Violation(rel, lineno, "avoid-word", f"{term!r} in: {cleaned[:80]}")
                )
    return violations


def _markdown_files(root: Path) -> list[str]:
    files = [rel for rel in NORMATIVE_MARKDOWN if (root / rel).is_file()]
    for pattern in NORMATIVE_GLOBS:
        files.extend(
            path.relative_to(root).as_posix() for path in sorted(root.glob(pattern))
        )
    return files


def _python_files(root: Path) -> list[str]:
    found: list[str] = []
    for pattern in PYTHON_GLOBS:
        found.extend(
            path.relative_to(root).as_posix()
            for path in sorted(root.glob(pattern))
            if path.is_file() and "__pycache__" not in path.parts
        )
    return sorted(set(found))


def scan_repo(root: Path) -> list[Violation]:
    root = Path(root)
    violations: list[Violation] = []
    for rel in _markdown_files(root):
        text = (root / rel).read_text(encoding="utf-8")
        violations.extend(markdown_violations(rel, text))
    for rel in _python_files(root):
        text = (root / rel).read_text(encoding="utf-8")
        violations.extend(python_violations(rel, text))
    return violations


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def self_test() -> None:
    words = " ".join(["word"] * 25)
    _assert(word_count(words) == 25, "word_count")
    _assert(
        not markdown_violations("x.md", words + ".\n"),
        "25 words must pass",
    )
    _assert(
        any(v.rule == "long-sentence" for v in markdown_violations("x.md", words + " word.\n")),
        "26 words must fail",
    )
    _assert(
        any(v.rule == "avoid-word" for v in markdown_violations("x.md", "This is mission complete.\n")),
        "theater phrase must fail",
    )
    _assert(
        any(v.rule == "avoid-word" for v in markdown_violations("x.md", "This is just a note.\n")),
        "ambiguous word must fail",
    )
    ignored = (
        "```\nmission complete " + words + " word\n```\n\n"
        "| mission complete | just |\n| --- | --- |\n\n"
        "Use `mission complete` and https://example.com/x or STE-001 or scripts/of.py.\n"
    )
    _assert(not markdown_violations("x.md", ignored), "code, tables, URLs, IDs ignored")
    py = (
        '"""mission complete ' + words + ' word."""\n'
        'import re\n'
        'PAT = re.compile("mission complete " + "' + 'x")\n'
        'KEY = "mission_complete"\n'
        'MSG = "This is mission complete."\n'
        'LONG = "' + words + ' word."\n'
    )
    hits = python_violations("x.py", py)
    _assert(any(v.rule == "avoid-word" and v.line == 5 for v in hits), "python avoid")
    _assert(any(v.rule == "long-sentence" and v.line == 6 for v in hits), "python long")
    _assert(not any(v.line in (1, 2, 3, 4) for v in hits), "docstring/regex/key ignored")
    with tempfile.TemporaryDirectory(prefix="of-writing-selftest-") as tmp:
        root = Path(tmp)
        (root / "docs").mkdir(parents=True)
        (root / "README.md").write_text("Short sentence.\n", encoding="utf-8")
        _assert(scan_repo(root) == [], "clean repo")
        (root / "README.md").write_text(words + " word.\n", encoding="utf-8")
        _assert(len(scan_repo(root)) == 1, "scan_repo finds long sentence")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint Orderfield prose and of human text.")
    parser.add_argument("--self-test", action="store_true", help="run internal checks")
    parser.add_argument("--root", default=str(ROOT), help="repository root")
    args = parser.parse_args(argv)
    if args.self_test:
        self_test()
        print("OK writing self-test")
        return 0
    root = Path(args.root).resolve()
    violations = scan_repo(root)
    for item in violations:
        print(f"{item.path}:{item.line}: {item.rule}: {item.message}")
    if violations:
        print(f"FAIL writing: {len(violations)} violations", file=sys.stderr)
        return 1
    print(
        f"OK writing: {len(_markdown_files(root))} markdown files, "
        f"{len(_python_files(root))} python files"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
