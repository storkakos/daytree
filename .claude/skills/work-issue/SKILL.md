---
name: work-issue
description: Work GitHub issues of this repo end to end in git worktrees with Sonnet agents (herdr + gh): worktree, agent, pull request into dev, checks, merge, close, tag, cleanup. Use when the owner says "work issues #a, #b" or asks to implement, merge or finish an issue. For the coordinating agent only.
---

# work-issue

For the **coordinating agent**. The issue agent itself follows `AGENTS.md` section 6; it does not read this skill.
The rules (one issue per branch, merge into `dev` only when checks pass, `main` and releases only with the owner's
approval) are in `AGENTS.md`; model routing is in `docs/releases.md`. This skill only runs the steps.

Script: `.claude/skills/work-issue/work-issue.sh`. Every subcommand takes `--dry-run` as the first argument after
the subcommand: it prints the commands and runs none. Run it before the first real use in a session.

## Steps for each issue (one after another, never in parallel)

1. `work-issue.sh start <issue> <branch>`: creates the worktree on `<branch>` (for example `feature/19-waste-bins`)
   from `origin/dev` with `herdr worktree create`, starts a Sonnet agent there and prompts it with
   "Implement GitHub issue #<n> ..." using `herdr agent prompt --wait --timeout`. Prints the worktree path.
2. The agent commits, pushes and opens the pull request into `dev` (it does not merge). Read its reply for the URL.
3. `work-issue.sh merge <pr>`: waits until no check is pending (polls `gh pr checks --json state`; `--watch` can
   return early), requires every check to be `SUCCESS`, merge commit into `dev`, closes the issue by hand
   naming the pull request (a pull request into `dev` does not close it), tags the merge commit
   `vx.y.z` only when `daytree/__init__.py` `VERSION` changed against the previous `dev`, pushes the tag, then
   removes the worktree and local branch.
4. Any failure stops the chain and leaves the worktree. Look at it, fix, run the step again.

For a series, do the steps for the next issue only after `merge` of the previous one printed `DONE`.

## Traps this script already handles

- `herdr agent prompt` needs `--wait` (and a `--timeout`) to block until the agent is done.
- `gh pr checks --watch` may return while checks are still running: the script polls instead.
- The machine has no git identity: tags use `-c user.name=storkakos -c user.email=<noreply>` per command; git
  config is never changed. The agent is told to commit the same way.
- Docs/tests/CI-only work does not change `VERSION`, so it gets no tag.

## Not covered

Releases to `main` (needs the owner's approval, see `docs/releases.md`). Running issues in parallel.
