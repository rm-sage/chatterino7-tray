#!/usr/bin/env bash
# Finds the newest stable Chatterino7 release and applies our patches to it.
#
# Usage: scripts/prepare.sh <work directory> [upstream tag]
#
# Results are written as key=value lines to $GITHUB_OUTPUT (or stdout):
#   upstream_tag, release_tag, version, needs_build, qt_version, conan_version
# The re-generated patches end up in <work directory>/patches, with the tag
# they're made for in the file "base".
set -euo pipefail

UPSTREAM=SevenTV/chatterino7
root=$(cd "$(dirname "$0")/.." && pwd)
work=$1
tag=${2:-}
out=${GITHUB_OUTPUT:-/dev/stdout}

if [ -z "$tag" ]; then
    # Some upstream betas aren't marked as pre-releases, so check the name too.
    tag=$(gh api "repos/$UPSTREAM/releases?per_page=50" --jq '
        [.[] | select((.prerelease or .draft) | not)
             | select(.tag_name | test("^v[0-9]+\\.[0-9]+\\.[0-9]+$"))]
        | sort_by(.published_at) | last | .tag_name // ""')
fi
if ! [[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "::error::No usable upstream release found (got '$tag')"
    exit 1
fi
echo "Upstream release: $tag"
echo "upstream_tag=$tag" >> "$out"

mkdir -p "$work"
src=$work/source
# The whole history is needed to merge a patch if it doesn't apply directly.
git clone --quiet --filter=blob:none "https://github.com/$UPSTREAM.git" "$src"
git -C "$src" -c advice.detachedHead=false checkout --quiet "$tag"
git -C "$src" config user.name "${GIT_USER_NAME:-chatterino7-tray}"
git -C "$src" config user.email "${GIT_USER_EMAIL:-actions@users.noreply.github.com}"

# Where a patch builds on an earlier one in the same file, merging it needs that
# file as the earlier patch left it on the old release. Applying the patches to
# that release first creates it.
base=$(cat "$root/patches/base")
if [ "$base" != "$tag" ]; then
    git -C "$src" -c advice.detachedHead=false checkout --quiet "$base"
    if ! git -C "$src" am --3way "$root"/patches/*.patch; then
        echo "::error::The patches don't apply to $base, which patches/base says they're made for"
        exit 1
    fi
    git -C "$src" -c advice.detachedHead=false checkout --quiet "$tag"
fi

if ! git -C "$src" am --3way "$root"/patches/*.patch; then
    echo "::error::The patches conflict with $tag"
    git -C "$src" diff --name-only --diff-filter=U
    exit 1
fi
# git am --3way skips a patch whose changes are already there, and succeeds
patches=("$root"/patches/*.patch)
commits=$(git -C "$src" rev-list --count "$tag..HEAD")
if [ "$commits" != "${#patches[@]}" ]; then
    echo "::error::expected ${#patches[@]} commits, got $commits"
    exit 1
fi

mkdir -p "$work/patches"
git -C "$src" format-patch --quiet --zero-commit -N --no-signature --full-index \
    -o "$(cd "$work/patches" && pwd)" "$tag..HEAD"
echo "$tag" > "$work/patches/base"

revision=$(sed -n 's/^#define CHATTERINO_TRAY_REVISION "\([0-9]*\)"$/\1/p' \
    "$src/src/common/TrayFork.hpp")
# Upstream's version is what the application compares, not the tag.
app=$(sed -n 's/.*CHATTERINO_VERSION = QStringLiteral("\([0-9.]*\)").*/\1/p' \
    "$src/src/common/Version.hpp")
# Build with the same Qt and Conan versions as upstream.
qt=$(grep -A1 -- '- os: windows-latest' "$src/.github/workflows/build.yml" |
    sed -n 's/.*qt-version: *"\{0,1\}\([0-9.]*\).*/\1/p' | head -n1 || true)
conan=$(sed -n 's/^ *CONAN_VERSION: *"\{0,1\}\([0-9.]*\).*/\1/p' \
    "$src/.github/workflows/build.yml" | head -n1)
for name in revision app qt conan; do
    if [ -z "${!name}" ]; then
        echo "::error::Couldn't determine '$name' from the $tag source"
        exit 1
    fi
done

release_tag="$tag-tray.$revision"
needs_build=true
if [ -n "${GITHUB_REPOSITORY:-}" ] &&
    gh release view "$release_tag" -R "$GITHUB_REPOSITORY" > /dev/null 2>&1; then
    needs_build=false
fi
{
    echo "release_tag=$release_tag"
    echo "version=$app+tray.$revision"
    echo "needs_build=$needs_build"
    echo "qt_version=$qt"
    echo "conan_version=$conan"
} >> "$out"
echo "$release_tag: needs_build=$needs_build (Qt $qt, Conan $conan)"
