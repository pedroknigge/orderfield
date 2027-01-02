"""install.sh and the shipped files: what a user gets, and how it goes away."""
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text().strip()


@unittest.skipIf(os.name == "nt", "install.sh needs a POSIX shell")
class Install(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name).resolve()
        self.home = self.d / "home"
        self.home.mkdir()
        self.skill = self.home / ".agents/skills/orderfield"

    def sh(self, *a, rc=0, script=ROOT / "install.sh", path="/usr/bin:/bin", **env):
        py = self.d / "py"  # the Python of the tests, and no agent CLI of this machine
        py.mkdir(exist_ok=True)
        if not (py / "python3").exists():
            (py / "python3").symlink_to(shutil.which("python3"))
        r = subprocess.run(["bash", str(script), *a], cwd=self.d, capture_output=True, text=True,
                           env={"HOME": str(self.home), "PATH": f"{py}:{path}", "TMPDIR": str(self.d), **env})
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def files(self, d):
        return {str(p.relative_to(d)) for p in d.rglob("*") if p.is_file()}

    def test_the_installed_copy_works_and_has_only_what_it_needs(self):
        self.sh("--global")
        got = self.files(self.skill)
        self.assertEqual({p.split("/")[0] for p in got}, {"SKILL.md", "VERSION", "LICENSE", "SECURITY.md", "install.sh", "install.py", "install.ps1", "of", "scripts", "hooks", ".claude-plugin"})
        self.assertEqual({p for p in got if p.startswith("scripts/")},
                         {"scripts/of.py", "scripts/skill_place.py", *(f"scripts/direct/{p.name}" for p in (ROOT / "scripts/direct").glob("*.py"))})
        self.assertLess(sum((self.skill / p).stat().st_size for p in got), 400_000)
        self.assertEqual((self.home / ".agents/skills/of/SKILL.md").read_bytes(), (ROOT / "of/SKILL.md").read_bytes())
        out = subprocess.run([self.home / ".local/bin/of", "--version"], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), VERSION, out.stderr)

    def test_each_agent_that_is_here_gets_it(self):
        for d in (".claude", ".codex", ".grok", ".opencode", ".cursor", ".gemini", ".fx"):
            (self.home / d).mkdir()
        self.sh("--global")
        self.assertTrue((self.home / ".agents/skills/orderfield/scripts/of.py").is_file())
        self.assertTrue((self.home / ".agents/skills/of/SKILL.md").is_file())
        self.assertTrue((self.home / ".claude/skills/orderfield").is_symlink())
        self.assertEqual((self.home / ".claude/skills/orderfield").resolve(), self.skill.resolve())
        for d in (".codex/skills", ".grok/skills", ".opencode/skills", ".cursor/skills", ".gemini/skills", ".fx/skills"):
            self.assertFalse((self.home / d / "orderfield").exists(), d)
            self.assertFalse((self.home / d / "of").exists(), d)
        self.assertFalse((self.home / ".qwen").exists())
        self.assertIn("/of", (self.home / ".codex/AGENTS.md").read_text())

    def test_an_update_removes_the_files_of_version_1(self):
        (self.skill / "scripts/of").mkdir(parents=True)
        (self.skill / "SKILL.md").write_text("---\nname: orderfield\ndescription: \"old\"\n---\n")
        (self.skill / "scripts/of/cli.py").write_text("old")
        (self.skill / "CHILD.md").write_text("old")
        self.sh("--global")
        self.assertFalse((self.skill / "scripts/of").exists() or (self.skill / "CHILD.md").exists())

    def test_uninstall_leaves_nothing_also_after_link(self):
        for d in (".claude", ".codex", ".gemini"):
            (self.home / d).mkdir()
        (self.home / ".codex/AGENTS.md").write_text("my own rules\n")
        for flags in ((), ("--link",)):
            self.sh("--global", *flags)
            self.assertTrue((self.home / ".claude/skills/orderfield").is_symlink())
            self.sh("--global", "--uninstall")
            left = [str(p) for p in self.home.rglob("*") if (p.is_file() or p.is_symlink()) and p.name != "AGENTS.md"]
            self.assertEqual(left, [])
            self.assertEqual((self.home / ".codex/AGENTS.md").read_text().strip(), "my own rules")

    def test_an_installed_copy_can_install_itself(self):
        (self.home / ".claude").mkdir()
        self.sh("--global")
        before = self.files(self.home)
        for d in (".agents", ".claude"):
            self.sh("--global", script=self.home / d / "skills/orderfield/install.sh")
            self.assertEqual(self.files(self.home), before)
        self.assertEqual(list(self.d.glob("orderfield-install.*")), [])

    def test_link_when_the_directory_of_an_agent_is_a_link(self):
        (self.home / ".claude").mkdir()
        (self.home / ".agents/skills").mkdir(parents=True)
        (self.home / ".claude/skills").symlink_to("../.agents/skills")
        self.sh("--global", "--link")
        self.assertTrue((self.skill / "SKILL.md").is_file())

    def test_uninstall_leaves_the_files_of_the_user(self):
        for d in (".claude/skills/of", ".codex"):
            (self.home / d).mkdir(parents=True)
        (self.home / ".claude/skills/of/SKILL.md").write_text("mine")
        self.sh("--global", "--uninstall")
        self.assertEqual((self.home / ".claude/skills/of/SKILL.md").read_text(), "mine")
        (self.home / ".codex/AGENTS.md").write_text("my rules\n")
        self.sh("--global")
        size = (self.home / ".codex/AGENTS.md").stat().st_size
        self.sh("--global")
        self.assertEqual((self.home / ".codex/AGENTS.md").stat().st_size, size)
        shutil.rmtree(self.home / ".claude/skills")
        (self.home / ".claude/skills").mkdir()
        for n in ("orderfield", "of"):
            (self.home / ".claude/skills" / n).symlink_to(self.home / ".agents/skills" / n)
        self.sh("--global", "--uninstall")
        self.assertEqual((self.home / ".codex/AGENTS.md").read_text(), "my rules\n")
        self.assertEqual(list((self.home / ".claude/skills").iterdir()), [])

    def test_a_project_install_does_not_touch_the_home_directory(self):
        self.sh("--root", str(self.d / "app"))
        self.assertTrue((self.d / "app/.agents/skills/orderfield/SKILL.md").is_file())
        self.assertTrue((self.d / "app/.local/bin/of").is_symlink())
        self.assertEqual(list(self.home.iterdir()), [])

    def release(self):
        """A release directory: the script alone, the archive and its sums."""
        d = self.d / "release"
        d.mkdir()
        shutil.copy(ROOT / "install.sh", d)
        name = f"orderfield-{VERSION}.tar.gz"
        with tarfile.open(d / name, "w:gz") as t:
            for p in ("SKILL.md", "VERSION", "LICENSE", "SECURITY.md", "install.sh", "install.py", "install.ps1", "of", "scripts", "hooks", ".claude-plugin"):
                t.add(ROOT / p, f"orderfield-{VERSION}/{p}", filter=lambda x: None if "__pycache__" in x.name else x)
        (d / "SHA256SUMS").write_text(f"{hashlib.sha256((d / name).read_bytes()).hexdigest()}  {name}\n")
        return d, {"ORDERFIELD_ARCHIVE": str(d / name), "ORDERFIELD_SHA256SUMS": str(d / "SHA256SUMS")}

    def test_a_release_installs_only_if_its_hash_is_correct(self):
        d, env = self.release()
        self.sh("--global", script=d / "install.sh", **env)
        self.assertEqual((self.skill / "VERSION").read_text().strip(), VERSION)
        shutil.rmtree(self.skill)
        (d / "SHA256SUMS").write_text(f"{'0' * 64}  orderfield-{VERSION}.tar.gz\n")
        self.assertIn("SHA-256 mismatch", self.sh("--global", script=d / "install.sh", rc=1, **env))
        self.assertEqual(list(self.d.glob("orderfield-install.*")), [])
        (d / "SHA256SUMS").write_text("")
        self.assertIn("no entry", self.sh("--global", script=d / "install.sh", rc=1, **env))
        env.pop("ORDERFIELD_SHA256SUMS")
        self.assertIn("requires ORDERFIELD_SHA256", self.sh("--global", script=d / "install.sh", rc=1, **env))
        self.assertFalse(self.skill.exists())

    def test_from_release_ignores_the_checkout_and_refuses_a_branch(self):
        _, env = self.release()
        self.sh("--global", "--from-release", **env)
        self.assertTrue(self.skill.is_dir())
        self.assertIn("refusing unsigned mutable ref", self.sh("--global", "--from-release", rc=2, ORDERFIELD_REF="main", **env))

    def test_a_piped_from_release_install_ignores_the_checkout(self):
        d, env = self.release()
        py = self.d / "py"
        py.mkdir(exist_ok=True)
        if not (py / "python3").exists():
            (py / "python3").symlink_to(shutil.which("python3"))
        r = subprocess.run(
            ["bash", "-s", "--", "--global", "--from-release"],
            input=(d / "install.sh").read_text(encoding="utf-8"),
            cwd=ROOT,
            capture_output=True,
            text=True,
            env={"HOME": str(self.home), "PATH": f"{py}:/usr/bin:/bin", "TMPDIR": str(self.d), **env},
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.skill / "VERSION").read_text().strip(), VERSION)
        out = subprocess.run([self.home / ".local/bin/of", "--version"], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), VERSION, out.stderr)

    def test_codex_and_cursor_hooks_sync_idempotently_and_preserve_user_hooks(self):
        for d in (".codex", ".cursor"):
            (self.home / d).mkdir()
        codex_hooks = self.home / ".codex/hooks.json"
        cursor_hooks = self.home / ".cursor/hooks.json"
        codex_hooks.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo user"}]}]}}))
        cursor_hooks.write_text(json.dumps({"version": 1, "hooks": {"stop": [{"command": "echo user-cursor"}]}}))
        self.sh("--global")
        c1 = json.loads(codex_hooks.read_text())
        u1 = json.loads(cursor_hooks.read_text())
        self.assertTrue(any("echo user" in str(x) for x in c1["hooks"]["Stop"]))
        self.assertTrue(any("/orderfield/hooks/run.sh" in str(x) for x in c1["hooks"]["PreToolUse"]))
        self.assertTrue(any("echo user-cursor" in str(x) for x in u1["hooks"]["stop"]))
        self.assertTrue(any("/orderfield/hooks/run.sh" in str(x) for x in u1["hooks"]["preToolUse"]))
        mt_c, mt_u = codex_hooks.stat().st_mtime_ns, cursor_hooks.stat().st_mtime_ns
        self.sh("--global")
        self.assertEqual((codex_hooks.stat().st_mtime_ns, cursor_hooks.stat().st_mtime_ns), (mt_c, mt_u))
        self.sh("--global", "--uninstall")
        c2 = json.loads(codex_hooks.read_text())
        u2 = json.loads(cursor_hooks.read_text())
        self.assertNotIn("/orderfield/hooks/run.sh", json.dumps(c2))
        self.assertIn("echo user", json.dumps(c2))
        self.assertNotIn("/orderfield/hooks/run.sh", json.dumps(u2))
        self.assertIn("echo user-cursor", json.dumps(u2))


