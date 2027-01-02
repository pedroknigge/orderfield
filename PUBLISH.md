# Publish

Each step needs the one before it. The owner says yes before the push, the tag and the release.

## Order of the work

1. Open a draft pull request with the first commit. CI then runs each push on Linux, macOS and Windows, before a person or an agent reviews it.
2. When CI is green and the work is complete, do one review round. Repair its findings, each with a test.
3. Do not start a second round to get to zero findings. For 2.0.0, nine rounds found 62 defects, and the first run of CI found two that no round saw.

## Before the merge

```bash
git status --short
git diff --check
python3 scripts/set_version.py X.Y.Z     # after the section in CHANGELOG.md
python3 scripts/run_tests.py
bash scripts/validate-skill.sh
npx --yes skills add . --list --full-depth
```

If the engine changed, search longer than CI does: `python3 -m tests.test_direct_random 1000 200` runs 200 other random sequences, in 10 to 20 minutes.

All commands must exit 0. The last one must list `orderfield` and `of`. Files of the user in the worktree stay out of the commit.

Run the classic installer and CLI from an isolated root:

```bash
install_root="$(mktemp -d)"
bash install.sh --root "$install_root"
test -f "$install_root/.agents/skills/orderfield/SKILL.md"
test -f "$install_root/.agents/skills/of/SKILL.md"
"$install_root/.local/bin/of" --version
```

## Tag and GitHub release

Merge the release commit through protected `main`. Then tag that exact commit.

```bash
release_version="$(tr -d '[:space:]' < VERSION)"
release_tag="v${release_version}"
git fetch origin main --tags
test "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)"
git tag -a "$release_tag" -m "Orderfield $release_version"
git push origin "$release_tag"
gh release create "$release_tag" --verify-tag --title "Orderfield $release_version" --notes-from-tag
```

Pushing a `v*.*.*` tag triggers `.github/workflows/release.yml` (`release-assets`). That workflow builds the tarball and `SHA256SUMS`, runs `scripts/check_release_assets.py`, and uploads all five release assets automatically. You can also run it via `workflow_dispatch` with `tag`.

The commands below are the manual local fallback. Publish the installer, the archive and their SHA-256 sums.

```bash
asset_dir="$(mktemp -d)"
git archive --format=tar --prefix="orderfield-${release_version}/" "$release_tag" \
  | gzip -n > "${asset_dir}/orderfield-${release_version}.tar.gz"
cp install.sh install.py install.ps1 "${asset_dir}/"
(
  cd "$asset_dir"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum install.sh install.py install.ps1 "orderfield-${release_version}.tar.gz" > SHA256SUMS
  else
    shasum -a 256 install.sh install.py install.ps1 "orderfield-${release_version}.tar.gz" > SHA256SUMS
  fi
)
python3 scripts/check_release_assets.py --assets "$asset_dir" --version "$release_version"
gh release upload "$release_tag" \
  "${asset_dir}/install.sh" \
  "${asset_dir}/install.py" \
  "${asset_dir}/install.ps1" \
  "${asset_dir}/orderfield-${release_version}.tar.gz" \
  "${asset_dir}/SHA256SUMS"
```

Verify the remote tag target, published release, and checksum assets before calling the release complete:

```bash
git fetch origin main --tags
test "$(git rev-list -n 1 "$release_tag")" = "$(git rev-parse origin/main)"
test "$(gh release view "$release_tag" --json tagName --jq .tagName)" = "$release_tag"
test -n "$(gh release view "$release_tag" --json publishedAt --jq .publishedAt)"
gh release view "$release_tag" --json url,tagName,isDraft,isPrerelease,publishedAt
test "$(gh release view "$release_tag" --json assets --jq '[.assets[].name] | sort | join(" ")')" = "SHA256SUMS install.ps1 install.py install.sh orderfield-${release_version}.tar.gz"
```

`scripts/check_release_assets.py` is that assertion as a command. `validate-skill.sh` runs it, so dropping any of the five names from this page fails the pre-publish gate. `--assets` checks the directory you are about to upload. The `gh release view` line above is the remote half; run it after upload. Call the release complete only after both succeed.

## Install from the release (after the upload)

The release is complete only after this works from a clean directory.

