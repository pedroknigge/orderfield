#!/usr/bin/env python3
"""PUBLISH.md release assets: git archive VERSION must match the released tree.

The release tarball comes from the tag commit. Before the leader commits a
release bump, a dirty worktree with a new VERSION still has to prove the
release archive builds and installs green, so the tests snapshot the worktree
through a temporary git index (never touching HEAD or the real index). A clean
tree whose VERSION differs from HEAD still fails: commit the release first.
"""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "install.sh"
sys.path.insert(0, str(ROOT / "scripts"))
import check_release_assets  # noqa: E402


def run(cwd: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    return subprocess.run(
        list(args),
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=merged,
    )


def _git_output(*args: str, env: dict | None = None) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        env=env,
    ).stdout.strip()


def release_treeish() -> str:
    """HEAD when it matches VERSION; otherwise a tree snapshot of a dirty release prep."""
    if not (ROOT / ".git").is_dir():
        raise unittest.SkipTest("not a git checkout")
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    head_ver = _git_output("show", "HEAD:VERSION")
    if head_ver == ver:
        return "HEAD"
    status = _git_output("status", "--porcelain")
    if not status:
        raise AssertionError(
            f"clean tree VERSION {ver} != HEAD VERSION {head_ver}; commit the release"
        )
    tmp = Path(tempfile.mkdtemp(prefix="of-release-index-"))
    try:
        env = {**os.environ, "GIT_INDEX_FILE": str(tmp / "index")}
        _git_output("read-tree", "HEAD", env=env)
        _git_output("add", "-A", env=env)
        return _git_output("write-tree", env=env)
    finally:
        shutil.rmtree(tmp, True)


def git_release_archive_gz(version: str, treeish: str) -> bytes:
    prefix = f"orderfield-{version}/"
    proc = subprocess.run(
        [
            "git",
            "archive",
            "--format=tar",
            f"--prefix={prefix}",
            treeish,
        ],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    gz = subprocess.run(
        ["gzip", "-n", "-c"],
        input=proc.stdout,
        capture_output=True,
        check=True,
    )
    return gz.stdout


class ReleaseArchivePin(unittest.TestCase):
    """PackagingBump: build tarballs only from committed HEAD (not a dirty tree)."""

    def test_git_archive_version_matches_version_file(self) -> None:
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        prefix = f"orderfield-{ver}/"
        treeish = release_treeish()
        proc = subprocess.run(
            [
                "git",
                "archive",
                "--format=tar",
                f"--prefix={prefix}",
                treeish,
            ],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tf:
            member = tf.getmember(f"{prefix}VERSION")
            archived = tf.extractfile(member).read().decode("utf-8").strip()
        self.assertEqual(archived, ver)

    def test_the_release_archive_installs_and_runs(self) -> None:
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        tmp = Path(tempfile.mkdtemp(prefix="of-release-head-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        archive = tmp / f"orderfield-{ver}.tar.gz"
        archive.write_bytes(git_release_archive_gz(ver, release_treeish()))
        script = tmp / "install.sh"
        shutil.copy(INSTALL, script)
        archive_digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        script_digest = hashlib.sha256(script.read_bytes()).hexdigest()
        sums = tmp / "SHA256SUMS"
        sums.write_text(
            f"{archive_digest}  {archive.name}\n"
            f"{script_digest}  install.sh\n",
            encoding="utf-8",
        )
        dest = tmp / "dest"
        home = tmp / "home"
        home.mkdir()
        proc = run(
            tmp,
            "bash",
            str(script),
            "--root",
            str(dest),
            env={
                "HOME": str(home),
                "ORDERFIELD_ARCHIVE": str(archive),
                "ORDERFIELD_SHA256SUMS": str(sums),
                "ORDERFIELD_VERSION": ver,
                "ORDERFIELD_REF": f"v{ver}",
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        of_bin = dest / ".local" / "bin" / "of"
        self.assertTrue(of_bin.is_file())
        out = run(dest, str(of_bin), "--version", env={"HOME": str(home)})
        self.assertEqual((out.returncode, out.stdout.strip()), (0, ver), out.stderr)


class ReleaseAssetAssertion(unittest.TestCase):
    """The publish asset check fails closed when a file is missing."""

    def test_page_keeps_the_three_asset_assertion(self) -> None:
        text = (ROOT / "PUBLISH.md").read_text(encoding="utf-8")
        self.assertEqual(check_release_assets.ReleaseAssets.page_errors(text), [])
        expected = " ".join(sorted(check_release_assets.ReleaseAssets.names("${release_version}")))
        self.assertIn(expected, check_release_assets.ASSET_ASSERTION)
        workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertIn(f'want="{expected}"', workflow)

    def test_dir_rejects_a_missing_tarball(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-assets-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "install.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        (tmp / "SHA256SUMS").write_text("abc  install.sh\n", encoding="utf-8")
        errors = check_release_assets.ReleaseAssets.dir_errors(tmp, "0.9.7")
        self.assertTrue(any("orderfield-0.9.7.tar.gz" in error for error in errors), errors)

    def test_dir_accepts_exactly_the_three_assets(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-assets-ok-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        for name in ("install.sh", "install.py", "install.ps1", "SHA256SUMS", "orderfield-0.9.7.tar.gz"):
            (tmp / name).write_bytes(b"x")
        self.assertEqual(
            check_release_assets.ReleaseAssets.dir_errors(tmp, "0.9.7"), []
        )


if __name__ == "__main__":
    unittest.main()
