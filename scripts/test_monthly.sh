#!/usr/bin/env bash
# Checks monthly.sh with a stand-in for gh.
#
# Usage: scripts/test_monthly.sh
set -euo pipefail

root=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
failed=0
mkdir "$tmp/bin"

# Run 1 is the first one that's started, and so on. The files in $STATE say what
# happens: jobs-<n> its jobs, no-start-<n> that it can't be started, no-id that
# GitHub doesn't tell the numbers of the runs, lost that
# questions about runs get no answer, no-jobs that only those about jobs don't,
# issue the number of an open issue, down how often the calls for issues fail.
cat > "$tmp/bin/gh" <<'GH'
#!/usr/bin/env bash
set -euo pipefail
echo "$*" >> "$STATE/calls"
if [[ $1 = label || $1 = issue ]]; then
    down=$(cat "$STATE/down" 2> /dev/null || echo 0)
    if [ "$down" -gt 0 ]; then
        echo $((down - 1)) > "$STATE/down"
        exit 1
    fi
    # Any other label would mix these issues up with others
    [[ $2 = comment || $2 = close || " $* " = *" monthly-test-failed "* ]] || exit 1
    [[ $1 = label || -e "$STATE/label" ]] || exit 1
fi
case "$1 $2" in
"label create")
    [[ ! -e "$STATE/label" || " $* " = *" --force "* ]] || exit 1
    touch "$STATE/label"
    ;;
"api -X")
    [[ " $* " = *" -f ref=$REF "* ]] || exit 1
    n=$(($(cat "$STATE/count" 2> /dev/null || echo 0) + 1))
    echo "$n" > "$STATE/count"
    [ ! -e "$STATE/no-start-$n" ] || exit 1
    [[ $4 != */update.yml/* || " $* " = *" -F inputs[force]=true "* ]] || exit 1
    echo "$4" | sed 's/.*workflows\/\(.*\)\/dispatches/\1/' > "$STATE/workflow-$n"
    # Like GitHub, which answers with nothing otherwise
    [[ " $* " != *" X-GitHub-Api-Version: 2026-03-10 "* || -e "$STATE/no-id" ]] || echo "$n"
    ;;
"api repos/"*)
    [ ! -e "$STATE/lost" ] || exit 1
    n=$(sed 's/.*runs\/\([0-9]*\).*/\1/' <<< "$2")
    if [[ $2 = */jobs* && -e "$STATE/no-jobs" ]]; then
        exit 1
    elif [[ $2 != */jobs* ]]; then
        # Isn't finished the first time, and has no answer the second time
        asked=$(($(cat "$STATE/asked-$n" 2> /dev/null || echo 0) + 1))
        echo "$asked" > "$STATE/asked-$n"
        case $asked in
        1) echo in_progress ;;
        2) exit 1 ;;
        *) echo completed ;;
        esac
    elif [ -e "$STATE/jobs-$n" ]; then
        cat "$STATE/jobs-$n"
    else
        cat "$STATE/good-$(cat "$STATE/workflow-$n")"
    fi
    ;;
"issue list")
    [[ " $* " = *" --state open "* ]] || exit 1
    [ ! -e "$STATE/issue" ] || cat "$STATE/issue"
    ;;
"issue create" | "issue comment")
    while [ "$1" != --body-file ]; do shift; done
    cp "$2" "$STATE/body"
    ;;
esac
GH
chmod +x "$tmp/bin/gh"

# start <name>: an empty state in which everything succeeds
start() {
    name=$1
    export STATE=$tmp/state REF=tray
    rm -rf "$STATE"
    mkdir "$STATE"
    printf '%s=success\n' "test (firefox)" "test (edge)" test-release release \
        "live (firefox)" "live (edge)" > "$STATE/good-userscript.yml"
    printf '%s=success\n' prepare build unit-tests > "$STATE/good-update.yml"
    printf '%s=skipped\n' publish report keepalive >> "$STATE/good-update.yml"
}

# bad <run> <workflow> <job> <conclusion>
bad() {
    sed "s/^$3=.*/$3=$4/" "$STATE/good-$2" > "$STATE/jobs-$1"
}

# check <issue command or none> <started runs> [text in the issue]
check() {
    local problem= calls
    PATH=$tmp/bin:$PATH PAUSE=0 GH_REPO=o/r RUN_URL=https://run \
        bash "$root/monthly.sh" > "$tmp/log" 2>&1 || problem+=" It failed."
    calls=$(grep -E "^issue (create|comment|close)" "$STATE/calls" | cut -d' ' -f1-3 || true)
    calls=${calls//$'\n'/, }
    [ "${calls:-none}" = "$1" ] || problem+=" '${calls:-none}' instead of '$1'."
    [ "$(cat "$STATE/count")" = "$2" ] || problem+=" $(cat "$STATE/count") runs, not $2."
    [ -z "${3:-}" ] || grep -qF -- "$3" "$STATE/body" || problem+=" No '$3'."
    if [ -z "$problem" ]; then
        echo "PASS: $name"
    else
        echo "FAIL: $name:$problem"
        sed 's/^/  | /' "$tmp/log"
        failed=1
    fi
}

start "all is well"
check none 2

start "all is well again"
printf '7\n5\n' > "$STATE/issue"
check "issue close 7, issue close 5" 2

start "one bad moment"
bad 1 userscript.yml "live (edge)" failure
check none 3

start "Twitch changed"
bad 1 userscript.yml "live (firefox)" failure
bad 2 userscript.yml "live (firefox)" failure
check "issue create --label" 3 "userscript.yml, live (firefox): failure, https://github.com/o/r/actions/runs/2"

start "still broken"
printf '7\n5\n' > "$STATE/issue"
bad 2 update.yml build failure
bad 3 update.yml build failure
check "issue comment 7" 3 "update.yml, build: failure"

for job in "test (firefox)" "test (edge)" test-release release "live (edge)"; do
    start "userscript.yml, $job"
    echo 7 > "$STATE/issue"
    bad 1 userscript.yml "$job" failure
    bad 2 userscript.yml "$job" failure
    check "issue comment 7" 3 "userscript.yml, $job: failure"
done

for job in prepare unit-tests; do
    start "update.yml, $job"
    bad 2 update.yml "$job" skipped
    bad 3 update.yml "$job" skipped
    check "issue create --label" 3 "update.yml, $job: skipped"
done

start "nothing is released from another branch"
REF=other
sed -i 's/^release=.*/release=skipped/' "$STATE/good-userscript.yml"
check none 2

start "GitHub has a bad moment at the end"
echo 3 > "$STATE/down"
bad 1 userscript.yml "live (edge)" failure
bad 2 userscript.yml "live (edge)" failure
check "issue create --label" 3 "live (edge): failure"

start "the label can't be updated"
touch "$STATE/label"
echo 5 > "$STATE/down"
bad 1 userscript.yml "live (edge)" failure
bad 2 userscript.yml "live (edge)" failure
check "issue create --label" 3 "live (edge): failure"

start "a job is missing"
sed -i '/^live (edge)/d' "$STATE/good-userscript.yml"
check "issue create --label" 3 "live (edge): missing"

start "can't be started"
touch "$STATE/no-start-2" "$STATE/no-start-3"
check "issue create --label" 3 "update.yml couldn't be started"

start "GitHub doesn't tell which run it started"
touch "$STATE/no-id"
check "issue create --label" 4 "update.yml couldn't be started"

start "no answers"
touch "$STATE/lost"
check "issue create --label" 4 "no answer about run"

start "no answers about jobs"
touch "$STATE/no-jobs"
check "issue create --label" 4 "no answer about the jobs of run"

exit $failed
