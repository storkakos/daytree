# AGENTS.md — instructions for the implementing AI agent

Read this file completely before touching anything. It is the single source of truth for what this
repository must do, what has already been built and what has **not** been verified. Planned work is
tracked in GitHub issues. Everything in this repository (code, UI strings, comments, docs, commit
messages) must be written in **English**.

---

## 1. Goal

A small, self-hosted Docker service that:

1. Exports a **TimeTree** calendar to an **iCalendar (`.ics`)** file on a schedule.
2. Serves that file under a secret-token URL so **Microsoft Outlook** can subscribe to it
   ("Add calendar → Subscribe from web").
3. Provides a **homepage** with events, tasks, weather and waste collection, a read-only `/kiosk` view for
   fixed screens, and a separate **Settings** menu with the sync status.
4. Optionally exposes the dashboard and/or the ICS file to the internet through a **Cloudflare tunnel**
   that is started from inside the container using a tunnel token entered in the dashboard.
5. Stores **no secret in plaintext**, anywhere.
6. Ships as a **slim Alpine-based image**.

Owner/user context: a single technical user running this on a home server / homelab (Docker). Not a
multi-tenant product.

---

## 2. Decisions

The requirements history (what the owner asked for, in order) is in `docs/requirements-history.md`; read it when you
question one of these decisions.

### Decisions that follow from those requirements

| Decision | Rationale |
|---|---|
| **No built-in dashboard login.** | The user answered "No" to adding a dashboard password. Compensation: public dashboard mode is read-only, settings/sync are never reachable from the public side, and the UI recommends a Cloudflare Access policy. The one exception the owner asked for is the settings padlock (`SETTINGS_LOCK`): a password for the settings only, with no login page and no user accounts. **Do not add other app-level auth unless the user asks.** |
| Everything in **English**. | "Everything must be in English." German exists only as the app's second language, through the translations in `daytree/i18n.py`. |
| Tunnel is controlled **from the dashboard** (token pasted in Settings), `cloudflared` runs inside the same container. | Mirrors how Uptime Kuma's tunnel feature works. Users who prefer an external `cloudflared` (e.g. the one in Uptime Kuma) can point its public hostname to `http://daytree:8080`. |
| The shared areas (**ICS feed, homepage read-only, API with token**, any combination, none by default) are **enforced by the app**, not only by Cloudflare config. | The tunnel token is remotely managed, so path rules live in Cloudflare; the app must not rely on them. |
| One container, Flask, **no database**. | Keep it slim. State = one encrypted settings file + one ICS file + a small status JSON. |

---

## 3. Architecture

```
Browser / Outlook ──► :8080 (internal) ┐
Cloudflare tunnel ──► :8080 (Cf-* hdrs) ├─► gunicorn (1 worker, 4 threads) ─► Flask app (daytree/)
                                         ┘        │
                                                  ├─ scheduler thread  ─► `timetree-exporter` subprocess ─► /data/calendars/<code>.enc
                                                  ├─ tunnel supervisor ─► `cloudflared tunnel run` subprocess (TUNNEL_TOKEN via env)
                                                  └─ /data/settings.enc (Fernet), key in /secrets/secret.key
```

### Files

Descriptions of what a module does are in its docstring and the code. This table keeps only who may write what, and why.

