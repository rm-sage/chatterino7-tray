#!/usr/bin/env bash
# Checks that prepare.sh applies every patch, or fails, and that it can merge
# into a newer release. Clones upstream twice.
#
# Usage: scripts/test_prepare.sh [upstream tag]
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
tag=${1:-v2.5.6}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# A copy, so that a patch can be added without touching the real ones
cp -r "$root/scripts" "$root/patches" "$tmp/"
patches=("$tmp"/patches/*.patch)
n=${#patches[@]}
failed=0

# check <name> <expected exit code> <expected output, may be empty>
# Runs the prepare.sh in $tmp on $tag.
check() {
    local status=0
    env -u GITHUB_OUTPUT -u GITHUB_REPOSITORY \
        bash "$tmp/scripts/prepare.sh" "$tmp/$1" "$tag" >> "$tmp/$1.log" 2>&1 ||
        status=$?
    if [ "$status" = "$2" ] && grep -qF -- "$3" "$tmp/$1.log"; then
        echo "PASS: $1"
    else
        echo "FAIL: $1: exit $status, expected $2 and '$3'"
        sed 's/^/  | /' "$tmp/$1.log"
        failed=1
    fi
}

check unchanged 0 ""
# git am --3way skips a patch that's already applied, and still succeeds
cp "${patches[n - 1]}" "$tmp/patches/9999-copy.patch"
check skipped 1 "expected $((n + 1)) commits, got $n"

# A newer release that changes a line close to what the second patch changes.
# Both patches change the same file, so merging the second one needs the file as
# the first one left it on the old release. A small local upstream stands in.
up=$tmp/upstream
git init --quiet "$up"
git -C "$up" config core.autocrlf false
git -C "$up" config user.name test
git -C "$up" config user.email test@example.invalid
git -C "$up" config uploadpack.allowFilter true
git -C "$up" config uploadpack.allowAnySHA1InWant true
mkdir -p "$up/src/common" "$up/.github/workflows"
seq 20 > "$up/shared.txt"
echo 'CHATTERINO_VERSION = QStringLiteral("9.0.0")' > "$up/src/common/Version.hpp"
printf '%s\n' '- os: windows-latest' '  qt-version: "6.0.0"' 'CONAN_VERSION: 2.0.0' \
    > "$up/.github/workflows/build.yml"
git -C "$up" add .
git -C "$up" commit --quiet -m release
git -C "$up" tag v9.0.0

# The patches are made in a clone: the real upstream has none of their blobs
fork=$tmp/fork
git clone --quiet -c core.autocrlf=false "$up" "$fork"
git -C "$fork" config user.name test
git -C "$fork" config user.email test@example.invalid

# edit <repository> <line number> <new text>
edit() {
    sed "$2s/.*/$3/" "$1/shared.txt" > "$tmp/edited"
    cp "$tmp/edited" "$1/shared.txt"
    git -C "$1" add .
}
echo '#define CHATTERINO_TRAY_REVISION "1"' > "$fork/src/common/TrayFork.hpp"
edit "$fork" 2 first
git -C "$fork" commit --quiet -m first
edit "$fork" 12 second
git -C "$fork" commit --quiet -m second
rm "$tmp"/patches/*
git -C "$fork" format-patch --quiet --zero-commit -N --no-signature --full-index \
    -o ../patches v9.0.0..HEAD
echo v9.0.0 > "$tmp/patches/base"

edit "$up" 10 upstream
git -C "$up" commit --quiet -m "next release"
git -C "$up" tag v9.0.1

# Git Bash needs the Windows form of the path
path=$(cd "$up" && { pwd -W 2> /dev/null || pwd; })
export GIT_CONFIG_COUNT=2
export GIT_CONFIG_KEY_0="url.file:///${path#/}.insteadOf"
export GIT_CONFIG_VALUE_0=https://github.com/SevenTV/chatterino7.git
export GIT_CONFIG_KEY_1=core.autocrlf GIT_CONFIG_VALUE_1=false
tag=v9.0.1
check newer 0 ""
if [ "$(cat "$tmp/newer/patches/base" 2> /dev/null)" != v9.0.1 ]; then
    echo "FAIL: newer: patches/base doesn't name $tag"
    failed=1
fi
exit $failed
