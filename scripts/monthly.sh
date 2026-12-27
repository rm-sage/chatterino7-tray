#!/usr/bin/env bash
# Runs all tests of update.yml and userscript.yml, although nothing changed here,
# and leaves an issue if something fails twice in a row.
#
# Usage: GH_REPO=<owner/name> REF=<branch> RUN_URL=<url> scripts/monthly.sh
#
# What's already released isn't published again. The issue has its own label:
# update.yml closes the ones labeled update-failed as soon as a daily run has
# nothing to do.
set -euo pipefail

label=monthly-test-failed
pause=${PAUSE:-60}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# try <workflow> <jobs that have to succeed, one per line> [input=value]
# Prints what went wrong, nothing if all is well
try() {
    local id status='' lost=0 job result
    # Older versions of the API don't tell which run was started
    id=$(gh api -X POST "repos/$GH_REPO/actions/workflows/$1/dispatches" \
        -H "X-GitHub-Api-Version: 2026-03-10" \
        -f ref="$REF" ${3:+-F "inputs[${3%%=*}]=${3#*=}"} --jq .workflow_run_id) || id=
    if ! [[ $id =~ ^[0-9]+$ ]]; then
        echo "- $1 couldn't be started"
        return
    fi
    echo "$1: run $id" >&2
    until [ "$status" = completed ]; do
        sleep "$pause"
        # GitHub sometimes doesn't answer
        if status=$(gh api "repos/$GH_REPO/actions/runs/$id" --jq .status); then
            lost=0
        elif [ $((lost += 1)) -ge 15 ]; then
            echo "- $1: no answer about run $id"
            return
        fi
    done
    gh api "repos/$GH_REPO/actions/runs/$id/jobs?per_page=100" \
        --jq '.jobs[] | "\(.name)=\(.conclusion)"' > "$work/jobs" || {
        echo "- $1: no answer about the jobs of run $id"
        return
    }
    # Not the run's own result: that's a success even if "live" failed
    while read -r job; do
        result=$(sed -n "s/^$job=//p" "$work/jobs")
        [ "$result" = success ] ||
            echo "- $1, $job: ${result:-missing}, https://github.com/$GH_REPO/actions/runs/$id"
    done <<< "$2"
}

# check <the same as try>
# Twice, because a runner or Twitch can have a bad moment
check() {
    local problems
    problems=$(try "$@")
    if [ -n "$problems" ]; then
        printf 'First try:\n%s\n' "$problems" >&2
        sleep $((pause * 5))
        problems=$(try "$@")
    fi
    [ -z "$problems" ] || echo "$problems"
}

# retry <command>: after hours of tests, one bad moment mustn't lose the result
retry() {
    local attempt
    for attempt in 1 2 3 4 5; do
        "$@" && return
        echo "Try $attempt failed: ${*:1:3}" >&2
        sleep "$pause"
    done
    return 1
}

userscript_jobs="test (firefox)
test (edge)
test-release
live (firefox)
live (edge)"
# Without it, a fixed script that browsers never got would count as fixed. On
# other branches it's skipped.
[ "$REF" != tray ] || userscript_jobs+=$'\nrelease'

check userscript.yml "$userscript_jobs" > "$work/problems"
check update.yml $'prepare\nbuild\nunit-tests' force=true >> "$work/problems"
cat "$work/problems"

# If this fails, the label is most likely there from an earlier month
retry gh label create "$label" --color d73a4a --force || true
issues=$(retry gh issue list --label "$label" --state open --json number --jq '.[].number')
if [ -s "$work/problems" ]; then
    {
        echo "Twice in a row:"
        echo
        cat "$work/problems"
        printf '\nStarted by %s\n\nSee FIXING.md.\n' "$RUN_URL"
    } > "$work/body"
    if [ -n "$issues" ]; then
        retry gh issue comment "${issues%%$'\n'*}" --body-file "$work/body"
    else
        retry gh issue create --label "$label" --title "The monthly test failed" \
            --body-file "$work/body"
    fi
else
    echo "All is well"
    for issue in $issues; do
        retry gh issue close "$issue" --comment "Fixed: $RUN_URL"
    done
fi