| Path | Rule |
|---|---|
| `daytree/settings.py` | **Every setting's default and rule** (`RULES`; `DEFAULTS` derives from it). **The only code that writes the shared settings** (`settings.change()`, `replace()` for a restore, `save()`; `calendars.py` writes only `settings["calendars"]`): nothing else assigns to, updates, clears or saves `settings` or writes `settings.enc`. A new setting gets its default and rule here, and nowhere else. `change()` checks all values first and applies all or none; a value breaking a rule raises `SettingError`. Values from storage or a backup are corrected (`normalize()`, which also migrates the pre-0.33.6 keys `sources` → `calendars`, old `calendars` → `timetree_offer`); wrong types in a backup are refused (`check_types()`). A scan in `tests/test_settings.py` enforces the write rule. No Flask. |
| `daytree/calendars.py` | **The only code that writes Calendars:** nothing else assigns to or mutates `settings["calendars"]` or writes or deletes the stored-event files (`core.py` only defines their location). Commands that drop Calendars also drop their stored events and sync status. **The only place where bytes become stored events:** `store()` checks raw iCalendar bytes, repairs them (`fix_ics()`, the ICS repair) and saves them with their TimeTree colors; the TimeTree export, uploads and Fetches all go through it. Owns the upload size limit (`MAX_BYTES`, `read_upload()`), which the Fetch also uses. Python code outside it asks its questions instead of checking `kind` or flags; templates may still read `kind`. New calendar code goes here. `tests/test_settings.py` enforces the write rule. |
| `daytree/status.py` | **The only code that writes the sync status** (`state.json`, the per-calendar results under `sources`, and the `alerted` flag). It answers `staleness()` and `notice_due()`; the homepage words the freshness note and `notify` only sends. `summary()` is the read-only copy for pages and `/api/status` (no `alerted`). Calendar addresses never enter it. Time can be passed in (`when`). No Flask. |
| `daytree/tasks.py` | **The only code that writes the Tasks file** (`/data/tasks.enc`; `core.py` only defines its location). Holds the Task rules (title 1–200 characters, `done` a flag) and the lock; offers list, get, add, change, delete, and `check()` / `replace_all()` for a restore. The tasks API routes only map HTTP to it, and the backup calls it. A broken rule raises `TaskError`. `tests/test_settings.py` enforces the write rule. No Flask. |
| `daytree/waste.py` | **The only code that writes the Waste calendar file** (`/data/waste.enc`; `core.py` only defines its location). The Waste calendar is not a Calendar. Checks an upload and owns its size limit (`MAX_BYTES`); `update()` applies the settings form (an upload switches the display on), `remove()` deletes the file and resets the waste settings, both through `settings.change()`; `check()` / `restore()` for a backup. Answers the homepage's questions: `types()`, `color()`, `days()`, `stamp()`. A broken rule raises `WasteError`. The settings route, the backup and the homepage call it. `tests/test_settings.py` enforces the write rule. No Flask. |
| `daytree/weather.py` | **The Weather's cache, its 30-minute expiry, geocoding and forecast** (Open-Meteo). The current time is passed in (`now`) and the network through `fetch`. The failure rule: a failed lookup before any data means no weather (`current()` returns None), a later failure keeps the last data and tries again next time. `clear()` after a new address, unit or restore. The weather route only maps HTTP and words the conditions. No Flask. |
| `daytree/background.py` | **The Background photo's cache, the stored photos file** (`/data/background.json`; `core.py` only defines its location), **when a new photo is fetched and the manual refresh** (`refresh()`). The current time is passed in (`now`) and the network through `fetch`. Nothing is read at import; the file is read on first use. A failed lookup keeps the current photo, or none before the first. The background routes only map HTTP. No Flask. |
| `daytree/network.py` | The network adapter for homepage lookups (Weather and Background photo): `get_json()` with a short timeout; callers fail quietly on any error. Tests pass a fake callable as `fetch`. Subscribed calendar fetches and notifications keep their own code. No Flask. |
| `daytree/timetree.py` | **TimeTree sign-in, the TimeTree offer and the export.** `sign_in()` returns the offer; `ready()` says whether credentials and a TimeTree calendar are set; `export()` runs the exporter non-interactively for one calendar and hands its bytes to `calendars.store()`. **The only code that hands the TimeTree credentials to the exporter**, through the child's environment only. The exporter is reached through `run` (default `subprocess.run`) and `timeout` (600 s) so tests pass a fake. The settings page calls it for the sign-in. No Flask. |
| `daytree/sync.py` | Runs a Sync: exports the TimeTree calendars through `timetree` (never touches the credentials; tests can replace the module with a fake) and records the result. The Fetch of Subscribed calendars hands its bytes to `calendars.store()`; never repairs or stores calendar bytes itself; records a Subscribed calendar's fetch result through `status.record_calendar()`. **Owns the Sync timing:** `request()` (restarts the interval and starts a Sync unless one runs), `running()`, `next_due_at()`, `due(now)` and `restart_interval()`; the scheduler thread only loops around `tick(now)`. Other code asks these instead of reading the lock or the next-due time. `run_sync(run=…, timeout=…)` passes a fake exporter and its timeout on to the TimeTree module. |
| `daytree/api.py` | Routes only map HTTP to `calendars.combined_feed_text()` and `calendars.feed_text()`. |
| `daytree/auth.py` | Access control. Every route goes into the access table in `tests/test_access.py`. |
| `daytree/core.py` | Paths, key and encrypted files. No Flask. |
| `daytree/web.py` | Only joins the areas, registers the access guard and starts the threads. |
| `daytree/i18n.py` | German translations; every string needs an entry (tests check). |
| `templates/` | Plain HTML, CSS and JS; the homepage follows the Chromium 56 rules (section 6). The dark colors of the settings UI are written once in a Jinja `set`. |
| `static/` | No service worker: no offline mode on purpose. |
| `Dockerfile`, `docker-compose.yml` | Alpine, non-root `appuser`; named volumes `daytree-data` (`/data`) and `daytree-secrets` (`/secrets`); only port 8080 published; both `image:` and `build: .`. |
| `requirements.txt`, `requirements-dev.txt` | Generated with `pip-compile` from the `.in` files. Do not edit by hand. |
| `.env.example` | Only `PORT` and an optional `SECRET_KEY`. **No credentials belong in env files.** |
| `.github/` | Tests on every pull request, Dependabot against `dev` (grouped: one pull request for all actions updates, one for all pip updates; commit prefix `#176`; a grouped pip pull request is taken over by an agent branch that raises the patch version, since it changes shipped code), `publish.yml` publishes the image on a GitHub release. |
| `tools/check_version.py` | CI version check (section 6, Releases). |
| `tools/release_check.py` | Real-app check before a release; see `docs/releases.md`. |
| `.claude/skills/work-issue/` | Steps of the coordinating agent; issue agents do not need it. |
| `tests/` | pytest, no network or Docker. File-mode and fake `cloudflared` tests need Linux. `tests/port_check.py` checks port detection against a running container. |

