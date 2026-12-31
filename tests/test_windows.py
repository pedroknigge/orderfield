"""Windows install and loop: PowerShell installer, of.cmd, and a real loop pass."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
TRUE = f'"{sys.executable}" -c "pass"'

FAKE = r'''
import json, os, re, sys, pathlib
if "--version" in sys.argv:
    print("2.1.400"); raise SystemExit(0)
text = sys.stdin.read()
open("prompt.txt", "w", encoding="utf-8").write(text)
d = re.search(r"as one file (\S+)/case-1", text)[1]
name = pathlib.Path(d).name
n = int(re.match(r"p(\d+)", name)[1])
plan = json.load(open("cases.json")).get(str(n), {})
mine = re.findall(r"^>> (L[\d.]+) ", text, re.M)
k = 0
for line in mine:
    rule = re.search(r"^>> " + re.escape(line) + r" (.+)$", text, re.M)[1]
    for body in plan.get(line, ["exit 0"]):
        k += 1
        pathlib.Path(d, f"case-{k}.sh").write_text(
            f"# LINE: {line}\n# RULE: {rule}\n# WHY: because\n{body}\n", encoding="utf-8")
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
    lines = []
    for fname in ("install.sh", "install.py", "install.ps1", name):
        src = ROOT / fname if fname != name else d / name
        if fname != name:
            shutil.copy2(src, d / fname)
        digest = hashlib.sha256((d / fname).read_bytes()).hexdigest()
        lines.append(f"{digest}  {fname}")
    (d / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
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
        def of_cmd_run(*args, rc=0, text=None):
            r = subprocess.run(["cmd", "/c", str(of_cmd), *args], cwd=project, env=loop_env,
                               input=text, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
            return r.stdout + r.stderr

        of_cmd_run("start", "--no-loop", text="add works\n")
        of_cmd_run("prove", "L1", TRUE)
        (project / "cases.json").write_text(json.dumps({"1": {"L1": ["if not exist fixed exit 1"]}}), encoding="utf-8")
        first = of_cmd_run("loop", rc=1)
        self.assertIn("c1", first)
        self.assertTrue((project / ".orderfield/loop.lock").exists())
        self.assertTrue((project / ".orderfield/cases/c1.sh").is_file())
        prompt = (project / "prompt.txt").read_text(encoding="utf-8")
        self.assertIn("cmd.exe", prompt)
        self.assertNotIn("with sh", prompt)
        (project / "fixed").write_text("ok\n", encoding="utf-8")
        of_cmd_run("prove", "L1", TRUE)
        (project / "cases.json").write_text(json.dumps({"2": {"L1": ["if not exist fixed exit 1"]}}), encoding="utf-8")
        clean = of_cmd_run("loop")
        self.assertIn("LOOP CLEAN", clean)

    def test_irm_iex_uses_release_base(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-win-irm-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        assets, env = release_dir(tmp)
        home = tmp / "profile"
        home.mkdir()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=str(assets), **k)

            def log_message(self, *_args) -> None:
                return

        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.shutdown)
        self.addCleanup(httpd.server_close)
        base = f"http://127.0.0.1:{port}"
        bindir = home / ".local/bin"
        merged = {
            **os.environ, **env,
            "HOME": str(home),
            "USERPROFILE": str(home),
            "ORDERFIELD_RELEASE_BASE": base,
            "PATH": f"{bindir};{os.environ.get('PATH', '')}",
        }
        # Local archive pins would skip the download path that irm | iex uses.
        merged.pop("ORDERFIELD_ARCHIVE", None)
        merged.pop("ORDERFIELD_SHA256SUMS", None)
        ps = shutil.which("powershell") or shutil.which("pwsh")
        self.assertTrue(ps, "PowerShell is required")
        r = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
             f"irm {base}/install.ps1 | iex"],
            cwd=tmp, env=merged, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        of_cmd = bindir / "of.cmd"
        self.assertTrue(of_cmd.is_file(), r.stdout + r.stderr)
        self.assertTrue((home / ".agents/skills/orderfield/SKILL.md").is_file())
        self.assertTrue((home / ".agents/skills/of/SKILL.md").is_file())
        ver = subprocess.run(["cmd", "/c", str(of_cmd), "--version"], env=merged, capture_output=True, text=True)
        self.assertEqual(ver.stdout.strip(), VERSION, ver.stderr)


if __name__ == "__main__":
    unittest.main()