```bash
release_version="$(tr -d '[:space:]' < VERSION)"
release_tag="v${release_version}"
asset_base="https://github.com/pedroknigge/orderfield/releases/download/${release_tag}"
verify_root="$(mktemp -d)"
curl -fsSL "$asset_base/SHA256SUMS" -o "$verify_root/SHA256SUMS"
curl -fsSL "$asset_base/install.sh" -o "$verify_root/install.sh"
curl -fsSL "$asset_base/install.py" -o "$verify_root/install.py"
curl -fsSL "$asset_base/install.ps1" -o "$verify_root/install.ps1"
curl -fsSL "$asset_base/orderfield-${release_version}.tar.gz" \
  -o "$verify_root/orderfield-${release_version}.tar.gz"
python3 - "$verify_root" <<'PY'
import hashlib, pathlib, sys
root = pathlib.Path(sys.argv[1])
wanted = {}
for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#"):
        continue
    digest, name = line.split(None, 1)
    wanted[name.lstrip("*")] = digest.lower()
for path in root.iterdir():
    if path.name == "SHA256SUMS":
        continue
    expected = wanted.get(path.name)
    if expected is None:
        raise SystemExit(f"SHA256SUMS missing {path.name}")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise SystemExit(f"SHA-256 mismatch: {path.name}")
for needed in ("install.sh", "install.py", "install.ps1"):
    if needed not in wanted:
        raise SystemExit(f"SHA256SUMS missing {needed}")
print("SHA-256 ok")
PY
```

Confirm the published source still exposes both skill names and that the verified classic installer reports the release version:

```bash
# only a list; this path has no version pin
npx --yes skills add pedroknigge/orderfield --list --full-depth
remote_root="$(mktemp -d)"
ORDERFIELD_REF="$release_tag" \
ORDERFIELD_VERSION="$release_version" \
ORDERFIELD_ARCHIVE="$verify_root/orderfield-${release_version}.tar.gz" \
ORDERFIELD_SHA256SUMS="$verify_root/SHA256SUMS" \
bash "$verify_root/install.sh" --root "$remote_root"
grep -q "version: \"$release_version\"" "$remote_root/.agents/skills/orderfield/SKILL.md"
grep -q "version: \"$release_version\"" "$remote_root/.agents/skills/of/SKILL.md"
"$remote_root/.local/bin/of" --version
```

## Public install

Agents get this prompt first. The README and the site show it as its own copy block:

```
Install Orderfield globally.
On macOS or Linux, run:
curl -fsSL https://github.com/pedroknigge/orderfield/releases/latest/download/install.sh | bash -s -- --global --from-release
On Windows, run:
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://github.com/pedroknigge/orderfield/releases/latest/download/install.ps1 | iex"
Then run of --version and report the version.
If the shell cannot find of on macOS or Linux, put ~/.local/bin on PATH and run of --version again.
If the shell cannot find of on Windows, put %USERPROFILE%\.local\bin on PATH and run of --version again.
```

People who install by hand use one line. It uses `releases/latest/download`, so a new release does not need a docs bump of the URL.

macOS and Linux:

```bash
curl -fsSL https://github.com/pedroknigge/orderfield/releases/latest/download/install.sh | bash -s -- --global --from-release
```

Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://github.com/pedroknigge/orderfield/releases/latest/download/install.ps1 | iex"
```

`install.sh --from-release` and `install.py --from-release` download the tag-pinned archive of the baked-in version and check that archive against `SHA256SUMS`. A separate check of `install.sh` against the same `SHA256SUMS` file adds no extra protection: both files come from the same origin. The README and the site keep that manual check as an optional path.

The default install writes `~/.agents/skills/orderfield` and `~/.agents/skills/of`. Claude Code gets adapter symlinks. `install.sh doctor` lists leftover copies. `install.sh doctor --fix` moves owned leftovers to `~/.agents/.skill-trash/`.

The publisher still verifies the uploaded assets with the commands in **Install from the release** above.

## Optional Vercel check

GitHub Pages stays the host. If Pedro connects a Vercel project, Vercel can run the same site check as its `buildCommand`: `python3 -m unittest tests.test_site`. Set the output directory to `site`. Do not switch hosting, and do not remove GitHub Actions.

## Limits of the install path

- `npx skills add pedroknigge/orderfield` has no version argument. The path with a pin is `install.sh` on macOS and Linux, and `install.ps1` on Windows.
- The releases have SHA-256 sums and no signature.