class Files(unittest.TestCase):
    def test_the_hooks_call_verbs_that_exist(self):
        for event in json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"].values():
            for h in event[0]["hooks"]:
                args = h["command"].split("run.sh\" ")[1].split()
                r = subprocess.run(["python3", ROOT / "scripts/of.py", "hook", *args], input="{}", capture_output=True, text=True, cwd=tempfile.gettempdir())
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
                r_sh = subprocess.run(["sh", ROOT / "hooks/run.sh", *args], input="{}", capture_output=True, text=True, cwd=tempfile.gettempdir())
                self.assertEqual((r_sh.returncode, r_sh.stdout, r_sh.stderr), (0, "", ""))

    def test_each_action_of_the_ci_is_in_the_list(self):
        import re
        text = (ROOT / "DEPENDENCIES.md").read_text(encoding="utf-8")
        used = {x for p in (ROOT / ".github/workflows").glob("*.yml") for x in re.findall(r"uses: *([^@\s]+)@", p.read_text(encoding="utf-8"))}
        self.assertEqual([x for x in sorted(used) if f"`{x}`" not in text], [])

    def test_the_skill_names_only_verbs_and_flags_that_exist(self):
        import re
        helps = {}
        for doc in ("SKILL.md", "README.md", "site/llms.txt", "site/llms-full.txt", "docs/troubleshooting.md", "docs/architecture.md"):
            text = (ROOT / doc).read_text(encoding="utf-8")
            for verb, rest in re.findall(r"(?:`|^|\s)of ([a-z]+)\b([^`\n]*)", "\n".join(re.findall(r"`of [^`]+`|^ *of .*$", text, re.M))):
                if verb not in helps:
                    r = subprocess.run(["python3", ROOT / "scripts/of.py", verb, "--help"], capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, f"{doc}: of {verb}")
                    helps[verb] = r.stdout
                for flag in re.findall(r"(?<![\w-])--[a-z][a-z-]+", re.sub(r"'[^']*'", "", rest)):
                    self.assertIn(flag, helps[verb], f"{doc}: of {verb} {flag}")


if __name__ == "__main__":
    unittest.main()
