#!/usr/bin/env bash
# Coordinator helper: start an issue agent in a worktree, merge its pull request. Wraps herdr and gh.
# Usage: work-issue.sh start [--dry-run] <issue> <branch>
#        work-issue.sh merge [--dry-run] <pr>
set -euo pipefail

NAME=storkakos
EMAIL=37488505+storkakos@users.noreply.github.com
AGENT_TIMEOUT_MS=${AGENT_TIMEOUT_MS:-3600000}
CHECK_POLL_S=${CHECK_POLL_S:-20}
CHECK_MAX_POLLS=${CHECK_MAX_POLLS:-90}
GIT_ID=(-c "user.name=$NAME" -c "user.email=$EMAIL")

die() { echo "error: $*" >&2; exit 1; }
DRY=0
run() { if [ "$DRY" = 1 ]; then printf '+'; printf ' %q' "$@"; echo; else "$@"; fi; }

cmd=${1:-}; [ -n "$cmd" ] || die "usage: $0 start|merge [--dry-run] ..."; shift
if [ "${1:-}" = "--dry-run" ]; then DRY=1; shift; fi

start() {
  local issue=${1:?issue number} branch=${2:?branch name}
  local repo; repo=$(git rev-parse --show-toplevel)
  run git -C "$repo" fetch origin dev
  run herdr worktree create --cwd "$repo" --branch "$branch" --base origin/dev --no-focus --trust-repository
  local prompt="Implement GitHub issue #$issue (gh issue view $issue; read the parent too and GLOSSARY.md). Follow AGENTS.md section 6. Commit with: git -c user.name=$NAME -c user.email=$EMAIL commit. Name #$issue in every commit. Push, open a pull request into dev with 'Closes #$issue', do not merge. Reply with only the PR URL and the pytest summary line."
  if [ "$DRY" = 1 ]; then
    echo "+ herdr agent start (kind claude, Sonnet, effort low) in the new worktree's pane, name issue-$issue"
    echo "+ herdr agent prompt issue-$issue <prompt for #$issue> --wait --timeout $AGENT_TIMEOUT_MS"
    return
  fi
  echo "Worktree created. Start the agent in the worktree's pane (check 'herdr worktree list' and 'herdr pane list')," >&2
  echo "e.g. herdr agent start issue-$issue --kind claude --pane <pane> -- --model sonnet --effort low" >&2
  echo "then: herdr agent prompt issue-$issue \"$prompt\" --wait --timeout $AGENT_TIMEOUT_MS" >&2
}

wait_checks() {
  local pr=$1 i=0 states
  while :; do
    states=$(gh pr checks "$pr" --json state --jq '[.[].state] | join(" ")')
    [ -n "$states" ] || die "pull request #$pr has no checks yet"
    case " $states " in
      *" PENDING "*|*" QUEUED "*|*" IN_PROGRESS "*|*" WAITING "*) ;;
      *) break ;;
    esac
    i=$((i+1)); [ "$i" -le "$CHECK_MAX_POLLS" ] || die "checks still pending after $((i*CHECK_POLL_S))s"
    sleep "$CHECK_POLL_S"
  done
  for s in $states; do [ "$s" = SUCCESS ] || [ "$s" = SKIPPED ] || die "a check reports $s; not merging"; done
  echo "all checks succeeded"
}

merge() {
  local pr=${1:?pull request number}
  if [ "$DRY" = 1 ]; then
    echo "+ poll gh pr checks $pr --json state until none is pending; require all SUCCESS"
  else
    wait_checks "$pr"
  fi
  local branch issue base
  if [ "$DRY" = 1 ]; then branch='<branch>'; issue='<issue>'; else
    branch=$(gh pr view "$pr" --json headRefName --jq .headRefName)
    base=$(gh pr view "$pr" --json baseRefName --jq .baseRefName)
    [ "$base" = dev ] || die "pull request #$pr targets $base, not dev"
    issue=$(gh pr view "$pr" --json closingIssuesReferences,body --jq '(.body | capture("Closes #(?<n>[0-9]+)").n) // empty')
    [ -n "$issue" ] || die "no 'Closes #n' in the pull request body"
  fi
  local before=
  if [ "$DRY" = 0 ]; then
    git fetch -q origin dev
    before=$(git show origin/dev:daytree/__init__.py | grep -oE '[0-9]+\.[0-9]+\.[0-9]+')
  fi
  run gh pr merge "$pr" --merge
  run gh issue close "$issue" --comment "Merged into dev by #$pr."
  if [ "$DRY" = 1 ]; then
    echo "+ git fetch origin dev; if VERSION changed: git ${GIT_ID[*]} tag -a vX.Y.Z -m 'Release X.Y.Z' <merge commit>; git push origin vX.Y.Z"
    echo "+ herdr worktree remove (worktree of $branch); git branch -D $branch"
    echo DONE; return
  fi
  git fetch -q origin dev
  local after merge_sha
  after=$(git show origin/dev:daytree/__init__.py | grep -oE '[0-9]+\.[0-9]+\.[0-9]+')
  merge_sha=$(gh pr view "$pr" --json mergeCommit --jq .mergeCommit.oid)
  if [ "$after" != "$before" ]; then
    git "${GIT_ID[@]}" tag -a "v$after" -m "Release $after" "$merge_sha"
    git push origin "v$after"
    echo "tagged v$after"
  else
    echo "VERSION unchanged ($after): no tag"
  fi
  local wt
  wt=$(git worktree list --porcelain | awk -v b="refs/heads/$branch" '$1=="worktree"{p=$2} $1=="branch"&&$2==b{print p}')
  if [ -n "$wt" ]; then herdr worktree remove --force --trust-repository 2>/dev/null || git worktree remove "$wt"; fi
  git branch -D "$branch" 2>/dev/null || true
  echo DONE
}

case $cmd in
  start) start "$@" ;;
  merge) merge "$@" ;;
  *) die "unknown subcommand $cmd" ;;
esac
