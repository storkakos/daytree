# Releases and model routing

Moved out of `AGENTS.md` section 6. For the coordinating agent: read it before merging `dev` into `main` or publishing a release. Issue agents only need the versioning rule in `AGENTS.md` (Workflow).

## Model routing

- **Haiku** (subagents only): summarising issues and pull requests, extracting facts from logs or CI output,
  reformatting changelog and README text, and the German translations in `daytree/i18n.py`. Never code, tests, access
  rules or anything that touches secrets.
- **Sonnet** (main model for an issue, effort low; medium for refactors across several modules or hard bugs): code,
  tests, integrations, diagnosis, pull requests.
- **Opus** (advisor, effort low, asked as a subagent): unclear requirements, architecture and security questions,
  before a larger decision, after two failed attempts at the same problem, and a final review before a release to
  `main`. Not for routine work.
- The agent that coordinates several issues (herdr, worktrees) may itself run on Opus; it reviews and merges, and the
  issues are worked by Sonnet.


## Releases

- Every issue that changes the code shipped in the image raises the version in its own branch, so two builds never
  share a number: bug fixes, corrections, refactoring, rewrites and dependency updates raise the last number
  (`x.x.+`), new functions the middle number (`x.+.x`) and very large changes the first number (`+.x.x`). Changes to
  tests, CI or docs only raise nothing; their notes, if any, wait under `Unreleased` for the next version. Refactoring
  gets a short line starting with `Internal:` in the changelog, saying that nothing visible changes.
- CI checks this on pull requests into `dev` (`tools/check_version.py`; run `python tools/check_version.py origin/dev`
  locally): shipped code (`daytree/`, `templates/`, `static/`, `app.py`, `Dockerfile`, `requirements.txt`) needs a higher
  `VERSION` and a changelog section for it.
- Raise the version even when no GitHub release follows yet, so `dev` can be several versions ahead of the release
  running in production. Each of those versions gets its own changelog section and tag; the next GitHub release
  collects all of them.
- Steps in the issue's branch, before the pull request:
  1. Set `VERSION` in `daytree/__init__.py`.
  2. Move the notes under `Unreleased` in `CHANGELOG.md` to a section with the version and date, start it with one
     sentence for users, and add the compare link.
  3. Run `pytest`, and check `README.md` and the changelog section against the app.
- After the pull request is merged into `dev`, tag the merge commit with an annotated tag and push it:
  `git tag -a vx.y.z -m "Release x.y.z"`.
- `dev` goes into `main` only when the owner says so. Then:
  1. Run `pytest`, and check `README.md` and `CHANGELOG.md` against the app.
  2. Check the real app in the throwaway container (`DAYTREE_TEST_SECRETS=<file> python tools/release_check.py` does most of it): every change since the last GitHub release, sign-in and sync,
     the calendars, the homepage and `/kiosk`, the feeds with their tokens, backup and restore, and that no secret
     appears in plaintext in `/data`, `/secrets` or the logs. Also start the Cloudflare tunnel with the owner's test
     token and hostname: the status reaches connected, each shared area (none, `ics`, `homepage`, `api`) answers from
     the public hostname as in the access table, and `/settings` is never reachable there. Record what was checked in
     `docs/verification.md`.
  3. Merge `dev` into `main` by pull request.
  4. Publish a GitHub release for the newest version. Below 1.0.0 name it `vx.y.z (Beta)` and mark it as pre-release.
     From 1.0.0 on name it `vx.y.z` and publish it as a normal release. Use every changelog section since the last
     GitHub release as the text, and add upgrade notes.

---

