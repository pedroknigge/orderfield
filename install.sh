#!/usr/bin/env bash
# Install orderfield into Agent Skills directories.
# Always lands in .agents/skills. Claude Code gets one adapter symlink.
set -euo pipefail

NAME="orderfield"
REPO_URL="${ORDERFIELD_REPO:-https://github.com/pedroknigge/orderfield.git}"
# INSTALL-001: remote fetch pins this release; keep in lockstep with VERSION.
DEFAULT_VERSION="2.0.10"
BEGIN_MARKER="<!-- BEGIN orderfield skill -->"
END_MARKER="<!-- END orderfield skill -->"
LEGACY_ROOTS=(
  .claude/skills .codex/skills .grok/skills .cursor/skills .fx/skills
  .opencode/skills .config/opencode/skills .qwen/skills .orca/skills
  .gemini/skills .gemini/config/skills .gemini/antigravity-cli/skills
  .gemini/antigravity/skills .copilot/skills .config/devin/skills
  .codeium/windsurf/skills .github/skills .windsurf/skills .devin/skills
  .agent/skills
)

MODE="auto"
UNINSTALL=0
GENERIC_ONLY=0
FROM_RELEASE=0
LINK=0
DOCTOR=0
FIX=0
JSON=0
base=""
ORIG_ARGS=("$@")

if [[ "${1:-}" == "doctor" ]]; then
  DOCTOR=1
  shift
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --global) MODE="global"; shift ;;
    --project) MODE="project"; shift ;;
    --generic) GENERIC_ONLY=1; shift ;;
    --from-release) FROM_RELEASE=1; shift ;;
    --link) LINK=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    --fix) FIX=1; shift ;;
    --json) JSON=1; shift ;;
    --root)
      MODE="project"
      base="${2:?--root needs a path}"
      shift 2
      ;;
    -h|--help)
      cat <<'EOF'
Usage: install.sh [--global|--project|--generic] [--from-release] [--link] [--uninstall] [--root PATH]
       install.sh doctor [--global|--project|--root PATH] [--json] [--fix]

  --global        install under $HOME (default when no path is given)
  --project       install under the current directory
  --generic       only the portable path: .agents/skills/orderfield
  --from-release  ignore a local checkout; fetch tag-pinned archive + SHA-256
  --link          accepted; the default install already keeps one real copy
  --root PATH     project-style install under PATH
  --uninstall     remove copies this script manages
  doctor          list duplicate copies; --fix moves owned leftovers to trash

  After install, creates an `of` symlink to the installed skill copy of
  scripts/of.py (not the checkout used as the install source):
    global  → ~/.local/bin/of
    --root / project → <base>/.local/bin/of (hermetic; does not touch $HOME)
  Uninstall removes that symlink when it is a symlink.

  A checkout next to this script is installed as-is. A remote install
  fetches a tag-pinned GitHub release archive and verifies SHA-256.
  It does not clone unsigned mutable main.

  Pin / verify (remote only):
    ORDERFIELD_VERSION   version (0.9.8, leading v accepted)
    ORDERFIELD_REF       release tag (default: v<version>)
    ORDERFIELD_ARCHIVE / ORDERFIELD_SHA256  local archive + expected hash
    ORDERFIELD_SHA256SUMS                 local SHA256SUMS file
    ORDERFIELD_RELEASE_BASE               override release asset base URL

  Uninstall without a checkout: download+verify install.sh (see PUBLISH.md),
  then: bash install.sh --uninstall
EOF
      exit 0
      ;;
    *)
      if [[ "$1" == -* ]]; then
        echo "unknown flag: $1" >&2
        exit 2
      fi
      MODE="project"
      base="$1"
      shift
      ;;
  esac
done

python_ok() {
  command -v python3 >/dev/null 2>&1 || return 1
  python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
}

delegate_python() {
  local py="$1"
  shift
  "$py" "$@"
  exit $?
}

if [[ -z "$base" ]]; then
  if [[ "$MODE" == "project" ]]; then
    base="."
  else
    base="$HOME"
    MODE="global"
  fi
fi

if [[ -d "$base" ]]; then
  base="$(cd "$base" && pwd -P)"
