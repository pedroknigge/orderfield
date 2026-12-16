#!/usr/bin/env python3
"""CUT-006: WAL reuses unchanged parent blobs with hardlinks (fallback: copy)."""
from __future__ import annotations

import contextlib
import errno
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import run_of  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import of.field as field  # noqa: E402
import of.wal as wal  # noqa: E402


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class WalIncremental(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-walinc-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / ".orderfield"
        self.wal = self.home / "wal"
        self.ok("init", "--mission", "incremental", "--phase", "explore")

    def ok(self, *args: str, env: dict | None = None):
        r = run_of(self.tmp, *args, env=env)
        self.assertEqual(r.returncode, 0, f"of {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def current(self) -> dict:
        return json.loads((self.wal / "CURRENT.json").read_text(encoding="utf-8"))

    def manifest(self, gid: str) -> dict:
        return json.loads((self.wal / gid / "MANIFEST.json").read_text(encoding="utf-8"))

    def snapshots(self) -> tuple[str, dict, str, dict]:
        cur = self.current()
        gid = str(cur["generation"])
        return gid, self.manifest(gid), str(cur["seq"]), cur

    def test_unchanged_blobs_share_parent_inode_and_changed_blob_rewrites(self) -> None:
        gid0, man0, _seq0, _cur0 = self.snapshots()
        self.ok("checkpoint", "--summary", "one")
        gid1, man1, _seq1, cur1 = self.snapshots()
        self.assertNotEqual(gid0, gid1)
        self.assertEqual(man1["parent"], gid0)
        unchanged = [
            rel
            for rel, digest in man1["files"].items()
            if man0["files"].get(rel) == digest
        ]
        self.assertTrue(unchanged, "expected inherited unchanged blobs")
        for rel in unchanged:
            parent = self.wal / gid0 / rel
            child = self.wal / gid1 / rel
            pstat, cstat = os.stat(parent), os.stat(child)
            self.assertEqual(
                (pstat.st_dev, pstat.st_ino),
                (cstat.st_dev, cstat.st_ino),
                f"{rel} should be hardlinked to the parent generation",
            )
            self.assertGreaterEqual(cstat.st_nlink, 2, rel)
            self.assertEqual(sha256_file(child), man1["files"][rel], rel)

        # A changed file gets fresh bytes and a distinct inode.
        self.ok("patch", "--constraints-add", "c-new")
        gid2, man2, _seq2, _cur2 = self.snapshots()
        order1 = self.wal / gid1 / "ORDER.json"
        order2 = self.wal / gid2 / "ORDER.json"
        self.assertEqual(man2["files"]["ORDER.json"], sha256_file(order2))
        self.assertNotEqual(man2["files"]["ORDER.json"], man1["files"]["ORDER.json"])
        self.assertNotEqual(os.stat(order1).st_ino, os.stat(order2).st_ino)
        self.assertIn(
            "c-new", json.loads(order2.read_text(encoding="utf-8"))["constraints"]
        )
        # Still-unchanged PHASE.md chains through the previous pair.
        phase1 = self.wal / gid1 / "PHASE.md"
        phase2 = self.wal / gid2 / "PHASE.md"
        self.assertEqual(
            man2["files"]["PHASE.md"], man1["files"]["PHASE.md"], "phase digest moved"
        )
        self.assertEqual(os.stat(phase1).st_ino, os.stat(phase2).st_ino)

    def test_new_and_deleted_blobs_are_not_hardlinked(self) -> None:
        gid0, _man0, _seq0, _cur0 = self.snapshots()
        self.ok("pack", "--slice", "s", "--role", "explorer", "--child-id", "e1")
        gid1, man1, _seq1, _cur1 = self.snapshots()
        pkt = "waves/001/packets/e1.json"
        prompt = "waves/001/prompts/e1.md"
        for rel in (pkt, prompt):
            self.assertIn(rel, man1["files"])
            self.assertNotIn(rel, (self.wal / gid0 / "MANIFEST.json").read_text())
            self.assertEqual(os.stat(self.wal / gid1 / rel).st_nlink, 1, rel)
        self.assertEqual(
            os.stat(self.wal / gid0 / "ORDER.json").st_ino,
            os.stat(self.wal / gid1 / "ORDER.json").st_ino,
        )
        self.ok("unpack", "--child-id", "e1")
        gid2, man2, _seq2, _cur2 = self.snapshots()
        for rel in (pkt, prompt):
            self.assertIn(rel, man2["deletions"])
            self.assertNotIn(rel, man2["files"])
            self.assertFalse((self.wal / gid2 / rel).exists(), rel)
            self.assertFalse((self.home / rel).exists(), rel)
        self.assertEqual(
            os.stat(self.wal / gid1 / "PHASE.md").st_ino,
            os.stat(self.wal / gid2 / "PHASE.md").st_ino,
        )

    def test_pruning_old_generation_keeps_hardlinked_bytes(self) -> None:
        gid0, man0, _s, _c = self.snapshots()
        for n in range(1, 4):
            self.ok("checkpoint", "--summary", f"c{n}")
        gid, man, _seq, _cur = self.snapshots()
        self.assertFalse((self.wal / gid0).exists(), "old generation not pruned")
        for rel, digest in man["files"].items():
            staged = self.wal / gid / rel
            self.assertTrue(staged.is_file(), rel)
            self.assertEqual(sha256_file(staged), digest, rel)
        # Removing the parent generation does not corrupt the head's links.
        parent = str(man["parent"])
        shutil.rmtree(self.wal / parent)
        for rel, digest in man["files"].items():
            self.assertEqual(sha256_file(self.wal / gid / rel), digest, rel)

    def test_fallback_to_copy_when_hardlink_is_unavailable(self) -> None:
        gid0, man0, _seq0, _cur0 = self.snapshots()
        field.set_field_home(self.home)
        self.addCleanup(field.clear_field_home)
        with mock.patch.object(
            wal.os, "link", side_effect=OSError(errno.EXDEV, "cross-device link")
        ):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                with wal.field_generation(self.tmp):
                    wal.dump_text(self.home / "PHASE.md", "fallback phase\n")
            self.assertNotIn("wal_materialize", err.getvalue())
        gid1, man1, seq1, cur1 = self.snapshots()
        self.assertEqual(man1["parent"], gid0)
        self.assertEqual(int(seq1), int(_seq0) + 1)
        self.assertEqual(man1["files"]["PHASE.md"], sha256_file(self.wal / gid1 / "PHASE.md"))
        for rel in ("ORDER.json", "state.json", "PHASE.md"):
            self.assertTrue((self.wal / gid1 / rel).is_file(), rel)
            self.assertEqual(sha256_file(self.wal / gid1 / rel), man1["files"][rel], rel)
            self.assertNotEqual(
                os.stat(self.wal / gid0 / rel).st_ino,
                os.stat(self.wal / gid1 / rel).st_ino,
                rel,
            )
        self.assertEqual(
            (self.home / "PHASE.md").read_text(encoding="utf-8"), "fallback phase\n"
        )
        self.assertTrue(wal.LeaderKey.verify_head(self.tmp, cur1, man1))
        self.assertEqual(wal.recover_field_wal(self.tmp), gid1)
        self.assertEqual(wal.wal_drift(self.tmp), [])

    def test_recovery_and_materialize_restore_hardlinked_bytes(self) -> None:
        self.ok("checkpoint", "--summary", "one")
        gid, man, _seq, _cur = self.snapshots()
        live = self.home / "ORDER.json"
        expected = live.read_bytes()
        self.assertEqual(sha256_file(self.wal / gid / "ORDER.json"), man["files"]["ORDER.json"])
        # Reader materialize fills a missing live file from the hardlinked gen.
        live.write_text('{"mission": "stale"}\n', encoding="utf-8")
        phase = self.home / "PHASE.md"
        phase_bytes = phase.read_bytes()
        phase.unlink()
        status = self.ok("status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertEqual(phase.read_bytes(), phase_bytes)
        self.assertEqual(live.read_bytes(), b'{"mission": "stale"}\n')
        # Leader restore copies verified CURRENT bytes over drifted live.
        self.ok("patch", "--from-current")
        self.assertEqual(live.read_bytes(), expected)
        self.assertEqual(wal.committed_bytes(self.tmp, "ORDER.json"), expected)
        self.assertEqual(wal.wal_drift(self.tmp), [])


if __name__ == "__main__":
    unittest.main()