### Runtime data

| File | Content | Protection |
|---|---|---|
| `/data/settings.enc` | **All** settings as one Fernet-encrypted JSON blob: TimeTree e-mail + password, selected calendar, interval, ICS token, tunnel token, scrypt hash of the padlock password, API tokens (name, access, SHA-256 hash, dates), shared tunnel areas, public hostname, language, time zone, date/time formats, tasks switch. | Encrypted, mode 600 |
| `/data/tasks.enc` | Tasks shown on the homepage, as one Fernet-encrypted JSON blob. | Encrypted, mode 600 |
| `/data/waste.enc` | The uploaded waste collection calendar, as one Fernet-encrypted JSON blob. | Encrypted, mode 600 |
| `/secrets/secret.key` | Fernet key, generated on first start (or `SECRET_KEY` env / `SECRET_KEY_FILE`). | Separate volume, mode 600 |
| `/data/calendars/<id>.enc` | One per calendar (TimeTree, uploaded file or URL; ids are checked against `calendars.ID` because they become file names): the repaired ICS and the TimeTree colors by event UID (`fix_ics()` removes COLOR from the feed). Written only after a successful export; files of calendars no longer selected are removed. The feeds are decrypted per request. Up to 0.26 this was the unencrypted `/data/timetree.ics` plus `event_colors.json`, migrated on start. | Encrypted, mode 600 |
| `/data/state.json` | Last run / success time, event count, last message. | Plain, contains no secrets |
| `/data/background.json` | Current photos and when they were fetched, so a restart does not change them. | Plain, contains no secrets |

Legacy `/data/settings.json` (plaintext, from an earlier iteration) is migrated to `settings.enc` and deleted on startup.

A backup from **Settings → Backup** (`daytree/backup.py`) is a JSON file with a readable header (`format`, `version`,
`app`, scrypt parameters and salt) and `data`: settings, tasks and waste ICS, Fernet-encrypted with a key derived from
the backup password. A restore refuses scrypt parameters outside what real backups use, checks every settings type,
task and the waste calendar, and only then replaces anything; old settings formats go through `settings.normalize()`.

### HTTP routes