elif [[ "$UNINSTALL" -eq 1 || "$DOCTOR" -eq 1 ]]; then
  if [[ "$UNINSTALL" -eq 1 ]]; then
    echo "removed from 0 location(s)"
    exit 0
  fi
else
  mkdir -p "$base"
  base="$(cd "$base" && pwd -P)"
fi

SRC="$(cd "$(dirname "$0")" 2>/dev/null && pwd || true)"
cleanup_src=""
trap '[[ -n "$cleanup_src" ]] && rm -rf "$cleanup_src"' EXIT

have_local() {
  [[ -n "${SRC}" && -f "${SRC}/SKILL.md" && -f "${SRC}/scripts/of.py" ]]
}

resolve_pin() {
  PINNED_VERSION="${ORDERFIELD_VERSION:-$DEFAULT_VERSION}"
  PINNED_VERSION="${PINNED_VERSION#v}"
  PINNED_REF="${ORDERFIELD_REF:-v${PINNED_VERSION}}"
  if [[ -n "${ORDERFIELD_REF:-}" && -z "${ORDERFIELD_VERSION:-}" ]]; then
    PINNED_VERSION="${PINNED_REF#v}"
  fi
}

mutable_ref() {
  case "$1" in
    main|master|HEAD|origin/main|origin/master|refs/heads/main|refs/heads/master)
      return 0 ;;
    *)
      return 1 ;;
  esac
}

lower_hex() {
  printf '%s' "$1" | tr 'ABCDEF' 'abcdef'
}

