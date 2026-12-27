"""The list items of a plan file, word for word, with their lines.

An item owns the lines below it that are indented more: wrapped text and `a.` steps. A nested `-`, `*` or `1.` item is
an item of its own. A code block is no item. A heading is one if it starts with an identifier (`## REQ-002 Login`).
"""
from __future__ import annotations

import re

ITEM = re.compile(r"(?:[-*+]|\d+[.)])\s+(?=\S)")
FENCE = re.compile(r"(?:(?:[-*+]|\d+[.)])\s+)*(`{3,}|~{3,})")
NOT_ID = r"(?!\W{0,3}(?:SHA|ISO|RFC|UTF|TLS|SSL|HTTP|IPV|MD|AES|CRC|PEP|V|P)-?\d)"
HEAD = re.compile(rf"#+\s+({NOT_ID}\W{{0,3}}(?:[A-Z][A-Z0-9]{{0,15}}(?:-[A-Z]?\d+)+\b|[A-Z]\d+(?:\s*[:—–)-]|\.\s)).*)")
MIN = 8  # characters; a shorter item is a label


def indent(line: str) -> int:
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip())


def items(text: str) -> list[tuple[str, int, int]]:
    """[(text, first line, last line)]"""
    out: list[list] = []
    open_, col, fence = None, 0, ""
    for n, line in enumerate(text.split("\n"), 1):
        s = line.strip()
        if fence:
            if s.startswith(fence) and not s.strip(fence[0]):
                fence = ""
            continue
        if m := FENCE.match(s):
            fence, open_ = m[1], None
        elif s.startswith("#"):
            open_ = None
            if m := HEAD.match(s):
                out.append([m[1].strip(), n, n])
        elif m := ITEM.match(s):
            open_, col = [s[m.end():].strip(), n, n], indent(line)
            out.append(open_)
        elif s and open_:
            if indent(line) > col:
                open_[0], open_[2] = f"{open_[0].removesuffix(chr(92)).rstrip()} {s}", n
            else:
                open_ = None
    seen: dict[str, tuple] = {}
    for t, a, b in out:
        t = " ".join(re.sub(r"^\[[ xX]\]\s*", "", t).split())
        if len(t) >= MIN:
            seen.setdefault(t.casefold(), (t, a, b))
    return list(seen.values())
