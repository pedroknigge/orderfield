"""Windows install and loop: PowerShell installer, of.cmd, and a real loop pass."""
from __future__ import annotations

import contextlib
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
PATH_LOCK = Path(tempfile.gettempdir()) / "orderfield-user-path-test.lock"


@contextlib.contextmanager
def hold_user_path():
    fd = os.open(PATH_LOCK, os.O_CREAT | os.O_RDWR)
    try:
        if os.name == "nt":
            import msvcrt
            import time
            for _ in range(60):
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(1)
            else:
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        saved = read_user_path() if os.name == "nt" else ("", 0)
        try:
            yield
        finally:
            if os.name == "nt":
                write_user_path(*saved)
    finally:
        if os.name == "nt":
            import msvcrt
            with contextlib.suppress(OSError):
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        os.close(fd)


def path_without_test(path: str) -> str:
    keep = []
    for part in path.split(os.pathsep):
        if part and not (Path(part) / "test.exe").is_file() and not (Path(part) / "test").is_file():
            keep.append(part)
    return os.pathsep.join(keep)


def read_user_path() -> tuple[str, int]:
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment")
    try:
        try:
            raw, typ = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return "", winreg.REG_EXPAND_SZ
        return str(raw), int(typ)
    finally:
        winreg.CloseKey(key)


def write_user_path(raw: str, typ: int) -> None:
    import winreg
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment")
    try:
        winreg.SetValueEx(key, "Path", 0, typ, raw)
    finally:
        winreg.CloseKey(key)


def path_has(raw: str, bindir: Path) -> bool:
    want = str(bindir).rstrip("\\/").lower()
    return any(os.path.expandvars(p).rstrip("\\/").lower() == want for p in raw.split(";") if p)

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
        guard = hold_user_path()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        r = subprocess.run([sys.executable, ROOT / "install.py", "--global", "--from-release"],
                           cwd=tmp, env=merged, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        if os.name == "nt":
            self.assertTrue(path_has(read_user_path()[0], home / ".local/bin"), r.stdout)
            self.assertIn("user PATH", r.stdout)
        kernel = home / ".agents/skills/orderfield/scripts/of.py"
        self.assertTrue(kernel.is_file())
        self.assertFalse((home / ".fx/skills/orderfield").exists())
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
        guard = hold_user_path()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        merged = {
            **os.environ, **env,
            "HOME": str(home),
            "USERPROFILE": str(home),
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
        user_path = read_user_path()[0]
        self.assertTrue(path_has(user_path, bindir), user_path)
        self.assertEqual(user_path.lower().count(str(bindir).lower()), 1, user_path)
        again = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "install.ps1")],
            cwd=tmp, env=merged, capture_output=True, text=True,
        )
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        user_path = read_user_path()[0]
        self.assertEqual(user_path.lower().count(str(bindir).lower()), 1, user_path)
        fresh = subprocess.run(
            [ps, "-NoProfile", "-Command",
             "$env:PATH = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + "
             "[Environment]::GetEnvironmentVariable('Path','User'); of --version"],
            env={**merged, "PATH": os.environ.get("PATH", "")},
            capture_output=True, text=True,
        )
        self.assertEqual(fresh.stdout.strip(), VERSION, fresh.stdout + fresh.stderr)

        project = tmp / "project"
        project.mkdir()
        fake = tmp / "bin"
        fake.mkdir()
        (fake / "claude.py").write_text(FAKE, encoding="utf-8")
        (fake / "claude.cmd").write_text(f'@echo off\r\n"{sys.executable}" "%~dp0claude.py" %*\r\n', encoding="utf-8")
        loop_env = {**merged, "PATH": f"{fake};{bindir};{os.environ.get('PATH', '')}", "OF_HARNESS": "claude"}
        merged = {**merged, "PATH": loop_env["PATH"]}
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
        closed = of_cmd_run("close")
        self.assertIn("CLOSED.", closed)
        self.assertIn("Repaired loop defects.", closed)
        self.assertIn("c1  L1  add works: because", closed)

        posix = tmp / "posix-case"
        posix.mkdir()
        posix_env = {**loop_env, "PATH": path_without_test(loop_env["PATH"])}
        def of_posix(*args, rc=0, text=None):
            r = subprocess.run(["cmd", "/c", str(of_cmd), *args], cwd=posix, env=posix_env,
                               input=text, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
            return r.stdout + r.stderr
        of_posix("start", "--loop", text="add works\n")
        of_posix("prove", "L1", TRUE)
        (posix / "cases.json").write_text(json.dumps({"1": {"L1": ["test -f fixed || exit 1"]}}), encoding="utf-8")
        bad = of_posix("loop", rc=1)
        self.assertIn("cmd.exe", bad)
        self.assertIn("py -3 -c", bad)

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
        guard = hold_user_path()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        merged = {
            **os.environ, **env,
            "HOME": str(home),
            "USERPROFILE": str(home),
            "ORDERFIELD_RELEASE_BASE": base,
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
        self.assertTrue(path_has(read_user_path()[0], bindir))
        fresh = subprocess.run(
            [ps, "-NoProfile", "-Command",
             "$env:PATH = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + "
             "[Environment]::GetEnvironmentVariable('Path','User'); of --version"],
            env=merged, capture_output=True, text=True,
        )
        self.assertEqual(fresh.stdout.strip(), VERSION, fresh.stdout + fresh.stderr)


@unittest.skipUnless(os.name == "nt", "native Windows has no fx build")
class WindowsFx(unittest.TestCase):
    def test_fx_child_stops_with_a_clear_message(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="of-win-fx-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("OF_")}
        start = subprocess.run([sys.executable, ROOT / "scripts/of.py", "start", "--no-loop"],
                               cwd=tmp, env=env, input="build a\n", capture_output=True, text=True)
        self.assertEqual(start.returncode, 0, start.stdout + start.stderr)
        r = subprocess.run([sys.executable, ROOT / "scripts/of.py", "run", "a", "L1", "do it",
                            "--files", "a.py", "--check", TRUE, "--with", "fx"],
                           cwd=tmp, env=env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("fx has no native Windows build", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
