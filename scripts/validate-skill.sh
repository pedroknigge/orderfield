#!/usr/bin/env bash
# Structure + version sync for the orderfield skill package.
set -euo pipefail

ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILL_FILE="$ROOT/SKILL.md"
ALIAS_FILE="$ROOT/of/SKILL.md"
NAME="orderfield"
MAX_DESC=1024

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "OK $*"; }

[[ -f "$SKILL_FILE" ]] || fail "SKILL.md missing"
[[ -f "$ALIAS_FILE" ]] || fail "of/SKILL.md missing"
[[ -f "$ROOT/scripts/of.py" ]] || fail "scripts/of.py missing"
[[ -f "$ROOT/scripts/of_adapters.py" ]] || fail "scripts/of_adapters.py missing"
[[ -f "$ROOT/CHILD.md" ]] || fail "CHILD.md missing"
[[ -f "$ROOT/VERSION" ]] || fail "VERSION missing"

head -1 "$SKILL_FILE" | grep -q '^---' || fail "SKILL.md missing frontmatter"

FM=$(awk 'BEGIN{n=0} /^---$/{n++; next} n==1{print} n==2{exit}' "$SKILL_FILE")
echo "$FM" | grep -q '^name:' || fail "missing name:"
echo "$FM" | grep -q '^description:' || fail "missing description:"

NAME_VAL=$(echo "$FM" | awk -F': *' '/^name:/{print $2; exit}' | tr -d '"' | tr -d "'")
[[ "$NAME_VAL" == "$NAME" ]] || fail "name '$NAME_VAL' != $NAME"
ok "name $NAME"

VER_FILE=$(tr -d '[:space:]' < "$ROOT/VERSION")
VER_SKILL=$(echo "$FM" | awk -F'"' '/^[[:space:]]*version:/{print $2; exit}')
[[ -n "$VER_SKILL" ]] || fail "SKILL.md metadata.version empty"
[[ "$VER_FILE" == "$VER_SKILL" ]] || fail "VERSION $VER_FILE != SKILL.md $VER_SKILL"
ok "version $VER_FILE"

VER_ALIAS=$(awk -F'"' '/^[[:space:]]*version:/{print $2; exit}' "$ALIAS_FILE")
[[ "$VER_FILE" == "$VER_ALIAS" ]] || fail "VERSION $VER_FILE != of/SKILL.md $VER_ALIAS"
grep -q '^name: of$' "$ALIAS_FILE" || fail "of/SKILL.md name is not of"
grep -q '^  alias-of: orderfield$' "$ALIAS_FILE" || fail "of/SKILL.md missing alias-of"
ok "alias /of $VER_ALIAS"

# ## Unreleased / ## next above the current line is not a cut.
HEADING=$(grep -E '^## [0-9]+\.[0-9]+\.[0-9]+$' "$ROOT/CHANGELOG.md" | head -1 | awk '{print $2}')
[[ "$HEADING" == "$VER_FILE" ]] || fail "CHANGELOG heading $HEADING != $VER_FILE"
ok "changelog $HEADING"

grep -q "<strong>v${VER_FILE}</strong>" "$ROOT/README.md" || fail "README version text != $VER_FILE"
grep -q "skill-${VER_FILE}-" "$ROOT/README.md" || fail "README badge != $VER_FILE"
grep -q "Version:\*\* \`${VER_FILE}\`" "$ROOT/docs/architecture.md" || fail "architecture version != $VER_FILE"
grep -q "Code rev:\*\* VERSION \`${VER_FILE}\`" "$ROOT/docs/audit/claims-matrix.md" || fail "claims matrix version != $VER_FILE"
grep -q "current in \`${VER_FILE}\`" "$ROOT/docs/features/kernel/README.md" || fail "kernel feature version != $VER_FILE"
grep -q "current in \`${VER_FILE}\`" "$ROOT/docs/features/adapters/README.md" || fail "adapters feature version != $VER_FILE"
[[ -f "$ROOT/docs/roadmap.md" ]] || fail "docs/roadmap.md missing"
[[ -f "$ROOT/docs/roadmap-history.md" ]] || fail "docs/roadmap-history.md missing"
grep -q "docs/roadmap.md" "$ROOT/AGENTS.md" || fail "AGENTS.md missing canonical roadmap link"
grep -q "Qwen Code" "$ROOT/docs/roadmap.md" "$ROOT/docs/roadmap-history.md" \
  || fail "roadmap missing Qwen Code support"
grep -q 'scale_up' "$ROOT/docs/roadmap.md" "$ROOT/docs/roadmap-history.md" \
  || fail "roadmap missing scale_up/accounting decision"
ok "README + current docs $VER_FILE"

desc_len() {
  local file="$1"
  local fm desc flat
  fm=$(awk 'BEGIN{n=0} /^---$/{n++; next} n==1{print} n==2{exit}' "$file")
  desc=$(echo "$fm" | awk '
    /^description:/{
      sub(/^description:[[:space:]]*/, "")
      if ($0 == ">" || $0 == "|" || $0 == ">-" || $0 == "|-") { grab=1; next }
      print $0
      grab=1
      next
    }
    grab && /^[a-zA-Z0-9_-]+:/ { exit }
    grab { print }
  ')
  flat=$(echo "$desc" | tr '\n' ' ' | sed 's/  */ /g' | sed 's/^ *//;s/ *$//')
  echo "${#flat}"
}

DESC_LEN=$(desc_len "$SKILL_FILE")
[[ "$DESC_LEN" -gt 0 ]] || fail "description empty"
[[ "$DESC_LEN" -le "$MAX_DESC" ]] || fail "description length $DESC_LEN > $MAX_DESC"
ok "description length $DESC_LEN"

ALIAS_DESC_LEN=$(desc_len "$ALIAS_FILE")
[[ "$ALIAS_DESC_LEN" -gt 0 ]] || fail "of/SKILL.md description empty"
[[ "$ALIAS_DESC_LEN" -le "$MAX_DESC" ]] || fail "of/SKILL.md description length $ALIAS_DESC_LEN > $MAX_DESC"
ok "alias description length $ALIAS_DESC_LEN"

for f in \
  "$ROOT/assets/fixtures/residual.threshold.json" \
  "$ROOT/assets/fixtures/residual.done.json" \
  "$ROOT/evals/expected/field-residual.json" \
  "$ROOT/evals/expected/done-not-phase.json" \
  "$ROOT/tests/test_kernel.py" \
  "$ROOT/schemas/order.schema.json" \
  "$ROOT/schemas/state.schema.json"
do
  [[ -f "$f" ]] || fail "missing $f"
done
ok "fixtures + tests present"

python3 "$ROOT/docs/audit/check-claims.py" "$ROOT" || fail "claims honesty gate"
ok "claims honesty"

python3 "$ROOT/scripts/check_writing.py" || fail "writing standard"
ok "writing standard"

python3 "$ROOT/scripts/skill_surface.py" "$ROOT" || fail "skill surface core+appendix"
ok "skill surface"

python3 "$ROOT/scripts/living_map.py" "$ROOT" || fail "living map checklist verbs"
ok "living map"

python3 "$ROOT/scripts/check_packaging_bump.py" "$ROOT" || fail "packaging bump discipline"
ok "packaging bump"

python3 "$ROOT/scripts/check_release_assets.py" || fail "release asset assertion"
ok "release assets"

python3 "$ROOT/scripts/check_agent_lessons.py" "$ROOT" || fail "agent lessons"
ok "agent lessons"

echo "OK validate-skill"