is_sha256() {
  local h
  h="$(lower_hex "$1")"
  [[ ${#h} -eq 64 ]] || return 1
  [[ "$h" != *[!0-9a-f]* ]] || return 1
  return 0
}

sha256_of() {
  local f="$1" out
  if command -v sha256sum >/dev/null 2>&1; then
    out="$(sha256sum "$f" | awk '{print $1}')"
  elif command -v shasum >/dev/null 2>&1; then
    out="$(shasum -a 256 "$f" | awk '{print $1}')"
  elif command -v openssl >/dev/null 2>&1; then
    out="$(openssl dgst -sha256 "$f" | awk '{print $NF}')"
  elif command -v python3 >/dev/null 2>&1; then
    out="$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$f")"
  else
    echo "install.sh: need sha256sum, shasum, openssl, or python3" >&2
    exit 1
  fi
  if [[ -z "$out" ]]; then
    echo "install.sh: empty SHA-256 for $f" >&2
    exit 1
  fi
  printf '%s\n' "$out"
}

fetch_url() {
  local url="$1" dest="$2"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$url" -o "$dest"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$dest" "$url"
  else
    echo "install.sh: need curl or wget to fetch $url" >&2
    exit 1
  fi
}

expected_sha256_from_sums() {
  local sums="$1" name="$2"
  awk -v n="$name" '
    NF >= 2 {
      f=$NF
      sub(/^\*/, "", f)
      if (f == n) { print $1; exit }
    }
  ' "$sums"
}

github_release_base() {
  local url="${REPO_URL%.git}"
  printf '%s/releases/download/%s\n' "$url" "$PINNED_REF"
}

pinned_source_root() {
  local dest="$1" d
  if [[ -f "$dest/SKILL.md" && -f "$dest/scripts/of.py" ]]; then
    printf '%s\n' "$dest"
    return 0
  fi
  for d in "$dest"/*; do
    if [[ -d "$d" && -f "$d/SKILL.md" && -f "$d/scripts/of.py" ]]; then
      printf '%s\n' "$d"
      return 0
    fi
  done
  echo "install.sh: pinned archive is missing SKILL.md + scripts/of.py" >&2
  return 1
}

fetch_pinned_source() {
  local dest="$1" archive sums_file expected actual archive_name release_base
  resolve_pin
  if mutable_ref "$PINNED_REF"; then
    echo "install.sh: refusing unsigned mutable ref '$PINNED_REF'" >&2
    echo "install.sh: set ORDERFIELD_REF to a release tag (e.g. v${DEFAULT_VERSION})" >&2
    exit 2
  fi
  archive_name="orderfield-${PINNED_VERSION}.tar.gz"
  release_base="${ORDERFIELD_RELEASE_BASE:-$(github_release_base)}"
  archive="${dest}/.orderfield-src.tar.gz"
  if [[ -n "${ORDERFIELD_ARCHIVE:-}" ]]; then
    cp "${ORDERFIELD_ARCHIVE}" "$archive"
  else
    fetch_url "${ORDERFIELD_ARCHIVE_URL:-${release_base}/${archive_name}}" "$archive"
  fi
  if [[ -n "${ORDERFIELD_SHA256:-}" ]]; then
    expected="${ORDERFIELD_SHA256}"
  elif [[ -n "${ORDERFIELD_SHA256SUMS:-}" ]]; then
    expected="$(expected_sha256_from_sums "${ORDERFIELD_SHA256SUMS}" "$archive_name")"
  elif [[ -n "${ORDERFIELD_ARCHIVE:-}" ]]; then
    echo "install.sh: ORDERFIELD_ARCHIVE requires ORDERFIELD_SHA256 or ORDERFIELD_SHA256SUMS" >&2
    exit 1
  else
    sums_file="${dest}/.orderfield-SHA256SUMS"
    fetch_url "${ORDERFIELD_SUMS_URL:-${release_base}/SHA256SUMS}" "$sums_file"
    expected="$(expected_sha256_from_sums "$sums_file" "$archive_name")"
    rm -f "$sums_file"
  fi
  if [[ -z "$expected" ]]; then
    echo "install.sh: SHA256SUMS has no entry for ${archive_name}" >&2
    exit 1
  fi
  if ! is_sha256 "$expected"; then
    echo "install.sh: invalid SHA-256 '$expected'" >&2
    exit 1
  fi
  actual="$(sha256_of "$archive")"
  if [[ "$(lower_hex "$actual")" != "$(lower_hex "$expected")" ]]; then
    echo "install.sh: SHA-256 mismatch for ${archive_name}" >&2
    echo "install.sh: expected ${expected}" >&2
    echo "install.sh: actual   ${actual}" >&2
    exit 1
  fi
  tar -xzf "$archive" -C "$dest"
  rm -f "$archive"
}

# Uninstall only deletes dests; no fetch required.
# --from-release ignores a checkout next to this script (consent update).
if [[ "$DOCTOR" -eq 0 && "$UNINSTALL" -eq 0 ]] && { [[ "$FROM_RELEASE" -eq 1 ]] || ! have_local; }; then
  SRC="$(mktemp -d "${TMPDIR:-/tmp}/orderfield-install.XXXXXX")"
  cleanup_src="$SRC"
  fetch_pinned_source "$SRC"
  SRC="$(pinned_source_root "$SRC")"
fi

if python_ok; then
  if [[ -f "${SRC}/install.py" && -f "${SRC}/scripts/skill_place.py" ]]; then
    args=()
    for a in "${ORIG_ARGS[@]}"; do
      [[ "$a" == "--from-release" && "$FROM_RELEASE" -eq 1 && -n "$cleanup_src" ]] && continue
      args+=("$a")
    done
    delegate_python python3 "${SRC}/install.py" "${args[@]}"
  fi
  if [[ "$DOCTOR" -eq 1 && -f "$HOME/.agents/skills/orderfield/install.py" ]]; then
    delegate_python python3 "$HOME/.agents/skills/orderfield/install.py" "${ORIG_ARGS[@]}"
  fi
fi

if [[ "$DOCTOR" -eq 1 ]]; then
  echo "install.sh: doctor needs Python 3.11+" >&2
  exit 2
fi

# Only what the skill needs to run, not the git tree.
SKILL_SURFACE_FILES=(SKILL.md VERSION LICENSE SECURITY.md install.sh install.py install.ps1)
SKILL_SURFACE_TREES=(of scripts/direct hooks .claude-plugin)
SKILL_SURFACE_SCRIPTS=(scripts/of.py scripts/skill_place.py)

copy_skill_surface() {
  local dest="$1" rel
  mkdir -p "$dest"
  for rel in "${SKILL_SURFACE_FILES[@]}"; do
    if [[ -f "$SRC/$rel" ]]; then
      cp -a "$SRC/$rel" "$dest/$rel"
    fi
  done
  for rel in "${SKILL_SURFACE_TREES[@]}"; do
    if [[ -d "$SRC/$rel" ]]; then
      mkdir -p "$dest/$rel"
      if command -v rsync >/dev/null 2>&1; then
        rsync -a --delete --exclude '__pycache__' "$SRC/$rel/" "$dest/$rel/"
      else
        cp -R "$SRC/$rel"/. "$dest/$rel/"
        find "$dest/$rel" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
      fi
    fi
  done
  for rel in "${SKILL_SURFACE_SCRIPTS[@]}"; do
    if [[ -f "$SRC/$rel" ]]; then
      mkdir -p "$dest/$(dirname "$rel")"
      cp -a "$SRC/$rel" "$dest/$rel"
    fi
  done
  chmod +x "$dest/hooks/run.sh" 2>/dev/null || true
}

# The destination can be below the source, or be the source: each installed copy
# has this script. So the files go to a temporary directory first.
if [[ "$UNINSTALL" -eq 0 && -z "$cleanup_src" ]]; then
  cleanup_src="$(mktemp -d "${TMPDIR:-/tmp}/orderfield-install.XXXXXX")"
  copy_skill_surface "$cleanup_src"
  SRC="$cleanup_src"
fi

alias_skill_md() {
  # Keep classic installs identical to the repository-owned npx alias surface.
  cat "$SRC/of/SKILL.md"
}

owned_skill() {
  local dest="$1" name="$2" skill fm
  skill="$dest/SKILL.md"
  [[ -f "$skill" ]] || return 1
  fm="$(awk 'BEGIN{p=0} /^---$/{p++; next} p==1{print} p==2{exit}' "$skill")"
  printf '%s\n' "$fm" | grep -q "^name: ${name}$" || return 1
  if [[ "$name" == "of" ]]; then
    printf '%s\n' "$fm" | grep -q "alias-of: orderfield" || return 1
  fi
  return 0
}

write_alias_for() {
  local skill_dest="$1" alias_dest
  alias_dest="$(dirname "$skill_dest")/of"
  if [[ -e "$alias_dest" || -L "$alias_dest" ]]; then
    if [[ -L "$alias_dest" ]]; then
      rm -f "$alias_dest"
    elif ! owned_skill "$alias_dest" of; then
      echo "left foreign $alias_dest"
      return 0
    else
      rm -rf "$alias_dest"
    fi
  fi
  mkdir -p "$alias_dest"
  alias_skill_md > "$alias_dest/SKILL.md"
  echo "installed $alias_dest (alias /of)"
}

copy_one() {
  local dest="$1"
  mkdir -p "$(dirname "$dest")"
  rm -rf "$dest"
  mkdir -p "$dest"
  copy_skill_surface "$dest"
  echo "installed $dest"
  if [[ "$(basename "$dest")" == "$NAME" ]]; then
    write_alias_for "$dest"
  fi
}

link_one() {
  local dest="$1" target="$base/.agents/skills/$NAME"
  mkdir -p "$(dirname "$dest")"
  [[ "$(dirname "$dest")" -ef "$base/.agents/skills" ]] && return 0  # a link to the generic directory
  rm -rf "$dest"
  ln -s "$target" "$dest"
  echo "linked $dest -> $target"
  if [[ "$(basename "$dest")" == "$NAME" ]]; then
    write_alias_for "$dest"
  fi
}

install_one() {
  if [[ "$LINK" -eq 1 ]]; then
    link_one "$1"
  else
    copy_one "$1"
  fi
}

remove_one() {
  local dest="$1" alias_dest hit=1 name
  name="$(basename "$dest")"
  if [[ -L "$dest" ]]; then
    rm -f "$dest"
    echo "removed $dest"
    hit=0
  elif [[ -d "$dest" ]] && owned_skill "$dest" "$name"; then
    rm -rf "$dest"
    echo "removed $dest"
    hit=0
  fi
  if [[ "$hit" -eq 0 && "$name" == "$NAME" ]]; then
    alias_dest="$(dirname "$dest")/of"
    if [[ -L "$alias_dest" ]]; then
      rm -f "$alias_dest"
      echo "removed $alias_dest"
    elif [[ -d "$alias_dest" ]] && owned_skill "$alias_dest" of; then
      rm -rf "$alias_dest"
      echo "removed $alias_dest"
    fi
  fi
  return $hit
}

# PATH symlink for `of`: always targets the installed skill copy (generic dest),
# never ephemeral $SRC. Global → ~/.local/bin/of; project/--root → $base/.local/bin/of
# so hermetic --root tests do not touch the real HOME.
of_bin_dir() {
  if [[ "$MODE" == "global" ]]; then
    printf '%s\n' "$HOME/.local/bin"
  else
    printf '%s\n' "$base/.local/bin"
  fi
}

of_installed_kernel() {
  printf '%s\n' "$base/.agents/skills/$NAME/scripts/of.py"
}

install_of_path() {
  local bindir link target
  target="$(of_installed_kernel)"
  if [[ ! -f "$target" ]]; then
    echo "warn: missing installed kernel at $target; skip of PATH symlink" >&2
    return 0
  fi
  chmod +x "$target" || true
  bindir="$(of_bin_dir)"
  link="$bindir/of"
  mkdir -p "$bindir"
  ln -sf "$target" "$link"
  echo "of: $link -> $target"
  if [[ "$MODE" == "global" ]]; then
    echo "Ensure ~/.local/bin is on your PATH"
  else
    echo "project of symlink at $link (use --global for ~/.local/bin/of)"
  fi
}

uninstall_of_path() {
  local bindir link
  bindir="$(of_bin_dir)"
  link="$bindir/of"
  if [[ -L "$link" ]]; then
    rm -f "$link"
    echo "removed $link"
  fi
}

codex_pointer_block() {
  cat <<'EOF'
# orderfield skill

Install location: `~/.agents/skills/orderfield/`

Use it when the user says `/of` or `/orderfield`, when `.orderfield/` exists in
the project, or for a request that does not fit in one session. A harness name
alone or one ordinary subagent is not a trigger.
If the skill folder is missing: `npx skills add pedroknigge/orderfield -g -y --full-depth -s '*'`
EOF
}

strip_block() {
  local file="$1"
  [[ -f "$file" ]] || return 0
  local tmp
  tmp="$(mktemp)"
  awk -v b="$BEGIN_MARKER" -v e="$END_MARKER" '
    $0 == b { skip = 1; next }
    $0 == e { skip = 0; next }
    !skip   { print }
  ' "$file" > "$tmp"
  cat "$tmp" > "$file"
  rm -f "$tmp"
}

write_codex_pointer() {
  local agents_md="$1"
  mkdir -p "$(dirname "$agents_md")"
  touch "$agents_md"
  strip_block "$agents_md"
  {
    echo "$BEGIN_MARKER"
    codex_pointer_block
    echo "$END_MARKER"
  } >> "$agents_md"
  echo "pointer $agents_md"
}

sync_hooks_json() {
  local mode="$1" target="$2" template="$3" run_sh="$4"
  command -v python3 >/dev/null 2>&1 || return 0
  python3 - "$mode" "$target" "$template" "$run_sh" <<'PY'
import json, os, sys
from pathlib import Path

mode, target_s, tmpl_s, run_sh = sys.argv[1:5]
target = Path(target_s)
marker = "/orderfield/hooks/run.sh"
old_raw = None
old_data = None
data = {}
if target.exists():
    try:
        old_raw = target.read_text(encoding="utf-8")
        loaded = json.loads(old_raw)
        if not isinstance(loaded, dict):
            print(f"warn: skip {target} (not a JSON object)", file=sys.stderr)
            sys.exit(0)
        old_data = json.loads(old_raw)
        data = loaded
    except (OSError, ValueError) as exc:
        print(f"warn: skip {target} ({exc})", file=sys.stderr)
        sys.exit(0)
elif mode == "remove":
    sys.exit(0)

def is_ours(entry):
    if not isinstance(entry, dict):
        return False
    cmd = entry.get("command")
    if isinstance(cmd, str) and marker in cmd:
        return True
    nested = entry.get("hooks")
    return isinstance(nested, list) and bool(nested) and all(is_ours(x) for x in nested)

hooks = data.get("hooks")
if hooks is None:
    hooks = {}
elif not isinstance(hooks, dict):
    print(f"warn: skip {target} (hooks is not a JSON object)", file=sys.stderr)
    sys.exit(0)

cleaned = {}
for ev, entries in hooks.items():
    if isinstance(entries, list):
        kept = [e for e in entries if not is_ours(e)]
        if kept:
            cleaned[ev] = kept
    else:
        cleaned[ev] = entries

if mode == "remove":
    data["hooks"] = cleaned
    if not cleaned and set(data.keys()) <= {"hooks", "version"}:
        target.unlink()
        print(f"removed {target}")
        sys.exit(0)
    if old_data == data:
        sys.exit(0)
    tmp = target.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    print(f"stripped hooks from {target}")
    sys.exit(0)

tmpl_text = Path(tmpl_s).read_text(encoding="utf-8").replace("${HOME}/.agents/skills/orderfield/hooks/run.sh", run_sh)
tmpl = json.loads(tmpl_text)
if "version" in tmpl and "version" not in data:
    data["version"] = tmpl["version"]
for ev, entries in tmpl.get("hooks", {}).items():
    if ev in cleaned and not isinstance(cleaned[ev], list):
        print(f"warn: skip {target} ({ev} is not a list)", file=sys.stderr)
        sys.exit(0)
    cleaned.setdefault(ev, []).extend(entries)
data["hooks"] = cleaned
if old_data == data:
    sys.exit(0)
target.parent.mkdir(parents=True, exist_ok=True)
tmp = target.with_suffix(f".{os.getpid()}.tmp")
tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
os.replace(tmp, target)
print(f"hooks {target}")
PY
}

copied=0
removed=0

install_generic() {
  copy_one "$base/.agents/skills/$NAME"
  copied=$((copied + 1))
}

uninstall_generic() {
  if remove_one "$base/.agents/skills/$NAME"; then
    removed=$((removed + 1))
  fi
}

harness_present() {
  local h="$1"
  [[ -d "$base/.$h" ]] && return 0
  case "$h" in
    claude) command -v claude >/dev/null 2>&1 ;;
    codex) command -v codex >/dev/null 2>&1 ;;
    cursor) command -v cursor >/dev/null 2>&1 || command -v agent >/dev/null 2>&1 || command -v cursor-agent >/dev/null 2>&1 ;;
    opencode) command -v opencode >/dev/null 2>&1 ;;
    grok) command -v grok >/dev/null 2>&1 || command -v grok-cli >/dev/null 2>&1 ;;
    orca) command -v orca >/dev/null 2>&1 ;;
    qwen) command -v qwen >/dev/null 2>&1 ;;
    fx) command -v fx >/dev/null 2>&1 ;;
    *) return 1 ;;
  esac
}

agy_dests() {
  # Global antigravity-cli + Shared ~/.gemini/skills. config is optional legacy.
  printf '%s\n' \
    "$base/.gemini/antigravity-cli/skills/$NAME" \
    "$base/.gemini/skills/$NAME" \
    "$base/.gemini/config/skills/$NAME"
}

# Iterate dests in this shell so copied/removed persist. Command
# substitution into a here-doc, not process substitution.
install_agy_dests() {
  local dest parent agy_bin=0
  if [[ "$MODE" == "global" ]] && command -v agy >/dev/null 2>&1; then
    agy_bin=1
  fi
  while IFS= read -r dest; do
    [[ -n "$dest" ]] || continue
    parent="$(dirname "$(dirname "$dest")")"
    # config/skills is optional legacy: only when that home already exists.
    if [[ "$dest" == *".gemini/config/skills/"* ]]; then
      if [[ -d "$parent" ]]; then
        install_one "$dest"
        copied=$((copied + 1))
      fi
      continue
    fi
    if [[ "$agy_bin" -eq 1 || -d "$parent" ]]; then
      install_one "$dest"
      copied=$((copied + 1))
    fi
  done <<EOF
$(agy_dests)
EOF
}

uninstall_agy_dests() {
  local dest
  while IFS= read -r dest; do
    [[ -n "$dest" ]] || continue
    if remove_one "$dest"; then
      removed=$((removed + 1))
    fi
  done <<EOF
$(agy_dests)
EOF
}

if [[ "$UNINSTALL" -eq 1 ]]; then
  uninstall_generic
  for root in "${LEGACY_ROOTS[@]}"; do
    if [[ "$root" == ".claude/skills" && -L "$base/.claude/skills" ]]; then
      resolved="$(cd "$base/.claude/skills" && pwd -P)"
      if [[ -d "$base/.agents/skills" && "$resolved" == "$(cd "$base/.agents/skills" && pwd -P)" ]]; then
        continue
      fi
    fi
    if remove_one "$base/$root/$NAME"; then
      removed=$((removed + 1))
    fi
  done
  uninstall_of_path
  sync_hooks_json remove "$base/.codex/hooks.json" "" ""
  sync_hooks_json remove "$base/.cursor/hooks.json" "" ""
  if [[ -f "$base/.codex/AGENTS.md" ]]; then
    strip_block "$base/.codex/AGENTS.md"
    echo "stripped Codex pointer"
  fi
  echo "removed from $removed location(s)"
  exit 0
fi

# Canonical copy first. Other harnesses read ~/.agents/skills.
install_generic
copied=1

move_owned() {
  local dest="$1" name="$2" stamp trash
  if [[ -L "$dest" ]]; then
    owned_link=0
    target="$(readlink "$dest" || true)"
    [[ "$target" == *".agents/skills/${name}" ]] && owned_link=1
    [[ "$owned_link" -eq 1 ]] || return 0
  elif [[ -d "$dest" ]]; then
    owned_skill "$dest" "$name" || return 0
  else
    return 0
  fi
  stamp="$(date +%Y%m%d-%H%M%S)"
  trash="$base/.agents/.skill-trash/$stamp/${dest#"$base"/}"
  mkdir -p "$(dirname "$trash")"
  mv "$dest" "$trash"
  echo "moved $dest -> $trash"
}

cleanup_legacy_bash() {
  local name root dest
  for name in "$NAME" of; do
    for root in "${LEGACY_ROOTS[@]}"; do
      dest="$base/$root/$name"
      [[ -e "$dest" || -L "$dest" ]] || continue
      if [[ "$root" == ".claude/skills" && -L "$dest" ]]; then
        continue
      fi
      move_owned "$dest" "$name"
    done
  done
}

claude_adapter_bash() {
  local name dest target
  [[ "$GENERIC_ONLY" -eq 1 ]] && return 0
  if [[ -L "$base/.claude/skills" ]]; then
    local resolved
    resolved="$(cd "$base/.claude/skills" && pwd -P)"
    if [[ "$resolved" == "$(cd "$base/.agents/skills" && pwd -P)" ]]; then
      echo "skip Claude adapter: .claude/skills resolves to .agents/skills"
      return 0
    fi
  fi
  if [[ ! -d "$base/.claude" && ! -d "$base/.claude/skills" ]] && ! command -v claude >/dev/null 2>&1; then
    return 0
  fi
  mkdir -p "$base/.claude/skills"
  for name in "$NAME" of; do
    dest="$base/.claude/skills/$name"
    target="../../.agents/skills/$name"
    if [[ -L "$dest" && "$(readlink "$dest")" == "$target" ]]; then
      continue
    fi
    if [[ -e "$dest" || -L "$dest" ]]; then
      if [[ -L "$dest" ]]; then
        rm -f "$dest"
      elif owned_skill "$dest" "$name"; then
        move_owned "$dest" "$name"
      else
        echo "left foreign $dest"
        continue
      fi
    fi
    ln -s "$target" "$dest"
    echo "adapter $dest -> $target"
  done
}

cleanup_legacy_bash
claude_adapter_bash

if [[ "$MODE" == "global" && -d "$base/.codex" ]]; then
  write_codex_pointer "$base/.codex/AGENTS.md"
  sync_hooks_json install "$base/.codex/hooks.json" "$SRC/hooks/codex-hooks.json" "$base/.agents/skills/$NAME/hooks/run.sh"
fi
if [[ "$MODE" == "global" && -d "$base/.cursor" ]]; then
  sync_hooks_json install "$base/.cursor/hooks.json" "$SRC/hooks/cursor-hooks.json" "$base/.agents/skills/$NAME/hooks/run.sh"
fi

chmod +x "$SRC/scripts/of.py" || true
install_of_path
echo "copied to $copied skill dir(s)"
echo "generic: $base/.agents/skills/$NAME"
echo "check: of --version  # or: python3 $(of_installed_kernel) --version"
