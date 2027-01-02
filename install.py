#!/usr/bin/env python3
"""Install Orderfield. Stdlib only. POSIX uses install.sh; Windows uses this file."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

NAME = "orderfield"
ALIAS = "of"
DEFAULT_VERSION = "2.0.10"
REPO = os.environ.get("ORDERFIELD_REPO", "https://github.com/pedroknigge/orderfield.git")
SURFACE_FILES = ("SKILL.md", "VERSION", "LICENSE", "SECURITY.md", "install.sh", "install.py", "install.ps1")
SURFACE_TREES = ("of", "scripts/direct", "hooks", ".claude-plugin")
SURFACE_SCRIPTS = ("scripts/of.py", "scripts/skill_place.py")
BEGIN, END = "<!-- BEGIN orderfield skill -->", "<!-- END orderfield skill -->"
HOOK_MARK = "/orderfield/hooks/run.sh"
ALIAS_OF = "orderfield"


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


def load_place(root: Path):
    path = root / "scripts" / "skill_place.py"
    if not path.is_file():
        die(f"missing {path}")
    spec = importlib.util.spec_from_file_location("skill_place", path)
    if spec is None or spec.loader is None:
        die(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_place_root(here: Path) -> Path | None:
    for root in (here, Path.home() / ".agents/skills/orderfield"):
        if (root / "scripts/skill_place.py").is_file():
            return root
    return None


def owned_skill(place, path: Path, name: str) -> bool:
    if name == ALIAS:
        return place.default_owned(path, name, ALIAS_OF)
    return place.default_owned(path, name)


def make_placer(place, base: Path, scope: str):
    return place.Place(
        base,
        scope,
        [NAME, ALIAS],
        owned=lambda path, name: owned_skill(place, path, name),
        alias_rules={ALIAS: ALIAS_OF},
    )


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


def launcher_file(bindir: Path) -> Path:
    return bindir / ("of.cmd" if os.name == "nt" else "of")


def launcher_points_at(path: Path) -> str:
    if not path.exists() and not path.is_symlink():
        return ""
    if path.is_symlink():
        try:
            return str(path.readlink())
        except OSError:
            return ""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    for token in text.replace('"', " ").split():
        if token.endswith("of.py") or token.endswith("of.py\r"):
            return token.strip()
    return text.strip()


def launcher_findings(bindir: Path, kernel: Path) -> list[dict[str, str]]:
    path = launcher_file(bindir)
    if not path.exists() and not path.is_symlink():
        return []
    pointed = launcher_points_at(path).replace("\\", "/")
    want = str(kernel).replace("\\", "/")
    if pointed and Path(pointed).exists() and Path(pointed).resolve() == kernel.resolve():
        return []
    if want in pointed.replace("\\", "/") and kernel.is_file():
        return []
    return [{
        "kind": "launcher",
        "name": NAME,
        "path": str(path),
        "detail": f"launcher points at {pointed or 'nothing'}, not {kernel}",
    }]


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


def hook_commands(entry: object) -> list[str]:
    found: list[str] = []
    if isinstance(entry, dict):
        cmd = entry.get("command")
        if isinstance(cmd, str):
            found.append(cmd)
        nested = entry.get("hooks")
        if isinstance(nested, list):
            for item in nested:
                found.extend(hook_commands(item))
    return found


def ours_hook(entry: object) -> bool:
    return any(HOOK_MARK.replace("/", os.sep) in cmd.replace("/", os.sep) for cmd in hook_commands(entry))


def hook_findings(target: Path, canonical_run: str) -> list[dict[str, str]]:
    if not target.is_file():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return []
    rows: list[dict[str, str]] = []
    want = canonical_run.replace("\\", "/")
    for ev, entries in hooks.items():
        if not isinstance(entries, list):
            continue
        ours = [e for e in entries if ours_hook(e)]
        if len(ours) > 1:
            rows.append({"kind": "hooks", "name": NAME, "path": str(target), "detail": f"repeat {ev}"})
        for entry in ours:
            for cmd in hook_commands(entry):
                got = cmd.replace("\\", "/")
                if HOOK_MARK in got and want not in got and "${HOME}/.agents/skills/orderfield/hooks/run.sh" not in got:
                    rows.append({"kind": "hooks", "name": NAME, "path": str(target), "detail": f"legacy path in {ev}"})
    return rows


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
    cleaned = {}
    for ev, entries in hooks.items():
        if isinstance(entries, list):
            kept = [e for e in entries if not ours_hook(e)]
            if kept:
                cleaned[ev] = kept
        else:
            cleaned[ev] = entries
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
        escaped = json.dumps(run_sh)[1:-1]
        tmpl = json.loads(template.read_text(encoding="utf-8").replace("${HOME}/.agents/skills/orderfield/hooks/run.sh", escaped))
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


def scope_base(args: argparse.Namespace) -> tuple[str, Path]:
    mode = "project" if args.project or args.root else "global"
    base = Path(args.root or ("." if mode == "project" else Path.home())).expanduser().resolve()
    return mode, base


def bindir_for(mode: str, base: Path) -> Path:
    return (base / ".local/bin") if mode != "global" else (Path.home() / ".local/bin")


def doctor_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="install.py doctor", description="List duplicate skill copies")
    p.add_argument("--global", dest="global_", action="store_true")
    p.add_argument("--project", action="store_true")
    p.add_argument("--root")
    p.add_argument("--json", action="store_true")
    p.add_argument("--fix", action="store_true")
    try:
        args = p.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    if sys.version_info < (3, 11):
        die(f"Orderfield needs Python 3.11+ (found {sys.version_info.major}.{sys.version_info.minor})", 2)
    here = Path(__file__).resolve().parent
    root = find_place_root(here)
    if root is None:
        die("doctor needs scripts/skill_place.py", 2)
    place = load_place(root)
    mode, base = scope_base(args)
    placer = make_placer(place, base, mode)
    bindir = bindir_for(mode, base)
    kernel = base / ".agents/skills" / NAME / "scripts/of.py"
    hook = str(base / ".agents/skills" / NAME / "hooks/run.sh")

    def extra() -> list[dict[str, str]]:
        rows = launcher_findings(bindir, kernel)
        rows.extend(hook_findings(base / ".codex/hooks.json", hook))
        rows.extend(hook_findings(base / ".cursor/hooks.json", hook))
        return rows

    if args.fix:
        placer.cleanup_legacy()
        placer.ensure_adapters(generic=False)
        if launcher_findings(bindir, kernel) and kernel.is_file():
            of_launcher(bindir, kernel)
        src_hooks = root / "hooks"
        if (base / ".codex/hooks.json").is_file() or (base / ".codex").is_dir():
            if hook_findings(base / ".codex/hooks.json", hook):
                sync_hooks("install", base / ".codex/hooks.json", src_hooks / "codex-hooks.json", hook)
        if (base / ".cursor/hooks.json").is_file() or (base / ".cursor").is_dir():
            if hook_findings(base / ".cursor/hooks.json", hook):
                sync_hooks("install", base / ".cursor/hooks.json", src_hooks / "cursor-hooks.json", hook)
    rows = placer.findings() + extra()
    findings = [r for r in rows if r["kind"] in place.FINDING_KINDS]
    if args.json:
        print(json.dumps({"contract": place.CONTRACT, "findings": rows, "moved": placer.moved}, indent=2))
    else:
        if not rows:
            print("doctor: clean")
        for row in rows:
            print(f"{row['kind']}: {row['name']} {row['path']} ({row['detail']})")
        if args.fix:
            print(f"moved {len(placer.moved)} path(s)")
    return 1 if findings else 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "doctor":
        return doctor_main(argv[1:])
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
    if args.link:
        print("install.py: --link is a no-op; the default install keeps one real copy")
    mode, base = scope_base(args)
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
        place_root = src if (src / "scripts/skill_place.py").is_file() else find_place_root(here)
        if place_root is None:
            die("missing scripts/skill_place.py")
        place = load_place(place_root)
        placer = make_placer(place, base, mode)
        generic = base / ".agents/skills" / NAME
        bindir = bindir_for(mode, base)
        if args.uninstall:
            n = placer.uninstall()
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
            if (src / "scripts/skill_place.py").is_file():
                place = load_place(src)
                placer = make_placer(place, base, mode)

        def place_one(name: str, dest: Path) -> None:
            if name == NAME:
                if dest.exists():
                    shutil.rmtree(dest)
                dest.mkdir(parents=True)
                copy_surface(src, dest)
                return
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "SKILL.md").write_text(alias_text(src), encoding="utf-8")

        placer.install(place_one, generic=args.generic)
        kernel = generic / "scripts/of.py"
        if mode == "global" and (base / ".codex").is_dir():
            write_codex_pointer(base / ".codex/AGENTS.md")
            hook = str(generic / "hooks/run.sh")
            sync_hooks("install", base / ".codex/hooks.json", src / "hooks/codex-hooks.json", hook)
        if mode == "global" and (base / ".cursor").is_dir():
            hook = str(generic / "hooks/run.sh")
            sync_hooks("install", base / ".cursor/hooks.json", src / "hooks/cursor-hooks.json", hook)
        of_launcher(bindir, kernel)
        print("copied to 1 skill dir(s)")
        print(f"generic: {generic}")
        print(f"check: of --version  # or: {sys.executable} {kernel} --version")
        return 0
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
