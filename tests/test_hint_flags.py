"""Every flag that the kernel suggests exists in the real parser."""
from __future__ import annotations

import argparse
import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from of.cli import build_parser  # noqa: E402
from of.cli.ops import ProtocolCompiler  # noqa: E402

FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")


def verbs() -> dict[str, set[str]]:
    """verb -> its flags, with the flags of its subcommands."""
    def subs(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
        return {name: child for action in parser._actions
                if isinstance(action, argparse._SubParsersAction)
                for name, child in action.choices.items()}

    def flags(parser: argparse.ArgumentParser) -> set[str]:
        own = {o for a in parser._actions for o in a.option_strings}
        return own.union(*(flags(p) for p in subs(parser).values()))

    top = build_parser()
    common = {o for a in top._actions for o in a.option_strings}
    return {name: flags(p) | common for name, p in subs(top).items()}


def unknown(text: str, known: dict[str, set[str]], default: str = "") -> list[str]:
    """``of VERB --flag`` pairs of ``text`` that the parser does not have."""
    bad, verb = [], default
    for token in re.finditer(r"(?<![\w./-])of ([a-z][a-z-]*)|" + FLAG.pattern, text):
        if token.group(1):
            verb = token.group(1) if token.group(1) in known else verb
        elif verb and token.group(0) not in known[verb]:
            bad.append(f"of {verb} {token.group(0)}")
    return bad


class SuggestedFlags(unittest.TestCase):
    def setUp(self) -> None:
        self.known = verbs()

    def test_the_check_sees_a_wrong_flag(self) -> None:
        self.assertEqual(unknown("run of patch --constraints X", self.known),
                         ["of patch --constraints"])
        self.assertEqual(unknown("of patch --constraints-add X", self.known), [])

    def test_every_protocol_hint_names_real_flags(self) -> None:
        for action, hint in ProtocolCompiler.HINTS.items():
            with self.subTest(action):
                default = action.split()[0] if action.split()[0] in self.known else ""
                self.assertEqual(unknown(hint, self.known, default), [])

    def test_every_message_of_the_kernel_names_real_flags(self) -> None:
        """A flag right after ``of VERB`` in any string of the kernel."""
        near = re.compile(r"(?<![\w./-])of ([a-z][a-z-]*)((?: --[a-z][a-z0-9-]*)+)")
        bad = []
        for path in sorted((ROOT / "scripts/of").rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                    continue
                for verb, run in near.findall(node.value):
                    if verb in self.known:
                        bad += [f"{path.name}:{node.lineno} of {verb} {flag}"
                                for flag in run.split() if flag not in self.known[verb]]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
