#!/usr/bin/env python3
"""Install + version sync against the shipped package."""
from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OF_PY = ROOT / "scripts" / "of.py"
INSTALL = ROOT / "install.sh"
_SCRIPTS = ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
from living_map import (  # noqa: E402
    LivingMap,
    SkillHarnessMix,
    SkillRunbookPath,
)
from skill_surface import SkillSurface  # noqa: E402
from skill_artifact_prove import SkillArtifactProve as ArtifactProve  # noqa: E402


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


class VersionSync(unittest.TestCase):
    def test_version_files_agree(self) -> None:
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"## {ver}", changelog)
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(f'version: "{ver}"', skill)
        alias = (ROOT / "of" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(f'version: "{ver}"', alias)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"<strong>v{ver}</strong>", readme)
        self.assertIn(f"skill-{ver}-", readme)
        self.assertIn("--full-depth -s '*' -a '*'", readme)
        for rel in (
            "docs/architecture.md",
            "docs/audit/claims-matrix.md",
            "docs/features/kernel/README.md",
            "docs/features/adapters/README.md",
        ):
            self.assertIn(f"`{ver}`", (ROOT / rel).read_text(encoding="utf-8"), rel)
        brief = (ROOT / "docs" / "external-brief.md").read_text(encoding="utf-8")
        self.assertIn(f"Current line `{ver}`", brief)
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("docs/roadmap.md", agents)
        # The working roadmap keeps the current line and decisions; shipped
        # lines before 0.9.20 live in roadmap-history.md. Both are the docs.
        roadmap = "\n".join(
            (ROOT / "docs" / name).read_text(encoding="utf-8")
            for name in ("roadmap.md", "roadmap-history.md")
        )
        for required in ("0.5.0", "Qwen Code", "trust profiles", "of doctor", "scale_up"):
            self.assertIn(required, roadmap)

    def test_docs_name_agy(self) -> None:
        for rel in ("SKILL.md", "references/adapters.md", "README.md", "AGENTS.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("agy", text, rel)
            self.assertNotIn("--adapter antigravity", text)

    def test_publish_verification_uses_supported_gh_release_fields(self) -> None:
        publish = (ROOT / "PUBLISH.md").read_text(encoding="utf-8")
        self.assertNotIn("isLatest", publish)
        self.assertIn('--json tagName --jq .tagName', publish)
        self.assertIn('--json publishedAt --jq .publishedAt', publish)
        self.assertIn("url,tagName,isDraft,isPrerelease,publishedAt", publish)
        self.assertIn("SHA256SUMS", publish)
        self.assertIn("git archive", publish)
        self.assertIn("gh release upload", publish)
        self.assertIn("SHA-256", publish)
        self.assertNotIn(
            "raw.githubusercontent.com/pedroknigge/orderfield/main/install.sh",
            publish,
        )
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn(
            "raw.githubusercontent.com/pedroknigge/orderfield/main/install.sh",
            readme,
        )
        self.assertIn("SHA-256", readme)
        self.assertIn("releases/download", readme)
        self.assertIn("SHA256SUMS", readme)

    def test_slave_heartbeat_is_activity_evidence_not_process_health(self) -> None:
        slave = (ROOT / "CHILD.md").read_text(encoding="utf-8")
        self.assertIn("activity evidence for `of pulse`", slave)
        self.assertIn("shared-repo product mtime", slave)
        self.assertIn("not process health or per-child write attribution", slave)
        self.assertIn("print the last 1–3 lines under `running`", slave)
        self.assertNotIn("liveness is derived", slave)


class InstallScript(unittest.TestCase):
    def test_literal_project_install_uses_stable_source_and_absolute_link(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-project-source-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        source = tmp / "orderfield"
        shutil.copytree(
            ROOT,
            source,
            ignore=shutil.ignore_patterns(
                ".git",
                ".orderfield",
                ".agents",
                ".claude",
                ".codex",
                ".cursor",
                ".opencode",
                ".grok",
                ".gemini",
                ".local",
                "__pycache__",
                "vibe-proof-audit-report.*",
            ),
        )

        proc = run(source, "bash", "./install.sh", "--project")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        dest = source / ".agents" / "skills" / "orderfield"
        self.assertTrue((dest / "SKILL.md").is_file())
        self.assertFalse((dest / ".agents").exists(), proc.stdout)
        link = source / ".local" / "bin" / "of"
        self.assertTrue(link.is_symlink(), proc.stdout)
        self.assertTrue(link.exists(), proc.stdout)
        self.assertEqual(link.resolve(), (dest / "scripts" / "of.py").resolve())

    def test_empty_root_gets_agents_fallback(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run(tmp, "bash", str(INSTALL), str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        dest = tmp / ".agents" / "skills" / "orderfield"
        self.assertTrue((dest / "SKILL.md").is_file(), dest)
        self.assertTrue((dest / "scripts" / "of.py").is_file(), dest)
        self.assertTrue((dest / "CHILD.md").is_file(), dest)
        self.assertFalse((dest / "SLAVE.md").exists(), dest)
        self.assertFalse((tmp / ".claude").exists())
        self.assertFalse((tmp / ".codex").exists())
        self.assertFalse((tmp / ".agy").exists())
        self.assertFalse((tmp / ".gemini").exists())
        # project/--root: hermetic of symlink under base, not real HOME
        link = tmp / ".local" / "bin" / "of"
        self.assertTrue(link.is_symlink(), proc.stdout)
        self.assertEqual(link.resolve(), (dest / "scripts" / "of.py").resolve())
        self.assertIn("of:", proc.stdout)

    def test_existing_harness_dir_also_gets_generic(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-h-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".claude").mkdir()
        proc = run(tmp, "bash", str(INSTALL), str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((tmp / ".claude" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertTrue((tmp / ".agents" / "skills" / "orderfield" / "SKILL.md").is_file())

    def test_link_mode_links_harness_copies_to_one_source(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-link-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".claude").mkdir()
        proc = run(tmp, "bash", str(INSTALL), str(tmp), "--link")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        generic = tmp / ".agents" / "skills" / "orderfield"
        linked = tmp / ".claude" / "skills" / "orderfield"
        self.assertTrue(linked.is_symlink(), proc.stdout)
        self.assertEqual(linked.resolve(), generic.resolve())
        self.assertTrue((linked / "SKILL.md").is_file())
        self.assertTrue((tmp / ".agents" / "skills" / "of" / "SKILL.md").is_file())

    def test_orca_qwen_dirs_get_skill(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-orca-qwen-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".orca").mkdir()
        (tmp / ".qwen").mkdir()
        proc = run(tmp, "bash", str(INSTALL), str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((tmp / ".orca" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertTrue((tmp / ".qwen" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertTrue((tmp / ".agents" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertIn(".orca/skills/orderfield", proc.stdout)
        self.assertIn(".qwen/skills/orderfield", proc.stdout)

    def test_global_orca_qwen_on_path_creates_dests(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-oq-path-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        bindir = tmp / "bin"
        bindir.mkdir()
        for name in ("orca", "qwen"):
            fake = bindir / name
            fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            fake.chmod(0o755)
        env = {
            "HOME": str(tmp),
            "PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
        }
        proc = run(tmp, "bash", str(INSTALL), "--global", env=env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((tmp / ".orca" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertTrue((tmp / ".qwen" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertTrue((tmp / ".agents" / "skills" / "orderfield" / "SKILL.md").is_file())

    def test_dest_is_skill_surface_not_repo(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-surface-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run(tmp, "bash", str(INSTALL), "--generic", "--root", str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        dest = tmp / ".agents" / "skills" / "orderfield"
        must = (
            "SKILL.md",
            "VERSION",
            "install.sh",
            "README.md",
            "scripts/of.py",
            "scripts/of_adapters.py",
            "scripts/skill_artifact_prove.py",
            "scripts/of/__init__.py",
            "scripts/direct/core.py",
            "hooks/hooks.json",
            ".claude-plugin/plugin.json",
            "references/kernel-1x.md",
            "schemas/order.schema.json",
            "references/skill-appendix.md",
            "of/SKILL.md",
        )
        for rel in must:
            self.assertTrue((dest / rel).is_file(), rel)
        self.assertTrue((dest / "CHILD.md").is_file(), "dest must copy CHILD.md")
        self.assertFalse((dest / "SLAVE.md").exists(), "do not copy SLAVE.md")
        forbidden = (
            "tests",
            "evals",
            "docs",
            ".git",
            ".cursor",
            "CHANGELOG.md",
            "CONTRIBUTING.md",
        )
        for name in forbidden:
            self.assertFalse((dest / name).exists(), name)
        # verify-of is a checkout skill. It is not on the install whitelist.
        self.assertFalse((dest / "scripts" / "verify_of.py").exists())
        files = [p for p in dest.rglob("*") if p.is_file()]
        self.assertLessEqual(len(files), 85, len(files))
        size = sum(p.stat().st_size for p in files)
        # measured_dest: 2054202
        self.assertLessEqual(size, 2054402, size)
        ceiling = 2054402
        for rel in ("docs/context-control.md", "docs/architecture.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(f"{size:,} B / {len(files)} files measured", text, rel)
            self.assertIn(f"{ceiling:,} B ceiling", text, rel)

    def test_docs_quote_actual_surface_loads(self) -> None:
        ctx = (ROOT / "docs" / "context-control.md").read_text(encoding="utf-8")
        arch = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
        index = (ROOT / "references" / "skill-appendix.md").stat().st_size
        verbs = sorted((ROOT / "references" / "verbs").glob("*.md"))
        loads = {p.name: index + p.stat().st_size for p in verbs}
        self.assertIn(f"{index:,} B", ctx)
        for name, load in loads.items():
            self.assertIn(f"{load:,} B", ctx, name)
        self.assertIn(f"max verb load {max(loads.values()):,} B", ctx)
        self.assertIn(f"max {max(loads.values()):,} B", arch)

    def test_generic_only_flag(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-g-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".claude").mkdir()
        proc = run(tmp, "bash", str(INSTALL), "--generic", "--root", str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((tmp / ".agents" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertFalse((tmp / ".claude" / "skills").exists())
        link = tmp / ".local" / "bin" / "of"
        self.assertTrue(link.is_symlink())
        self.assertEqual(
            link.resolve(),
            (tmp / ".agents" / "skills" / "orderfield" / "scripts" / "of.py").resolve(),
        )

    def test_gemini_dirs_get_agy_skill_not_dot_agy(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-agy-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".gemini" / "config").mkdir(parents=True)
        (tmp / ".gemini" / "antigravity-cli").mkdir(parents=True)
        proc = run(tmp, "bash", str(INSTALL), str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(
            (tmp / ".gemini" / "config" / "skills" / "orderfield" / "SKILL.md").is_file()
        )
        self.assertTrue(
            (
                tmp / ".gemini" / "antigravity-cli" / "skills" / "orderfield" / "SKILL.md"
            ).is_file()
        )
        self.assertTrue(
            (tmp / ".gemini" / "skills" / "orderfield" / "SKILL.md").is_file()
        )
        self.assertTrue((tmp / ".agents" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertFalse((tmp / ".agy").exists())

    def test_gemini_home_gets_shared_agy_skill(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-agy-shared-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".gemini").mkdir(parents=True)
        proc = run(tmp, "bash", str(INSTALL), str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(
            (tmp / ".gemini" / "skills" / "orderfield" / "SKILL.md").is_file()
        )
        self.assertTrue((tmp / ".gemini" / "skills" / "of" / "SKILL.md").is_file())
        self.assertFalse((tmp / ".gemini" / "antigravity-cli" / "skills").exists())
        self.assertFalse((tmp / ".gemini" / "config" / "skills").exists())
        self.assertFalse((tmp / ".agy").exists())

    def test_generic_only_skips_gemini_agy_dests(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-agy-g-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".gemini" / "config").mkdir(parents=True)
        (tmp / ".gemini" / "antigravity-cli").mkdir(parents=True)
        proc = run(tmp, "bash", str(INSTALL), "--generic", "--root", str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((tmp / ".agents" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertFalse((tmp / ".gemini" / "config" / "skills").exists())
        self.assertFalse((tmp / ".gemini" / "antigravity-cli" / "skills").exists())
        self.assertFalse((tmp / ".gemini" / "skills" / "orderfield").exists())
        self.assertFalse((tmp / ".agy").exists())

    def test_global_agy_on_path_creates_gemini_dests_not_dot_agy(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-agy-path-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        bindir = tmp / "bin"
        bindir.mkdir()
        fake = bindir / "agy"
        fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake.chmod(0o755)
        env = {
            "HOME": str(tmp),
            "PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
        }
        proc = run(tmp, "bash", str(INSTALL), "--global", env=env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertFalse(
            (tmp / ".gemini" / "config" / "skills" / "orderfield").exists()
        )
        self.assertTrue(
            (
                tmp / ".gemini" / "antigravity-cli" / "skills" / "orderfield" / "SKILL.md"
            ).is_file()
        )
        self.assertTrue(
            (tmp / ".gemini" / "skills" / "orderfield" / "SKILL.md").is_file()
        )
        self.assertTrue((tmp / ".gemini" / "skills" / "of" / "SKILL.md").is_file())
        self.assertTrue((tmp / ".agents" / "skills" / "orderfield" / "SKILL.md").is_file())
        self.assertFalse((tmp / ".agy").exists())
        dest_of = tmp / ".agents" / "skills" / "orderfield" / "scripts" / "of.py"
        link = tmp / ".local" / "bin" / "of"
        self.assertTrue(link.is_symlink(), proc.stdout)
        self.assertEqual(link.resolve(), dest_of.resolve())
        # Must not point at the install source checkout (adversary E / cut-plan).
        self.assertNotEqual(link.resolve(), (ROOT / "scripts" / "of.py").resolve())
        self.assertIn("Ensure ~/.local/bin is on your PATH", proc.stdout)

    def test_global_uninstall_removes_of_symlink(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-un-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        env = {"HOME": str(tmp)}
        proc = run(tmp, "bash", str(INSTALL), "--global", env=env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        link = tmp / ".local" / "bin" / "of"
        self.assertTrue(link.is_symlink())
        proc = run(tmp, "bash", str(INSTALL), "--global", "--uninstall", env=env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertFalse(link.exists(), proc.stdout)
        self.assertIn("removed", proc.stdout)

    def test_root_uninstall_removes_hermetic_of_symlink(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-un-root-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run(tmp, "bash", str(INSTALL), "--root", str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        link = tmp / ".local" / "bin" / "of"
        self.assertTrue(link.is_symlink())
        proc = run(tmp, "bash", str(INSTALL), "--root", str(tmp), "--uninstall")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertFalse(link.exists(), proc.stdout)

    def test_install_sh_agy_dests_are_gemini_not_dot_agy(self) -> None:
        src = INSTALL.read_text(encoding="utf-8")
        self.assertIn(".gemini/config/skills", src)
        self.assertIn(".gemini/antigravity-cli/skills", src)
        self.assertIn(".gemini/skills", src)
        self.assertNotIn("/.agy/", src)
        self.assertNotRegex(src, r"\$base/\.agy")
        harnesses = src.split("KNOWN_HARNESSES=", 1)[1].split(")", 1)[0]
        self.assertNotIn("agy", harnesses)
        self.assertNotIn("antigravity", harnesses)
        self.assertIn("orca", harnesses)
        self.assertIn("qwen", harnesses)
        self.assertIn("copy_skill_surface", src)
        self.assertIn("SKILL_SURFACE_FILES", src)
        # PATH symlink targets installed dest, not $SRC (adversary E).
        self.assertIn("of_installed_kernel", src)
        self.assertIn('"$base/.agents/skills/$NAME/scripts/of.py"', src)
        self.assertNotRegex(
            src,
            r'ln -sf\s+"\$SRC/scripts/of\.py"',
        )
        self.assertIn("--full-depth -s '*'", src)
        self.assertIn("A harness name alone or one ordinary", src)
        self.assertIn("DEFAULT_VERSION=", src)
        self.assertIn("fetch_pinned_source", src)
        self.assertIn("--from-release", src)
        self.assertIn("SHA-256", src)
        self.assertNotIn("git clone", src)
        self.assertNotIn(
            "raw.githubusercontent.com/pedroknigge/orderfield/main/install.sh",
            src,
        )

    def test_install_sh_has_no_dev_fd_process_substitution(self) -> None:
        # CLI-001: dest iteration must not use < <(cmd) / /dev/fd.
        src = INSTALL.read_text(encoding="utf-8")
        self.assertNotRegex(src, r"<\s*<\s*\(")
        self.assertNotRegex(src, r"(^|[^<])<\(")
        self.assertNotRegex(src, r">\(")
        self.assertNotIn("/dev/fd", src)
        self.assertIn("agy_dests", src)
        self.assertIn("$(agy_dests)", src)


class InstallPin(unittest.TestCase):
    """INSTALL-001: tag-pinned remote install with SHA-256 verify."""

    def _detached_installer(self, tmp: Path) -> Path:
        script = tmp / "install.sh"
        shutil.copy(INSTALL, script)
        return script

    def _archive(self, tmp: Path, version: str) -> Path:
        tree = tmp / "tree"
        (tree / "scripts").mkdir(parents=True)
        (tree / "of").mkdir()
        (tree / "SKILL.md").write_text(
            f'---\nname: orderfield\nversion: "{version}"\n---\n# skill\n',
            encoding="utf-8",
        )
        (tree / "of" / "SKILL.md").write_text(
            "---\nname: of\nalias-of: orderfield\n---\n",
            encoding="utf-8",
        )
        of_py = tree / "scripts" / "of.py"
        of_py.write_text("#!/usr/bin/env python3\nprint('ok')\n", encoding="utf-8")
        of_py.chmod(0o755)
        archive = tmp / f"orderfield-{version}.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            tf.add(tree, arcname=f"orderfield-{version}")
        return archive

    def _sha256(self, path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _run_detached(
        self,
        tmp: Path,
        dest: Path,
        env: dict[str, str],
        extra_args: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        script = self._detached_installer(tmp)
        merged = {
            "HOME": str(tmp / "home"),
            "ORDERFIELD_REF": env.get("ORDERFIELD_REF", "v0.0.0-pin"),
            "ORDERFIELD_VERSION": env.get("ORDERFIELD_VERSION", "0.0.0-pin"),
        }
        merged.update(env)
        return run(
            tmp,
            "bash",
            str(script),
            "--root",
            str(dest),
            *extra_args,
            env=merged,
        )

    def test_default_pin_matches_version_file(self) -> None:
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        src = INSTALL.read_text(encoding="utf-8")
        self.assertIn(f'DEFAULT_VERSION="{ver}"', src)

    def test_remote_archive_matching_sha256_installs(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-pin-ok-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = tmp / "dest"
        archive = self._archive(tmp, "0.0.0-pin")
        digest = self._sha256(archive)
        proc = self._run_detached(
            tmp,
            dest,
            {
                "ORDERFIELD_ARCHIVE": str(archive),
                "ORDERFIELD_SHA256": digest,
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        skill = dest / ".agents" / "skills" / "orderfield"
        self.assertTrue((skill / "SKILL.md").is_file(), proc.stdout)
        self.assertTrue((skill / "scripts" / "of.py").is_file())
        self.assertIn("copied to", proc.stdout)

    def test_remote_archive_matching_sha256sums_file_installs(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-pin-sums-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = tmp / "dest"
        archive = self._archive(tmp, "0.0.0-pin")
        digest = self._sha256(archive)
        sums = tmp / "SHA256SUMS"
        sums.write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
        proc = self._run_detached(
            tmp,
            dest,
            {
                "ORDERFIELD_ARCHIVE": str(archive),
                "ORDERFIELD_SHA256SUMS": str(sums),
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(
            (dest / ".agents" / "skills" / "orderfield" / "SKILL.md").is_file()
        )

    def test_remote_archive_sha256_mismatch_refuses(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-pin-bad-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = tmp / "dest"
        archive = self._archive(tmp, "0.0.0-pin")
        proc = self._run_detached(
            tmp,
            dest,
            {
                "ORDERFIELD_ARCHIVE": str(archive),
                "ORDERFIELD_SHA256": "0" * 64,
            },
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("SHA-256 mismatch", proc.stderr)
        self.assertFalse((dest / ".agents" / "skills" / "orderfield").exists())

    def test_remote_archive_without_checksum_refuses(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-pin-nocheck-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = tmp / "dest"
        archive = self._archive(tmp, "0.0.0-pin")
        proc = self._run_detached(
            tmp,
            dest,
            {"ORDERFIELD_ARCHIVE": str(archive)},
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ORDERFIELD_SHA256", proc.stderr)
        self.assertFalse((dest / ".agents" / "skills" / "orderfield").exists())

    def test_v_prefixed_version_installs_bare_archive(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-vprefix-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = tmp / "dest"
        version = "0.9.8"
        archive = self._archive(tmp, version)
        digest = self._sha256(archive)
        sums = tmp / "SHA256SUMS"
        sums.write_text(
            f"{digest}  orderfield-{version}.tar.gz\n",
            encoding="utf-8",
        )
        proc = run(
            tmp,
            "bash",
            str(INSTALL),
            "--root",
            str(dest),
            "--from-release",
            env={
                "HOME": str(tmp / "home"),
                "ORDERFIELD_VERSION": f"v{version}",
                "ORDERFIELD_REF": "",
                "ORDERFIELD_SHA256": "",
                "ORDERFIELD_ARCHIVE": str(archive),
                "ORDERFIELD_SHA256SUMS": str(sums),
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn(f"orderfield-v{version}.tar.gz", proc.stderr)
        skill = dest / ".agents" / "skills" / "orderfield"
        body = (skill / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(f'version: "{version}"', body)
        kernel = (skill / "scripts" / "of.py").read_text(encoding="utf-8")
        self.assertIn("print('ok')", kernel)

    def test_v_prefixed_version_default_ref_is_one_v(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-vref-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        bindir = tmp / "bin"
        bindir.mkdir()
        log = tmp / "curl.log"
        stub = bindir / "curl"
        stub.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$CURL_LOG\"\nexit 1\n",
            encoding="utf-8",
        )
        stub.chmod(0o755)
        dest = tmp / "dest"
        proc = run(
            tmp,
            "bash",
            str(self._detached_installer(tmp)),
            "--root",
            str(dest),
            "--from-release",
            env={
                "HOME": str(tmp / "home"),
                "PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
                "CURL_LOG": str(log),
                "ORDERFIELD_VERSION": "v0.9.8",
                "ORDERFIELD_REF": "",
                "ORDERFIELD_ARCHIVE": "",
                "ORDERFIELD_ARCHIVE_URL": "",
                "ORDERFIELD_RELEASE_BASE": "",
                "ORDERFIELD_SHA256": "",
                "ORDERFIELD_SHA256SUMS": "",
            },
        )
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        fetched = log.read_text(encoding="utf-8")
        self.assertIn(
            "releases/download/v0.9.8/orderfield-0.9.8.tar.gz",
            fetched,
        )
        self.assertNotIn("vv0.9.8", fetched)
        self.assertNotIn("orderfield-v0.9.8.tar.gz", fetched)
        self.assertFalse((dest / ".agents" / "skills" / "orderfield").exists())

    def test_help_splits_version_and_tag(self) -> None:
        proc = run(ROOT, "bash", str(INSTALL), "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = proc.stdout
        self.assertIn("ORDERFIELD_VERSION   version (0.9.8, leading v accepted)", text)
        self.assertIn("ORDERFIELD_REF       release tag (default: v<version>)", text)
        self.assertNotIn("ORDERFIELD_REF / ORDERFIELD_VERSION", text)

    def test_from_release_ignores_local_checkout(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-from-rel-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = tmp / "dest"
        archive = self._archive(tmp, "0.0.0-pin")
        digest = self._sha256(archive)
        checkout_ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        proc = run(
            tmp,
            "bash",
            str(INSTALL),
            "--root",
            str(dest),
            "--from-release",
            env={
                "HOME": str(tmp / "home"),
                "ORDERFIELD_REF": "v0.0.0-pin",
                "ORDERFIELD_VERSION": "0.0.0-pin",
                "ORDERFIELD_ARCHIVE": str(archive),
                "ORDERFIELD_SHA256": digest,
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        skill = dest / ".agents" / "skills" / "orderfield" / "SKILL.md"
        body = skill.read_text(encoding="utf-8")
        self.assertIn('version: "0.0.0-pin"', body)
        self.assertNotIn(checkout_ver, body)

    def test_unsigned_mutable_main_refuses(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-pin-main-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = tmp / "dest"
        archive = self._archive(tmp, "0.0.0-pin")
        proc = self._run_detached(
            tmp,
            dest,
            {
                "ORDERFIELD_REF": "main",
                "ORDERFIELD_VERSION": "0.0.0-pin",
                "ORDERFIELD_ARCHIVE": str(archive),
                "ORDERFIELD_SHA256": self._sha256(archive),
            },
        )
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("refusing unsigned mutable ref", proc.stderr)
        self.assertFalse((dest / ".agents" / "skills" / "orderfield").exists())


class PhaseMdEnglish(unittest.TestCase):
    def test_init_writes_english_phase_md(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-phase-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run(
            tmp,
            sys.executable,
            str(OF_PY),
            "init",
            "--mission",
            "architecture for a pricing tool",
            "--phase",
            "explore",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = (tmp / ".orderfield" / "PHASE.md").read_text(encoding="utf-8")
        self.assertIn("# Phase:", text)
        self.assertIn("Mission:", text)
        self.assertNotIn("Fase:", text)
        self.assertNotIn("Mision:", text)

    def test_patch_rewrites_english_phase_md(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-phase-patch-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run(
            tmp,
            sys.executable,
            str(OF_PY),
            "init",
            "--mission",
            "architecture for a pricing tool",
            "--phase",
            "explore",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = run(
            tmp,
            sys.executable,
            str(OF_PY),
            "patch",
            "--mission",
            "patched mission",
            "--done-when",
            "patched criterion",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = (tmp / ".orderfield" / "PHASE.md").read_text(encoding="utf-8")
        self.assertIn("# Phase:", text)
        self.assertIn("patched mission", text)
        self.assertIn("patched criterion", text)
        self.assertNotIn("Fase:", text)


class ValidateSkill(unittest.TestCase):
    def test_validate_skill_exits_zero(self) -> None:
        script = ROOT / "scripts" / "validate-skill.sh"
        self.assertTrue(script.is_file())
        mode = script.stat().st_mode
        if not (mode & stat.S_IXUSR):
            script.chmod(mode | stat.S_IXUSR)
        proc = run(ROOT, "bash", str(script))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


class RunnerModuleTimeout(unittest.TestCase):
    """test_kernel_cli exceeded the 900s cap under the parallel runner."""

    def _runner(self):
        path = ROOT / "scripts" / "run_tests.py"
        spec = importlib.util.spec_from_file_location("run_tests", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_kernel_cli_floor_has_headroom_over_the_900s_cap(self) -> None:
        runner = self._runner()
        # Standalone was ~302s (131 tests). Under load it passed 900s.
        # 1800s is 2× that cap and ~6× standalone, inside the 30 min CI job.
        self.assertEqual(runner.module_timeout("test_kernel_cli", 900), 1800)
        self.assertEqual(runner.module_timeout("test_wal_chain", 900), 900)
        self.assertEqual(runner.module_timeout("test_kernel_cli", 2400), 2400)


class DeadDefsGate(unittest.TestCase):
    """Gate: no definition under scripts/ that nothing references."""
    def test_self_test_passes(self) -> None:
        proc = run(ROOT, sys.executable, str(ROOT / "scripts" / "check_dead_defs.py"), "--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK self-test", proc.stdout)

    def test_tree_has_no_dead_defs(self) -> None:
        proc = run(ROOT, sys.executable, str(ROOT / "scripts" / "check_dead_defs.py"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK dead-defs 0 candidates", proc.stdout)


def _load_packaging_bump() -> object:
    spec = importlib.util.spec_from_file_location(
        "of_check_packaging_bump",
        ROOT / "scripts" / "check_packaging_bump.py",
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.PackagingBump


PackagingBump = _load_packaging_bump()


class PackagingBumpDiscipline(unittest.TestCase):
    """One VERSION per proven invariant. Packaging/docs-only lockstep dies."""

    REAL_CUT = (
        "# Changelog\n\n"
        "## 9.9.9\n\n"
        "Real cut. Same 0.6 line.\n\n"
        "- **Proof:** a kernel or public-surface change landed.\n"
        "- Packaging: VERSION 9.9.9; skill/alias description preview "
        "`v9.9.9 — …`. `install.sh` `DEFAULT_VERSION` in lockstep.\n"
    )
    PACKAGING_ONLY = (
        "# Changelog\n\n"
        "## 9.9.9\n\n"
        "Packaging identity only.\n\n"
        "- Packaging: VERSION 9.9.9; skill/alias description preview "
        "`v9.9.9 — …`. `install.sh` `DEFAULT_VERSION` in lockstep.\n"
    )
    DOCS_ONLY = (
        "# Changelog\n\n"
        "## 9.9.9\n\n"
        "Docs wording only.\n\n"
        "- Docs: README badge color.\n"
        "- Packaging: VERSION 9.9.9; skill/alias description preview "
        "`v9.9.9 — …`. `install.sh` `DEFAULT_VERSION` in lockstep.\n"
    )
    UNPROVEN = (
        "# Changelog\n\n"
        "## 9.9.9\n\n"
        "Caption without proof.\n\n"
        "- Feature: did a thing.\n"
        "- Packaging: VERSION 9.9.9; skill/alias description preview "
        "`v9.9.9 — …`. `install.sh` `DEFAULT_VERSION` in lockstep.\n"
    )
    HISTORICAL_WITHOUT_PROOF = (
        "# Changelog\n\n"
        "## 9.9.9\n\n"
        "Current proven cut.\n\n"
        "- **Proof:** `PackagingBumpDiscipline` current heading.\n"
        "- Packaging: VERSION 9.9.9; skill/alias description preview "
        "`v9.9.9 — …`. `install.sh` `DEFAULT_VERSION` in lockstep.\n"
        "\n"
        "## 1.0.0\n\n"
        "- Feature: shipped before the Proof marker existed.\n"
    )

    def _stage(self, changelog: str, version: str = "9.9.9") -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="of-pack-bump-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "VERSION").write_text(version + "\n", encoding="utf-8")
        (tmp / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
        return tmp

    def test_repo_passes(self) -> None:
        self.assertEqual(PackagingBump.errors(ROOT), [])

    def test_cli_exits_zero_on_repo(self) -> None:
        script = ROOT / "scripts" / "check_packaging_bump.py"
        proc = run(ROOT, sys.executable, str(script), str(ROOT))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertIn(f"OK packaging bump {ver}", proc.stdout)

    def test_real_cut_plus_lockstep_passes(self) -> None:
        tmp = self._stage(self.REAL_CUT)
        self.assertEqual(PackagingBump.errors(tmp), [])

    def test_packaging_only_fails(self) -> None:
        tmp = self._stage(self.PACKAGING_ONLY)
        errs = PackagingBump.errors(tmp)
        self.assertTrue(any("packaging-only VERSION 9.9.9" in e for e in errs), errs)
        script = ROOT / "scripts" / "check_packaging_bump.py"
        proc = run(tmp, sys.executable, str(script), str(tmp))
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("packaging-only VERSION 9.9.9", proc.stderr)

    def test_duplicate_version_heading_fails(self) -> None:
        text = self.REAL_CUT + "\n## 9.9.9\n\n- **Again:** same cut twice.\n"
        tmp = self._stage(text)
        errs = PackagingBump.errors(tmp)
        self.assertTrue(any("duplicate VERSION 9.9.9" in e for e in errs), errs)

    def test_heading_mismatch_fails(self) -> None:
        tmp = self._stage(self.REAL_CUT, version="0.0.1")
        errs = PackagingBump.errors(tmp)
        self.assertTrue(
            any("first heading 9.9.9 != VERSION 0.0.1" in e for e in errs),
            errs,
        )

    def test_docs_only_current_fails(self) -> None:
        tmp = self._stage(self.DOCS_ONLY)
        errs = PackagingBump.errors(tmp)
        self.assertTrue(any("docs-only VERSION 9.9.9" in e for e in errs), errs)
        script = ROOT / "scripts" / "check_packaging_bump.py"
        proc = run(tmp, sys.executable, str(script), str(tmp))
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("docs-only VERSION 9.9.9", proc.stderr)

    def test_unproven_current_fails(self) -> None:
        tmp = self._stage(self.UNPROVEN)
        errs = PackagingBump.errors(tmp)
        self.assertTrue(any("unproven VERSION 9.9.9" in e for e in errs), errs)
        script = ROOT / "scripts" / "check_packaging_bump.py"
        proc = run(tmp, sys.executable, str(script), str(tmp))
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("unproven VERSION 9.9.9", proc.stderr)

    def test_historical_without_proof_still_ok(self) -> None:
        tmp = self._stage(self.HISTORICAL_WITHOUT_PROOF)
        self.assertEqual(PackagingBump.errors(tmp), [])

    def test_policy_docs_name_the_gate(self) -> None:
        contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        publish = (ROOT / "PUBLISH.md").read_text(encoding="utf-8")
        evals = (ROOT / "evals" / "README.md").read_text(encoding="utf-8")
        self.assertIn("One VERSION per real cut", contributing)
        self.assertIn("proven user-facing or kernel invariant", contributing)
        self.assertIn("10 tags/day", contributing)
        self.assertIn("check_packaging_bump.py", contributing)
        self.assertIn("PackagingBumpDiscipline", contributing)
        self.assertIn("one VERSION per real cut", publish)
        self.assertIn("proven invariant", publish)
        self.assertIn("10 tags/day", publish)
        self.assertIn("GitHub release tag", publish)
        self.assertIn("check_packaging_bump.py", publish)
        self.assertIn("PackagingBumpDiscipline", evals)
        self.assertIn("check_packaging_bump.py", evals)
        self.assertIn("proven invariant", evals)
        skill = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = skill.split("## What to type next", 1)[1].split(
            "## When to use", 1
        )[0]
        for text in (table, appendix):
            folded = text.casefold()
            self.assertIn("proven invariant", folded)
            self.assertIn("10-tags", folded)
            self.assertIn("check_packaging_bump.py", text)
            self.assertIn("**Proof:**", text)


class ReadmeProductSurface(unittest.TestCase):
    """README opens with problem → feature. Haken analogy stays below."""

    def test_use_cases_before_kernel_and_haken(self) -> None:
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        folded = text.casefold()
        use = text.index("# Typical problems")
        midflight = text.index("## Mid-flight, the plan can change without dying")
        install = text.index("## Install")
        kernel = text.index("## What the kernel enforces")
        haken = folded.index("haken")
        self.assertLess(use, midflight)
        self.assertLess(midflight, install)
        self.assertLess(use, install)
        self.assertLess(use, kernel)
        self.assertLess(use, haken)
        self.assertGreater(haken, kernel)
        self.assertIn("references/principles.md", text)
        self.assertIn("analogy, not a science claim", folded)
        kernel_block = text[kernel : text.index("## Generic mode")]
        self.assertIn("when work goes through `of`", kernel_block)
        self.assertIn("remain protocol", kernel_block)
        self.assertIn("slaving-by-contract", kernel_block.casefold())
        self.assertIn("not a jail", kernel_block.casefold())
        hero = text[:install]
        self.assertNotIn("budget.tokens", hero)
        for needle in (
            "Anyone can persist a plan. Only the leader may change it.",
            "The brief lives on disk as SPEC",
            "of resume",
            "of handoff",
            "Close is proof",
            "CLOSE.json",
            ".orderfield/",
            "When NOT to use OF",
            "## Mid-flight, the plan can change without dying",
            "You intervene.",
            "A child reports the field is wrong.",
            "A child finds something the plan missed.",
            "sibling fields",
            "cheap vs frontier",
            "A child residual cannot replace",
            "InitAskSkip",
            "Stay session",
        ):
            self.assertIn(needle, hero)
        self.assertIn("when not", hero.casefold())
        front = text[:use]
        self.assertIn("ORDERFIELD_REF=v", front)
        self.assertIn("--from-release", front)
        self.assertIn("~/.local/bin", front)
        self.assertNotIn("ORDERFIELD_ARCHIVE", front)
        self.assertNotIn("ORDERFIELD_SHA256SUMS", front)
        install_block = text[install:text.index("## Uninstall")]
        chunks = install_block.split("```")
        lead, first_fence = chunks[0], chunks[1]
        self.assertTrue(first_fence.startswith("bash"), first_fence[:20])
        self.assertIn("./install.sh", first_fence)
        self.assertIn("~/.local/bin", first_fence)
        self.assertIn("of doctor", first_fence)
        self.assertNotIn("ORDERFIELD_ARCHIVE", first_fence)
        self.assertNotIn("ORDERFIELD_SHA256SUMS", first_fence)
        self.assertNotIn("npx skills add pedroknigge/orderfield", first_fence)
        self.assertIn("SHA-256", lead)
        self.assertIn("unpinned", lead.casefold())
        self.assertIn("npx skills add", lead.casefold())
        self.assertIn("not", lead.casefold())
        self.assertIn("trusted", lead.casefold())
        npx_cmd = install_block.index("npx skills add pedroknigge/orderfield")
        self.assertLess(install_block.index("SHA256SUMS"), npx_cmd)
        self.assertLess(install_block.index("releases/download"), npx_cmd)
        self.assertLess(install_block.index("./install.sh"), npx_cmd)
        self.assertIn("first close", install_block.casefold())
        self.assertIn("unpinned", install_block.casefold())
        self.assertIn("not the trusted", install_block.casefold())
        self.assertIn("SHA-256", install_block)
        self.assertIn("PUBLISH.md", install_block)
        compared = text[text.index("## Compared-to"):]
        self.assertIn("planning-with-files", compared)
        self.assertIn("refuse_child_forge", compared)
        self.assertIn("authority kernel through `of`", compared)
        self.assertIn("cooperative CLI, not a jail", compared)
        skill = (ROOT / "references" / "kernel-1x.md").read_text(encoding="utf-8")
        appendix = SkillSurface.appendix(ROOT)
        self.assertIn("typical problems", skill.casefold())
        self.assertIn("mid-flight", skill.casefold())
        self.assertIn("planning-with-files", skill.casefold())
        self.assertIn("only the leader may change it", skill.casefold())
        self.assertIn("first close", skill.casefold())
        for surface, label in (
            (skill, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            folded = surface.casefold()
            self.assertIn("sha-256", folded, label)
            self.assertIn("unpinned", folded, label)
            self.assertIn("npx", folded, label)
            self.assertTrue(
                "not trusted" in folded or "not the trusted" in folded,
                f"{label} missing not-trusted",
            )
        self.assertIn("planning-with-files", appendix.casefold())
        self.assertIn("when work goes through `of`", skill)
        self.assertIn("remain protocol", skill)
        self.assertIn("slaving-by-contract through `of`", appendix)
        self.assertIn("not a jail", appendix.casefold())


class FieldEvidenceHonesty(unittest.TestCase):
    """In-repo lab proof is re-runnable; external dogfood stays Partial."""

    LAB = "in-repo lab"
    EVAL = "of eval --strict --kernel"
    PARTIAL = "external dogfood stays partial (c-153)"
    NO_INVENT = "do not invent case studies"
    LAB_SURFACES = (
        "references/skill-appendix.md",
        "README.md",
        "docs/external-brief.md",
    )

    @staticmethod
    def surfaces() -> dict[str, str]:
        return {
            "SKILL.md": SkillSurface.core(ROOT),
            "references/skill-appendix.md": SkillSurface.appendix(ROOT),
            "README.md": (ROOT / "README.md").read_text(encoding="utf-8"),
            "docs/external-brief.md": (ROOT / "docs" / "external-brief.md").read_text(
                encoding="utf-8"
            ),
        }

    def test_surfaces_teach_lab_vs_partial_dogfood(self) -> None:
        for rel, text in self.surfaces().items():
            folded = text.casefold()
            self.assertIn(self.LAB, folded, rel)
            self.assertIn(self.PARTIAL, folded, rel)
            self.assertIn(self.NO_INVENT, folded, rel)
            if rel in self.LAB_SURFACES:
                self.assertIn(self.EVAL, text, rel)

    def test_hot_path_does_not_teach_eval_as_next(self) -> None:
        """Lean-audit: kernel eval stays; SKILL/alias do not teach it as next."""
        core = SkillSurface.core(ROOT)
        table = core.split("## What to type next", 1)[1].split("## When to use", 1)[0]
        self.assertNotIn("of eval", table)
        self.assertNotIn("of eval", SkillSurface.alias(ROOT))
        self.assertIn(self.EVAL, SkillSurface.appendix(ROOT))

    def test_claims_matrix_keeps_external_dogfood_partial(self) -> None:
        matrix = (ROOT / "docs" / "audit" / "claims-matrix.md").read_text(
            encoding="utf-8"
        )
        self.assertRegex(
            matrix,
            r"\| C-153 \|.*\| normal \| Partial \|",
        )
        self.assertIn("in-repo lab", matrix.casefold())
        self.assertIn("no invented customers", matrix.casefold())


class SkillLeaderInitiative(unittest.TestCase):
    """Leader must propose cheap vs frontier in chat before a multi-role pack."""

    def test_skill_proposes_before_pack_and_alias_mirrors(self) -> None:
        skill = (ROOT / "references" / "kernel-1x.md").read_text(encoding="utf-8")
        alias = (ROOT / "references" / "kernel-1x-alias.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        table = skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]
        propose_at = table.casefold().index("propose in chat")
        pack_at = table.index("--model-tier")
        self.assertLess(propose_at, pack_at)
        self.assertIn("must propose", skill.casefold())
        self.assertIn("never silent switch", skill.casefold())
        hero = readme[: readme.index("## Install")]
        self.assertIn("cheap vs frontier", hero.casefold())
        self.assertIn("confirm", hero.casefold())


class SkillHarnessAsk(unittest.TestCase):
    """Leader must ask same-harness vs multi-harness mix before pack."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    @staticmethod
    def folded(text: str) -> str:
        return text.casefold()

    def test_skill_asks_before_pack_and_alias_mirrors(self) -> None:
        skill = (ROOT / "references" / "kernel-1x.md").read_text(encoding="utf-8")
        alias = (ROOT / "references" / "kernel-1x-alias.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        table = self.folded(self.table(skill))
        ask_at = table.index("ask in chat")
        detect_at = table.index("of detect")
        self.assertLess(ask_at, detect_at)
        self.assertIn("same-harness", table)
        self.assertIn("multi-harness", table)
        self.assertIn("must ask", self.folded(skill))
        self.assertIn("never silent mix", self.folded(skill))
        hero = self.folded(readme[: readme.index("## Install")])
        self.assertIn("same-harness", hero)
        self.assertIn("multi-harness", hero)
        self.assertIn("of detect", hero)


class SkillModelCatalogConsult(unittest.TestCase):
    """Leader consults the living catalog before cheap/frontier or mix."""

    def test_skill_consults_catalog_before_propose_and_alias_mirrors(self) -> None:
        skill = (ROOT / "references" / "kernel-1x.md").read_text(encoding="utf-8")
        alias = (ROOT / "references" / "kernel-1x-alias.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        table = skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]
        folded = table.casefold()
        consult_at = folded.index("consult")
        propose_at = folded.index("propose in chat")
        ask_at = folded.index("ask in chat")
        self.assertLess(consult_at, propose_at)
        self.assertLess(consult_at, ask_at)
        self.assertIn("model-catalog", folded)
        self.assertIn("headroom", table)
        self.assertIn("sin dato", table)
        self.assertIn("smarter", folded)
        self.assertNotIn("budget.tokens", folded)
        hero = readme[: readme.index("## Install")].casefold()
        self.assertIn("model catalog", hero)
        self.assertIn("cheap vs frontier", hero)

    def test_live_discovery_precedes_any_model_recommendation(self) -> None:
        for path in ("references/kernel-1x.md", "references/skill-appendix.md", "references/adapters.md",
                     "docs/model-catalog.md", "README.md"):
            with self.subTest(path=path):
                text = (
                    SkillSurface.appendix(ROOT)
                    if path == "references/skill-appendix.md"
                    else (ROOT / path).read_text(encoding="utf-8")
                )
                self.assertIn("of models --adapter HARNESS --json", text)
                self.assertIn("last_checked", text)
        doc = (ROOT / "docs/model-catalog.md").read_text(encoding="utf-8")
        self.assertIn("tier_source", doc)
        self.assertIn("price_source", doc)
        self.assertIn("Provider order is preserved", doc)


class ModelCatalogHonesty(unittest.TestCase):
    """Catalog is sourced or unknown. Not IQ ranks. Not budget.tokens."""

    def test_catalog_is_honest_and_lockstep(self) -> None:
        from of.model_catalog import ModelCatalog

        errors = ModelCatalog.errors(ROOT)
        self.assertEqual(errors, [])
        doc = ModelCatalog.load(ROOT)
        models = ModelCatalog.models(doc)
        self.assertGreaterEqual(len(models), 8)
        harnesses = {str(row["harness"]) for row in models}
        for name in ("claude", "codex", "cursor", "grok", "agy"):
            self.assertIn(name, harnesses)
        known = [row for row in models if row.get("price_known")]
        self.assertTrue(known)
        unknown = [row for row in models if not row.get("price_known")]
        self.assertTrue(unknown)

    def test_doctor_prints_advisory_pointer(self) -> None:
        from of.model_catalog import ModelCatalog

        lines = ModelCatalog.doctor_lines()
        self.assertTrue(any("model-catalog.md" in line for line in lines))
        self.assertTrue(any("not a token budget" in line for line in lines))
        self.assertFalse(any("of catalog" in line for line in lines))

    def test_agy_rows_are_the_gemini_4_cli_identifiers(self) -> None:
        from of.model_catalog import ModelCatalog

        doc = ModelCatalog.load(ROOT)
        agy = [row for row in ModelCatalog.models(doc) if row.get("harness") == "agy"]
        self.assertEqual(
            [row["model_id"] for row in agy],
            [
                "gemini-4-neon",
                "gemini-4-carbon",
                "gemini-4-argon",
                "gemini-4-hydrogen",
            ],
        )
        for row in agy:
            self.assertEqual(row["last_checked"], "2026-11-25")
            self.assertFalse(row["price_known"])
            self.assertEqual(row["price_public"], "unknown")
            self.assertEqual(row["source_id"], "agy-models")
        text = (ROOT / "docs" / "model-catalog.md").read_text(encoding="utf-8")
        for stale in ("gemini-2.5-flash", "gemini-3.8-flash", "gemini-3.1-pro"):
            self.assertNotIn(stale, text)
        self.assertIn("https://antigravity.google/docs/models/", text)
        self.assertIn("https://antigravity.google/docs/cli/headless/", text)
        self.assertIn("https://antigravity.google/docs/enterprise/", text)


class AdapterDetectHonesty(unittest.TestCase):
    """After mix ask, leader surfaces present/missing/PATH≠auth. Not login."""

    def test_skill_and_alias_teach_detect_honesty(self) -> None:
        skill = (ROOT / "references" / "kernel-1x.md").read_text(encoding="utf-8")
        alias = (ROOT / "references" / "kernel-1x-alias.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        table = skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]
        folded = table.casefold()
        detect_at = folded.index("of detect")
        self.assertLess(detect_at, folded.index("present"))
        self.assertLess(detect_at, folded.index("missing"))
        self.assertIn("path≠auth", folded)
        self.assertIn("never claim login", folded)
        hero = readme[: readme.index("## Install")].casefold()
        self.assertIn("present", hero)
        self.assertIn("missing", hero)
        self.assertIn("path≠auth", hero)
        self.assertIn("login", hero)


class SkillSpawnAdapterMissing(unittest.TestCase):
    """SKILL / alias / appendix teach present:none HOLD. #273."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_zero_adapter_hold(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("present:none", table)
        self.assertIn("hold", table)
        self.assertIn("do not pack a second child", table)
        self.assertIn("handoff-to-self", table)
        self.assertIn("spawned wave", table)
        appendix_fold = appendix.casefold()
        self.assertIn("spawnadaptermissing", appendix_fold)
        self.assertIn("present:none", appendix_fold)
        self.assertIn("not silent", appendix_fold)
        self.assertIn("mode=handoff", appendix_fold)
        self.assertIn("spawned child wave", appendix_fold)
        self.assertIn("single-session only", appendix_fold)
        self.assertIn("multi-agent dogfood", appendix_fold)
        self.assertNotIn("of continue", appendix_fold)
        self.assertLessEqual(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_MAX_BYTES
        )


class HardnessDetectAuthWorktree(unittest.TestCase):
    """C-015/C-016 stay Partial: detect ≠ auth; worktree is not a jail."""

    DETECT = ("credentials", "session authority")
    WORKTREE = ("honesty surface", "not a jail")
    OVERCLAIM = "already authenticated"

    @staticmethod
    def surfaces() -> dict[str, str]:
        return {
            "SKILL.md": SkillSurface.core(ROOT),
            "references/skill-appendix.md": SkillSurface.appendix(ROOT),
            "README.md": (ROOT / "README.md").read_text(encoding="utf-8"),
            "docs/architecture.md": (ROOT / "docs" / "architecture.md").read_text(
                encoding="utf-8"
            ),
        }

    @staticmethod
    def folded(text: str) -> str:
        return text.casefold()

    def test_surfaces_teach_detect_not_auth(self) -> None:
        for rel, text in self.surfaces().items():
            folded = self.folded(text)
            for needle in self.DETECT:
                self.assertIn(needle, folded, f"{rel} missing {needle}")
            compact = folded.replace("-", " ")
            self.assertNotIn(self.OVERCLAIM, compact, rel)

    def test_surfaces_teach_worktree_honesty(self) -> None:
        for rel, text in self.surfaces().items():
            folded = self.folded(text)
            self.assertTrue(
                "honesty surface" in folded or "honesty surfaces" in folded,
                f"{rel} missing honesty surface",
            )
            self.assertIn("not a jail", folded, rel)
        for rel in (
            "references/skill-appendix.md",
            "README.md",
            "docs/architecture.md",
            "CHILD.md",
        ):
            body = (
                SkillSurface.appendix(ROOT)
                if rel == "references/skill-appendix.md"
                else (ROOT / rel).read_text(encoding="utf-8")
            )
            folded = self.folded(body)
            self.assertIn("security guarantee", folded, rel)

    def test_doctor_names_credentials_not_session(self) -> None:
        ops = (ROOT / "scripts" / "of" / "cli" / "ops.py").read_text(encoding="utf-8")
        self.assertIn(
            "PATH is not auth, credentials, or session authority",
            ops,
        )
        detect = (ROOT / "scripts" / "of_adapters.py").read_text(encoding="utf-8")
        self.assertIn("Not credentials or session authority", detect)

    def test_claims_matrix_keeps_partials(self) -> None:
        matrix = (ROOT / "docs" / "audit" / "claims-matrix.md").read_text(
            encoding="utf-8"
        )
        self.assertRegex(matrix, r"\| C-015 \|.*\| normal \| Partial \|")
        self.assertRegex(matrix, r"\| C-016 \|.*\| normal \| Partial \|")
        self.assertIn("credentials/session authority", matrix.casefold())
        self.assertIn("honesty surface", matrix.casefold())


class SkillFrontmatterQuoted:
    """Strict YAML-ish frontmatter load. description/compatibility must be quoted."""

    MUST_QUOTE = ("description", "compatibility")

    @staticmethod
    def block(text: str) -> str:
        if not text.startswith("---\n"):
            raise ValueError("missing opening ---")
        end = text.find("\n---\n", 4)
        if end < 0:
            raise ValueError("missing closing ---")
        return text[4:end]

    @staticmethod
    def unescape_dq(inner: str) -> str:
        out: list[str] = []
        esc = False
        for ch in inner:
            if esc:
                mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
                if ch not in mapping:
                    raise ValueError(f"unknown escape \\{ch}")
                out.append(mapping[ch])
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                raise ValueError("unescaped quote in double-quoted scalar")
            else:
                out.append(ch)
        if esc:
            raise ValueError("dangling escape")
        return "".join(out)

    @classmethod
    def parse_value(cls, key: str, raw: str) -> object:
        raw = raw.strip()
        if raw == "":
            return {}
        if raw.startswith('"'):
            if len(raw) < 2 or not raw.endswith('"'):
                raise ValueError(f"{key}: unclosed double quote")
            return cls.unescape_dq(raw[1:-1])
        if key in cls.MUST_QUOTE:
            raise ValueError(f"{key} must be double-quoted")
        if ":" in raw or "—" in raw:
            raise ValueError(f"{key}: unquoted scalar contains : or em dash")
        return raw

    @classmethod
    def load(cls, text: str) -> dict:
        data: dict = {}
        nest: dict | None = None
        for line in cls.block(text).splitlines():
            if not line.strip():
                continue
            if line.startswith("  ") and nest is not None:
                if ":" not in line:
                    raise ValueError(f"bad nested line: {line}")
                key, _, rest = line.strip().partition(":")
                nest[key] = cls.parse_value(key, rest)
                continue
            nest = None
            if ":" not in line or line.startswith(" "):
                raise ValueError(f"bad line: {line}")
            key, _, rest = line.partition(":")
            val = rest.strip()
            if val == "":
                nest = {}
                data[key] = nest
                continue
            data[key] = cls.parse_value(key, rest)
        return data


class VersionedDescription(unittest.TestCase):
    def test_description_preview_starts_with_version(self) -> None:
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(f'description: "v{ver}.', skill)
        self.assertIn("Use when", skill)


class SkillFrontmatterQuotedGate(unittest.TestCase):
    """Unquoted em dash / colons skip the skill in agy. Quoted form must load."""

    def test_live_skills_strict_load(self) -> None:
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        for rel in ("SKILL.md", "of/SKILL.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            data = SkillFrontmatterQuoted.load(text)
            self.assertIsInstance(data["description"], str, rel)
            self.assertTrue(data["description"].startswith(f"v{ver}."), rel)
            self.assertIn("Use when", data["description"], rel)
            if rel == "SKILL.md":
                self.assertIn("compatibility", data)
                self.assertIsInstance(data["compatibility"], str)
                self.assertIn("3.11", data["compatibility"])
            meta = data.get("metadata")
            self.assertIsInstance(meta, dict, rel)
            self.assertEqual(meta.get("version"), ver, rel)

    def test_unquoted_emdash_colon_description_refused(self) -> None:
        bad = (
            "---\n"
            "name: orderfield\n"
            "description: v0.7.54 — Gaps as prose: of contrast --diff.\n"
            "compatibility: Requires Python 3.11+.\n"
            "---\n# body\n"
        )
        with self.assertRaises(ValueError) as ctx:
            SkillFrontmatterQuoted.load(bad)
        self.assertIn("must be double-quoted", str(ctx.exception))

    def test_quoted_colon_emdash_round_trip(self) -> None:
        good = (
            '---\n'
            'name: orderfield\n'
            'description: "v0.7.54 — Gaps as prose: of contrast --diff."\n'
            'compatibility: "Requires Python 3.11+."\n'
            'metadata:\n'
            '  version: "0.7.54"\n'
            '---\n# body\n'
        )
        data = SkillFrontmatterQuoted.load(good)
        self.assertEqual(
            data["description"], "v0.7.54 — Gaps as prose: of contrast --diff."
        )
        self.assertEqual(data["compatibility"], "Requires Python 3.11+.")
        self.assertEqual(data["metadata"]["version"], "0.7.54")


class RepositoryAliasSkill(unittest.TestCase):
    def _install(self) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="of-alias-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run(tmp, "bash", str(INSTALL), str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return tmp

    def test_alias_installed_next_to_skill(self) -> None:
        tmp = self._install()
        alias = tmp / ".agents" / "skills" / "of" / "SKILL.md"
        self.assertTrue(alias.is_file(), alias)
        body = alias.read_text(encoding="utf-8")
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertIn("name: of", body)
        self.assertIn(f'description: "v{ver}.', body)
        self.assertIn("Use when", body)
        self.assertIn("alias-of: orderfield", body)
        self.assertIn("../orderfield/SKILL.md", body)
        self.assertEqual(body, (ROOT / "of" / "SKILL.md").read_text(encoding="utf-8"))

    def test_source_package_owns_npx_discoverable_alias(self) -> None:
        alias = ROOT / "of" / "SKILL.md"
        self.assertTrue(alias.is_file(), alias)
        body = alias.read_text(encoding="utf-8")
        self.assertTrue(body.startswith("---\nname: of\n"))
        self.assertIn("alias-of: orderfield", body)
        self.assertIn("Do not trigger for a harness name alone", body)

    def test_uninstall_removes_alias_too(self) -> None:
        tmp = self._install()
        alias_dir = tmp / ".agents" / "skills" / "of"
        self.assertTrue(alias_dir.is_dir())
        proc = run(tmp, "bash", str(INSTALL), "--uninstall", "--root", str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertFalse(alias_dir.exists())
        self.assertFalse((tmp / ".agents" / "skills" / "orderfield").exists())


class MortalInstallDemo(unittest.TestCase):
    """One-sitting wrap of install.sh + of doctor. docs/demo/mortal-install.sh."""

    SCRIPT = ROOT / "docs" / "demo" / "mortal-install.sh"

    def test_hermetic_root_doctor_ok_and_names_disk_contract(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-mortal-install-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertTrue(self.SCRIPT.is_file(), self.SCRIPT)
        proc = run(ROOT, "bash", str(self.SCRIPT), "--root", str(tmp))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("doctor        ok", proc.stdout)
        self.assertNotIn("doctor        WARN", proc.stdout)
        self.assertNotIn("doctor        FAIL", proc.stdout)
        self.assertIn("disk contract", proc.stdout)
        self.assertIn(".orderfield/", proc.stdout)
        self.assertIn("of resume", proc.stdout)
        self.assertIn("process supervisor", proc.stdout)
        self.assertIn("of merge", proc.stdout)
        self.assertIn("mortal-install  ok", proc.stdout)
        dest = tmp / ".agents" / "skills" / "orderfield"
        self.assertTrue((dest / "SKILL.md").is_file(), proc.stdout)
        self.assertTrue((dest / "scripts" / "of.py").is_file())
        link = tmp / ".local" / "bin" / "of"
        self.assertTrue(link.is_symlink(), proc.stdout)
        self.assertEqual(link.resolve(), (dest / "scripts" / "of.py").resolve())

    def test_refuses_without_explicit_target(self) -> None:
        proc = run(ROOT, "bash", str(self.SCRIPT))
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("--root", proc.stderr)
        self.assertIn("--global", proc.stderr)

    def test_refuses_detached_script_without_tree(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-mortal-lone-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        lone = tmp / "mortal-install.sh"
        lone.write_text(self.SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
        proc = run(tmp, "bash", str(lone), "--root", str(tmp / "dest"))
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("extracted release tree", proc.stderr)
        self.assertIn("PUBLISH.md", proc.stderr)


class SkillRespawnInFlight(unittest.TestCase):
    """SKILL teaches leftover residual does not hide a started-only re-spawn."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_leftover_residual(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("leftover residual", table)
        self.assertIn("started-only", table)
        self.assertIn("re-spawn", table)
        appendix_fold = appendix.casefold()
        self.assertIn("leftover residual", appendix_fold)
        self.assertIn("started-only", appendix_fold)
        self.assertIn("re-spawn", appendix_fold)


class SkillEmptyWavePhase(unittest.TestCase):
    """SKILL teaches empty-wave of phase without --force. #166."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_empty_wave_phase(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("empty current wave", table)
        self.assertIn("of phase", table)
        self.assertIn("nothing to integrate", table)
        self.assertIn("do not `--force`", table)
        self.assertIn("packets still require integrate", table)
        appendix_fold = appendix.casefold()
        self.assertIn("packed_children", appendix_fold)
        self.assertIn("nothing to integrate", appendix_fold)
        self.assertIn("do not `--force`", appendix_fold)
        self.assertIn("skip-cut", appendix_fold)


class SkillResumeRecompute(unittest.TestCase):
    """SKILL teaches resume INTEGRATE --RECOMPUTE when the report digest drifted."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_resume_recompute(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("integrate --recompute", table)
        self.assertIn("digest drifted", table)
        self.assertIn("do not next-wave", table)
        appendix_fold = appendix.casefold()
        self.assertIn("integrate --recompute", appendix_fold)
        self.assertIn("integrationdigest", appendix_fold)
        self.assertIn("session_id", appendix_fold)
        source = (ROOT / "scripts" / "of" / "regime.py").read_text(encoding="utf-8")
        self.assertIn("class IntegrationDigest:", source)


class SkillClosedScratch(unittest.TestCase):
    """SKILL teaches successful close wipes work/scratch."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_wipe_on_close(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("wipes scratch", table)
        self.assertIn("successful close", table)
        appendix_fold = appendix.casefold()
        self.assertIn("closedscratch", appendix_fold)
        self.assertIn("work/scratch", appendix_fold)
        self.assertIn("closed-ephemeral", appendix_fold)
        source = (ROOT / "scripts" / "of" / "retain.py").read_text(encoding="utf-8")
        self.assertIn("class ClosedScratch:", source)


class SkillAuditPressure(unittest.TestCase):
    """SKILL teaches gc / shrink before close when audit is OVER."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_gc_before_close(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("audit over", table)
        self.assertIn("of gc --audit", table)
        self.assertIn("plan-only", table)
        self.assertIn("before", table)
        self.assertIn("of close", table)
        self.assertIn("not fail", table)
        self.assertIn("not a close gate", table)
        appendix_fold = appendix.casefold()
        self.assertIn("auditpressure", appendix_fold)
        self.assertIn("of gc --audit", appendix_fold)
        self.assertIn("plan-only", appendix_fold)
        self.assertIn("before close", appendix_fold)
        source = (ROOT / "scripts" / "of" / "retain.py").read_text(encoding="utf-8")
        self.assertIn("class AuditPressure:", source)


class SkillPlanDocSync(unittest.TestCase):
    """SKILL teaches Mode A default vs Mode B dump+ask for cited plan docs."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_modes_and_findings(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("docs/plans", table)
        self.assertIn("mode a default", table)
        self.assertIn("owns_path", table)
        self.assertIn("mode b", table)
        self.assertIn("ask", table)
        self.assertIn("plandocsync", table)
        self.assertIn("not a close gate", table)
        self.assertIn("project finding", table)
        appendix_fold = appendix.casefold()
        self.assertIn("plandocsync", appendix_fold)
        self.assertIn("mode a default", appendix_fold)
        self.assertIn("same turn", appendix_fold)
        self.assertIn("mode b", appendix_fold)
        self.assertIn("docs_sync.md", appendix_fold)
        self.assertIn("project finding", appendix_fold)
        self.assertIn("not a consent ask", appendix_fold)
        source = (ROOT / "scripts" / "of" / "regime.py").read_text(encoding="utf-8")
        self.assertIn("class PlanDocSync:", source)


class SkillPlanFirstOrder(unittest.TestCase):
    """SKILL teaches high effort on ORDER; medium implementer slices."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_plan_first(self) -> None:
        core = SkillSurface.core(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("incoming plan", table)
        self.assertIn("high effort on order", table)
        self.assertIn("medium", table)
        self.assertIn("plan_cover", table)
        self.assertIn("re-architect", table)
        self.assertIn("owns-requirement", table)
        self.assertIn("cite the path", table)
        self.assertIn("@folder", table)
        self.assertIn("chat paste", table)
        self.assertIn("fail-closed", table)
        appendix_fold = appendix.casefold()
        self.assertIn("plan_cover", appendix_fold)
        self.assertIn("high effort on order", appendix_fold)
        self.assertIn("tracer", appendix_fold)
        self.assertIn("chat paste", appendix_fold)
        self.assertIn("@folder", appendix_fold)
        self.assertIn("fail-closed", appendix_fold)
        for cherry in (
            "architect",
            "sequence-verifiable-units",
            "encode-lessons-in-structure",
            "blast-radius",
            "prove-it-works",
            "attack-the-premise",
        ):
            self.assertIn(cherry, appendix_fold, cherry)
        slave = (ROOT / "CHILD.md").read_text(encoding="utf-8").casefold()
        self.assertIn("re-architect", slave)
        self.assertIn("medium", slave)
        source = (ROOT / "scripts" / "of" / "regime.py").read_text(encoding="utf-8")
        self.assertIn("class PlanCoverage:", source)
        self.assertIn("class PlanIngress:", source)


class SkillPlanIngress(unittest.TestCase):
    """SKILL teaches three ingress modes + materialize+fidelity before pack."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_child_teach_three_modes(self) -> None:
        core = SkillSurface.core(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        alias = SkillSurface.alias(ROOT)
        table = self.table(core).casefold()
        for needle in (
            "folder",
            "chat",
            "prompt",
            "materialize",
            "fidelity",
            "before pack",
            "plan_source",
            "verbatim",
            "plan_fidelity",
        ):
            self.assertIn(needle, table, needle)
        appendix_fold = appendix.casefold()
        self.assertIn("planingress", appendix_fold)
        self.assertIn("plan_fidelity", appendix_fold)
        self.assertIn("verbatim", appendix_fold)
        self.assertIn("chat-capture", appendix_fold)
        alias_fold = alias.casefold()
        self.assertIn("folder", alias_fold)
        self.assertIn("chat", alias_fold)
        self.assertIn("prompt", alias_fold)
        child = (ROOT / "CHILD.md").read_text(encoding="utf-8").casefold()
        self.assertIn("do not invent a parallel plan", child)
        source = (ROOT / "scripts" / "of" / "regime.py").read_text(encoding="utf-8")
        self.assertIn("class PlanIngress:", source)


class SkillPlanWriteBack(unittest.TestCase):
    """SKILL teaches surgical plan write-back after green collect."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_appendix_slave_teach_writeback(self) -> None:
        core = SkillSurface.core(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("write-back", table)
        self.assertIn("ownedwrite", table)
        self.assertIn("hitl", table)
        self.assertIn("docs_sync=done", table)
        self.assertIn("skip", table)
        appendix_fold = appendix.casefold()
        self.assertIn("planwriteback", appendix_fold)
        self.assertIn("write-back", appendix_fold)
        self.assertIn("shipped", appendix_fold)
        self.assertIn("ownedwrite", appendix_fold)
        slave = (ROOT / "CHILD.md").read_text(encoding="utf-8").casefold()
        self.assertIn("plan_write skip", slave)
        self.assertIn("do not rewrite the whole plan", slave)
        source = (ROOT / "scripts" / "of" / "regime.py").read_text(encoding="utf-8")
        self.assertIn("class PlanWriteBack:", source)


class SkillPstackCherries(unittest.TestCase):
    """Appendix + SLAVE teach pstack-shaped pack/plan cherries. Skill-only."""

    FORBIDDEN_CLONE = (
        "orch.ts",
        "frontier.json",
        "preferences.md",
        "of merge",
        "budget.tokens",
    )

    def test_appendix_slave_teach_five_cuts(self) -> None:
        appendix = SkillSurface.appendix(ROOT)
        slave = (ROOT / "CHILD.md").read_text(encoding="utf-8")
        alias = SkillSurface.alias(ROOT)
        appendix_fold = appendix.casefold()
        slave_fold = slave.casefold()
        self.assertIn("throughput checkpoint", appendix_fold)
        for bullet in (
            "Blocking first steps",
            "Independent workstreams",
            "Shared mutable state",
            "Smallest safe decomposition",
        ):
            self.assertIn(bullet, appendix, bullet)
        self.assertIn("`--owns-path`", appendix)
        self.assertIn("path independence is not dependency independence", appendix_fold)
        for field in (
            "GOAL",
            "SCOPE",
            "CONTEXT",
            "ACCEPTANCE",
            "VERIFY",
            "TIMEBOX",
            "FORBIDDEN",
            "REPORT",
        ):
            self.assertIn(field, appendix, field)
            self.assertIn(field, slave, field)
        self.assertIn("budget.seconds", appendix)
        self.assertIn("removed in 0.9.12", appendix_fold)
        self.assertIn("file/SPEC pointers, never the parent transcript", appendix)
        self.assertIn("done-because-of", appendix_fold)
        self.assertIn("done-because-of", slave_fold)
        self.assertIn("Files · Build · You see", appendix)
        self.assertIn("Files · Build · You see", slave)
        self.assertIn("ten-live-lanes", appendix_fold)
        self.assertIn("`act` / `consider` / `noted` / `dismissed`", appendix)
        self.assertIn("`act` / `consider` / `noted` / `dismissed`", slave)
        self.assertIn("escalate_up", appendix)
        self.assertIn("escalate_up", slave)
        self.assertIn("proposed_patch.notes", appendix)
        self.assertIn("mode a default", appendix_fold)
        self.assertIn("constraints-add", appendix_fold)
        self.assertIn("of learn --protocol", appendix)
        for needle in self.FORBIDDEN_CLONE:
            self.assertNotIn(needle, slave)
        self.assertNotIn("orch.ts", appendix)
        self.assertNotIn("frontier.json", appendix)
        self.assertNotIn("preferences.md", appendix)


class SkillArtifactProve(unittest.TestCase):
    """Published artifact before FACTIBLE. CUMPLE+bed-overlap fails. No of prove."""

    CLEAN = """required_window: 08:00-12:00

| id | bed | start | end |
| P07 | R1 | 08:00 | 10:00 |
| P15 | R2 | 09:30 | 11:00 |

## A
FACTIBLE

## D
CUMPLE

## F
occupancy 08:00-12:00
08:00-10:00 R1 P07
09:30-11:00 R2 P15
"""

    HONEST_FAIL = """required_window: 08:00-12:00

| id | bed | start | end |
| P07 | R1 | 08:00 | 10:00 |
| P15 | R1 | 09:30 | 11:00 |

## A
INFACTIBLE

## D
ROMPE bed R1 P07 and P15

## F
occupancy 08:00-12:00
09:30-10:00 R1 P07 and P15
"""

    def test_core_alias_appendix_name_published_artifact_hook(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        self.assertEqual(
            ArtifactProve.teaching_errors(core, alias, appendix),
            [],
        )
        self.assertEqual(ArtifactProve.appendix_text(ROOT), appendix)
        table = core.split("## What to type next", 1)[1].split("## When to use", 1)[0]
        self.assertIn("published_artifact", table)
        self.assertIn("collect fail-closed", table.casefold())
        self.assertIn("published_artifact", appendix)
        self.assertNotRegex(core, r"(?<![Nn]ot )`of prove`")

    def test_collect_hook_fails_closed_without_product_bytes(self) -> None:
        residual = {
            "status": "done",
            "result_ref": ".orderfield/work/scratch/e1/result.md",
            "residual": {"evidence": "FACTIBLE\nCUMPLE"},
        }
        self.assertTrue(ArtifactProve.applies(residual))
        errors = ArtifactProve.errors(residual, ROOT)
        self.assertTrue(errors, errors)
        self.assertTrue(
            any("published artifact missing" in err for err in errors),
            errors,
        )

    def test_cumple_with_bed_overlap_fails(self) -> None:
        fixture = (ROOT / ArtifactProve.FIXTURE).read_text(encoding="utf-8")
        rows = ArtifactProve.parse_rows(fixture)
        self.assertEqual(
            ArtifactProve.overlaps(rows),
            [("P07", "P15", "R1")],
        )
        errors = ArtifactProve.claim_errors(fixture)
        self.assertTrue(
            any("overlap" in err for err in errors),
            errors,
        )
        self.assertTrue(
            any("occupancy" in err for err in errors),
            errors,
        )

    def test_teaching_page_without_published_duty_fails(self) -> None:
        fake = (
            "## What to type next\n"
            "| Disk says | You type |\n"
            "| claim FACTIBLE | D said CUMPLE |\n"
            "## When to use\n"
        )
        errs = ArtifactProve.teaching_errors(fake, fake, fake)
        self.assertTrue(errs, errs)
        self.assertTrue(
            any("published_artifact" in e for e in errs),
            errs,
        )

    def test_clean_schedule_and_honest_fail_pass(self) -> None:
        self.assertEqual(ArtifactProve.claim_errors(self.CLEAN), [])
        self.assertEqual(ArtifactProve.claim_errors(self.HONEST_FAIL), [])

    def test_script_refuses_overlap_fixture(self) -> None:
        proc = run(
            ROOT,
            sys.executable,
            str(ROOT / "scripts" / "skill_artifact_prove.py"),
            str(ROOT / ArtifactProve.FIXTURE),
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("overlap", proc.stderr.casefold())
        self.assertNotIn("of prove", proc.stderr.casefold())

    def test_present_oracle_does_not_crash_done_residual(self) -> None:
        from of.pack import skill_artifact_prove_errors

        errs = skill_artifact_prove_errors({"status": "done", "evidence": ""}, ROOT)
        self.assertIsInstance(errs, list)

    def test_missing_oracle_warns_and_skips(self) -> None:
        import of.pack as pack

        pack._ARTIFACT_PROVE_WARNED = False
        missing = ROOT / "scripts" / "no-such-skill-artifact-prove.py"
        buf = __import__("io").StringIO()
        old = sys.stderr
        sys.stderr = buf
        try:
            errs = pack.skill_artifact_prove_errors(
                {"status": "done"},
                ROOT,
                module_path=missing,
            )
        finally:
            sys.stderr = old
        self.assertEqual(errs, [])
        self.assertIn("skill_artifact_prove missing", buf.getvalue())


class SkillCollectNextIntegrate(unittest.TestCase):
    """After successful collect, printed next is INTEGRATE. #204."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_integrate_after_collect(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("resume next `integrate`", table)
        appendix_fold = appendix.casefold()
        self.assertIn("next=integrate", appendix_fold)
        self.assertIn("do not collect again", appendix_fold)
        self.assertIn("collectready", appendix_fold)
        self.assertIn("invalid=0", appendix_fold)
        source = (ROOT / "scripts" / "of" / "field.py").read_text(encoding="utf-8")
        self.assertIn("class CollectReady:", source)
        self.assertIn("ACTION = \"integrate\"", source)


class SkillWaveEndTriage(unittest.TestCase):
    """Wave-end / pre-close surplus: ask, do not auto-promote leftovers."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_slave_teach_wave_end_triage(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        slave = (ROOT / "CHILD.md").read_text(encoding="utf-8")
        table = self.table(core).casefold()
        self.assertIn("after close", table)
        self.assertIn("not between waves", table)
        self.assertIn("of learn", table)
        self.assertIn("--protocol", table)
        self.assertIn("--promote", table)
        self.assertIn("docs/plans", table)
        self.assertIn("of issue", table)
        self.assertIn("plandocsync", table)
        self.assertIn("not auto-promote", table)
        self.assertIn("not a new close gate", table)
        self.assertIn("must ask", table)
        appendix_fold = appendix.casefold()
        self.assertIn("wave-end / pre-close surplus", appendix_fold)
        self.assertIn("not auto-promote-all", appendix_fold)
        self.assertIn("of learn --list", appendix_fold)
        self.assertIn("--protocol", appendix_fold)
        self.assertIn("--promote", appendix_fold)
        self.assertIn("docs/plans", appendix_fold)
        self.assertIn("of issue", appendix_fold)
        self.assertIn("mode a", appendix_fold)
        self.assertIn("mode b", appendix_fold)
        self.assertIn("driveafterintegrate", appendix_fold)
        self.assertIn("not a close gate", appendix_fold)
        self.assertIn("not a new verb", appendix_fold)
        self.assertIn("chat vapor", appendix_fold)
        slave_fold = slave.casefold()
        self.assertIn("wave-end", slave_fold)
        self.assertIn("do not expect auto-promote", slave_fold)
        self.assertIn("issue.md", slave_fold)
        self.assertIn("docs_sync.md", slave_fold)
        self.assertIn("die with the field", slave_fold)
        self.assertNotIn("of triage", core.casefold())
        self.assertNotIn("of triage", appendix_fold)
        self.assertNotIn("auto-promote-all kernel", appendix_fold)
        self.assertIn("Wave-end / pre-close surplus", SkillSurface.APPENDIX_MARKERS)
        self.assertEqual(SkillSurface.errors(ROOT), [])

    def test_does_not_claim_kernel_auto_promote_or_close_gate(self) -> None:
        appendix = SkillSurface.appendix(ROOT)
        core = SkillSurface.core(ROOT)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertNotIn("doctor warns unpromoted", fold, name)
            self.assertNotIn("close refuses unpromoted", fold, name)
            self.assertNotIn("of learn --promote-all", fold, name)
            self.assertIn("not auto-promote", fold, name)


class SkillEscalateUnblock(unittest.TestCase):
    """SKILL / /of / appendix teach escalate_up continue recipe. #254."""

    STOP = "≠ stop"
    REV = "rev must exceed"
    PATCH = "of patch"
    NEXT = "next-wave"
    FLYING = "mid-flight"

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_escalate_continue(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("escalate_up", table)
        self.assertIn(self.STOP, table)
        self.assertIn(self.REV, table)
        self.assertIn(self.PATCH, table)
        self.assertIn(self.NEXT, table)
        self.assertIn("hold", table)
        self.assertIn("collect then patch", table)
        self.assertIn(self.FLYING, table)
        appendix_fold = appendix.casefold()
        self.assertIn("escalate_up", appendix_fold)
        self.assertIn(self.STOP, appendix_fold)
        self.assertIn("blocked_at_order_rev", appendix_fold)
        self.assertIn("do not `of patch` mid-flight", appendix)
        self.assertIn("EscalateUnblockNext", appendix)
        source = (ROOT / "scripts" / "of" / "field.py").read_text(encoding="utf-8")
        self.assertIn("class EscalateUnblock:", source)
        self.assertIn("rev must exceed", source)
        wave = (ROOT / "scripts" / "of" / "regime.py").read_text(encoding="utf-8")
        self.assertIn("ORDER.rev must exceed blocked_at_order_rev", wave)


class SkillPackSpawnChain(unittest.TestCase):
    """Never chain pack|spawn|next-wave in one shell. #255.

    Reuse (design-first; written before the wording cut):

    | Existing | Already covers | This cut |
    |---|---|---|
    | `spawn --packet` required | argparse names `--packet` | lock teaching; no louder kernel |
    | pack first stdout line | `print(out_physical_rel)` | parse that line; do not `&&` |
    | Tool-call discipline | same-turn `of` verbs | one mutating verb per invocation |
    | SkillSurface core/appendix | hosts load the core | needles + packaging test |

    Net-new surface: none. No mega-command. No VERSION bump (0.8.20 is #258).
    Same turn may still pack then spawn as separate `of` processes.
    """

    CHAIN = "Never chain pack|spawn|next-wave"
    VERB = "one mutating verb per invocation"
    PACKET = "--packet"

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_forbid_shell_chaining(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        self.assertIn(self.CHAIN, core)
        self.assertIn(self.VERB, core)
        self.assertIn("First pack line", core)
        self.assertIn(self.PACKET, core)
        appendix_fold = appendix.casefold()
        self.assertIn("never chain", appendix_fold)
        self.assertIn("of pack && of spawn", appendix)
        self.assertIn(self.VERB, appendix_fold)
        self.assertIn("first stdout line", appendix_fold)
        self.assertIn("no packet bound", appendix_fold)
        self.assertIn("no mega-command", appendix_fold)
        self.assertIn(self.CHAIN, SkillSurface.CORE_POINTERS)
        self.assertIn("One mutating verb per invocation", SkillSurface.APPENDIX_MARKERS)
        self.assertEqual(SkillSurface.errors(ROOT), [])
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertNotIn("of pack-and-spawn", fold, name)
            self.assertNotIn("of chain", fold, name)


class SkillDriveAfterIntegrate(unittest.TestCase):
    """After integrate, execute next same turn. Report is not a stop. #191."""

    SPEAK = "report is not a stop"
    WAIT = "do not wait for ok/pulse"
    CONSENT = "not a consent ask"

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_agents_teach_drive_not_consent_bleed(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        table = self.table(core).casefold()
        self.assertIn("collect+integrate", table)
        self.assertIn(self.SPEAK, table)
        self.assertIn(self.WAIT, table)
        self.assertIn(self.CONSENT, table)
        self.assertIn("not after ordinary integrate", table)
        self.assertIn("fresh-context review packet", table)
        self.assertIn("must ask", table)
        core_fold = core.casefold()
        self.assertIn("not invent a consent ask", core_fold)
        self.assertIn("ordinary next-wave/pack is not the adversary", core_fold)
        appendix_fold = appendix.casefold()
        self.assertIn(self.SPEAK, appendix_fold)
        self.assertIn("driveafterintegrate", appendix_fold)
        self.assertIn("not invent a consent ask", appendix_fold)
        self.assertIn("ordinary next-wave/pack is not the adversary", appendix_fold)
        self.assertIn("recovery/drive-after-integrate", appendix_fold)
        agents_fold = agents.casefold()
        self.assertIn(self.SPEAK, agents_fold)
        self.assertIn(self.WAIT, agents_fold)
        self.assertIn("not invent a consent ask", agents_fold)
        source = (ROOT / "scripts" / "of" / "cli" / "ops.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("class DriveAfterIntegrate:", source)
        self.assertIn("report is not a stop", source)
        wave = (ROOT / "scripts" / "of" / "cli" / "wave.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("def _emit_drive_after_spawn(", wave)
        self.assertIn("DriveAfterIntegrate.emit_from_disk", wave)

    def test_consent_gates_still_ask(self) -> None:
        core = SkillSurface.core(ROOT)
        table = self.table(core).casefold()
        self.assertIn("init / first wave", table)
        self.assertIn("after close", table)
        self.assertIn("must ask", table)
        self.assertIn("of close --checklist", table)
        self.assertIn("same-harness", table)
        self.assertIn("must propose", table)


class SkillObservationPack(unittest.TestCase):
    """Oversized residual speak is a handle. Do not paste the body. #283."""

    HANDLE = "cite handle"
    EXCERPT = "head/tail excerpt"
    DISK = "full file stays on disk"
    PASTE = "do not paste the body"
    RECEIPT = "of_evidence_receipt"
    PATHS = "wave-end roles read paths"
    SMALL = "small residuals may print fully"

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_handle_not_paste(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn(self.HANDLE, table)
        self.assertIn(self.EXCERPT, table)
        self.assertIn(self.DISK, table)
        self.assertIn(self.PASTE, table)
        self.assertIn(self.RECEIPT, table)
        self.assertIn(self.PATHS, table)
        self.assertIn(self.SMALL, table)
        self.assertIn("10kib", table)
        alias_fold = alias.casefold()
        self.assertIn("path+excerpt", alias_fold)
        self.assertIn("#283", alias)
        appendix_fold = appendix.casefold()
        self.assertIn("observationpack", appendix_fold)
        self.assertIn("of_evidence_receipt", appendix_fold)
        self.assertIn("do not paste the body", appendix_fold)
        self.assertIn("wave-end verifier/adversary", appendix_fold)
        self.assertIn("recovery/observation-pack", appendix_fold)
        source = (ROOT / "scripts" / "of" / "cli" / "ops.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("class ObservationPack:", source)
        self.assertIn("THRESHOLD = 10 * 1024", source)
        self.assertIn("OF_EVIDENCE_RECEIPT", source)
        self.assertEqual(SkillSurface.errors(ROOT), [])
        self.assertLessEqual(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_MAX_BYTES
        )
        self.assertLess(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_TARGET_BYTES
        )

    def test_does_not_invent_verb_or_strip_receipts(self) -> None:
        for rel, body in (
            ("SKILL.md", SkillSurface.core(ROOT)),
            ("of/SKILL.md", SkillSurface.alias(ROOT)),
            ("references/skill-appendix.md", SkillSurface.appendix(ROOT)),
        ):
            fold = body.casefold()
            self.assertNotIn("of residual", fold, rel)
            self.assertNotIn("of excerpt", fold, rel)
            self.assertNotIn("of continue", fold, rel)


class SkillWaveSettleAutoContinue(unittest.TestCase):
    """After wave settles, execute printed next. No poke unless real HITL. #263."""

    SETTLE = "in_flight=0"
    NEXT = "printed `next`"
    PATH = "collect/integrate/next-wave/contrast/close"
    NO_SEGUIMOS = "¿seguimos?"
    NO_POKE = "no poke"
    HITL = "hitl only"
    REFUSE = "kernel refuse"
    STORED = "stored consent"
    INIT_ASKS = "named init-time asks"
    LEARN = "learnings after close"
    FORBIDDEN = "bare ok/dale"
    KEEPALIVE = "keepalive"

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_wave_settle_no_poke(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn(self.SETTLE, table)
        self.assertIn(self.NEXT, self.table(core))
        self.assertIn(self.PATH, table)
        self.assertIn(self.NO_SEGUIMOS, table)
        self.assertIn(self.NO_POKE, table)
        self.assertIn("do not wait for ok/pulse", table)
        core_fold = core.casefold()
        self.assertIn(self.HITL, core_fold)
        self.assertIn(self.REFUSE, core_fold)
        self.assertIn(self.STORED, core_fold)
        self.assertIn(self.INIT_ASKS, core_fold)
        self.assertIn(self.LEARN, core_fold)
        self.assertIn(self.FORBIDDEN, core_fold)
        self.assertIn(self.KEEPALIVE, core_fold)
        self.assertIn("adversary+verifier at end", core_fold)
        appendix_fold = appendix.casefold()
        self.assertIn(self.SETTLE, appendix_fold)
        self.assertIn(self.PATH, appendix_fold)
        self.assertIn(self.NO_SEGUIMOS, appendix_fold)
        self.assertIn(self.NO_POKE, appendix_fold)
        self.assertIn(self.HITL, appendix_fold)
        self.assertIn(self.FORBIDDEN, appendix_fold)
        self.assertIn(self.KEEPALIVE, appendix_fold)
        self.assertIn("resume_next_lines", appendix_fold)
        self.assertIn("driveafterintegrate", appendix_fold)
        self.assertIn("evaluatorpacket", appendix_fold)
        self.assertIn("learnings after close", appendix_fold)
        self.assertNotIn("of continue", table)
        self.assertNotIn("of continue", appendix_fold)
        self.assertEqual(SkillSurface.errors(ROOT), [])
        self.assertLessEqual(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_MAX_BYTES
        )
        self.assertIn("in_flight=0", SkillSurface.CORE_POINTERS)
        self.assertIn("HITL only", SkillSurface.CORE_POINTERS)
        self.assertIn("bare ok/dale", SkillSurface.CORE_POINTERS)
        self.assertIn("HITL only", SkillSurface.APPENDIX_MARKERS)
        self.assertIn("bare ok/dale", SkillSurface.APPENDIX_MARKERS)
        self.assertIn("learnings after close", SkillSurface.APPENDIX_MARKERS)

    def test_does_not_invent_supervisor_or_new_verb(self) -> None:
        for rel, body in (
            ("SKILL.md", SkillSurface.core(ROOT)),
            ("of/SKILL.md", SkillSurface.alias(ROOT)),
            ("references/skill-appendix.md", SkillSurface.appendix(ROOT)),
        ):
            fold = body.casefold()
            self.assertNotIn("of continue", fold, rel)
            self.assertNotIn("of poke", fold, rel)
            self.assertNotIn("of keepalive", fold, rel)


class SkillCheckoutAutoContinueHonesty(unittest.TestCase):
    """Clone/checkout of an open field still auto-continues. Rule 0 stays."""

    RISK = "operator risk"
    ESCAPE = "not an escape"
    CLONE = "clone/checkout"
    DEST = "home dest"
    RULE0 = (
        "Only explicit user pause/stop/cancel (`pause`, `stop`, "
        "`wait on the field`, `cancel the mission`, `of init --force`) "
        "or `spec_closed` ends auto-continue."
    )
    FORBIDDEN = (
        "OF_NO_AUTO_CONTINUE",
        "checkout mode",
        "auto_continue=off",
    )

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    @staticmethod
    def surfaces() -> dict[str, str]:
        return {
            "SKILL.md": SkillSurface.core(ROOT),
            "references/skill-appendix.md": SkillSurface.appendix(ROOT),
            "AGENTS.md": (ROOT / "AGENTS.md").read_text(encoding="utf-8"),
            "README.md": (ROOT / "README.md").read_text(encoding="utf-8"),
            "docs/external-brief.md": (ROOT / "docs" / "external-brief.md").read_text(
                encoding="utf-8"
            ),
            "docs/troubleshooting.md": (
                ROOT / "docs" / "troubleshooting.md"
            ).read_text(encoding="utf-8"),
        }

    def test_rule_0_stays(self) -> None:
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(self.RULE0, agents)
        self.assertIn("Open field auto-continues.", agents)

    def test_surfaces_teach_checkout_risk_not_escape(self) -> None:
        for rel, text in self.surfaces().items():
            folded = text.casefold()
            self.assertIn(self.RISK, folded, rel)
            self.assertTrue(
                self.ESCAPE in folded or "not a silent escape" in folded,
                f"{rel} missing not-an-escape",
            )
            self.assertTrue(
                self.CLONE in folded or "cloning" in folded or "clone or checkout" in folded,
                f"{rel} missing clone/checkout",
            )
            if rel == "docs/troubleshooting.md":
                self.assertIn("not invent", folded, rel)
                continue
            compact = folded.replace("-", " ").replace("_", " ")
            for banned in self.FORBIDDEN:
                self.assertNotIn(
                    banned.casefold().replace("-", " ").replace("_", " "),
                    compact,
                    rel,
                )

    def test_core_table_and_dests_pair(self) -> None:
        core = SkillSurface.core(ROOT)
        table = self.table(core).casefold()
        self.assertIn("clone/checkout", table)
        self.assertIn(self.RISK, table)
        self.assertIn(self.ESCAPE, table)
        self.assertIn("of resume", table)
        appendix = SkillSurface.appendix(ROOT).casefold()
        readme = (ROOT / "README.md").read_text(encoding="utf-8").casefold()
        for rel, text in (
            ("references/skill-appendix.md", appendix),
            ("README.md", readme),
        ):
            self.assertIn(self.DEST, text, rel)
            self.assertIn("~/.agents", text, rel)
            self.assertIn("~/.claude", text, rel)
            self.assertIn("~/.cursor", text, rel)
        self.assertIn("~/.orca/skills/orderfield", readme)
        self.assertIn("~/.qwen/skills/orderfield", readme)

    def test_kernel_has_no_silent_skip(self) -> None:
        ops = (ROOT / "scripts" / "of" / "cli" / "ops.py").read_text(encoding="utf-8")
        self.assertNotIn("OF_NO_AUTO_CONTINUE", ops)
        self.assertIn("resume_auto_continue_lines", ops)
        self.assertIn("class DriveAfterIntegrate:", ops)

    def test_claims_matrix_keeps_rule_0(self) -> None:
        matrix = (ROOT / "docs" / "audit" / "claims-matrix.md").read_text(
            encoding="utf-8"
        )
        self.assertRegex(matrix, r"\| C-025 \|.*\| normal \| OK \|")
        self.assertIn("SkillCheckoutAutoContinueHonesty", matrix)
        self.assertIn("operator risk, not an escape", matrix.casefold())


class SkillRevStaleUnpack(unittest.TestCase):
    """SKILL teaches rev-stale dead child → UNPACK --FORCE, not spawn."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_rev_stale_unpack(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("unpack --force", table)
        self.assertIn("do not spawn", table)
        self.assertIn("order.rev", table)
        appendix_fold = appendix.casefold()
        self.assertIn("unpack --force", appendix_fold)
        self.assertIn("packetrevstale", appendix_fold)
        self.assertIn("do not spawn", appendix_fold)
        source = (ROOT / "scripts" / "of" / "pack.py").read_text(encoding="utf-8")
        self.assertIn("class PacketRevStale:", source)


class SkillPatchRevStaleFlying(unittest.TestCase):
    """SKILL teaches mid-flight of patch refuse → HOLD. #253."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_patch_while_flying_hold(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("of patch", table)
        self.assertIn("refuses", table)
        self.assertIn("hold", table)
        self.assertIn("constraints before first pack", table)
        appendix_fold = appendix.casefold()
        self.assertIn("of patch", appendix_fold)
        self.assertIn("refuse_patch", appendix_fold)
        self.assertIn("hold", appendix_fold)
        self.assertIn("before the first pack", appendix_fold)
        source = (ROOT / "scripts" / "of" / "pack.py").read_text(encoding="utf-8")
        self.assertIn("def refuse_patch(", source)
        self.assertIn("PATCH_REFUSE_KIND", source)


class SkillPostCloseTerminal(unittest.TestCase):
    """SKILL teaches successful close is terminal. #180."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_post_close_terminal(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("successful close", table)
        self.assertIn("not active", table)
        self.assertIn("not alive", table)
        self.assertIn("spawn_blocked", table)
        self.assertIn("recovery/post-close-terminal", table)
        appendix_fold = appendix.casefold()
        self.assertIn("not a live spawn surface", appendix_fold)
        self.assertIn("spawn_blocked", appendix_fold)
        self.assertIn("recovery/post-close-terminal", appendix_fold)


class SkillPhaseNextWave(unittest.TestCase):
    """SKILL teaches of phase then next-wave without recomputing the prior wave."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_phase_then_next_wave(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("after successful `of phase`", table)
        self.assertIn("of next-wave", table)
        self.assertIn("do not `--recompute`", table)
        appendix_fold = appendix.casefold()
        self.assertIn("phasedigest", appendix_fold)
        self.assertIn("of next-wave", appendix_fold)
        self.assertIn("do not", appendix_fold)
        self.assertIn("integrate --recompute", appendix_fold)
        source = (ROOT / "scripts" / "of" / "regime.py").read_text(encoding="utf-8")
        self.assertIn("class PhaseDigest:", source)


class SkillPackedOnlyStatus(unittest.TestCase):
    """SKILL teaches PACKED / SPAWN. Packed-only is not ALIVE."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_packed_and_spawn(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("packed", table)
        self.assertIn("not spawned", table)
        self.assertIn("next spawn", table)
        self.assertIn("spawn metadata", table)
        self.assertIn("do not hold", table)
        self.assertIn("quote-pulse", table)
        self.assertIn("PACKED", appendix)
        self.assertIn("SPAWN", appendix)
        self.assertIn("not spawned", appendix)
        self.assertIn("no spawn record", appendix)


class SkillProductionMode(unittest.TestCase):
    """SKILL teaches production-mode invariants + Gate A before features."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_gate_a_before_features(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("production mission", table)
        self.assertIn("gate a", table)
        self.assertIn("before features", table)
        self.assertIn("--role implementer", table)
        self.assertIn("runtime-ownership", table)
        self.assertIn("of merge", table)
        self.assertNotIn("of merge --", table)
        appendix_fold = appendix.casefold()
        self.assertIn("#### production mode", appendix_fold)
        self.assertIn("**gate a before features.**", appendix_fold)
        self.assertIn("--role implementer", appendix_fold)
        self.assertIn("runtime-ownership", appendix_fold)
        self.assertIn("never invent a **sí**", appendix_fold)
        self.assertIn("of pack --owns-requirement", appendix_fold)
        self.assertIn("no `of gate`", appendix_fold)
        self.assertNotIn("of merge --", appendix)
        self.assertIn("#### Production mode", appendix)
        self.assertIn("**Gate A before features.**", appendix)
        self.assertEqual(SkillRunbookPath.errors(ROOT), [])
        for text, rel in (
            (self.table(core), "SKILL.md table"),
            (appendix, "references/skill-appendix.md"),
        ):
            errs = SkillRunbookPath.mention_errors(text, rel)
            self.assertEqual(errs, [], errs)

    def test_captions_only_prod15_fails(self) -> None:
        fake = "production mode day-90 ops are important; write docs later"
        errs = SkillRunbookPath.mention_errors(fake, "fake.md")
        self.assertTrue(any(SkillRunbookPath.ROW in e for e in errs), errs)
        self.assertTrue(any(SkillRunbookPath.RUNBOOK in e for e in errs), errs)
        self.assertTrue(any(SkillRunbookPath.DONE_WHEN in e for e in errs), errs)
        self.assertTrue(any(SkillRunbookPath.REFUSE in e for e in errs), errs)


class SkillWebhookReplayPair(unittest.TestCase):
    """SKILL teaches webhook signature + replay is a contrast PAIR gate."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_webhook_pair(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("webhook", table)
        self.assertIn("replay", table)
        self.assertIn("hmac", table)
        self.assertIn("--both-sides", table)
        self.assertIn("pair", table)
        appendix_fold = appendix.casefold()
        self.assertIn("webhook", appendix_fold)
        self.assertIn("hmac", appendix_fold)
        self.assertIn("replay", appendix_fold)
        self.assertIn("--both-sides", appendix_fold)
        self.assertIn("webhookpair", appendix_fold.replace(" ", ""))


class LivingMapGate(unittest.TestCase):
    """Living map names checklist → of contrast / of close / residual."""

    def test_pages_name_verbs_not_captions(self) -> None:
        self.assertEqual(LivingMap.errors(ROOT), [])

    def test_captions_only_page_fails(self) -> None:
        text = "close checklist captions only; no mapped verbs"
        errs = LivingMap.page_errors(text, "fake.md")
        self.assertTrue(
            any(LivingMap.BINDING in e for e in errs),
            errs,
        )
        self.assertTrue(any("of close" in e for e in errs), errs)
        self.assertTrue(any("residual" in e for e in errs), errs)
        self.assertTrue(any(LivingMap.NO_SECOND in e for e in errs), errs)

    def test_captions_only_prod15_teaching_fails(self) -> None:
        fake = "production checklist captions; day-90 ops later"
        errs = SkillRunbookPath.mention_errors(fake, "fake.md")
        self.assertTrue(any("prod§15" in e for e in errs), errs)
        self.assertTrue(any("runbook" in e for e in errs), errs)
        self.assertTrue(any("done_when" in e for e in errs), errs)
        self.assertTrue(any("close refuse" in e for e in errs), errs)

    def test_mix_captions_without_verbs_fail(self) -> None:
        text = "multi-harness mix is powerful; use many CLIs"
        errs = SkillHarnessMix.mention_errors(text, "fake.md")
        self.assertTrue(any("of pack" in e for e in errs), errs)
        self.assertTrue(any("of doctor" in e for e in errs), errs)
        self.assertTrue(any("of detect" in e for e in errs), errs)
        self.assertTrue(any("must ask" in e for e in errs), errs)

    def test_script_exits_ok_on_checkout(self) -> None:
        proc = run(ROOT, sys.executable, str(ROOT / "scripts" / "living_map.py"), str(ROOT))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK living map", proc.stdout)


class SkillLivingMap(unittest.TestCase):
    """SKILL / /of / appendix teach checklist → contrast / close / residual."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_living_map(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn(LivingMap.BINDING, table)
        self.assertIn("of close --checklist", table)
        self.assertIn("residual", table)
        self.assertIn(LivingMap.NO_SECOND, table)
        self.assertIn("closeevidence", table.replace(" ", "").replace("`", ""))
        appendix_fold = appendix.casefold()
        self.assertIn(LivingMap.BINDING, appendix_fold)
        self.assertIn("#### production mode", appendix_fold)
        self.assertIn("contractsurface", appendix_fold.replace(" ", ""))
        self.assertIn("closeevidence", appendix_fold.replace(" ", ""))
        self.assertIn("of close --checklist", appendix_fold)
        self.assertIn(LivingMap.NO_SECOND, appendix_fold)
        self.assertIn("prod§15", appendix_fold)
        self.assertIn("runbook", appendix_fold)
        self.assertIn("done_when", appendix_fold)


class SkillHarnessMixPlaybook(unittest.TestCase):
    """SKILL teaches when to mix vs roles-on-one; captions-only mix fails."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_bind_mix_to_verbs(self) -> None:
        self.assertEqual(SkillHarnessMix.errors(ROOT), [])
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn(SkillHarnessMix.MIX, table)
        self.assertIn(SkillHarnessMix.WHEN, table)
        self.assertIn("of doctor", table)
        self.assertIn("of detect", table)
        self.assertIn("of pack", table)
        self.assertIn("of spawn", table)
        self.assertIn("of collect", table)
        self.assertIn("of contrast", table)
        self.assertIn("of close", table)
        self.assertIn(SkillHarnessMix.HEADING, appendix)
        section = SkillHarnessMix.playbook_section(appendix)
        self.assertIsNotNone(section)
        folded = section.casefold()
        self.assertIn(SkillHarnessMix.WHEN, folded)
        for name in SkillHarnessMix.HARNESSES:
            self.assertIn(name, folded)
        for verb in SkillHarnessMix.VERBS:
            self.assertIn(verb, folded)

    def test_captions_only_mix_playbook_fails(self) -> None:
        fake = "#### Multi-harness mix\n\nUse many CLIs. multi-harness mix is great.\n"
        errs = SkillHarnessMix.playbook_errors(fake, "fake.md")
        self.assertTrue(any("of pack" in e for e in errs), errs)
        self.assertTrue(any("of doctor" in e for e in errs), errs)
        self.assertTrue(any(SkillHarnessMix.WHEN in e for e in errs), errs)
        self.assertTrue(any("claude" in e for e in errs), errs)


class SkillCloseEvidence(unittest.TestCase):
    """SKILL teaches done residual close evidence: artifact SHA + rollback."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_close_evidence(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("artifact_sha", table)
        self.assertIn("rollback", table)
        self.assertIn("not scratch", table)
        self.assertIn("owned product", table)
        self.assertIn("closeevidence", table.replace(" ", "").replace("`", ""))
        appendix_fold = appendix.casefold()
        self.assertIn("artifact_sha", appendix_fold)
        self.assertIn("rollback:", appendix_fold)
        self.assertIn("not scratch", appendix_fold)
        self.assertIn("closeevidence", appendix_fold.replace(" ", ""))


class SkillEvidenceReceipt(unittest.TestCase):
    """SKILL teaches receipts + wave-end verifier prefers them over narrative."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_slave_name_receipts(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        slave = (ROOT / "CHILD.md").read_text(encoding="utf-8")
        table = self.table(core).casefold()
        self.assertIn("evidence_receipt", table)
        self.assertIn("evidencereceipt", table.replace(" ", "").replace("`", ""))
        self.assertIn("wave-end verifier prefers receipts", table)
        self.assertIn("published artifacts", table)
        self.assertIn("file read/search bypass", table)
        appendix_fold = appendix.casefold()
        self.assertIn("evidence_receipt", appendix_fold)
        self.assertIn("evidencereceipt", appendix_fold.replace(" ", "").replace("`", ""))
        self.assertIn("wave-end verifier", appendix_fold)
        self.assertIn("published artifacts", appendix_fold)
        self.assertIn("observationpack", appendix_fold.replace(" ", "").replace("`", ""))
        self.assertIn("must not strip", appendix_fold)
        self.assertIn("bad receipt", appendix_fold)
        self.assertIn("file reads", appendix_fold)
        slave_fold = slave.casefold()
        self.assertIn("evidence_receipt", slave_fold)
        self.assertIn("evidencereceipt", slave_fold.replace(" ", "").replace("`", ""))
        self.assertIn("wave-end verifier prefers receipts", slave_fold)
        self.assertIn("not a second contract", alias.casefold())


class SkillOwnedWrite(unittest.TestCase):
    """SKILL teaches implementer done needs an owned write. Do not trust status."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_owned_write(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("ownedwrite", table.replace(" ", "").replace("`", ""))
        self.assertIn("owned_write_missing", table)
        self.assertIn("mtime-only", table)
        self.assertIn("do not trust status", table)
        self.assertIn("not `of prove`", table)
        appendix_fold = appendix.casefold()
        self.assertIn("ownedwrite", appendix_fold.replace(" ", "").replace("`", ""))
        self.assertIn("owned_write_missing", appendix_fold)
        self.assertIn("mtime-only", appendix_fold)
        self.assertIn("do not cumple-wash", appendix_fold)
        self.assertIn("do not trust status", appendix_fold)
        self.assertIn("not `of prove`", appendix_fold)


class SkillContractSurface(unittest.TestCase):
    """SKILL teaches timeout / idempotency / health / version as VERIFIED_CONTRACT."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_contract_surface(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("timeout", table)
        self.assertIn("idempoten", table)
        self.assertIn("health", table)
        self.assertIn("/version", table)
        self.assertIn("release header", table)
        self.assertIn("verified_contract", table)
        self.assertIn("contractsurface", table.replace(" ", "").replace("`", ""))
        appendix_fold = appendix.casefold()
        self.assertIn("timeout", appendix_fold)
        self.assertIn("idempoten", appendix_fold)
        self.assertIn("/health", appendix_fold)
        self.assertIn("/version", appendix_fold)
        self.assertIn("release header", appendix_fold)
        self.assertIn("verified_contract", appendix_fold)
        self.assertIn("contractsurface", appendix_fold.replace(" ", ""))


class SkillPrimarySource(unittest.TestCase):
    """SKILL: a named primary source skips adversary. ContractSurface does not."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_and_appendix_name_the_fact_lane(self) -> None:
        table = self.table(SkillSurface.core(ROOT)).casefold()
        appendix = SkillSurface.appendix(ROOT).casefold()
        self.assertIn("primary source", table)
        self.assertIn("primarysource", table.replace(" ", "").replace("`", ""))
        self.assertIn("skip adversary", table)
        self.assertIn("not code", table)
        self.assertIn("health/cli", table)
        self.assertIn("primary source", appendix)
        self.assertIn("verified_source", appendix)
        self.assertIn("skip adversary", appendix)
        self.assertIn("outside verifier", appendix)
        self.assertIn("not code", appendix)


class SkillRequirementSurface(unittest.TestCase):
    """SKILL teaches of spec --surface ID reclassify; not --supersede."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_reclassify(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("of spec --surface internal", table)
        self.assertIn("never public", table)
        self.assertIn("supersede", table)
        appendix_fold = appendix.casefold()
        self.assertIn("of spec --surface internal", appendix_fold)
        self.assertIn("never public", appendix_fold)
        self.assertIn("supersede", appendix_fold)


class SkillLearnLengthAdvisory(unittest.TestCase):
    """SKILL teaches of learn length is advisory like pack --slice."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_learn_advisory(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("of learn", table)
        self.assertIn("advisory", table)
        self.assertIn("do not refuse", table)
        self.assertIn("work/scratch/leader", table)
        appendix_fold = appendix.casefold()
        self.assertIn("of learn", appendix_fold)
        self.assertIn("advisory", appendix_fold)
        self.assertIn("do not refuse", appendix_fold)
        self.assertIn("work/scratch/leader", appendix_fold)
        self.assertIn("learning.lines", appendix)


class SkillLearnListClosedFields(unittest.TestCase):
    """SKILL teaches of learn --list after close without --field."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_list_without_open_field(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("of learn", table)
        self.assertIn("--list", table)
        self.assertIn("protocol if no open field", table)
        appendix_fold = appendix.casefold()
        self.assertIn("of learn --list", appendix_fold)
        self.assertIn("protocol store", appendix_fold)
        self.assertIn("no active/open field", appendix_fold)
        self.assertIn("do not require `--field`", appendix)


class SkillDoctorClosedHistorical(unittest.TestCase):
    """SKILL teaches closed-field historical packs are informational."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_closed_historical(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("of doctor", table)
        self.assertIn("closed-field historical", table)
        self.assertIn("informational", table)
        self.assertIn("not fail", table)
        self.assertIn("do not rewrite a closed audit trail", table)
        appendix_fold = appendix.casefold()
        self.assertIn("closed-field historical", appendix_fold)
        self.assertIn("informational", appendix_fold)


class SkillDoctorOpenHygiene(unittest.TestCase):
    """SKILL teaches leftover root migrate-required and open-sibling CLOSE."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_name_migrate_and_open_siblings(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("of doctor", table)
        self.assertIn("leftover root", table)
        self.assertIn("of migrate", table)
        self.assertIn("sibling fields without close", table)
        self.assertIn("hygiene", table)
        self.assertIn("warn", table)
        appendix_fold = appendix.casefold()
        self.assertIn("leftover root", appendix_fold)
        self.assertIn("migrate required", appendix_fold)
        self.assertIn("of migrate", appendix_fold)
        self.assertIn("sibling fields without close", appendix_fold)
        self.assertIn("hygiene", appendix_fold)
        self.assertIn("warn", appendix_fold)


class SkillResidualHomeHint(unittest.TestCase):
    """SLAVE / appendix name proposed_patch as the docs_sync home."""

    def test_slave_and_appendix_name_docs_sync_home(self) -> None:
        slave = (ROOT / "CHILD.md").read_text(encoding="utf-8").casefold()
        self.assertIn("proposed_patch.docs_sync", slave)
        self.assertIn("not on `residual`".casefold(), slave)
        self.assertIn("collect names that home", slave)
        appendix = SkillSurface.appendix(ROOT).casefold()
        self.assertIn("schemahomehint", appendix.replace(" ", "").replace("`", ""))
        self.assertIn("did you mean", appendix)
        self.assertIn("proposed_patch.docs_sync", appendix)
        source = (ROOT / "scripts" / "of" / "schema.py").read_text(encoding="utf-8")
        self.assertIn("class SchemaHomeHint:", source)


class SkillCollectConservativeDiagnostic(unittest.TestCase):
    """Missing residual diagnostics report facts, not universal inability."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_pending_and_possible_permissions(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        for text in (self.table(core), appendix):
            folded = text.casefold()
            self.assertIn("pending/unavailable", folded)
            self.assertIn("adapter", folded)
            self.assertIn("outcome", folded)
            self.assertIn("denied_actions", folded)
            self.assertIn("permissions may be involved", folded)
            self.assertIn("possibility, not proof", folded)
            self.assertIn("conservative children may still write", folded)


class SkillPartialIntegrateInFlight(unittest.TestCase):
    """Appendix teaches --partial hold names in-flight siblings."""

    def test_appendix_names_landed_complete_not_wave_closed(self) -> None:
        appendix = SkillSurface.appendix(ROOT).casefold()
        self.assertIn("integrate --wave n --partial", appendix)
        self.assertIn("skipped_in_flight", appendix)
        self.assertIn("landed residuals are complete", appendix)
        self.assertIn("siblings still in flight", appendix)
        self.assertIn("wave closed", appendix)
        self.assertIn("complete-wave", appendix)
        self.assertIn("recovery/partial-integrate-in-flight", appendix)


class SkillAntiDoneTheater(unittest.TestCase):
    """Claim shipped requires contrast + residual empty + quoted speak.

    Reuse (design-first; written before the wording cut):

    | Existing | Already covers | This cut |
    |---|---|---|
    | `CloseChecklist.speak_line` (0.7.68) | prints SPEAK on `--checklist` | Skill must quote that line |
    | `SkillAntiDoneTheater` | contrast RESOLVED + residual empty | speak-quote duty on core/alias/appendix |
    | `CloseChecklistProof` | SPEAK on checklist stdout | stays |
    | `InFlightSignal.speak_line` | quote-PULSE while flying | pair; do not fork |
    | Prod§21 living map | checklist → contrast / close / residual | ship row names quote speak |

    Net-new surface: none. Protocol, not a kernel chat parser. The
    evaluator `speak` row is a different line — quote CloseChecklist.SPEAK.
    """

    QUOTE = "quote the printed `speak` line"
    SPEAK = "do not claim shipped unless contrast RESOLVED and residual empty"

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    @staticmethod
    def speak_quote_errors(text: str, rel: str) -> list[str]:
        """Refuse pages that print speak without requiring the quote."""
        errors: list[str] = []
        folded = text.casefold()
        if SkillAntiDoneTheater.QUOTE.casefold() not in folded:
            errors.append(f"{rel} missing {SkillAntiDoneTheater.QUOTE!r}")
        if SkillAntiDoneTheater.SPEAK not in text:
            errors.append(f"{rel} missing {SkillAntiDoneTheater.SPEAK!r}")
        if "that `speak` line is not quoted" not in text:
            errors.append(f"{rel} missing refuse unless speak quoted")
        return errors

    def test_core_and_alias_refuse_shipped_without_disk_facts(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core)
        table_fold = table.casefold()
        self.assertIn("claim shipped", table_fold)
        self.assertIn("of contrast", table_fold)
        self.assertIn("of close --checklist", table_fold)
        self.assertIn("residual empty", table_fold)
        self.assertIn("mechanical", table_fold)
        self.assertIn("not your judgment", table_fold)
        self.assertIn("quote-pulse", table_fold)
        self.assertIn("Anti-done-theater", core)
        self.assertIn("mechanical", core.casefold())
        self.assertIn(self.SPEAK, appendix)
        self.assertIn("mechanical", appendix.casefold())
        self.assertIn("not your judgment", appendix.casefold())
        self.assertEqual(self.speak_quote_errors(table, "SKILL.md table"), [])
        self.assertEqual(
            self.speak_quote_errors(appendix, "references/skill-appendix.md"),
            [],
        )
        self.assertIn(self.QUOTE, core)
        self.assertIn(self.SPEAK, core)

    def test_prints_speak_without_quote_duty_fails(self) -> None:
        text = (
            "run of contrast and of close --checklist. "
            "quote contrast RESOLVED and residual empty. "
            "Checklist prints speak. Mechanical, not your judgment."
        )
        errs = self.speak_quote_errors(text, "fake.md")
        self.assertTrue(
            any(self.QUOTE in e for e in errs),
            errs,
        )
        self.assertTrue(
            any(self.SPEAK in e for e in errs),
            errs,
        )


class SkillOrcaWorkerTeardown(unittest.TestCase):
    """Orca worker-start must pair stop/release. Not a process supervisor."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_adapters_teach_stop_release(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        adapters = (ROOT / "references" / "adapters.md").read_text(encoding="utf-8")
        slave = (ROOT / "CHILD.md").read_text(encoding="utf-8")
        table = self.table(core).casefold()
        self.assertIn("worker-start", table)
        self.assertIn("worker-stop", table)
        self.assertIn("worker-release", table)
        self.assertIn("of worktree remove", table)
        self.assertIn("orca worktree rm", table)
        self.assertIn("terminal close --tab", table)
        self.assertIn("not a supervisor", table)
        stop_at = table.index("worker-stop")
        release_at = table.index("worker-release")
        self.assertLess(stop_at, release_at)
        appendix_fold = appendix.casefold()
        self.assertIn("worker-start", appendix_fold)
        self.assertIn("worker-stop", appendix_fold)
        self.assertIn("worker-release", appendix_fold)
        self.assertIn("never leave `terminal=retained`", appendix_fold)
        self.assertIn("of worktree remove", appendix_fold)
        self.assertIn("orca worktree rm", appendix_fold)
        self.assertIn("terminal close --terminal", appendix_fold)
        self.assertIn("not a process supervisor", appendix_fold)
        adapters_fold = adapters.casefold()
        self.assertIn("start↔stop/release", adapters)
        self.assertIn("worker-stop --dispatch", adapters_fold)
        self.assertIn("worker-release --dispatch", adapters_fold)
        self.assertIn("worker-retain", adapters_fold)
        self.assertIn("worker-list", adapters_fold)
        self.assertIn("does not delete worktrees", adapters_fold)
        self.assertIn("orca worktree rm", adapters_fold)
        self.assertIn("terminal close --terminal", adapters_fold)
        self.assertIn("does not poll orca", adapters_fold)
        self.assertIn("not a process supervisor", adapters_fold)
        slave_fold = slave.casefold()
        # A child that drops its worktree destroys work that is not landed.
        self.assertNotIn("remove the worktree when the slice closes", slave_fold)
        self.assertIn("do not remove this worktree", slave_fold)
        self.assertIn("only the leader runs `of worktree land`", slave_fold)
        self.assertIn("stops and releases orca workers", slave_fold)
        self.assertIn("orca worktree rm", slave_fold)

    def test_teaching_is_not_a_kernel_process_manager(self) -> None:
        adapters = (ROOT / "scripts" / "of_adapters.py").read_text(encoding="utf-8")
        self.assertIn("task-create", adapters)
        self.assertNotIn("worker-stop", adapters)
        self.assertNotIn("worker-release", adapters)
        self.assertNotIn("worker-start", adapters)


class SkillGenericAgentArgv(unittest.TestCase):
    """Core, alias, appendix, and adapter docs teach OF_AGENT shlex argv."""

    def test_all_skill_surfaces_name_shlex_and_space_path(self) -> None:
        surfaces = {
            "SKILL.md": SkillSurface.core(ROOT),
            "references/skill-appendix.md": SkillSurface.appendix(ROOT),
            "references/adapters.md": (
                ROOT / "references" / "adapters.md"
            ).read_text(encoding="utf-8"),
        }
        for rel, text in surfaces.items():
            folded = text.casefold()
            with self.subTest(rel=rel):
                self.assertIn("of_agent", folded)
                self.assertIn("shlex", folded)
                self.assertIn("spaces", folded)
                self.assertIn("dry-run", folded)
                self.assertTrue(
                    "shlex.join" in folded or "shlex.join" in text,
                    rel,
                )

    def test_kernel_uses_static_generic_agent_class(self) -> None:
        source = (ROOT / "scripts" / "of_adapters.py").read_text(encoding="utf-8")
        self.assertIn("class GenericAgent:", source)
        self.assertIn("shlex.split", source)
        # ArgvRedact (shell-safe argv rendering) lives in of/redact.py;
        # of.field re-exports it for the kernel surface.
        redact = (ROOT / "scripts" / "of" / "redact.py").read_text(encoding="utf-8")
        self.assertIn("shlex.join", redact)


class SkillCodexWorktreeSpawn(unittest.TestCase):
    """Core, alias, appendix, and adapter docs teach the shipped Codex roots."""

    def test_all_skill_surfaces_name_worktree_roots_and_refusal(self) -> None:
        surfaces = {
            "SKILL.md": SkillSurface.core(ROOT),
            "references/skill-appendix.md": SkillSurface.appendix(ROOT),
            "references/adapters.md": (
                ROOT / "references" / "adapters.md"
            ).read_text(encoding="utf-8"),
        }
        for rel, text in surfaces.items():
            folded = text.casefold()
            with self.subTest(rel=rel):
                self.assertIn("-c <", folded)
                self.assertIn("worktree>", folded)
                self.assertIn("--add-dir", folded)
                self.assertIn("field", folded)
                self.assertIn("private git", folded)
                for directory in ("objects", "refs", "logs"):
                    self.assertIn(directory, folded)
                self.assertNotIn("--add-dir <git-common-dir>", folded)
                self.assertIn("refus", folded)
                self.assertIn("before launch", folded)

    def test_kernel_uses_static_child_worktree_argv_class(self) -> None:
        source = (ROOT / "scripts" / "of_adapters.py").read_text(encoding="utf-8")
        self.assertIn("class ChildWorktree:", source)
        self.assertIn('"-C"', source)
        self.assertIn('"--add-dir"', source)
        self.assertIn('"--git-common-dir"', source)


class SkillEvaluatorPacket(unittest.TestCase):
    """Store both-roles end intent at start; pack only if stored yes."""

    ASK = "At the end, run fresh-context adversary + verifier (both)?"
    OLD_ASK = "Run adversary + verifier before close?"
    XOR = (
        "and/or `--role verifier`",
        "adversary or verifier or close",
        "pick one role",
        "pick adversary or verifier",
    )

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    @staticmethod
    def xor_errors(text: str, rel: str) -> list[str]:
        errors: list[str] = []
        for needle in SkillEvaluatorPacket.XOR:
            if needle.casefold() in text.casefold() or needle in text:
                errors.append(f"{rel} still has XOR menu {needle!r}")
        return errors

    @staticmethod
    def timing_errors(text: str, rel: str) -> list[str]:
        errors: list[str] = []
        if SkillEvaluatorPacket.OLD_ASK in text:
            errors.append(f"{rel} still has start-pack ask {SkillEvaluatorPacket.OLD_ASK!r}")
        if "Yes → pack+spawn both" in text:
            errors.append(f"{rel} packs on start Yes")
        return errors

    def test_core_alias_appendix_ask_at_start_both_roles(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core)
        table_fold = table.casefold()
        init_row = next(
            line
            for line in table.splitlines()
            if "init / first wave" in line.casefold()
        )
        self.assertIn("must ask", init_row.casefold())
        self.assertIn("do not pack/spawn", init_row)
        self.assertIn("of close --checklist", init_row)
        self.assertIn("fresh-context review packet", table)
        self.assertIn(self.ASK, table)
        self.assertNotIn(self.OLD_ASK, table)
        self.assertIn("two packs", table)
        self.assertIn("two children", table)
        self.assertIn("pack+spawn both", table)
        self.assertIn("stored yes", table.casefold())
        self.assertIn("stored no", table.casefold())
        self.assertIn("not the review-role ask", table_fold)
        self.assertIn("never silent", table_fold)
        self.assertIn("both", table_fold)
        self.assertIn("--role adversary", table)
        self.assertIn("--role verifier", table)
        self.assertIn("--evaluator-consent", init_row)
        self.assertNotIn("store `--done-when-mission`", table)
        self.assertIn("after close", table_fold)
        self.assertIn("of learn", table)
        self.assertIn("self-praise", table_fold)
        self.assertIn("not a new close gate", table_fold)
        self.assertEqual(self.xor_errors(table, "SKILL.md table"), [])
        self.assertEqual(self.timing_errors(table, "SKILL.md table"), [])

        appendix_fold = appendix.casefold()
        self.assertIn("fresh-context review packet", appendix_fold)
        self.assertIn(self.ASK.casefold(), appendix_fold)
        self.assertNotIn(self.OLD_ASK, appendix)
        self.assertIn("do not pack/spawn", appendix_fold)
        self.assertIn("two packs", appendix_fold)
        self.assertIn("two children", appendix_fold)
        self.assertIn("pack+spawn both", appendix_fold)
        self.assertIn("stored yes", appendix_fold)
        self.assertIn("never silent", appendix_fold)
        self.assertIn("init / first wave", appendix_fold)
        self.assertIn("of learn", appendix_fold)
        self.assertIn("not the review-role ask", appendix_fold)
        self.assertIn("self-praise is not review", appendix_fold)
        self.assertIn("not a new close gate", appendix_fold)
        self.assertEqual(
            self.xor_errors(appendix, "references/skill-appendix.md"),
            [],
        )
        self.assertEqual(
            self.timing_errors(appendix, "references/skill-appendix.md"),
            [],
        )
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        hero = readme[: readme.index("## Install")]
        hero_fold = hero.casefold()
        self.assertIn("fresh-context review packet", hero_fold)
        self.assertIn(self.ASK, hero)
        self.assertNotIn(self.OLD_ASK, hero)
        self.assertIn("do not pack/spawn", hero_fold)
        self.assertIn("two packs", hero_fold)
        self.assertIn("pack+spawn both", hero_fold)
        self.assertIn("stored yes", hero_fold)
        self.assertIn("never silent", hero_fold)
        self.assertIn("init / first wave", hero_fold)
        self.assertIn("both", hero_fold)
        self.assertIn("not the review-role ask", hero_fold)
        self.assertIn("--evaluator-consent", hero)
        self.assertIn("evaluator_consent", hero)
        self.assertEqual(self.xor_errors(hero, "README.md hero"), [])
        self.assertEqual(self.timing_errors(hero, "README.md hero"), [])
        speak_src = (ROOT / "scripts" / "of" / "cli" / "spec_cmd.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("KEY = \"evaluator_consent\"", speak_src)
        self.assertIn("STATUS_UNSET", speak_src)
        self.assertNotIn(self.ASK, speak_src)
        self.assertNotIn(self.OLD_ASK, speak_src)
        self.assertIn("stored yes: pack+spawn both", speak_src)
        self.assertIn("stored no:", speak_src)

    def test_start_yes_must_not_pack(self) -> None:
        fake = (
            "## What to type next\n"
            f"| init / first wave plan | {self.ASK} Yes → pack+spawn both |\n"
            "## When to use\n"
        )
        errs = self.timing_errors(fake, "fake.md")
        self.assertTrue(errs, errs)
        self.assertTrue(any("packs on start Yes" in e for e in errs), errs)

    def test_xor_end_of_wave_menu_fails_teaching(self) -> None:
        fake = (
            "## What to type next\n"
            "| leftover learn | `--protocol` / `--promote` |\n"
            "| ask | `of pack --role adversary` and/or `--role verifier` |\n"
            "| menu | pick one role |\n"
            "| close | adversary or verifier or close |\n"
            "## When to use\n"
        )
        errs = self.xor_errors(fake, "fake.md")
        self.assertTrue(errs, errs)
        self.assertTrue(any("and/or `--role verifier`" in e for e in errs), errs)
        self.assertTrue(any("adversary or verifier or close" in e for e in errs), errs)
        self.assertTrue(any("pick one role" in e for e in errs), errs)


class SkillWaveReviewScope(unittest.TestCase):
    """Large N scoped to this wave owns-path / published set. #282."""

    def test_appendix_teaches_scope_not_init_ask_skip(self) -> None:
        appendix = SkillSurface.appendix(ROOT)
        section_start = appendix.find("#### Wave-end review scope")
        self.assertGreaterEqual(section_start, 0)
        rest = appendix[section_start:]
        nxt = rest.find("\n#### ", 1)
        if nxt < 0:
            nxt = rest.find("\n### ")
        section = rest if nxt < 0 else rest[:nxt]
        fold = section.casefold()
        self.assertIn("review_scope", fold)
        self.assertIn("scoped", fold)
        self.assertIn("this wave", fold)
        self.assertIn("owns-path", fold)
        self.assertIn("published", fold)
        self.assertIn("do not drop", fold)
        for band in ("1-4", "5-10", "10-50"):
            self.assertIn(band, section)
        skip = SkillInitAskSkip.skip_section(appendix)
        skip_fold = skip.casefold()
        for band in SkillInitAskSkip.BANDS:
            self.assertNotIn(band, skip_fold)
        self.assertIn("cite set", fold)
        self.assertNotIn("owns_paths write", fold)


class SkillInitAskSkip(unittest.TestCase):
    """Small fields skip theater init asks; large fields still store evaluator. #289."""

    HEADING = "#### Init ask skip"
    SMALL = "1-2 exclusive slices"
    FOUR = ("catalog", "cheap/frontier", "mix", "evaluator")
    BANDS = ("1-4", "5-10", "10-50")

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    @staticmethod
    def skip_section(text: str) -> str:
        start = text.find(SkillInitAskSkip.HEADING)
        if start < 0:
            return ""
        rest = text[start:]
        nxt = rest.find("\n#### ", 1)
        if nxt < 0:
            nxt = rest.find("\n### ")
        return rest if nxt < 0 else rest[:nxt]

    def test_small_field_skips_theater_asks(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core)
        table_fold = table.casefold()
        self.assertIn("InitAskSkip small", table)
        self.assertIn(self.SMALL, table)
        for needle in self.FOUR:
            self.assertIn(needle, table_fold)
        self.assertIn("skip catalog", table_fold)
        self.assertIn("no silent reviewers", table_fold)
        self.assertIn("never silent mix", table_fold)
        self.assertIn("detect or hold", table_fold)
        self.assertIn("contrast → close", table_fold)
        small_row = next(
            line for line in table.splitlines() if "InitAskSkip small" in line
        )
        small_fold = small_row.casefold()
        self.assertIn("skip", small_fold)
        self.assertNotIn("must ask", small_fold)
        self.assertNotIn("must propose", small_fold)
        self.assertNotIn("consult", small_fold)
        self.assertEqual(SkillSurface.errors(ROOT), [])
        self.assertLessEqual(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_MAX_BYTES
        )
        self.assertIn("InitAskSkip", SkillSurface.CORE_POINTERS)
        self.assertIn(self.HEADING, SkillSurface.APPENDIX_MARKERS)

    def test_large_field_still_stores_evaluator_on_yes(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core)
        init_row = next(
            line
            for line in table.splitlines()
            if "init / first wave" in line.casefold()
        )
        self.assertIn("InitAskSkip", init_row)
        self.assertIn("Large", init_row)
        self.assertIn("must ask", init_row.casefold())
        self.assertIn("--evaluator-consent", init_row)
        self.assertNotIn("store `--done-when-mission`", init_row)
        self.assertIn("stored yes", init_row.casefold())
        self.assertIn("pack+spawn both", init_row)
        self.assertIn(SkillEvaluatorPacket.ASK, init_row)
        self.assertIn("never silent", init_row.casefold())
        section = self.skip_section(appendix)
        self.assertTrue(section, "appendix missing Init ask skip table")
        self.assertIn(self.SMALL, section)
        self.assertIn("store `--evaluator-consent`", section)
        self.assertIn("stored yes", section.casefold())
        self.assertIn("pack+spawn both", section.casefold())
        self.assertIn("#281", section)
        self.assertIn("#273", section)
        self.assertIn("present:none", section.casefold())
        folded = section.casefold()
        for band in self.BANDS:
            self.assertNotIn(band, folded)
        self.assertNotIn("of ask", table.casefold())
        self.assertNotIn("of ask", section.casefold())


class SkillWaveEndBothRoles(unittest.TestCase):
    """After implementer settle, stored yes runs both review roles. #280.

    Reuse (design-first; written before the wording cut):

    | Existing | Already covers | This cut |
    |---|---|---|
    | EvaluatorPacket store-at-start (#235/#288) | `ORDER.evaluator_consent` | read `consent_of`; per-wave `due` |
    | `of pack --role verifier\\|adversary` | packet + role contracts | scoped to this wave residual |
    | SkillWaveSettleAutoContinue / DriveAfterIntegrate (#263/#191) | `in_flight=0` + printed `next` | gate: due→PACK; refuse→HOLD; green→printed next |
    | OwnedWrite / SkillArtifactProve (#251/#235) | verifier reads bytes | no `of prove` |
    | resume_next_lines | HOLD / PACK / NEXT-WAVE labels | review refuse + due detail |

    Trigger: pulse/resume `in_flight=0`, implementer residual published,
    wave not integrated. Consent yes → pack both before collect/next-wave.
    Consent no → skip. Refuse → HOLD. Green → DriveAfterIntegrate.
    Net-new verb: none. No supervisor. No VERSION bump.
    """

    SETTLE = "after each wave settle"
    SKIP = "skip review"
    HOLD = "review refused"
    BYTES = "published residual"

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_appendix_teach_per_wave_both_roles(self) -> None:
        core = SkillSurface.core(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core)
        table_fold = table.casefold()
        init_row = next(
            line
            for line in table.splitlines()
            if "init / first wave" in line.casefold()
        )
        self.assertIn(self.SETTLE, init_row.casefold())
        self.assertIn("before next-wave", init_row.casefold())
        self.assertIn(self.SKIP, init_row.casefold())
        self.assertIn("pack+spawn both", init_row)
        self.assertIn("--role adversary", init_row)
        self.assertIn("--role verifier", init_row)
        self.assertIn("--evaluator-consent", init_row)
        self.assertIn("not a second ask", table_fold)
        self.assertIn("in_flight=0", table)
        self.assertIn("Wave-end review scope", table)
        self.assertIn("pack both review roles", table_fold)
        self.assertNotIn("before close pack+spawn", table_fold)
        alias_fold = SkillSurface.alias(ROOT).casefold()
        self.assertIn("load sibling", alias_fold)
        self.assertNotIn("before close pack+spawn", alias_fold)
        appendix_fold = appendix.casefold()
        self.assertIn(self.SETTLE, appendix_fold)
        self.assertIn(self.SKIP, appendix_fold)
        self.assertIn("before next-wave", appendix_fold)
        self.assertIn("evaluatorpacket", appendix_fold)
        self.assertIn("evaluatorpacket.due", appendix_fold)
        self.assertIn("gate_action", appendix_fold)
        self.assertIn("do not drop", appendix_fold)
        self.assertIn("consent no", appendix_fold)
        self.assertIn("driveafterintegrate", appendix_fold)
        self.assertIn(self.HOLD, appendix_fold)
        self.assertIn("ownedwrite", appendix_fold)
        self.assertIn(self.BYTES, appendix_fold)
        self.assertNotIn("of continue", table_fold)
        self.assertNotIn("of continue", alias_fold)
        self.assertNotIn("of continue", appendix_fold)
        self.assertEqual(SkillEvaluatorPacket.xor_errors(table, "SKILL.md table"), [])
        self.assertEqual(SkillSurface.errors(ROOT), [])
        self.assertLessEqual(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_MAX_BYTES
        )
        source = (ROOT / "scripts" / "of" / "cli" / "spec_cmd.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("def due(", source)
        self.assertIn("def gate_action(", source)
        self.assertIn("KEY = \"evaluator_consent\"", source)
        self.assertIn("HOLD_DETAIL", source)
        ops = (ROOT / "scripts" / "of" / "cli" / "ops.py").read_text(encoding="utf-8")
        self.assertIn("DriveAfterIntegrate.gate", ops)

    def test_does_not_invent_supervisor_or_xor_or_new_verb(self) -> None:
        for rel, body in (
            ("SKILL.md", SkillSurface.core(ROOT)),
            ("of/SKILL.md", SkillSurface.alias(ROOT)),
            ("references/skill-appendix.md", SkillSurface.appendix(ROOT)),
        ):
            fold = body.casefold()
            self.assertNotIn("of continue", fold, rel)
            self.assertNotIn("of review", fold, rel)
            self.assertEqual(SkillEvaluatorPacket.xor_errors(body, rel), [])


class SkillSharedWorktree(unittest.TestCase):
    """SKILL teaches two worktrees or series; disjoint owns-path is not enough. #214."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_shared_worktree(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("shared_worktree", table)
        self.assertIn("owns-path", table)
        self.assertIn("worktree add", table)
        self.assertIn("series", table)
        self.assertIn("head/index", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("shared_worktree", fold, name)
            self.assertIn("owns-path", fold, name)
            self.assertIn("worktree add", fold, name)
            self.assertIn("series", fold, name)
        self.assertIn("disjoint `--owns-path` is not enough", appendix.casefold())
        self.assertIn("of worktree add --child-id", appendix)
        source = (ROOT / "scripts" / "of" / "pack.py").read_text(encoding="utf-8")
        self.assertIn("class SharedWorktree", source)
        self.assertIn('KIND = "shared_worktree"', source)


class SkillOwnsPathCoverage(unittest.TestCase):
    """SKILL teaches owns-path must cover every slice-named path. #257.

    Reuse (design-first; written before the wording cut):

    | Existing | Already covers | This cut |
    |---|---|---|
    | `--owns-path` / overlap | same-wave exclusive write set | coverage vs `--slice` |
    | `SharedWorktree` / `SliceLint` | advisory pack WARN | same emit path |
    | OwnedWrite #251/#252 | collect zero writes | pack-time only |
    | SkillSurface core/appendix | hosts load the core | needles + packaging test |

    Net-new surface: none. No VERSION bump (0.8.20 is #258).
    """

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_owns_path_coverage(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("owns-path", table)
        self.assertIn("covering slice paths", table)
        self.assertIn("empty owns-path", table)
        self.assertIn("warns", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("owns-path", fold, name)
            self.assertIn("slice", fold, name)
        appendix_fold = appendix.casefold()
        self.assertIn("owns_path_empty", appendix_fold)
        self.assertIn("owns_path_incomplete", appendix_fold)
        self.assertIn("every path `--slice` names", appendix_fold)
        self.assertIn("of unpack --child-id", appendix)
        self.assertIn("#251", appendix)
        self.assertIn("ark-check", appendix_fold)
        source = (ROOT / "scripts" / "of" / "pack.py").read_text(encoding="utf-8")
        self.assertIn("class OwnsPathCoverage", source)
        self.assertIn('EMPTY_KIND = "owns_path_empty"', source)
        self.assertIn('KIND = "owns_path_incomplete"', source)
        self.assertEqual(SkillSurface.errors(ROOT), [])


class SkillDeadStartedOnlyForce(unittest.TestCase):
    """SKILL teaches dead started-only HOLD → SPAWN --FORCE. #242."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_dead_started_only_force(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("spawn --force", table)
        self.assertIn("started-only", table)
        self.assertIn("do not pack", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("spawn --force", fold, name)
            self.assertIn("started-only", fold, name)
        source = (ROOT / "scripts" / "of" / "field.py").read_text(encoding="utf-8")
        self.assertIn("class DeadStartedOnly:", source)
        self.assertIn("SPAWN --FORCE", source)


class SkillLiveQuietStuck(unittest.TestCase):
    """SKILL teaches live pid + long QUIET + no residual → HITL next. #256."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_live_quiet_stuck(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("quiet past stale", table)
        self.assertIn("hitl", table)
        self.assertIn("force-spawn", table)
        self.assertIn("switch adapter", table)
        self.assertIn("do not claim done", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("quiet past stale", fold, name)
            self.assertIn("force-spawn", fold, name)
            self.assertIn("switch adapter", fold, name)
            self.assertIn("do not claim done", fold, name)
        source = (ROOT / "scripts" / "of" / "field.py").read_text(encoding="utf-8")
        self.assertIn("class LiveQuietStuck:", source)
        self.assertIn("do not claim done", source)
        self.assertNotIn("SIGKILL", source.split("class LiveQuietStuck:", 1)[1].split("class FieldSignal:", 1)[0])


class SkillForceSpawnPid(unittest.TestCase):
    """SKILL teaches force-spawn pid liveness and the stuck signal. #213."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_force_spawn_pid(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("force-spawn", table)
        self.assertIn("pid", table)
        self.assertIn("refuses", table)
        self.assertIn("stuck", table)
        self.assertIn("hung", table)
        self.assertIn("dead-without-metadata", table)
        self.assertIn("not a supervisor", table)
        self.assertNotIn("override a dead one", core.casefold())
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("force-spawn", fold, name)
            self.assertIn("pid", fold, name)
            self.assertIn("stuck", fold, name)
            self.assertIn("not a supervisor", fold, name)
        source = (ROOT / "scripts" / "of" / "field.py").read_text(encoding="utf-8")
        self.assertIn("def live_pid", source)
        self.assertIn("DEAD_WITHOUT_METADATA", source)


class SkillSpawnEndedSignal(unittest.TestCase):
    """SKILL teaches done_without_residual and host Write ≠ escalate_up. #200."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_ended_spawn_signal(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("done_without_residual", table)
        self.assertIn("not a healthy", table)
        self.assertIn("alive", table)
        self.assertIn("denied_actions", table)
        self.assertIn("write", table)
        self.assertIn("escalate_up", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("done_without_residual", fold, name)
            self.assertIn("ended_at", fold, name)
            self.assertIn("write", fold, name)
        self.assertIn("recovery/spawn-ended-without-residual", appendix)
        source = (ROOT / "scripts" / "of" / "field.py").read_text(encoding="utf-8")
        self.assertIn("ENDED_WITHOUT_RESIDUAL", source)
        regime = (ROOT / "scripts" / "of" / "regime.py").read_text(encoding="utf-8")
        self.assertIn("class HostWriteDenial:", regime)


class SkillCursorTierRefuse(unittest.TestCase):
    """SKILL / /of teach cursor tier-only refuses; pass --model; no invented alias."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_cursor_tier_refuse(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("cursor", table)
        self.assertIn("refuses", table)
        self.assertIn("--model", table)
        self.assertIn("no alias", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("cursor", fold, name)
            self.assertIn("refuses", fold, name)
            self.assertIn("--model", fold, name)
            self.assertIn("no", fold, name)
            self.assertIn("alias", fold, name)
        self.assertIn("recovery/cursor-tier-model", appendix)
        source = (ROOT / "scripts" / "of_adapters.py").read_text(encoding="utf-8")
        self.assertIn("TIER_NEED_MODEL", source)
        self.assertIn("require_named_model", source)


class SkillOperatorAction(unittest.TestCase):
    """SKILL / /of teach yolo + inherit as audited operator actions."""

    @staticmethod
    def table(skill: str) -> str:
        return skill.split("## What to type next", 1)[1].split("## When to use", 1)[0]

    def test_core_alias_appendix_teach_operator_actions(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = self.table(core).casefold()
        self.assertIn("of_trust=yolo", table)
        self.assertIn("of_spawn_env=inherit", table)
        self.assertIn("must ask", table)
        self.assertIn("operator action", table)
        self.assertIn("not silent defaults", table)
        self.assertIn("never invent", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("operator action", fold, name)
            self.assertIn("of_trust=yolo", fold, name)
            self.assertIn("of_spawn_env=inherit", fold, name)
            self.assertIn("not silent", fold, name)
            self.assertIn("must ask", fold, name)
        source = (ROOT / "scripts" / "of_adapters.py").read_text(encoding="utf-8")
        self.assertIn("class OperatorAction:", source)
        self.assertIn("not silent defaults", source)


class SkillWriteFloor(unittest.TestCase):
    """SKILL / /of / appendix teach residual write-floor across every adapter."""

    def test_core_alias_appendix_teach_write_floor(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = SkillOperatorAction.table(core).casefold()
        self.assertIn("write-floor", table)
        self.assertIn("conservative", table)
        self.assertIn("opt-out", table)
        self.assertIn("of_trust=yolo", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("write-floor", fold, name)
            self.assertIn("conservative", fold, name)
        appendix_fold = appendix.casefold()
        self.assertIn("worker-start", appendix_fold)
        self.assertIn("of_agent", appendix_fold)
        adapters = (ROOT / "references" / "adapters.md").read_text(encoding="utf-8")
        self.assertIn("WriteFloor", adapters)
        self.assertIn("worker-start", adapters)
        self.assertIn("settings.local.json", adapters)
        source = (ROOT / "scripts" / "of_adapters.py").read_text(encoding="utf-8")
        self.assertIn("class WriteFloor:", source)
        self.assertIn("CLAUDE_SETTINGS", source)
        self.assertIn('DEFAULT_TRUST_PROFILE = "auto-edit"', source)


class SkillHostMcp(unittest.TestCase):
    """SKILL / /of teach agy/grok host-MCP isolate + pulse cpu= on no writes yet."""

    def test_core_alias_appendix_teach_host_mcp(self) -> None:
        core = SkillSurface.core(ROOT)
        alias = SkillSurface.alias(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        table = SkillOperatorAction.table(core).casefold()
        self.assertIn("of_spawn_mcp=inherit", table)
        self.assertIn("cpu=", table)
        self.assertIn("no writes yet", table)
        for body, name in (
            (core, "SKILL.md"),
            (appendix, "references/skill-appendix.md"),
        ):
            fold = body.casefold()
            self.assertIn("of_spawn_mcp", fold, name)
            self.assertIn("isolate", fold, name)
            self.assertIn("cpu=", fold, name)
        source = (ROOT / "scripts" / "of_adapters.py").read_text(encoding="utf-8")
        self.assertIn("class HostMcp:", source)
        self.assertIn("SPAWN_MCP_VAR", source)



class SkillAliasPointer(unittest.TestCase):
    """ /of is a trigger. Hosts load sibling SKILL.md. Not a second contract. #287."""

    def test_alias_is_pointer_under_the_same_cap(self) -> None:
        self.assertEqual(SkillSurface.errors(ROOT), [])
        alias = SkillSurface.alias(ROOT)
        self.assertLessEqual(
            SkillSurface.alias_bytes(ROOT), SkillSurface.CORE_MAX_BYTES
        )
        desc = SkillSurface.quoted_description(alias)
        self.assertLessEqual(len(desc), SkillSurface.DESC_MAX_CHARS)
        self.assertLess(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_TARGET_BYTES
        )
        for needle in SkillSurface.ALIAS_POINTERS:
            self.assertIn(needle, alias, needle)
        self.assertNotIn("of eval", alias)
        self.assertNotIn("read the appendix before pack", alias.casefold())
        self.assertIn("not a second contract", alias.casefold())


class SkillSurfaceCore(unittest.TestCase):
    """Always-loaded SKILL.md is a short core. Appendix keeps full procedure."""

    def test_core_is_under_cap_and_points_at_appendix(self) -> None:
        self.assertEqual(SkillSurface.errors(ROOT), [])
        self.assertLessEqual(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_MAX_BYTES
        )
        self.assertLess(
            SkillSurface.core_bytes(ROOT),
            SkillSurface.CORE_TARGET_BYTES,
            "core must stay a cut vs the 62477-byte 0.7.65 monolith",
        )
        core = SkillSurface.core(ROOT)
        self.assertIn("Hosts load this file only", core)
        self.assertIn(SkillSurface.APPENDIX, core)
        self.assertIn("## What to type next", core)
        alias = SkillSurface.alias(ROOT)
        self.assertIn(SkillSurface.APPENDIX, alias)
        self.assertTrue((ROOT / SkillSurface.CHILD).is_file())
        self.assertFalse((ROOT / "SLAVE.md").exists())

    def test_install_skill_surface_list_names_child_not_slave(self) -> None:
        """#302 dest allowlist must copy CHILD.md, not the old hot-path name."""
        src = INSTALL.read_text(encoding="utf-8")
        if "SKILL_SURFACE_FILES" not in src:
            return
        start = src.index("SKILL_SURFACE_FILES")
        block = src[start : start + 240]
        self.assertIn("CHILD.md", block)
        self.assertNotIn("SLAVE.md", block)

    def test_hot_path_pointers_name_child_md(self) -> None:
        for rel in (
            "references/kernel-1x.md",
            "AGENTS.md",
            "README.md",
            "references/skill-appendix.md",
            "docs/glossary.md",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("CHILD.md", text, rel)
            stripped = text.replace(".orderfield/SLAVE.md", "")
            self.assertNotIn("](SLAVE.md)", stripped, rel)
            self.assertNotIn("](../SLAVE.md)", stripped, rel)

    def test_leader_surface_keeps_kernel_verbs(self) -> None:
        leader = SkillSurface.leader(ROOT)
        for needle in (
            "of resume",
            "of pack",
            "of spawn",
            "of collect",
            "of integrate",
            "of contrast",
            "of close --checklist",
            "of issue",
            "of eval --strict --kernel",
            "**Stay-on-the-run.**",
            "## Forbidden",
            "Do not pack a whole phase as one slice",
        ):
            self.assertIn(needle, leader, needle)
        core_table = SkillSurface.core(ROOT).split("## What to type next", 1)[1].split(
            "## When to use", 1
        )[0]
        self.assertNotIn("of eval", core_table)

    def test_install_copies_appendix(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-skill-surface-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = run(ROOT, "bash", str(INSTALL), "--root", str(tmp), "--generic")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        dest = tmp / ".agents" / "skills" / "orderfield"
        self.assertTrue((dest / SkillSurface.CORE).is_file())
        self.assertTrue((dest / SkillSurface.APPENDIX).is_file())
        self.assertTrue((dest / SkillSurface.CHILD).is_file())
        self.assertFalse((dest / "SLAVE.md").exists())
        installed = (dest / SkillSurface.CORE).read_text(encoding="utf-8")
        self.assertIn(SkillSurface.APPENDIX, installed)


class SkillProductBar(unittest.TestCase):
    """#323 design A: SKILL/appendix teach design-twice, deep modules, tests≠Ready."""

    def test_core_cannot_read_green_tests_as_ready(self) -> None:
        core = SkillSurface.core(ROOT)
        appendix = SkillSurface.appendix(ROOT)
        fold = core.casefold()
        self.assertIn("unittest/ci green is not ready", fold)
        self.assertIn("design-twice", fold)
        self.assertIn("deep modules", fold)
        appendix_fold = appendix.casefold()
        self.assertIn("unittest/ci green is not ready", appendix_fold)
        self.assertIn("design-twice", appendix_fold)
        self.assertIn("deep module", appendix_fold)
        self.assertIn("hurry-to-green", appendix_fold)
        self.assertNotIn("of design", fold)
        self.assertNotIn("of design", appendix_fold)
        self.assertEqual(SkillSurface.errors(ROOT), [])
        self.assertLess(
            SkillSurface.core_bytes(ROOT), SkillSurface.CORE_TARGET_BYTES
        )


if __name__ == "__main__":
    unittest.main()