| Route | Internal (no Cloudflare headers) | Public side (request with `Cf-Ray` / `Cf-Connecting-Ip`; one port, 8080) |
|---|---|---|
| `GET /` kiosk homepage with first-time setup popup | yes | area `homepage` (read-only view: no settings gear, no tasks, no setup popup) |
| `GET /kiosk` read-only homepage for fixed screens: tasks can be read, no settings gear, no setup popup | yes | area `homepage` (without tasks) |
| `GET /api/config`, `/api/events`, `/api/background`, `/api/weather`, `/api/waste`, `/static/…` | yes | area `homepage` without a token (the greeting name is removed); area `api` with a token |
| `/api/tasks` (GET, POST), `/api/tasks/<id>` (GET, PUT, PATCH, DELETE), `GET /api/calendars`, `GET /api/calendars/<id>/events`, `GET /api/status` | yes | area `api` with a token |
| `POST /api/background/refresh` | yes, padlock applies | area `api` with a read-write token |
| `POST /api/sync` | only with a read-write token (`TOKEN_ONLY_PATHS`), so a forged `Origin` cannot get around the padlock | area `api` with a read-write token |
| `POST /sync` | yes, padlock applies | never |
| `GET /settings`, `POST /settings/login`, `/settings/save`, `/settings/calendars`, `/settings/sources`, `/settings/display`, `/settings/waste`, `/settings/tunnel`, `/settings/lock`, `/settings/password`, `/settings/tokens`, `/settings/tokens/revoke` | yes, padlock applies | never |
| `POST /settings/unlock` (opens the padlock, or sets its first password) | yes | never |
| `GET /ics?token=…` | yes (token required) | area `ics` (token required) |
| `GET /ics/<id>?token=…` (one calendar, its own token; unknown id → 403 like a wrong token) | yes | area `ics` |
| `GET /calendar.ics?…` (old address) | 301 to `/ics` with the same query | area `ics`: 301 to `/ics` |
| `GET /ping` (health check for uptime monitors, returns only `pong`) | yes | always, whatever is shared |
| anything else on the public side | – | 404; `/api/` in area `api` without a token: 401 |

All state-changing requests additionally require a same-origin `Origin`/`Referer` (basic CSRF protection), except
`/api/` requests with a valid read-write API token. API tokens:

- count only in the `Authorization: Bearer` header of an `/api/` request, never in the URL;
- an unknown token on `/api/` gets 401, a read-only token gets 403 for anything but `GET`;
- open the API on the public side only when the area `api` is shared; they never open the settings or `/sync`.

"Padlock applies": with `SETTINGS_LOCK=true` these routes answer 403 until the browser is unlocked, and `GET /settings`
shows the padlock instead. `/settings/login` and `/settings/save` stay open while the app is not set up yet, so the
first-time setup on the homepage works.

### Key behaviours you must preserve

- **Single gunicorn worker** (scheduler, tunnel supervisor and state live in-process).
- **Secrets never reach templates, logs, argv or the browser.** `view()` strips `password` and
  `tunnel_token`; the TimeTree password is passed to the exporter and the tunnel token to
  `cloudflared` **only through the child's environment** (`TIMETREE_PASSWORD`, `TUNNEL_TOKEN`), and
  `SECRET_KEY` is removed from the child environment.
- A blank password field means "keep the stored password".
- API tokens are `dt_` plus 32 random bytes. Only their SHA-256 hash is stored; `last_used` is saved at most once a day.
- With `HTTPS_URL` set, plain HTTP on the internal side redirects `/` and `/settings` there (308) and refuses writes
  and any request with an `Authorization` header (403). `/kiosk`, its reads, `/ping` and the healthcheck stay on HTTP.
  `ProxyFix` trusts `X-Forwarded-Proto` for `request.is_secure`; the tunnel side is never redirected. An invalid
  `HTTPS_URL` stops the start.
- The padlock keeps unlocked sessions in process memory only, so a restart locks every browser. The cookie is
  `HttpOnly` and `SameSite=Strict`; a session closes after 30 minutes without a request, with **Lock now**, or when the
  password changes in another browser. Five wrong passwords block unlocking for 60 seconds.
