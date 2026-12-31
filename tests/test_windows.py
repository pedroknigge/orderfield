"""Windows install and loop: PowerShell installer, of.cmd, and a real loop pass."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
TRUE = f'"{sys.executable}" -c "pass"'

FAKE = r'''
import json, os, re, sys, pathlib
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
text = sys.stdin.read()
d = re.search(r"as one file (\S+)/case-1", text)[1]
mine = re.findall(r"^>> (L[\d.]+) ", text, re.M)
for i, line in enumerate(mine, 1):
    rule = re.search(r"^>> " + re.escape(line) + r" (.+)$", text, re.M)[1]
    pathlib.Path(d, f"case-{i}.sh").write_text(
        f"# LINE: {line}\n# RULE: {rule}\n# WHY: because\nexit 0\n", encoding="utf-8")
print(json.dumps(dict(type="result", is_error=False, result="done", usage={})), flush=True)
'''


def release_dir(tmp: Path) -> tuple[Path, dict[str, str]]:
    d = tmp / "release"
    d.mkdir()
    name = f"orderfield-{VERSION}.tar.gz"
    with tarfile.open(d / name, "w:gz") as tar:
        for rel in ("SKILL.md", "VERSION", "LICENSE", "SECURITY.md", "install.sh", "install.py", "install.ps1",
                    "of", "scripts", "hooks", ".claude-plugin"):
            tar.add(ROOT / rel, f"orderfield-{VERSION}/{rel}",
                    filter=lambda x: None if "__pycache__" in x.name else x)
    digest = hashlib.sha256((d / name).read_bytes()).hexdigest()
    (d / "SHA256SUMS").write_text(f"{digest}  {name}\n", encoding="utf-8")
    env = {
        "ORDERFIELD_ARCHIVE": str(d / name),
        "ORDERFIELD_SHA256SUMS": str(d / "SHA256SUMS"),
        "ORDERFIELD_VERSION": VERSION,
        "ORDERFIELD_REF": f"v{VERSION}",
    }
    return d, env


class InstallPy(unittest.TestCase):
    def test_install_py_checks_the_archive_and_writes_of(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-install-py-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        _, env = release_dir(tmp)
        home = tmp / "home"
        home.mkdir()
        merged = {**os.environ, **env, "HOME": str(home), "USERPROFILE": str(home)}
        r = subprocess.run([sys.executable, ROOT / "install.py", "--global", "--from-release"],
                           cwd=tmp, env=merged, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        kernel = home / ".agents/skills/orderfield/scripts/of.py"
        self.assertTrue(kernel.is_file())
        launcher = home / ".local/bin" / ("of.cmd" if os.name == "nt" else "of")
        self.assertTrue(launcher.exists())
        run = [str(launcher), "--version"] if os.name == "nt" else [str(launcher), "--version"]
        if os.name == "nt":
            out = subprocess.run(["cmd", "/c", str(launcher), "--version"], capture_output=True, text=True)
        else:
            out = subprocess.run(run, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), VERSION, out.stderr)
        bad = tmp / "bad"
        bad.mkdir()
        (bad / "SHA256SUMS").write_text(f"{'0' * 64}  orderfield-{VERSION}.tar.gz\n", encoding="utf-8")
        env["ORDERFIELD_SHA256SUMS"] = str(bad / "SHA256SUMS")
        home2 = tmp / "home2"
        home2.mkdir()
        r = subprocess.run([sys.executable, ROOT / "install.py", "--global", "--from-release"],
                           cwd=tmp, env={**os.environ, **env, "HOME": str(home2), "USERPROFILE": str(home2)},
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("SHA-256 mismatch", r.stdout + r.stderr)


@unittest.skipUnless(os.name == "nt", "PowerShell install is the Windows path")
class WindowsPowerShell(unittest.TestCase):
    def test_powershell_install_and_loop(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-win-e2e-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        _, env = release_dir(tmp)
        home = tmp / "profile"
        home.mkdir()
        bindir = home / ".local/bin"
        merged = {
            **os.environ, **env,
            "HOME": str(home),
            "USERPROFILE": str(home),
            "PATH": f"{bindir};{os.environ.get('PATH', '')}",
        }
        ps = shutil.which("powershell") or shutil.which("pwsh")
        self.assertTrue(ps, "PowerShell is required")
        r = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "install.ps1")],
            cwd=tmp, env=merged, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        of_cmd = bindir / "of.cmd"
        self.assertTrue(of_cmd.is_file(), r.stdout + r.stderr)
        ver = subprocess.run(["cmd", "/c", str(of_cmd), "--version"], env=merged, capture_output=True, text=True)
        self.assertEqual(ver.stdout.strip(), VERSION, ver.stderr)

        project = tmp / "project"
        project.mkdir()
        fake = tmp / "bin"
        fake.mkdir()
        (fake / "claude.py").write_text(FAKE, encoding="utf-8")
        (fake / "claude.cmd").write_text(f'@echo off\r\n"{sys.executable}" "%~dp0claude.py" %*\r\n', encoding="utf-8")
        loop_env = {**merged, "PATH": f"{fake};{bindir};{os.environ.get('PATH', '')}", "OF_HARNESS": "claude"}
        start = subprocess.run([sys.executable, ROOT / "scripts/of.py", "start", "--no-loop"],
                               cwd=project, env=loop_env, input="add works\n", capture_output=True, text=True)
        self.assertEqual(start.returncode, 0, start.stdout + start.stderr)
        prove = subprocess.run([sys.executable, ROOT / "scripts/of.py", "prove", "L1", TRUE],
                               cwd=project, env=loop_env, capture_output=True, text=True)
        self.assertEqual(prove.returncode, 0, prove.stdout + prove.stderr)
        loop = subprocess.run([sys.executable, ROOT / "scripts/of.py", "loop"],
                              cwd=project, env=loop_env, capture_output=True, text=True, timeout=60)
        self.assertEqual(loop.returncode, 0, loop.stdout + loop.stderr)
        self.assertIn("LOOP CLEAN", loop.stdout + loop.stderr)


if __name__ == "__main__":
    unittest.main()
