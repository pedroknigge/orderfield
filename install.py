#!/usr/bin/env python3
"""Install Orderfield. Stdlib only. POSIX uses install.sh; Windows uses this file."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

NAME = "orderfield"
DEFAULT_VERSION = "2.0.10"
REPO = os.environ.get("ORDERFIELD_REPO", "https://github.com/pedroknigge/orderfield.git")
HARNESSES = ("claude", "codex", "cursor", "opencode", "orca", "grok", "qwen", "fx")
SURFACE_FILES = ("SKILL.md", "VERSION", "LICENSE", "SECURITY.md", "install.sh", "install.py", "install.ps1")
SURFACE_TREES = ("of", "scripts/direct", "hooks", ".claude-plugin")
SURFACE_SCRIPTS = ("scripts/of.py",)
BEGIN, END = "<!-- BEGIN orderfield skill -->", "<!-- END orderfield skill -->"
HOOK_MARK = "/orderfield/hooks/run.sh"


def die(msg: str, code: int = 1) -> None:
    print(f"install.py: {msg}", file=sys.stderr)
    raise SystemExit(code)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, dest: Path) -> None:
    try:
        with urllib.request.urlopen(url, timeout=60) as src, dest.open("wb") as out:
            shutil.copyfileobj(src, out)
    except OSError as exc:
        die(f"cannot fetch {url}: {exc}")


def pin() -> tuple[str, str]:
    version = (os.environ.get("ORDERFIELD_VERSION") or DEFAULT_VERSION).lstrip("v")
    ref = os.environ.get("ORDERFIELD_REF") or f"v{version}"
    if os.environ.get("ORDERFIELD_REF") and not os.environ.get("ORDERFIELD_VERSION"):
        version = ref.lstrip("v")
    if ref in {"main", "master", "HEAD", "origin/main", "origin/master", "refs/heads/main", "refs/heads/master"}:
        die(f"refusing unsigned mutable ref {ref!r}", 2)
    return version, ref


def sums_hash(text: str, name: str) -> str:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == name:
            return parts[0]
    return ""


def source_root(dest: Path) -> Path:
    if (dest / "SKILL.md").is_file() and (dest / "scripts/of.py").is_file():
        return dest
    for child in dest.iterdir():
        if child.is_dir() and (child / "SKILL.md").is_file() and (child / "scripts/of.py").is_file():
            return child
    die("pinned archive is missing SKILL.md + scripts/of.py")
    raise AssertionError


def fetch_pinned(dest: Path) -> Path:
    version, ref = pin()
    archive_name = f"orderfield-{version}.tar.gz"
    base = os.environ.get("ORDERFIELD_RELEASE_BASE") or f"{REPO.removesuffix('.git')}/releases/download/{ref}"
    archive = dest / ".orderfield-src.tar.gz"
    if local := os.environ.get("ORDERFIELD_ARCHIVE"):
        shutil.copy(local, archive)
    else:
        fetch(os.environ.get("ORDERFIELD_ARCHIVE_URL") or f"{base}/{archive_name}", archive)
    if expected := os.environ.get("ORDERFIELD_SHA256"):
        pass
    elif sums := os.environ.get("ORDERFIELD_SHA256SUMS"):
        expected = sums_hash(Path(sums).read_text(encoding="utf-8"), archive_name)
    elif os.environ.get("ORDERFIELD_ARCHIVE"):
        die("ORDERFIELD_ARCHIVE requires ORDERFIELD_SHA256 or ORDERFIELD_SHA256SUMS")
    else:
        sums_file = dest / ".orderfield-SHA256SUMS"
        fetch(os.environ.get("ORDERFIELD_SUMS_URL") or f"{base}/SHA256SUMS", sums_file)
        expected = sums_hash(sums_file.read_text(encoding="utf-8"), archive_name)
        sums_file.unlink(missing_ok=True)
    if not expected:
        die(f"SHA256SUMS has no entry for {archive_name}")
    if len(expected) != 64 or any(c not in "0123456789abcdefABCDEF" for c in expected):
        die(f"invalid SHA-256 {expected!r}")
    actual = sha256_of(archive)
    if actual.lower() != expected.lower():
        die(f"SHA-256 mismatch for {archive_name}\ninstall.py: expected {expected}\ninstall.py: actual   {actual}")
    with tarfile.open(archive, "r:gz") as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dest, filter="data")
        else:
            tar.extractall(dest)
    archive.unlink(missing_ok=True)
    return source_root(dest)


def copy_surface(src: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for rel in SURFACE_FILES:
        if (src / rel).is_file():
            shutil.copy2(src / rel, dest / rel)
    for rel in SURFACE_TREES:
        if (src / rel).is_dir():
            target = dest / rel
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(src / rel, target, ignore=shutil.ignore_patterns("__pycache__"))
    for rel in SURFACE_SCRIPTS:
        if (src / rel).is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, dest / rel)


def alias_text(src: Path) -> str:
    return (src / "of" / "SKILL.md").read_text(encoding="utf-8")


def install_one(src: Path, dest: Path, link: bool, generic: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        if dest.is_dir() and not dest.is_symlink():
            shutil.rmtree(dest)
        else:
            dest.unlink()
    if link and dest.parent.resolve() != generic.parent.resolve():
        dest.symlink_to(generic, target_is_directory=True)
        print(f"linked {dest} -> {generic}")
    else:
        dest.mkdir(parents=True)
        copy_surface(src, dest)
        print(f"installed {dest}")
    if dest.name == NAME:
        alias = dest.parent / "of"
        if alias.exists() or alias.is_symlink():
            if alias.is_dir() and not alias.is_symlink():
                shutil.rmtree(alias)
            else:
                alias.unlink()
        alias.mkdir(parents=True)
        (alias / "SKILL.md").write_text(alias_text(src), encoding="utf-8")
        print(f"installed {alias} (alias /of)")


def remove_one(dest: Path) -> bool:
    hit = dest.exists() or dest.is_symlink()
    if hit:
        if dest.is_dir() and not dest.is_symlink():
            shutil.rmtree(dest)
        else:
            dest.unlink()
        print(f"removed {dest}")
        if dest.name == NAME:
            alias = dest.parent / "of"
            if alias.exists() or alias.is_symlink():
                if alias.is_dir() and not alias.is_symlink():
                    shutil.rmtree(alias)
                else:
                    alias.unlink()
                print(f"removed {alias}")
    return hit


def harness_present(base: Path, name: str) -> bool:
    if (base / f".{name}").is_dir():
        return True
    return shutil.which(name) is not None or (name == "cursor" and any(shutil.which(x) for x in ("agent", "cursor-agent")))


def _norm_path(entry: str) -> str:
    return os.path.expandvars(entry).rstrip("\\/").lower()


def add_user_path(bindir: Path) -> None:
    """Put bindir on PATH for this process, and on the Windows user PATH."""
    entry = str(bindir)
    parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    if not any(_norm_path(p) == _norm_path(entry) for p in parts):
        os.environ["PATH"] = entry + os.pathsep + os.environ.get("PATH", "")
    if os.name != "nt":
        return
    import ctypes
    import winreg

    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment")
    try:
        try:
            raw, typ = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            raw, typ = "", winreg.REG_EXPAND_SZ
        items = [p for p in str(raw).split(";") if p]
        if any(_norm_path(p) == _norm_path(entry) for p in items):
            print(f"{entry} is already on the user PATH.")
            return
        items.append(entry)
        kind = typ if typ in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) else winreg.REG_EXPAND_SZ
        winreg.SetValueEx(key, "Path", 0, kind, ";".join(items))
    finally:
        winreg.CloseKey(key)
    with contextlib.suppress(Exception):
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 0x0002, 5000, ctypes.byref(ctypes.c_ulong()))
    print(f"Added {entry} to the user PATH.")


def of_launcher(bindir: Path, kernel: Path) -> None:
    bindir.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        cmd = bindir / "of.cmd"
        cmd.write_text(f'@echo off\r\n"{sys.executable}" "{kernel}" %*\r\n', encoding="utf-8")
        print(f"of: {cmd} -> {kernel}")
        add_user_path(bindir)
    else:
        link = bindir / "of"
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(kernel)
        print(f"of: {link} -> {kernel}")


def strip_block(path: Path) -> None:
    if not path.is_file():
        return
    keep, skip = [], False
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        if line.strip() == BEGIN:
            skip = True
            continue
        if line.strip() == END:
            skip = False
            continue
        if not skip:
            keep.append(line)
    path.write_text("".join(keep), encoding="utf-8")


def write_codex_pointer(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    strip_block(path)
    block = (
        f"{BEGIN}\n# orderfield skill\n\nInstall location: `~/.agents/skills/orderfield/`\n\n"
        "Use it when the user says `/of` or `/orderfield`, when `.orderfield/` exists in\n"
        "the project, or for a request that does not fit in one session. A harness name\n"
        "alone or one ordinary subagent is not a trigger.\n"
        "If the skill folder is missing: `npx skills add pedroknigge/orderfield -g -y --full-depth -s '*'`\n"
        f"{END}\n"
    )
    path.write_text(path.read_text(encoding="utf-8") + block, encoding="utf-8")
    print(f"pointer {path}")


def sync_hooks(mode: str, target: Path, template: Path | None, run_sh: str) -> None:
    data: dict = {}
    old = None
    if target.exists():
        try:
            old = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"warn: skip {target}", file=sys.stderr)
            return
        if not isinstance(old, dict):
            return
        data = json.loads(json.dumps(old))
    elif mode == "remove":
        return
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}

    def ours(entry: object) -> bool:
        if not isinstance(entry, dict):
            return False
        cmd = entry.get("command")
        if isinstance(cmd, str) and HOOK_MARK.replace("/", os.sep) in cmd.replace("/", os.sep):
            return True
        nested = entry.get("hooks")
        return isinstance(nested, list) and bool(nested) and all(ours(x) for x in nested)

    cleaned = {ev: [e for e in entries if not ours(e)] if isinstance(entries, list) else entries for ev, entries in hooks.items()}
    if mode == "remove":
        data["hooks"] = cleaned
        if old == data:
            return
        if not cleaned and set(data) <= {"hooks", "version"}:
            target.unlink(missing_ok=True)
            print(f"removed {target}")
            return
        target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"stripped hooks from {target}")
        return
    if template and template.is_file():
        tmpl = json.loads(template.read_text(encoding="utf-8").replace("${HOME}/.agents/skills/orderfield/hooks/run.sh", run_sh))
        if "version" in tmpl and "version" not in data:
            data["version"] = tmpl["version"]
        for ev, entries in tmpl.get("hooks", {}).items():
            cleaned.setdefault(ev, [])
            if isinstance(cleaned[ev], list):
                cleaned[ev].extend(entries)
    data["hooks"] = cleaned
    if old == data:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"hooks {target}")


def agy_dests(base: Path) -> list[Path]:
    return [
        base / ".gemini/antigravity-cli/skills" / NAME,
        base / ".gemini/skills" / NAME,
        base / ".gemini/config/skills" / NAME,
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Install Orderfield")
    p.add_argument("--global", dest="global_", action="store_true")
    p.add_argument("--project", action="store_true")
    p.add_argument("--generic", action="store_true")
    p.add_argument("--from-release", action="store_true")
    p.add_argument("--link", action="store_true")
    p.add_argument("--uninstall", action="store_true")
    p.add_argument("--root")
    args = p.parse_args(argv)
    if sys.version_info < (3, 11):
        die(f"Orderfield needs Python 3.11+ (found {sys.version_info.major}.{sys.version_info.minor})")
    mode = "project" if args.project or args.root else "global"
    base = Path(args.root or ("." if mode == "project" else Path.home())).expanduser().resolve()
    if not base.exists():
        if args.uninstall:
            print("removed from 0 location(s)")
            return 0
        base.mkdir(parents=True)
    here = Path(__file__).resolve().parent
    local = (here / "SKILL.md").is_file() and (here / "scripts/of.py").is_file()
    cleanup: Path | None = None
    src = here
    if not args.uninstall and (args.from_release or not local):
        cleanup = Path(tempfile.mkdtemp(prefix="orderfield-install."))
        src = fetch_pinned(cleanup)
    try:
        generic = base / ".agents/skills" / NAME
        bindir = (base / ".local/bin") if mode != "global" else (Path.home() / ".local/bin")
        if args.uninstall:
            n = int(remove_one(generic))
            for h in HARNESSES:
                n += int(remove_one(base / f".{h}/skills" / NAME))
            for dest in agy_dests(base):
                n += int(remove_one(dest))
            for name in ("of", "of.cmd"):
                link = bindir / name
                if link.exists() or link.is_symlink():
                    link.unlink()
                    print(f"removed {link}")
            sync_hooks("remove", base / ".codex/hooks.json", None, "")
            sync_hooks("remove", base / ".cursor/hooks.json", None, "")
            if (base / ".codex/AGENTS.md").is_file():
                strip_block(base / ".codex/AGENTS.md")
            print(f"removed from {n} location(s)")
            return 0
        if cleanup is None:
            cleanup = Path(tempfile.mkdtemp(prefix="orderfield-install."))
            copy_surface(src, cleanup)
            src = cleanup
        copied = 0
        install_one(src, generic, False, generic)
        copied += 1
        if not args.generic:
            for h in HARNESSES:
                if h == "fx":
                    continue  # fx reads .agents/skills; a second copy makes $orderfield load neither
                if (mode == "project" and (base / f".{h}").is_dir()) or (mode == "global" and harness_present(base, h)):
                    install_one(src, base / f".{h}/skills" / NAME, args.link, generic)
                    copied += 1
            agy = mode == "global" and shutil.which("agy")
            for dest in agy_dests(base):
                parent = dest.parent.parent
                if dest.as_posix().endswith(".gemini/config/skills/" + NAME):
                    if parent.is_dir():
                        install_one(src, dest, args.link, generic)
                        copied += 1
                elif agy or parent.is_dir():
                    install_one(src, dest, args.link, generic)
                    copied += 1
        kernel = generic / "scripts/of.py"
        if mode == "global" and (base / ".codex").is_dir():
            write_codex_pointer(base / ".codex/AGENTS.md")
            hook = str(generic / "hooks/run.sh")
            sync_hooks("install", base / ".codex/hooks.json", src / "hooks/codex-hooks.json", hook)
        if mode == "global" and (base / ".cursor").is_dir():
            hook = str(generic / "hooks/run.sh")
            sync_hooks("install", base / ".cursor/hooks.json", src / "hooks/cursor-hooks.json", hook)
        of_launcher(bindir, kernel)
        print(f"copied to {copied} skill dir(s)")
        print(f"generic: {generic}")
        print(f"check: of --version  # or: {sys.executable} {kernel} --version")
        return 0
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
