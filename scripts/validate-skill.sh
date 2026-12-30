#!/usr/bin/env bash
# Everything that a test does not cover: structure, versions, documents.
set -euo pipefail
cd -P "$(dirname "${BASH_SOURCE[0]}")/.."

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "OK $*"; }

for f in SKILL.md of/SKILL.md VERSION LICENSE install.sh scripts/of.py scripts/direct/core.py hooks/hooks.json hooks/run.sh .claude-plugin/plugin.json; do
  [[ -f "$f" ]] || fail "$f missing"
done

python3 - <<'PY' || fail "skill frontmatter"
import re, sys
for path, name in (("SKILL.md", "orderfield"), ("of/SKILL.md", "of")):
    head = re.match(r"---\n(.*?)\n---\n", open(path, encoding="utf-8").read(), re.S)
    if not head:
        sys.exit(f"{path}: no frontmatter")
    rows = dict(re.findall(r"^(\w[\w-]*):\s*(.*)$", head[1], re.M))
    text = rows.get("description", "")
    if rows.get("name") != name:
        sys.exit(f"{path}: name is {rows.get('name')!r}, not {name!r}")
    if not re.fullmatch(r'"[^"]{1,1024}"', text):  # a loader reads ": " in a bare text as a new key
        sys.exit(f"{path}: the description needs double quotes and 1024 characters or fewer")
PY
ok "skill frontmatter"

python3 scripts/set_version.py --check || fail "versions do not agree"
VER=$(tr -d '[:space:]' < VERSION)
# The first section of the changelog is this version, and it names its tests.
awk -v v="$VER" '/^## [0-9]/ { n++; if (n == 1 && $2 != v) exit 1; if (n == 2) exit !proof }
  n == 1 && /^- \*\*Proof:\*\*/ { proof = 1 } END { if (n < 2) exit !proof }' CHANGELOG.md \
  || fail "the first section of CHANGELOG.md must be $VER and have a **Proof:** line"
ok "changelog $VER"

python3 scripts/check_writing.py || fail "writing standard"
python3 scripts/check_release_assets.py || fail "release assets in PUBLISH.md"
python3 scripts/check_unused_imports.py || fail "unused imports"
python3 scripts/check_dead_defs.py || fail "dead definitions"

python3 - <<'PY' || fail "architecture guardrail"
import ast, sys
from pathlib import Path

allowed = sys.stdlib_module_names | {"direct"}
files = [Path("scripts/of.py"), *sorted(Path("scripts/direct").glob("*.py"))]
bad, total = [], 0
for p in files:
    src = p.read_text(encoding="utf-8")
    n = len(src.splitlines())
    total += n
    cap = 1650 if p.name == "core.py" else 750 if p.name == "run.py" else 600
    if n > cap:
        bad.append(f"{p}: {n} lines exceeds {cap}")
    elif p.name != "core.py" and n > cap - 50:
        print(f"WARN {p}: {n} lines (>{cap - 50})")
    for node in ast.walk(ast.parse(src, filename=str(p))):
        mods = ([a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import)
                else [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and not node.level and node.module
                else [])
        for mod in mods:
            if mod not in allowed:
                bad.append(f"{p}:{node.lineno}: non-stdlib import {mod!r}")
if total > 4600:
    bad.append(f"engine total: {total} lines exceeds 4600")
if bad:
    sys.exit("\n".join(bad))
print(f"OK architecture ({total} engine lines)")
PY

python3 - <<'PY' || fail "a link in a document has no target"
import re, subprocess, sys
from pathlib import Path
bad = []
for path in subprocess.run(["git", "ls-files", "*.md"], capture_output=True, text=True).stdout.split("\n"):
    p = Path(path)
    if not path or not p.is_file() or path.startswith(("docs/plans/", "docs/CHANGELOG-archive", "docs/roadmap-history")):
        continue
    text = re.sub(r"```.*?```|`[^`]*`", "", p.read_text(encoding="utf-8"), flags=re.S)
    if path == "CHANGELOG.md":
        text = text.split("\n## 1.", 1)[0]
    for link in re.findall(r"\]\(([^)#\s]+)[^)]*\)", text):
        if "://" not in link and not link.startswith("mailto:") and not (p.parent / link).exists():
            bad.append(f"{path}: {link}")
print("\n".join(bad))
sys.exit(bool(bad))
PY
ok "links"

echo "OK validate-skill"
