#!/usr/bin/env python3
# skill-install-contract: v1
# body-sha256: f5a10d188a9e07a344b998867e9cef274d8f4738079cef4e974020cbc51493a2
"""Place one real skill copy and a Claude adapter. Stdlib only.

Contract v1. Four verbs: install, cleanup_legacy, doctor, uninstall.
The module hides roots, ownership, trash, junctions, and the double-load table.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

CONTRACT = "v1"
JUNCTION_TAG = 0xA0000003
ADAPTER_REL = Path("..") / ".." / ".agents" / "skills"

GLOBAL_ROOTS = (
    ".agents/skills",
    ".claude/skills",
    ".codex/skills",
    ".grok/skills",
    ".cursor/skills",
    ".fx/skills",
    ".opencode/skills",
    ".config/opencode/skills",
    ".qwen/skills",
    ".orca/skills",
    ".gemini/skills",
    ".gemini/config/skills",
    ".gemini/antigravity-cli/skills",
    ".gemini/antigravity/skills",
    ".copilot/skills",
    ".config/devin/skills",
    ".codeium/windsurf/skills",
)
PROJECT_ROOTS = (
    ".agents/skills",
    ".claude/skills",
    ".codex/skills",
    ".grok/skills",
    ".cursor/skills",
    ".fx/skills",
    ".opencode/skills",
    ".qwen/skills",
    ".orca/skills",
    ".gemini/skills",
    ".gemini/config/skills",
    ".gemini/antigravity-cli/skills",
    ".github/skills",
    ".windsurf/skills",
    ".devin/skills",
    ".agent/skills",
)
ENV_HOMES = {
    ".claude/skills": "CLAUDE_CONFIG_DIR",
    ".codex/skills": "CODEX_HOME",
    ".grok/skills": "GROK_HOME",
    ".fx/skills": "FX_HOME",
    ".config/opencode/skills": "OPENCODE_CONFIG_DIR",
    ".qwen/skills": "QWEN_HOME",
}
# harness -> roots it reads. "claude-adapter" means it may also see .claude/skills.
READS = {
    "fx": (".agents/skills", ".fx/skills"),
    "codex": (".agents/skills", ".codex/skills"),
    "claude": (".claude/skills",),
    "cursor": (".agents/skills", ".cursor/skills", ".claude/skills"),
    "grok": (".agents/skills", ".grok/skills", ".claude/skills"),
    "opencode": (".agents/skills", ".opencode/skills", ".config/opencode/skills", ".claude/skills"),
    "gemini": (".agents/skills", ".gemini/skills"),
    "qwen": (".agents/skills", ".qwen/skills"),
    "copilot": (".agents/skills", ".copilot/skills", ".github/skills", ".claude/skills"),
    "windsurf": (".agents/skills", ".codeium/windsurf/skills", ".windsurf/skills", ".config/devin/skills", ".devin/skills"),
    "antigravity": (".agents/skills", ".gemini/antigravity-cli/skills", ".gemini/antigravity/skills", ".gemini/config/skills"),
}
UNVERIFIED = frozenset({"grok", "opencode", "cursor", "copilot"})
FINDING_KINDS = frozenset({
    "duplicate-copy", "legacy-copy", "redundant-link", "broken-link",
    "missing-canonical", "missing-adapter", "double-load", "launcher", "hooks",
})


def is_junction(path: Path) -> bool:
    checker = getattr(path, "is_junction", None)
    if callable(checker):
        try:
            return bool(checker())
        except OSError:
            return False
    if os.name != "nt":
        return False
    try:
        st = path.lstat()
    except OSError:
        return False
    return getattr(st, "st_reparse_tag", 0) == JUNCTION_TAG


def is_link(path: Path) -> bool:
    try:
        if path.is_symlink() or is_junction(path):
            return True
    except OSError:
        return False
    return False


def exists_path(path: Path) -> bool:
    return path.exists() or is_link(path)


def frontmatter(skill_md: Path) -> dict[str, str]:
    try:
        text = skill_md.read_text(encoding="utf-8")
    except OSError:
        return {}
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        return {}
    data: dict[str, str] = {}
    meta = False
    for raw in match.group(1).splitlines():
        if raw.startswith("metadata:"):
            meta = True
            continue
        if meta and raw[:1] not in {" ", "\t"}:
            meta = False
        line = raw.strip()
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip().strip("\"'")
        if meta:
            data[f"metadata.{key}"] = value
        else:
            data[key] = value
    return data


def skill_md(path: Path) -> Path:
    return path / "SKILL.md"


def default_owned(path: Path, name: str, alias_of: str | None = None) -> bool:
    if is_link(path):
        return link_owned(path, name)
    if not path.is_dir():
        return False
    data = frontmatter(skill_md(path))
    if data.get("name") != name:
        return False
    if alias_of and data.get("metadata.alias-of") != alias_of and data.get("alias-of") != alias_of:
        return False
    return True


def link_target(path: Path) -> Path | None:
    try:
        raw = os.readlink(path)
    except OSError:
        return None
    target = Path(raw)
    if not target.is_absolute():
        target = path.parent / target
    return target


def resolved(path: Path) -> Path | None:
    try:
        return path.resolve()
    except OSError:
        return None


def canonical_dir(base: Path, name: str) -> Path:
    return base / ".agents" / "skills" / name


def claude_skills_dir(base: Path, scope: str) -> Path:
    if scope == "global":
        home = os.environ.get("CLAUDE_CONFIG_DIR")
        if home:
            return Path(home).expanduser() / "skills"
    return base / ".claude" / "skills"


def claude_home(base: Path, scope: str) -> Path:
    if scope == "global" and os.environ.get("CLAUDE_CONFIG_DIR"):
        return Path(os.environ["CLAUDE_CONFIG_DIR"]).expanduser()
    return base / ".claude"


def agents_skills_dir(base: Path) -> Path:
    return base / ".agents" / "skills"


def same_dir(a: Path, b: Path) -> bool:
    ra, rb = resolved(a), resolved(b)
    return ra is not None and rb is not None and ra == rb


def claude_is_canonical(base: Path, scope: str) -> bool:
    skills = claude_skills_dir(base, scope)
    return exists_path(skills) and same_dir(skills, agents_skills_dir(base))


def link_owned(path: Path, name: str, canonical: Path | None = None) -> bool:
    target = link_target(path)
    if target is None:
        return False
    ended = target.as_posix().replace("\\", "/").rstrip("/")
    if ended.endswith(f".agents/skills/{name}"):
        return True
    if canonical is not None:
        got, want = resolved(path), resolved(canonical)
        if got is not None and want is not None and got == want:
            return True
        try:
            if target.resolve() == canonical.resolve():
                return True
        except OSError:
            pass
    return False


def root_path(base: Path, rel: str, scope: str) -> Path:
    if scope == "global" and rel in ENV_HOMES:
        env = os.environ.get(ENV_HOMES[rel])
        if env:
            return Path(env).expanduser() / "skills"
    return base / rel


def scan_roots(base: Path, scope: str) -> list[tuple[str, Path]]:
    rels = GLOBAL_ROOTS if scope == "global" else PROJECT_ROOTS
    out = []
    seen: set[Path] = set()
    for rel in rels:
        path = root_path(base, rel, scope)
        key = resolved(path) or path
        if key in seen:
            continue
        seen.add(key)
        out.append((rel, path))
    return out


def trash_root(base: Path) -> Path:
    return base / ".agents" / ".skill-trash"


def stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def remove_link_only(path: Path) -> None:
    if is_junction(path):
        os.rmdir(path)
        return
    path.unlink()


def move_path(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or is_link(dest):
        dest = dest.parent / f"{dest.name}.{int(time.time() * 1000)}"
    if is_link(src):
        target = os.readlink(src) if src.is_symlink() else str(link_target(src) or "")
        if is_junction(src):
            make_junction(dest, Path(target) if target else src)
            os.rmdir(src)
            return
        dest.symlink_to(target, target_is_directory=True)
        src.unlink()
        return
    shutil.move(str(src), str(dest))


def make_junction(link: Path, target: Path) -> None:
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target.resolve())],
        check=True,
        capture_output=True,
        text=True,
    )


def adapter_points_at(link: Path, canonical: Path) -> bool:
    if not is_link(link):
        return False
    got, want = resolved(link), resolved(canonical)
    return got is not None and want is not None and got == want and canonical.exists()


def make_adapter(link: Path, canonical: Path) -> str:
    if adapter_points_at(link, canonical):
        return "adapter-ok"
    if exists_path(link):
        if is_link(link):
            remove_link_only(link)
        else:
            raise RuntimeError(f"refusing to replace non-link {link}")
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        try:
            make_junction(link, canonical)
            return "junction"
        except (OSError, subprocess.CalledProcessError):
            try:
                link.symlink_to(canonical.resolve(), target_is_directory=True)
                return "symlink"
            except OSError:
                shutil.copytree(canonical, link)
                return "adapter-copy"
    rel = os.path.relpath(canonical, start=link.parent)
    link.symlink_to(rel, target_is_directory=True)
    return "symlink"


def claude_wanted(base: Path, scope: str, names: list[str]) -> bool:
    if claude_is_canonical(base, scope):
        return False
    home = claude_home(base, scope)
    skills = claude_skills_dir(base, scope)
    if home.is_dir() or skills.is_dir() or is_link(skills):
        return True
    for name in names:
        if exists_path(skills / name):
            return True
    if scope == "global" and shutil.which("claude"):
        return True
    return False


def classify(path: Path, name: str, canonical: Path, owned, adapter: Path | None = None) -> str:
    if not exists_path(path):
        return "absent"
    if same_dir(path, canonical) and path.exists() and not is_link(path):
        return "canonical" if owned(path, name) else "foreign"
    if is_link(path):
        if not path.exists():
            return "broken-link" if link_owned(path, name, canonical) else "foreign"
        if canonical.exists() and adapter_points_at(path, canonical):
            if path.parent == canonical.parent:
                return "canonical"
            if adapter is not None and path == adapter:
                return "adapter-ok"
            if adapter is None and path.parent.name == "skills" and path.parent.parent.name == ".claude":
                return "adapter-ok"
            return "redundant-link"
        return "foreign"
    if path.is_dir():
        if owned(path, name):
            if canonical.exists() and not same_dir(path, canonical):
                return "duplicate-copy" if same_tree_skill(path, canonical) else "legacy-copy"
            return "legacy-copy"
        return "foreign"
    return "foreign"


def same_tree_skill(path: Path, canonical: Path) -> bool:
    a, b = skill_md(path), skill_md(canonical)
    try:
        return a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes()
    except OSError:
        return False


def newest(paths: list[Path]) -> Path:
    return max(paths, key=lambda p: p.stat().st_mtime if p.exists() else 0)


class Place:
    def __init__(
        self,
        base: Path,
        scope: str,
        names: list[str],
        owned=None,
        alias_rules: dict[str, str] | None = None,
    ) -> None:
        self.base = base
        self.scope = scope
        self.names = names
        self.alias_rules = alias_rules or {}
        self.owned = owned or (lambda path, name: default_owned(path, name, self.alias_rules.get(name)))
        self.moved: list[str] = []
        self.notes: list[str] = []

    def canonical(self, name: str) -> Path:
        return canonical_dir(self.base, name)

    def adapter(self, name: str) -> Path:
        return claude_skills_dir(self.base, self.scope) / name

    def promote_if_needed(self, name: str, trash: Path | None) -> None:
        canon = self.canonical(name)
        if exists_path(canon) and (canon.is_dir() or is_link(canon)):
            if is_link(canon) and canon.exists() and self.owned(canon, name):
                return
            if not is_link(canon) and canon.is_dir() and self.owned(canon, name):
                return
            if exists_path(canon) and not self.owned(canon, name) and not (
                is_link(canon) and link_owned(canon, name, canon)
            ):
                return
        owned_legacy: list[Path] = []
        for rel, root in scan_roots(self.base, self.scope):
            if rel == ".agents/skills":
                continue
            path = root / name
            if exists_path(path) and self.owned(path, name) and not is_link(path):
                owned_legacy.append(path)
        if not owned_legacy:
            return
        src = newest(owned_legacy)
        canon.parent.mkdir(parents=True, exist_ok=True)
        if exists_path(canon) and is_link(canon):
            remove_link_only(canon)
        shutil.move(str(src), str(canon))
        self.moved.append(f"promoted {src} -> {canon}")
        self.notes.append(f"promoted {src} -> {canon}")

    def cleanup_legacy(self, trash_stamp: str | None = None) -> list[str]:
        stamp_s = trash_stamp or stamp()
        trash = trash_root(self.base) / stamp_s
        moved: list[str] = []
        skip_claude = claude_is_canonical(self.base, self.scope)
        for name in self.names:
            self.promote_if_needed(name, trash)
            canon = self.canonical(name)
            adapter = self.adapter(name)
            for rel, root in scan_roots(self.base, self.scope):
                path = root / name
                if not exists_path(path):
                    continue
                if rel == ".agents/skills" or (not is_link(path) and same_dir(path, canon)):
                    continue
                if skip_claude and (rel == ".claude/skills" or same_dir(root, agents_skills_dir(self.base))):
                    continue
                kind = classify(path, name, canon, self.owned, self.adapter(name))
                keep_adapter = (
                    rel == ".claude/skills"
                    and kind == "adapter-ok"
                    and not skip_claude
                )
                if keep_adapter:
                    continue
                if kind in {"duplicate-copy", "legacy-copy", "redundant-link", "broken-link"}:
                    dest = trash / rel / name
                    move_path(path, dest)
                    moved.append(str(path))
                    self.moved.append(str(path))
                    print(f"moved {path} -> {dest}")
                elif kind == "adapter-ok":
                    continue
                elif kind == "foreign":
                    print(f"left foreign {path}")
        return moved

    def ensure_adapters(self, generic: bool) -> None:
        if generic or not claude_wanted(self.base, self.scope, self.names):
            return
        if claude_is_canonical(self.base, self.scope):
            print("skip Claude adapter: .claude/skills resolves to .agents/skills")
            return
        for name in self.names:
            canon = self.canonical(name)
            if not canon.is_dir():
                continue
            link = self.adapter(name)
            if exists_path(link) and not is_link(link):
                if self.owned(link, name):
                    continue
                print(f"left foreign {link}")
                continue
            kind = make_adapter(link, canon)
            print(f"adapter {link} -> {canon} ({kind})")

    def install(self, place_one, generic: bool = False) -> None:
        agents_skills_dir(self.base).mkdir(parents=True, exist_ok=True)
        for name in self.names:
            dest = self.canonical(name)
            if exists_path(dest) and not self.owned(dest, name) and not (
                is_link(dest) and not dest.exists()
            ):
                if not (is_link(dest) and link_owned(dest, name, dest)):
                    print(f"left foreign {dest}")
                    continue
            if is_link(dest):
                remove_link_only(dest)
            place_one(name, dest)
            print(f"installed {dest}")
        self.cleanup_legacy()
        self.ensure_adapters(generic)

    def uninstall(self) -> int:
        n = 0
        skip_claude = claude_is_canonical(self.base, self.scope)
        for name in self.names:
            for rel, root in scan_roots(self.base, self.scope):
                path = root / name
                if not exists_path(path):
                    continue
                if skip_claude and rel == ".claude/skills":
                    if same_dir(root, agents_skills_dir(self.base)):
                        pass
                    else:
                        continue
                if not self.owned(path, name) and not (is_link(path) and link_owned(path, name, self.canonical(name))):
                    continue
                if is_link(path):
                    remove_link_only(path)
                elif path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
                print(f"removed {path}")
                n += 1
        return n

    def findings(self) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        skip_claude = claude_is_canonical(self.base, self.scope)
        present: dict[str, list[str]] = {name: [] for name in self.names}
        adapters: dict[str, bool] = {name: False for name in self.names}
        for name in self.names:
            canon = self.canonical(name)
            if not exists_path(canon):
                rows.append({"kind": "missing-canonical", "name": name, "path": str(canon), "detail": "canonical copy is missing"})
            elif self.owned(canon, name) or (is_link(canon) and canon.exists()):
                rows.append({"kind": "canonical", "name": name, "path": str(canon), "detail": "canonical copy"})
                present[name].append(".agents/skills")
            else:
                rows.append({"kind": "foreign", "name": name, "path": str(canon), "detail": "canonical path is foreign"})
            for rel, root in scan_roots(self.base, self.scope):
                path = root / name
                if rel == ".agents/skills" or not exists_path(path):
                    continue
                if skip_claude and rel == ".claude/skills":
                    continue
                kind = classify(path, name, canon, self.owned, self.adapter(name))
                if kind == "absent":
                    continue
                detail = kind
                if kind == "adapter-ok":
                    detail = "Claude adapter"
                rows.append({"kind": kind, "name": name, "path": str(path), "detail": detail})
                if kind in {"duplicate-copy", "legacy-copy", "redundant-link"}:
                    present[name].append(rel)
                elif kind == "adapter-ok":
                    adapters[name] = True
            if (
                not skip_claude
                and claude_wanted(self.base, self.scope, self.names)
                and exists_path(canon)
                and self.owned(canon, name)
                and not exists_path(self.adapter(name))
            ):
                rows.append({
                    "kind": "missing-adapter",
                    "name": name,
                    "path": str(self.adapter(name)),
                    "detail": "Claude is present and the adapter is missing",
                })
        rows.extend(self.double_load(present, adapters))
        return rows

    def double_load(self, present: dict[str, list[str]], adapters: dict[str, bool]) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        roots = {rel for rel, _ in scan_roots(self.base, self.scope)}
        for name, hits in present.items():
            hitset = set(hits)
            for harness, reads in READS.items():
                seen = [rel for rel in reads if rel in hitset and (rel in roots or rel == ".agents/skills")]
                if harness == "claude":
                    seen = [rel for rel in (".claude/skills", ".agents/skills") if rel in hitset]
                    if claude_is_canonical(self.base, self.scope):
                        seen = [".agents/skills"] if ".agents/skills" in hitset or adapters.get(name) else []
                adapter_only = (
                    harness in UNVERIFIED
                    and adapters.get(name)
                    and ".agents/skills" in hitset
                    and ".claude/skills" not in hitset
                    and not any(rel in hitset for rel in reads if rel not in {".agents/skills", ".claude/skills"})
                )
                if adapter_only:
                    rows.append({
                        "kind": "double-load-unverified",
                        "name": name,
                        "path": harness,
                        "detail": "possible, unverified: Claude adapter may also load",
                    })
                    continue
                if len(seen) < 2:
                    continue
                if harness == "fx":
                    level = "error"
                    detail = "fx loads neither copy when two skills share a name"
                elif harness == "codex":
                    level = "warn"
                    detail = "Codex can show both copies"
                else:
                    level = "warn"
                    detail = "precedence picks one copy"
                rows.append({
                    "kind": "double-load",
                    "name": name,
                    "path": harness,
                    "detail": f"{level}: {detail} ({', '.join(seen)})",
                })
        return rows

    def doctor(self, fix: bool = False, as_json: bool = False, extra: list[dict[str, str]] | None = None) -> int:
        extra = extra or []
        if fix:
            before = self.findings() + extra
            self.cleanup_legacy()
            self.ensure_adapters(generic=False)
            extra_after = extra
            rows = self.findings() + extra_after
        else:
            rows = self.findings() + extra
        findings = [r for r in rows if r["kind"] in FINDING_KINDS]
        if as_json:
            print(json.dumps({"contract": CONTRACT, "findings": rows, "moved": self.moved}, indent=2))
        else:
            if not rows:
                print("doctor: clean")
            for row in rows:
                print(f"{row['kind']}: {row['name']} {row['path']} ({row['detail']})")
            if self.moved:
                print(f"moved {len(self.moved)} path(s)")
            elif fix:
                print("moved 0 path(s)")
        if fix:
            leftover = [r for r in self.findings() + extra if r["kind"] in FINDING_KINDS]
            return 1 if leftover else 0
        return 1 if findings else 0


def body_sha256(path: Path | None = None) -> str:
    import hashlib
    text = (path or Path(__file__)).read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    body = "".join(line for line in lines if not line.startswith("# skill-install-contract:") and not line.startswith("# body-sha256:"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()