- The ICS file is replaced only if the exporter exits 0 and produced a non-empty file.
- The sync interval defaults to 3 hours, is limited to 30–1440 minutes in 30-minute steps, and changes take effect immediately.
- Public-side access control fails **closed** (no area shared by default; the homepage area is an explicit list of
  paths in `HOMEPAGE_PATHS`); `is_public()` also treats
  Cloudflare headers as public, so a mis-pointed tunnel (to port 8080) is still restricted.
- If `settings.enc` cannot be decrypted, startup aborts with a clear message and **does not overwrite** the file.

### Upstream tools

Facts about `timetree-exporter` and `cloudflared` (including what `fix_ics()` repairs) are in `docs/upstream-facts.md`;
read it before touching the TimeTree export or the tunnel supervisor.

---

## 4. Verification status

Records of what was checked in the real app, on Docker and by pytest are in `docs/verification.md`. Read them before
changing something they cover, and add a record there after a real-app check.


### NOT verified — you must check these

1. **Real `cloudflared` failure paths**: error surfacing and behaviour after a token is revoked.
2. **Outlook/Google refresh interval**: subscribing works in both, confirmed by the owner. The refresh interval
   is believed to be hours and not controllable from the server; this was not measured. A subscription
   shows all events in one calendar color. The owner decided against one ICS per label.
3. The scheduler thread's real sleeps (3 s start delay, 10 s rounds) have no automated test; the due decision and the
   exporter timeout path are tested through the Sync module.
4. **Browsers**: there is no automated browser test. The homepage has been tested in current headless Chromium, and
   by the owner on their screens. Chromium 56 itself was not run here.

---

## 5. Planned work

