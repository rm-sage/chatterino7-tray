#!/usr/bin/env bash
# Checks release.sh with a repository in a temporary directory.
#
# Usage: userscript/test_release.sh
set -euo pipefail

root=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
file=chatterino-twitch.user.js
failed=0
unset GITHUB_REPOSITORY

git init --quiet --bare "$tmp/origin"
git init --quiet "$tmp/work"
cd "$tmp/work"
git config core.autocrlf false
git config user.name test
git config user.email test@example.invalid
git remote add origin "$tmp/origin"
mkdir userscript
cp "$root/release.sh" "$root/$file" userscript/

# change <sed expression>: commits a changed userscript
change() {
    sed -i "$1" "userscript/$file"
    git add .
    git commit --quiet --allow-empty -m "$1"
}
set_version() {
    change "s/^\(\/\/ @version  *\).*/\1$1/"
}
released() {
    git -C "$tmp/origin" rev-parse --quiet --verify userscript-release || true
}

# check <name> <expected exit code> <expected output> <released: yes or no>
#     [options for release.sh]
check() {
    local before after status=0 problem=
    before=$(released)
    bash userscript/release.sh "${@:5}" > "$tmp/log" 2>&1 || status=$?
    after=$(released)
    [ "$status" = "$2" ] || problem+=" exit $status, expected $2."
    grep -qF -- "$3" "$tmp/log" || problem+=" No '$3'."
    if [ "$4" = no ]; then
        [ "$after" = "$before" ] || problem+=" The branch changed."
    else
        # One more commit, with nothing but the userscript
        [ "$(git -C "$tmp/origin" rev-parse --quiet --verify "$after^" || true)" = "$before" ] ||
            problem+=" Not one commit more."
        [ "$(git -C "$tmp/origin" ls-tree -r "$after")" = \
            "$(printf '100644 blob %s\t%s' "$(git rev-parse "HEAD:userscript/$file")" "$file")" ] ||
            problem+=" Wrong files."
    fi
    if [ -z "$problem" ]; then
        echo "PASS: $1"
    else
        echo "FAIL: $1:$problem"
        sed 's/^/  | /' "$tmp/log"
        failed=1
    fi
}

set_version 1.9.0
check "first release, dry run" 0 "Releasing 1.9.0, the first one" no --dry-run
check "first release" 0 "Releasing 1.9.0, the first one" yes
check "nothing changed" 0 "already released" no
change '$a // changed'
check "changed, same version" 1 "higher than 1.9.0, not 1.9.0" no
set_version 1.10.0
check "1.10.0 after 1.9.0, dry run" 0 "Releasing 1.10.0 after 1.9.0" no --dry-run
check "1.10.0 after 1.9.0" 0 "Releasing 1.10.0 after 1.9.0" yes
set_version 1.9.1
check "1.9.1 after 1.10.0" 1 "higher than 1.10.0, not 1.9.1" no
set_version 1.11
check "not three numbers" 1 "has to be like 1.2.3" no
set_version 1.11.0
for key in downloadURL updateURL; do
    change "s/^\(\/\/ @$key .*\)userscript-release/\1tray/"
    check "wrong @$key" 1 "@$key isn't" no
    change "s/^\(\/\/ @$key .*\)tray\/chat/\1userscript-release\/chat/"
done

# Another run is faster: it pushes after this one looked at the branch, but
# before this one's push. A hook would be too late: git has read the branch
# again by then, so even a push with --force would be refused.
mkdir "$tmp/bin"
cat > "$tmp/bin/git" <<'WRAPPER'
#!/usr/bin/env bash
set -e
if [ "$1" = push ]; then
    cd "$ORIGIN"
    other=$("$GIT" -c user.name=other -c user.email=other@example.invalid \
        commit-tree 'userscript-release^{tree}' -p userscript-release -m other)
    "$GIT" update-ref refs/heads/userscript-release "$other"
    cd "$OLDPWD"
fi
exec "$GIT" "$@"
WRAPPER
chmod +x "$tmp/bin/git"
status=0
GIT=$(command -v git) ORIGIN=$tmp/origin PATH=$tmp/bin:$PATH \
    bash userscript/release.sh > "$tmp/log" 2>&1 || status=$?
if [ "$status" != 0 ] &&
    [ "$(git -C "$tmp/origin" log -1 --format=%s userscript-release)" = other ]; then
    echo "PASS: two at once"
else
    echo "FAIL: two at once: exit $status"
    sed 's/^/  | /' "$tmp/log"
    failed=1
fi
check "after the other one" 0 "Releasing 1.11.0 after 1.10.0" yes

git remote set-url origin "$tmp/missing"
check "server can't be reached" 1 "Couldn't look for the branch" no
exit $failed
