#!/bin/sh
# Fast-path wrapper for Orderfield hooks: zero forks when no field exists.
case "${1:-}" in
  pre|post) ;;
  *) [ -n "${OF_CHILD:-}" ] && exit 0 ;;
esac
case "${0:-}" in
  */*) script_dir=${0%/*} ;;
  *) script_dir=. ;;
esac
dir=${PWD:-}
[ -z "$dir" ] && dir=$(pwd 2>/dev/null || true)
while :; do
  case "$dir" in
    ?*/) dir=${dir%/} ;;
    *) break ;;
  esac
done
found=0
while [ -n "$dir" ]; do
  if [ -d "$dir/.orderfield" ] || [ -d "$dir/.orderfield.new" ]; then
    found=1
    break
  fi
  [ -e "$dir/.git" ] && break
  parent=${dir%/*}
  [ "$parent" = "$dir" ] && break
  if [ -z "$parent" ]; then
    if [ -d "/.orderfield" ] || [ -d "/.orderfield.new" ]; then
      found=1
    fi
    break
  fi
  dir=$parent
done
[ "$found" -eq 1 ] || exit 0
case "$script_dir" in
  */*) root=${script_dir%/*} ;;
  .) root=.. ;;
  *) root=. ;;
esac
[ -z "$root" ] && root=/
if command -v python3 >/dev/null 2>&1; then
  exec python3 "$root/scripts/of.py" hook "$@"
fi
if command -v python >/dev/null 2>&1; then
  exec python "$root/scripts/of.py" hook "$@"
fi
exit 0