Planned work is tracked in [GitHub issues](https://github.com/storkakos/daytree/issues). Work in the order their
dependencies give. After a change, update `docs/verification.md` with what you actually verified.

The acceptance checks for a release (container healthy, key and file modes, no plaintext secrets, every shared area
against the access table) are scripted in `tools/release_check.py` and `tests/test_access.py`; see `docs/releases.md`.

---

## 6. Rules for working in this repo

### Language

- Python is the project's language for the backend, tools and tests. The homepage and settings stay plain HTML, CSS
  and JavaScript in `templates/`, with no build step.
- **English only** — code, comments, docs, commit messages, issues and pull requests. Translate anything written in
  German into English. German is only the app's second language: UI strings are written in English and translated in
  `daytree/i18n.py`; every string needs a German entry (checked by the tests).

### Security

- Never introduce plaintext secret storage, never log secrets, never put secrets in argv, env files,
  compose files, templates or test fixtures. Redact tokens in any error output you add.
- There is one port, 8080. Public means "carries Cloudflare headers"; never treat a port, the `Host` header or an
  IP address as public or internal.
- Do not add a login/auth system, a database, or a JS framework without the owner's explicit request.
- Every new route goes into the access table in `tests/test_access.py`. Routes are closed by default, and opening one is the exception.
- Do not change what an area shares without updating the UI text, README, the access table and this file.
- The repo is public. No device names, IP addresses or personal data in code, commits, issues or screenshots.

### Architecture

- Keep the single-worker constraint.
- Only `daytree/settings.py` writes the shared settings; everything else calls `settings.change()` or `replace()`. A source-scanning test enforces it.
- Only `daytree/calendars.py` writes Calendars (`settings["calendars"]` and the stored-event files); everything else calls its commands. A source-scanning test enforces it.
- Put new code into the module of its area in `daytree/`. `web.py` only joins the areas, and `core.py` stays free of
  Flask.
- Keep dependencies minimal; every new package must be justified (image size).
- Background and weather lookups, the notification address and the calendar addresses the owner sets are the only
  outgoing calls besides TimeTree. Calendar addresses can hold a private key: store them only in `settings.enc`, pass
  pages only the host, and never put them in errors, logs or `state.json`. They must fail quietly with a short timeout and never use Bonjourr's own backend. Notifications never
  contain the sync error.
- The project is GPL-3.0 since the release after 0.9.0. Code from Bonjourr (GPL-3.0) may be reused with credit.
- The oldest supported browser is Chromium 56. Do not use object spread, CSS grid, `clamp()`, `min()`, `max()`,
  `inset`, flex `gap` or alpha hex colors on the homepage.
- Updates must not break an installation. New settings need a default that keeps the previous behavior, and breaking
  changes need a migration and a changelog note.

### Workflow

- Do not work without an issue. Every change belongs to one, and every commit names its number, for example `#19`.
- One issue can have several commits, but one commit must not belong to several issues.
- Settle open questions in an issue before building it.
- Use one branch per issue, for example `feature/19-waste-bins`. It goes by pull request into `dev`, then `dev` goes
  into `main`. The pull request closes the issue with `Closes #19`.
- Work each issue in its own git worktree on that branch, so several issues never share a checkout. Remove the
  worktree and the local branch once the pull request is merged.
- The coordinating agent runs these steps (worktree, issue agent, waiting for checks, merge, closing, tag, cleanup)
  with the `work-issue` skill (`.claude/skills/work-issue/`). Issue agents do not need it.
- A pull request into `dev` is merged as soon as its checks pass, so the owner can test it on the test box. GitHub requires
  the checks `tests`, `image` and (into `dev`) `version` to pass before any merge into `dev` or `main`. Merges into `main` and GitHub releases need the owner's approval.
- A pull request into `dev` does not close its issue, because `Closes #n` only works on the default branch. Close the
  issue by hand after the merge, naming the pull request.
- If the machine has no git identity, commit and tag with the owner's GitHub noreply address passed per command
  (`git -c user.name=… -c user.email=… commit`). Do not change the git config.

### Quality

- When you finish a task, run `pytest`. CI runs it on Linux, where the file-mode and tunnel tests are not skipped.
- Every bug gets a test: reproduce the fault first, then fix it.
- A pull request into `dev` is finished with `pytest` and green checks; it is not checked in the real app. Say so
  plainly in the pull request. The real app is checked once, before `dev` is merged into `main` (see Releases).
- Check the real app in a throwaway container next to any running installation: `docker build -t daytree-check .`,
  run it on `127.0.0.1:8099` with its own named volumes, send form posts with a matching `Origin` header, and remove the
  container, volumes and image afterwards. Test credentials and calendar addresses come from the owner and stay outside
  the repository; pass a password to the app only in a form post read from a temporary file, never in argv.
- Check `README.md` and `CHANGELOG.md` after every change, and correct them when they no longer match the app.
  Add every visible change to `CHANGELOG.md` under `Unreleased` right away, not at release time.

### Releases and model routing

- Every issue that changes the code shipped in the image raises the version in its own branch: bug fixes, refactoring
  and dependency updates raise the last number, new functions the middle number, very large changes the first.
  Changes to tests, CI or docs only raise nothing. `tools/check_version.py` checks it in CI (`python
  tools/check_version.py origin/dev` locally). Set `VERSION`, move the notes under `Unreleased` in `CHANGELOG.md` to a
  dated section with a compare link, and run `pytest`.
- Tagging, merging `dev` into `main`, the real-app check and the GitHub release are the coordinating agent's work:
  `docs/releases.md` (also holds the model routing). Read it before merging into `main`.

---

## 7. Open questions for the owner (do not decide these yourself)

Decided by the owner: the homepage is a TV/kiosk view for landscape and portrait screens, without an
Austrian or regional calendar or music. Multiple calendars are planned for later: one ICS token per
calendar, and a choice of which calendars appear on the homepage.

1. Should Settings ever be reachable through the tunnel (currently never; internal only)?

---

## 8. Known limitations (accepted)

- Uses an unofficial TimeTree API; it can break or rate-limit at any time.
- Only e-mail/password TimeTree accounts are supported.
- The dashboard is unauthenticated by design (owner decision); protect it with Cloudflare Access or keep it on the LAN.
- Anyone with both `/data` and `/secrets` (or the running container) can decrypt the settings — the password
  must be recoverable because the TimeTree API needs it.
- Only the *event preview* in the dashboard is limited to the next 60 days / 15 entries; the ICS file contains everything the exporter returns.

---

## Agent skills

### Issue tracker

Issues live in this repo's GitHub Issues (`storkakos/daytree`), managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one root `GLOSSARY.md` and `docs/adr/`, created lazily. See `docs/agents/domain.md`.