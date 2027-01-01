"""Typed epistemic board: caps, verifier, G-label unfold, boolean grep, notices, and overlap."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from direct import board, core
from tests.test_direct_core import Base


class Board(Base):
    def setUp(self):
        super().setUp()
        self.of("start", "--no-loop", text="build api\nbuild client\n")
        self.f = core.Field(self.d / ".orderfield")

    def test_caps_verifier_and_detail_unfold(self):
        self.of("keep", "--fact", "api uses json")
        self.of("keep", "--fail", "x" * 101, rc=2)
        self.of("keep", "--suggest", "change=rename field", rc=2)
        self.of("keep", "--suggest", "change=rename field | evidence=tbd", rc=2)
        self.of("keep", "--suggest", "change=rename field | evidence=looks right", rc=2)
        self.of("keep", "--summary", "files=api.py | idea=done | evidence=unverified", rc=2)
        self.of("keep", "--suggest", "change=rename field | evidence=test_api.py line 4", "--files", "api.py")
        detail = self.d / "detail.txt"
        detail.write_text("full stack trace line 1\nline 2\n", encoding="utf-8")
        out = self.of("keep", "--fail", "parser fails on empty input", "--detail", str(detail))
        self.assertIn("G3 FAIL", out)
        unfolded = self.of("keep", "--unfold", "G3,G99,bad")
        self.assertIn("full stack trace line 1", unfolded)
        self.assertIn("no detail stored", unfolded)
        self.assertIn("invalid label", unfolded)
        big = self.d / "big.txt"
        big.write_bytes(b"a" * (board.MAX_DETAIL_BYTES + 10))
        self.assertIn("exceeds", self.of("keep", "--fact", "too big detail", "--detail", str(big), rc=2))

    def test_dedup_summary_replace_and_fail_invalidation(self):
        board.post(self.f, "FACT", "port is 8080", by="w1")
        board.post(self.f, "FACT", "port is 8080", by="w2")
        rendered = board.render(self.f)
        self.assertIn("(x2)", rendered)
        board.post(self.f, "UPDATE_SUMMARY", "files=a.py | idea=v1 | evidence=test_a passed", by="w1", work="auth")
        board.post(self.f, "UPDATE_SUMMARY", "files=a.py | idea=v2 | evidence=test_a passed", by="w1", work="auth")
        sums = [r for r in board.entries(self.f) if r["kind"] == "UPDATE_SUMMARY"]
        self.assertEqual(len(sums), 1)
        self.assertIn("idea=v2", sums[0]["text"])
        board.post(self.f, "FAIL", "auth broke on empty token", by="w1", work="auth")
        self.assertIn("[invalidated: auth broke on empty token]", board.render(self.f))
        board.post(self.f, "RETIRE", "w1 gen 1 done", by="w1")
        board.post(self.f, "ONBOARD", "w1 gen 2 ready", by="w1")
        board.post(self.f, "FAIL", "gen 2 issue", by="w1", work="auth")
        sums2 = [r for r in board.entries(self.f) if r["kind"] == "UPDATE_SUMMARY"]
        self.assertIn("auth broke on empty token", sums2[0].get("_invalidated", ""))

    def test_boolean_gquery_and_depth_limit(self):
        board.post(self.f, "FACT", "redis timeout 5s", by="w1")
        board.post(self.f, "FAIL", "sqlite busy lock", by="w2")
        board.post(self.f, "OBSERVED", "redis & cache hit", by="w3")
        hits = self.of("keep", "--grep", "(redis & timeout) | sqlite")
        self.assertIn("redis timeout 5s", hits)
        self.assertIn("sqlite busy lock", hits)
        self.assertNotIn("cache hit", hits)
        esc = self.of("keep", "--grep", r"redis \& cache")
        self.assertIn("cache hit", esc)
        deep = "(" * 33 + "x" + ")" * 33
        self.assertIn("bad query", self.of("keep", "--grep", deep, rc=2))

    def test_drain_notices_cursor_and_file_filter(self):
        board.post(self.f, "FAIL", "do not use yaml load", by="w1")
        board.post(self.f, "SUGGESTION", "change=export Foo | evidence=client.py:9", by="w2", files=["api.py"])
        board.post(self.f, "SUGGESTION", "change=add retry | evidence=db.py:2", by="w3", files=["db.py"])
        n1 = board.drain_notices(self.f, "w1", owned_files=["api.py"], owned_lines=[1])
        self.assertNotIn("yaml load", n1)  # own note skipped
        self.assertIn("export Foo", n1)
        self.assertNotIn("add retry", n1)
        self.assertEqual(board.drain_notices(self.f, "w1", owned_files=["api.py"], owned_lines=[1]), "")
        self.of("amend", "--changes", "L1", text="api uses v2\n")
        n2 = board.drain_notices(self.f, "w1", owned_files=["api.py"], owned_lines=[1])
        self.assertIn("[AMEND]", n2)

    def test_claim_overlap_and_release(self):
        board.post(self.f, "CLAIM", "implement token refresh endpoint", by="w1", files=["auth.py"])
        claims = board.entries(self.f)
        self.assertEqual(board.claim_overlap("unrelated billing job", ["auth.py"], claims, by="w2")[0], "complete")
        self.assertEqual(board.claim_overlap("implement token refresh endpoint now", ["other.py"], claims, by="w2")[0], "complete")
        self.assertEqual(board.claim_overlap("token refresh tests", ["test_auth.py"], claims, by="w2")[0], "large")
        self.assertEqual(board.claim_overlap("render footer links", ["ui.py"], claims, by="w2")[0], "none")
        board.release_claims(self.f, "w1")
        self.assertEqual(board.active_claims(self.f), [])

    def test_record_child_notes_skips_bad_suggestions(self):
        board.record_child_notes(
            self.f, "kid", ["a.py"],
            "FACT: module uses utf-8\nSUGGESTION: no evidence here\nFAIL: timeout on zero\n",
            False, "AssertionError: boom\n",
        )
        rows = board.entries(self.f)
        kinds = [r["kind"] for r in rows]
        self.assertEqual(kinds, ["FACT", "FAIL", "FAIL"])
        self.assertIn("check failed", rows[-1]["text"])
        raw = (self.d / ".orderfield/log.jsonl").read_text(encoding="utf-8")
        self.assertTrue(all("kind" in json.loads(x) for x in raw.splitlines() if json.loads(x)["k"] == "keep"))


if __name__ == "__main__":
    unittest.main()
