#!/usr/bin/env bash
# Puts the committed userscript on the branch userscript-release, from where
# browsers update it. Only ever adds a commit to that branch.
#
# Usage: userscript/release.sh [--dry-run]
#
# Does nothing if this script is already there. Fails if it changed, but its
# @version isn't higher, because browsers wouldn't update it then.
set -euo pipefail
cd "$(dirname "$0")/.."

branch=userscript-release
file=chatterino-twitch.user.js
repository=${GITHUB_REPOSITORY:-rm-sage/chatterino7-tray}
url=https://raw.githubusercontent.com/$repository/$branch/$file

fail() {
    echo "::error::$1"
    exit 1
}

# version <commit> <path>
version() {
    local value
    value=$(git show "$1:$2" | sed -n 's/^\/\/ @version  *//p')
    # Always three numbers, so that sort -V compares them like a browser does
    [[ $value =~ ^(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}$ ]] ||
        fail "@version has to be like 1.2.3, not '$value'" >&2
    echo "$value"
}

blob=$(git rev-parse "HEAD:userscript/$file")
new=$(version HEAD "userscript/$file")
for key in downloadURL updateURL; do
    [ "$(git show "$blob" | sed -n "s/^\/\/ @$key  *//p")" = "$url" ] ||
        fail "@$key isn't $url"
done

status=0
git ls-remote --exit-code origin "refs/heads/$branch" > /dev/null || status=$?
parent=
if [ "$status" = 0 ]; then
    git fetch --quiet --depth=1 origin "refs/heads/$branch"
    parent=$(git rev-parse FETCH_HEAD)
    if [ "$(git rev-parse "$parent:$file")" = "$blob" ]; then
        echo "Version $new is already released"
        exit 0
    fi
    old=$(version "$parent" "$file")
    if [ "$new" = "$old" ] ||
        [ "$(printf '%s\n' "$old" "$new" | sort -V | tail -n1)" != "$new" ]; then
        fail "The userscript changed, so its @version has to be higher than $old, not $new"
    fi
    echo "Releasing $new after $old"
elif [ "$status" = 2 ]; then
    echo "Releasing $new, the first one"
else
    fail "Couldn't look for the branch $branch"
fi

tree=$(printf '100644 blob %s\t%s\n' "$blob" "$file" | git mktree)
commit=$(git -c user.name="github-actions[bot]" \
    -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit-tree "$tree" ${parent:+-p "$parent"} \
    -m "Release $new" -m "From $(git rev-parse HEAD)")
# Refused if something else was pushed since the look at the branch
git push "$@" origin "$commit:refs/heads/$branch"
