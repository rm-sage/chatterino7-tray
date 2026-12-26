#!/usr/bin/env bash
# Checks that prepare.sh applies every patch, or fails. Clones upstream twice.
#
# Usage: scripts/test_prepare.sh [upstream tag]
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
tag=${1:-v2.5.6}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# A copy, so that a patch can be added without touching the real ones
cp -r "$root/scripts" "$root/patches" "$tmp/"
patches=("$tmp"/patches/*)
n=${#patches[@]}
failed=0

# check <name> <expected exit code> <expected output, may be empty>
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
exit $failed
