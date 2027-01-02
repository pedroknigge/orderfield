"""Skill install contract v1: one real copy, Claude adapter, doctor, trash."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL_PY = ROOT / "install.py"
INSTALL_SH = ROOT / "install.sh"
INSTALL_PS1 = ROOT / "install.ps1"
NAME = "orderfield"
ALIAS = "of"
LEGACY_GLOBAL = (
    ".claude/skills",
    ".codex/skills",
    ".cursor/skills",
    ".opencode/skills",
    ".grok/skills",
    ".gemini/config/skills",
    ".gemini/antigravity-cli/skills",
    ".gemini/skills",
    ".orca/skills",
    ".qwen/skills",
    ".fx/skills",
)
FAKE_HARNESS = (
    ".claude",
    ".codex",
    ".grok",
    ".gemini/config",
    ".gemini/antigravity-cli",
    ".cursor",
    ".config/opencode",
    ".fx",
    ".qwen",
    ".orca",
)
OTHER_ROOTS = (
    ".codex/skills",
    ".grok/skills",
    ".cursor/skills",
    ".opencode/skills",
    ".config/opencode/skills",
    ".qwen/skills",
    ".orca/skills",
    ".fx/skills",
    ".gemini/skills",
    ".gemini/config/skills",
    ".gemini/antigravity-cli/skills",
)


def env_for(home: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in {
        "CLAUDE_CONFIG_DIR", "CODEX_HOME", "GROK_HOME", "FX_HOME",
        "OPENCODE_CONFIG_DIR", "QWEN_HOME",
    }}
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    if extra:
        env.update(extra)
    return env


def run_install(args: list[str], home: Path, cwd: Path, rc: int | None = 0) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(INSTALL_PY), *args]
    proc = subprocess.run(cmd, cwd=cwd, env=env_for(home), capture_output=True, text=True)
    if rc is not None:
        if proc.returncode != rc:
            raise AssertionError(f"rc {proc.returncode} != {rc}\n{proc.stdout}{proc.stderr}")
    return proc


def tree_sig(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not root.exists():
        return out
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            try:
                target = os.readlink(path)
            except OSError:
                target = "junction"
            out[rel] = f"link:{target}"
        elif path.is_file():
            out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        elif path.is_dir():
            out[rel] = "dir"
    return out


def write_skill(dest: Path, name: str, extra: str = "") -> None:
    dest.mkdir(parents=True, exist_ok=True)
    dest.joinpath("SKILL.md").write_text(
        f"---\nname: {name}\ndescription: \"seed\"\n{extra}---\n# {name}\n",
        encoding="utf-8",
    )


def seed_legacy(base: Path) -> None:
    for rel in LEGACY_GLOBAL:
        write_skill(base / rel / NAME, NAME)
        write_skill(base / rel / ALIAS, ALIAS, "metadata:\n  alias-of: orderfield\n")


def is_adapter(path: Path) -> bool:
    if path.is_symlink():
        return True
    checker = getattr(path, "is_junction", None)
    if callable(checker):
        try:
            return bool(checker())
        except OSError:
            return False
    if os.name != "nt":
        return False
    try:
        return getattr(path.lstat(), "st_reparse_tag", 0) == 0xA0000003
    except OSError:
        return False


class ContractE2E(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="of-contract-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        for rel in FAKE_HARNESS:
            (self.home / rel).mkdir(parents=True)

    def install(self, *args: str, rc: int = 0) -> subprocess.CompletedProcess[str]:
        return run_install(["--global", *args], self.home, self.tmp, rc)

    def doctor(self, *args: str, rc: int | None = None) -> subprocess.CompletedProcess[str]:
        return run_install(["doctor", "--global", *args], self.home, self.tmp, rc)

    def assert_one_copy(self, base: Path) -> None:
        canon = base / ".agents/skills" / NAME
        alias = base / ".agents/skills" / ALIAS
        self.assertTrue((canon / "SKILL.md").is_file(), canon)
        self.assertFalse(canon.is_symlink())
        self.assertTrue((alias / "SKILL.md").is_file(), alias)
        self.assertIn("alias-of: orderfield", (alias / "SKILL.md").read_text(encoding="utf-8"))
        claude = base / ".claude/skills" / NAME
        if (base / ".claude").exists():
            self.assertTrue(is_adapter(claude), claude)
            self.assertEqual(claude.resolve(), canon.resolve())
            self.assertTrue(is_adapter(base / ".claude/skills" / ALIAS))
        for rel in OTHER_ROOTS:
            for skill in (NAME, ALIAS):
                path = base / rel / skill
                if not (path.exists() or path.is_symlink()):
                    continue
                text = (path / "SKILL.md").read_text(encoding="utf-8") if (path / "SKILL.md").is_file() else ""
                owned = f"name: {skill}" in text and (skill != ALIAS or "alias-of: orderfield" in text)
                self.assertFalse(owned, path)
        self.assertFalse((base / ".fx/skills" / NAME).exists())

    def test_clean_install(self) -> None:
        self.install()
        self.assert_one_copy(self.home)
        self.assertFalse((self.home / ".fx/skills").exists() and any((self.home / ".fx/skills").iterdir()))

    def test_upgrade_from_legacy(self) -> None:
        seed_legacy(self.home)
        foreign = self.home / ".gemini/skills" / NAME
        write_skill(foreign, "other-skill")
        write_skill(self.home / ".agents/skills/unrelated", "unrelated")
        unrelated = self.home / ".agents/skills/unrelated/SKILL.md"
        self.install()
        self.assert_one_copy(self.home)
        self.assertIn("name: other-skill", foreign.joinpath("SKILL.md").read_text(encoding="utf-8"))
        self.assertTrue(unrelated.is_file())
        trash = self.home / ".agents/.skill-trash"
        self.assertTrue(trash.is_dir())
        moved = list(trash.rglob(NAME))
        self.assertTrue(moved, "legacy copies must land in trash")

    def test_doctor_before_and_after(self) -> None:
        seed_legacy(self.home)
        before = tree_sig(self.home)
        first = self.doctor(rc=1)
        self.assertEqual(tree_sig(self.home), before)
        text = first.stdout + first.stderr
        for rel in LEGACY_GLOBAL:
            self.assertIn(str(self.home / rel / NAME), text, rel)
        fixed = self.doctor("--fix", rc=0)
        self.assert_one_copy(self.home)
        self.assertTrue((self.home / ".agents/.skill-trash").is_dir())
        self.assertIn("moved", fixed.stdout)
        again = self.doctor(rc=0)
        self.assertEqual(again.returncode, 0)
        trash_before = tree_sig(self.home / ".agents/.skill-trash")
        second = self.doctor("--fix", rc=0)
        self.assertIn("moved 0 path(s)", second.stdout)
        self.assertEqual(tree_sig(self.home / ".agents/.skill-trash"), trash_before)

    def test_broken_link(self) -> None:
        (self.home / ".claude/skills").mkdir(parents=True)
        link = self.home / ".claude/skills" / NAME
        target = self.home / ".agents/skills" / NAME
        link.symlink_to(target)
        listed = self.doctor(rc=1)
        self.assertIn("broken-link", listed.stdout)
        self.doctor("--fix", rc=None)
        self.assertFalse(link.exists() or link.is_symlink())
        trash = self.home / ".agents/.skill-trash"
        trash_links = []
        if trash.exists():
            for dirpath, dirnames, filenames in os.walk(trash, followlinks=False):
                for name in dirnames + filenames:
                    if name == NAME:
                        trash_links.append(Path(dirpath) / name)
        self.assertTrue(trash_links)

    def test_install_twice_identical(self) -> None:
        self.install()
        first = tree_sig(self.home)
        self.install()
        self.assertEqual(tree_sig(self.home), first)

    def test_project_scope_clean_and_doctor(self) -> None:
        project = self.tmp / "project"
        project.mkdir()
        for rel in FAKE_HARNESS:
            (project / rel).mkdir(parents=True)
        run_install(["--project", "--root", str(project)], self.home, self.tmp)
        self.assert_one_copy(project)
        self.assertFalse((self.home / ".agents").exists())
        seed_legacy(project)
        listed = run_install(["doctor", "--project", "--root", str(project)], self.home, self.tmp, rc=1)
        self.assertIn(str(project / ".codex/skills" / NAME), listed.stdout)
        run_install(["doctor", "--project", "--root", str(project), "--fix"], self.home, self.tmp, rc=0)
        self.assert_one_copy(project)
        run_install(["doctor", "--project", "--root", str(project)], self.home, self.tmp, rc=0)

    def test_foreign_of_without_alias(self) -> None:
        dest = self.home / ".codex/skills" / ALIAS
        write_skill(dest, ALIAS)
        self.install()
        self.assertEqual((dest / "SKILL.md").read_text(encoding="utf-8"), "---\nname: of\ndescription: \"seed\"\n---\n# of\n")
        self.assert_one_copy(self.home)

    def test_legacy_of_alias_moves(self) -> None:
        write_skill(self.home / ".cursor/skills" / ALIAS, ALIAS, "metadata:\n  alias-of: orderfield\n")
        self.install()
        self.assertFalse((self.home / ".cursor/skills" / ALIAS).exists())
        self.assertTrue(list((self.home / ".agents/.skill-trash").rglob(ALIAS)))

    def test_launcher_repoint(self) -> None:
        self.install()
        kernel = self.home / ".agents/skills" / NAME / "scripts/of.py"
        launcher = self.home / ".local/bin" / ("of.cmd" if os.name == "nt" else "of")
        legacy = self.home / ".grok/skills" / NAME / "scripts/of.py"
        if os.name == "nt":
            launcher.write_text(f'@echo off\r\n"{sys.executable}" "{legacy}" %*\r\n', encoding="utf-8")
        else:
            launcher.unlink()
            launcher.symlink_to(legacy)
        listed = self.doctor(rc=1)
        self.assertIn("launcher", listed.stdout)
        self.doctor("--fix", rc=0)
        pointed = os.readlink(launcher) if launcher.is_symlink() else launcher.read_text(encoding="utf-8")
        self.assertIn(str(kernel), pointed.replace("\\", "/").replace(str(kernel).replace("\\", "/"), str(kernel)))
        if os.name != "nt":
            self.assertEqual(Path(os.readlink(launcher)).resolve(), kernel.resolve())

    def test_hook_dedupe(self) -> None:
        self.install()
        (self.home / ".codex").mkdir(exist_ok=True)
        hooks = self.home / ".codex/hooks.json"
        legacy = str(self.home / ".claude/skills" / NAME / "hooks/run.sh")
        hooks.write_text(json.dumps({
            "hooks": {
                "Stop": [
                    {"hooks": [{"type": "command", "command": f"sh {legacy} stop"}]},
                    {"hooks": [{"type": "command", "command": f"sh {legacy} stop"}]},
                    {"hooks": [{"type": "command", "command": "echo user"}]},
                ]
            }
        }), encoding="utf-8")
        listed = self.doctor(rc=1)
        self.assertIn("hooks", listed.stdout)
        self.doctor("--fix", rc=0)
        data = json.loads(hooks.read_text(encoding="utf-8"))
        stop = data["hooks"]["Stop"]
        ours = [e for e in stop if NAME in json.dumps(e)]
        self.assertEqual(len(ours), 1, stop)
        self.assertTrue(any("echo user" in json.dumps(e) for e in stop))
        blob = json.dumps(ours[0]).replace("\\", "/")
        while "//" in blob:
            blob = blob.replace("//", "/")
        self.assertIn(".agents/skills/orderfield/hooks/run.sh", blob)

    def test_generic_skips_adapter(self) -> None:
        self.install("--generic")
        self.assertTrue((self.home / ".agents/skills" / NAME / "SKILL.md").is_file())
        self.assertFalse((self.home / ".claude/skills" / NAME).exists())

    def test_claude_skills_link_is_not_deleted(self) -> None:
        (self.home / ".agents/skills").mkdir(parents=True)
        (self.home / ".claude/skills").symlink_to(self.home / ".agents/skills")
        self.install()
        self.assertTrue((self.home / ".agents/skills" / NAME / "SKILL.md").is_file())
        self.assertTrue((self.home / ".claude/skills").is_symlink())

    def test_header_hash(self) -> None:
        sys.path.insert(0, str(ROOT / "scripts"))
        import skill_place
        self.assertTrue(skill_place.body_sha256())
        self.assertTrue(callable(skill_place.Place.uninstall))
        text = (ROOT / "scripts/skill_place.py").read_text(encoding="utf-8")
        want = ""
        for line in text.splitlines():
            if line.startswith("# body-sha256:"):
                want = line.split(":", 1)[1].strip()
        body = "".join(
            line for line in text.splitlines(keepends=True)
            if not line.startswith("# skill-install-contract:") and not line.startswith("# body-sha256:")
        )
        self.assertEqual(hashlib.sha256(body.encode("utf-8")).hexdigest(), want)
        self.assertIn("# skill-install-contract: v1", text)

    def test_usage_error(self) -> None:
        proc = self.doctor("--nope", rc=2)
        self.assertEqual(proc.returncode, 2)


@unittest.skipIf(os.name == "nt", "install.sh needs a POSIX shell")
class PosixInstallSh(unittest.TestCase):
    def test_install_sh_doctor_passthrough(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-sh-doctor-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        home = tmp / "home"
        home.mkdir()
        (home / ".claude").mkdir()
        env = env_for(home)
        inst = subprocess.run(["bash", str(INSTALL_SH), "--global"], cwd=tmp, env=env, capture_output=True, text=True)
        self.assertEqual(inst.returncode, 0, inst.stdout + inst.stderr)
        doc = subprocess.run(["bash", str(INSTALL_SH), "doctor", "--global"], cwd=tmp, env=env, capture_output=True, text=True)
        self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)


@unittest.skipUnless(os.name == "nt", "Windows junctions")
class WindowsJunctions(unittest.TestCase):
    def test_adapter_is_junction_and_fix_keeps_canonical(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-win-junc-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        home = tmp / "home"
        home.mkdir()
        (home / ".claude").mkdir()
        run_install(["--global"], home, tmp)
        adapter = home / ".claude/skills" / NAME
        canon = home / ".agents/skills" / NAME
        self.assertTrue(is_adapter(adapter), adapter)
        self.assertTrue((canon / "SKILL.md").is_file())
        run_install(["doctor", "--global", "--fix"], home, tmp, rc=0)
        self.assertTrue((canon / "SKILL.md").is_file())
        self.assertTrue((canon / "scripts/of.py").is_file())

    def test_install_ps1_doctor(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-win-ps-doc-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        home = tmp / "home"
        home.mkdir()
        run_install(["--global"], home, tmp)
        ps = shutil.which("powershell") or shutil.which("pwsh")
        self.assertTrue(ps)
        proc = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALL_PS1), "doctor"],
            cwd=tmp,
            env=env_for(home),
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
