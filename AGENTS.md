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

## 2. Requirements history (what the user asked for, in order)

The user wrote in German; these are faithful English translations. Treat every item as a binding requirement.

1. Links given: `eoleedi/TimeTree-Exporter` and `gottfried1980/timetable-docker`.
   *"Can we turn these two into one TimeTree-to-ICS solution together with a dashboard, in Docker?
   We talked before about exporting TimeTree and linking it to my Outlook calendar."*
2. Link given: `Poeschl/docker-timetree-exporter`, *"And what did he do?"* — (answered: it runs
   cron + `timetree-exporter` and serves the ICS via nginx on port 8080; no dashboard, no token
   protection.) Reference only; its code is not used.
3. *"Can we also set the sync intervals in our dashboard?"*
4. *"Calendar selection must also be in the dashboard. All settings must be in the dashboard — in a
   separate menu."*
5. *"No, nothing may be stored in plaintext!"* (answer to the question whether to add a dashboard
   password, plus the plaintext-credentials complaint). Also: *"I may also want to set up a Cloudflare
   tunnel from the dashboard using the Cloudflare token. Uptime Kuma does that [in the same way].
   And I want to define whether Cloudflare exposes the dashboard or only the ICS. The Docker
   container should be slim — maybe with Alpine?"*
6. *"Create a ZIP with agent.md, the build and a README. Everything must be in English, including
   what I asked you. I will put it into a repo and another AI agent should implement it."*
   → this file, the code, and `README.md`.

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

| Path | Purpose |
|---|---|
| `app.py` | Entry point for gunicorn (`app:app`). Builds the app and starts the background threads. |
| `daytree/core.py` | Data paths, the encryption key and the encrypted files. No Flask. |
| `daytree/settings.py` | **Every setting's default and rule** (`RULES`: flag, text with a length limit, data, number with range and step, choice, subset, color, colors, address, time zone, tunnel token, host name; `DEFAULTS` derives from it), migrating old keys, `load()`/`save()`, the shared `settings` dict, the time zone, `theme()`, and `change(**values)`: plain values, all checked first, applied all or none, one save, the time zone applied; a value breaking a rule raises `SettingError`. Values from storage or a backup are corrected instead (`normalize()`: numbers clamped, unknown choices back to their default); wrong types in a backup are refused (`check_types()`). A new setting gets its default and rule here, and nowhere else. **It is the only code that writes the shared settings** (`settings.change()`, `replace()` for a restore, `save()`; `calendars.py` writes only `settings["calendars"]`): nothing else assigns to, updates, clears or saves `settings` or writes `settings.enc`. `tests/test_settings.py` scans the package source and fails on a violation. The `calendars` setting (the Calendars) is the Calendars module's; `timetree_offer` is the TimeTree offer. `normalize()` migrates the pre-0.33.6 keys (`sources` → `calendars`, old `calendars` → `timetree_offer`). No Flask. |
| `daytree/calendars.py` | What a Calendar is: defaults, kinds (TimeTree, Uploaded, Subscribed), the id rule, creating one, normalizing stored Calendars (legacy migrations, field fallback, identity drops) and the questions the rest of the app asks (all, find, TimeTree, homepage, Combined feed), each Calendar's stored events (store, load, prune, count, the legacy unencrypted file move) and the occurrences in a date range, which carry the Calendar's name, Name tag, color and id, the commands that change Calendars (choose from the TimeTree offer, add an Uploaded or Subscribed calendar, update options from plain values, renew tokens, remove, replace all on restore; each one that drops Calendars also drops their stored events and sync status), and the feeds: the Combined feed text (UIDs kept unique, named after the Calendar when there is one), a Calendar feed after its own token check, and the `/api/calendars` listing. Python code outside it asks these instead of checking `kind` or flags; templates may still read `kind`. **It is the only code that writes Calendars:** nothing else assigns to or mutates `settings["calendars"]` or writes or deletes the stored-event files (`core.py` only defines their location). `tests/test_settings.py` scans the package source and fails on a violation. New calendar code goes into this module. |
| `daytree/auth.py` | Access control: internal and public side, shared areas, CSRF check, API and ICS tokens, padlock. |
| `daytree/status.py` | The sync status: the result of the last TimeTree sync (`started()`, `record(ok, message, events, when=None)`), its in-memory `state`, `summary()` (a read-only copy without the internal `alerted` flag, for the settings page, the homepage note and `/api/status`) and `save()`/`load()` of `state.json`. Time can be passed in (`when`). Nothing else writes the overall status. It also keeps each Calendar's last fetch result: `record_calendar(calendar_id, format=None, error=None, when=None)` (never the address), `calendar_status()`, `last_fetch()` (the refresh decides what is due from it) and `forget()`, which the Calendars module calls when it drops a Calendar. Only `status` writes the per-calendar results (the `sources` key in `state.json`); it answers `staleness(interval_minutes, when=None)` (none, never synced, or the age) and `notice_due(enabled)` ("failure", "recovery" or none), and `delivered(notice)` keeps the `alerted` flag: only `status` touches it. The homepage words the freshness note and `notify` only sends. No Flask. |
| `daytree/sync.py` | TimeTree login and export, calendars from files and URLs, ICS repair and the scheduler. It hands fetched events to `calendars.save()` and never touches stored-event files, and records a Subscribed calendar's fetch result through `status.record_calendar()`. |
| `daytree/pages.py` | Events from a Contao calendar month view (school websites without a subscription): event links whose title carries the date, following the next-month link on the same server for `MONTHS`. `sync.fetch_url()` uses it when an address is not an ICS file. |
| `daytree/tunnel.py` | The `cloudflared` supervisor. |
| `daytree/display.py` | The homepage, `/kiosk` and their data: config, events, weather, background photos, waste bins. |
| `daytree/api.py` | Tasks API, `/api/status`, `/ping`, `/ics` and `/ics/<id>` (the routes only map HTTP to `calendars.combined_feed_text()` and `calendars.feed_text()`); `/calendar.ics` redirects to `/ics`. |
| `daytree/admin.py` | The settings pages and their forms. |
| `daytree/web.py` | Builds the Flask app from the areas above, registers the access guard and starts the threads. |
| `daytree/i18n.py` | German translations (English strings are the keys) and the language of a request. |
| `daytree/__init__.py` | `VERSION`. |
| `templates/kiosk.html` | Homepage and `/kiosk`: agenda, week, tasks, reminders, weather forecast, waste collection and setup popup. Vanilla JS, responsive for landscape, portrait and phones. |
| `templates/base.html`, `settings.html`, `locked.html` | Settings UI with sync status and the padlock page (server-rendered). Light/dark: class `light`/`dark` on `<html>` from the appearance setting, or no class to follow `prefers-color-scheme`; the dark colors are written once in a Jinja `set`. The homepage itself stays dark glass; only its setup popup and settings panel follow the setting. |
| `Dockerfile` | `python:3.15-alpine`; copies the static `cloudflared` binary from the official image; non-root user `appuser` (uid 1000). |
| `docker-compose.yml` | One service with both `image:` (prebuilt, `docker compose pull`) and `build: .` (from source, `--build`; the test box uses this); **named volumes** `daytree-data` (`/data`) and `daytree-secrets` (`/secrets`). Only port 8080 is published. |
| `requirements.in` | Direct dependencies: `timetree-exporter`, `flask`, `gunicorn`, `icalendar`, `recurring-ical-events`, `cryptography`. |
| `requirements.txt` | All pinned versions, generated from `requirements.in` with `pip-compile`. Do not edit by hand. |
| `requirements-dev.in`, `requirements-dev.txt` | Test tools (`pytest`), pinned the same way. Not installed in the image. |
| `.github/` | Tests on every pull request, Dependabot updates against `dev`, and `publish.yml`: on a published GitHub release, the image for amd64 and arm64 goes to `ghcr.io/storkakos/daytree` as `x.y.z`, `x.y` and `latest`. |
| `static/` | Logo, favicon, home screen icons, `manifest.json` (app install for `/` only; `icon-192.png` is the logo scaled down) and weather icons (`weather-sprites.svg`, from Bonjourr). No service worker: no offline mode on purpose. |
| `tests/`, `pytest.ini` | pytest suite (no network/Docker). `test_access.py` holds the access table. File modes and the fake `cloudflared` need Linux; those tests are skipped on Windows. |
| `.claude/skills/work-issue/` | Skill and `work-issue.sh` for the coordinating agent: start an issue agent in a worktree, merge its pull request after green checks, close the issue, tag, clean up. Tooling only. |
| `tools/check_version.py` | CI check that shipped code raises `VERSION` and has a changelog section; stdlib only. |
| `tools/release_check.py` | The real-app check before a release (section 6, Releases): builds the throwaway container, drives sign-in, calendars, forms, backup, the tunnel and every shared area against the access table in `tests/test_access.py`, searches for plaintext secrets and prints a result table for section 4. Secrets come from the JSON file named by `DAYTREE_TEST_SECRETS` (outside the repo, mode 600). `--dry-run` lists the steps. Not run in CI; stdlib and Docker only. |
| `tests/port_check.py` | Checks internal/public port detection against the running container. Prints `ALL OK`. |
| `.env.example` | Only `PORT` and an optional `SECRET_KEY`. **No credentials belong in env files.** |

### Runtime data

| File | Content | Protection |
|---|---|---|
| `/data/settings.enc` | **All** settings as one Fernet-encrypted JSON blob: TimeTree e-mail + password, selected calendar, interval, ICS token, tunnel token, scrypt hash of the padlock password, API tokens (name, access, SHA-256 hash, dates), shared tunnel areas, public hostname, language, time zone, date/time formats, tasks switch. | Encrypted, mode 600 |
| `/data/tasks.enc` | Tasks shown on the homepage, as one Fernet-encrypted JSON blob. | Encrypted, mode 600 |
| `/data/waste.enc` | The uploaded waste collection calendar, as one Fernet-encrypted JSON blob. | Encrypted, mode 600 |
| `/secrets/secret.key` | Fernet key, generated on first start (or `SECRET_KEY` env / `SECRET_KEY_FILE`). | Separate volume, mode 600 |
| `/data/calendars/<id>.enc` | One per calendar (TimeTree, uploaded file or URL; source ids are checked against `SOURCE_ID` because they become file names): the repaired ICS and the TimeTree colors by event UID (`fix_ics()` removes COLOR from the feed). Written only after a successful export; files of calendars no longer selected are removed. The feeds are decrypted per request. Up to 0.26 this was the unencrypted `/data/timetree.ics` plus `event_colors.json`, migrated on start. | Encrypted, mode 600 |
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

### Facts learned about upstream tools (verified by reading their source)

- `timetree-exporter` (PyPI, MIT, Python ≥ 3.11, uses an **unofficial** TimeTree web API):
  - CLI: `timetree-exporter -c <calendar_code> -o <file.ics>`; reads `TIMETREE_EMAIL` / `TIMETREE_PASSWORD`.
  - If the calendar code is not found it falls back to an **interactive prompt** → the app runs it
    with `stdin=DEVNULL` so it fails instead of hanging.
  - The app imports `timetree_exporter.api.auth.login` and `timetree_exporter.api.calendar.TimeTreeCalendar.get_metadata()`
    to list calendars (fields used: `name`, `alias_code`, `deactivated_at`).
  - Accounts without an e-mail/password (Google/Apple-only login) cannot log in.
  - Upstream warns about rate limiting and API breakage; keep the minimum interval conservative.
  - Version 1.0.0 writes all-day dates without `VALUE=DATE` and a VTIMEZONE that only covers the stored
    start dates. `fix_ics()` in `daytree/sync.py` repairs both after every export and also adds `CALSCALE`, `METHOD`
    and `X-WR-CALNAME` and removes `COLOR`. Keep the header changes when upstream fixes the defects.
- Every `/ics`, `/ics/<id>` and `/calendar.ics` request is logged with method, status and user agent, never with the query string.
- `cloudflared` official image: binary at `/usr/local/bin/cloudflared`, built with `CGO_ENABLED=0`
  (static → runs on Alpine); reads `TUNNEL_TOKEN` from the environment; logs the line
  `Registered tunnel connection` when a connection is established (used for the "connected" status).
- `gottfried1980/timetable-docker` is a separate TV/kiosk dashboard with its own TimeTree sync
  (session cookie, German UI). It is **not integrated**.

---

## 4. Verification status — READ THIS

The original author worked in a sandbox **without a Docker daemon, without access to PyPI, and without
real TimeTree/Cloudflare credentials**.

### Verified on real Docker (2026-11-01, Debian 13, Docker 29.9, `timetree-exporter` 1.0.0)

- The image builds and the container becomes healthy; it runs as non-root (uid 1000) without compiler tools.
- The test suite (then `tests/smoke_test.py`) passed with the real packages inside the image.
- `tests/port_check.py` against real gunicorn: `SERVER_PORT` reflects the listening socket and is not
  influenced by the `Host` header, so `is_public()` is correct as written.
- `/secrets/secret.key` and `/data/settings.enc` have mode 600; `/calendar.ics` returns 403 without or
  with a wrong token.
- The upstream functions used by the app exist with the expected signatures (not called against the live API).
- Event preview against a realistic fixture: all-day, timezone-aware, UTC, recurring events and EXDATE.
  Recurrences are expanded with `recurring-ical-events`.
- With the owner's real TimeTree account: sign-in, calendar list, export and event preview work
  (one small calendar including recurring and all-day events); `/calendar.ics` returns 200 with the
  correct token; saving a new interval changes the next-sync time without a restart; the stored password
  and ICS token were not found in plaintext in `/data`, `/secrets`, process arguments or HTML.
- With a real `cloudflared` and public hostname: `Registered tunnel connection` detection, and the then
  modes `off`, `ics` and `dashboard` (now no area, `ics`, `ics` + `homepage`) behaved as specified, both with the hostname pointing to port 8081 and
  to port 8080 (restricted by the Cloudflare-header fallback).
- `PORT` in `.env` changes the host port (tested with 8090) without affecting the tunnel.
- After the split into the `daytree/` package (2026-11-02): the image builds, the container becomes healthy as uid 1000,
  `tests/port_check.py` prints `ALL OK`, the key and settings files have mode 600, and `pytest` passes on Linux.

### Verified for 0.33.9 in the real app (2026-12-02, Docker, built from `dev`, before the release to `main`)

Covers every change since 0.33.0 (0.33.1–0.33.9). Throwaway container on `127.0.0.1:8099`, real TimeTree test account,
an events-page and an ICS Subscribed calendar, a real waste ICS and a real Cloudflare test tunnel.

- Sign-in, calendar choice and sync (TimeTree with all-day, timed and colored events; both Subscribed calendars OK),
  waste upload, display, notification, padlock password, API token and tunnel forms.
- The homepage, `/kiosk`, `/settings`, `/ics` and `/ics/<id>` with their tokens; `/api/status` no longer has `alerted`.
- Backup and restore bring back a removed Subscribed calendar; its events return with the next fetch.
- The tunnel reaches `connected`. From the public hostname, with no area, `ics`, `homepage`, `api` and all three
  shared: `/ping` always 200, every other path as in the access table, `/settings` and every `POST /settings/…`
  always 404, the API only with a token. Right after saving the tunnel settings Cloudflare answered 502/530 for a few
  seconds while the connection was renewed.
- The TimeTree password, the tunnel token, the backup password, the API token, the ICS token and the calendar
  addresses were not found in plaintext in `/data`, `/secrets`, the container log or process arguments; the key and
  settings files have mode 600; the app and `cloudflared` run as `appuser`.
- Not checked: Outlook or Google refreshing the feed, and a revoked tunnel token.

### Verified for 0.33.2 (2026-12-01, pytest only; not run in the real app or on Docker)

- A restore clamps numbers and resets unknown choices to their default with the limits of the settings form (the rules in `daytree/settings.py`, applied by `settings.normalize()`); the homepage and `/kiosk` answer 200 after restoring `font_family: comic` (tests in `tests/test_backup.py`). Wrong types are still refused.

### Verified for 0.33.1 (2026-12-01, pytest only; not run in the real app or on Docker)

- A restore prunes event files and sync status of calendars missing from the backup, and a per-calendar field of the
  wrong type falls back to its default (tests in `tests/test_backup.py`).

### Verified (by the pytest suite in `tests/`, with TimeTree HTTP mocked and a fake `cloudflared` script)

- Settings are encrypted at rest; legacy plaintext is migrated and deleted; key is stored outside `/data`.
- Wrong key → clean abort, data untouched.
- Login flow, calendar list (deactivated calendars filtered), calendar selection, interval clamping.
- CSRF origin check for every state-changing route.
- Access table: every route against the internal side, the internal side with the padlock closed, and the public side
  (port 8081, `Cf-Ray`, `Cf-Connecting-Ip`) with no area, `ics`, `homepage` or `api` shared, with a correct, wrong or
  missing ICS token; and API tokens through the tunnel with and without the `api` area.
- Settings padlock: first password, unlock, lock, idle timeout, lockout, password change, setup while locked.
- API tokens: shown once, stored as a hash, read and write access, revoke, never from the URL, nothing from outside;
  a table of every route with no, read-only, read-write and unknown token; every route is listed in the tables.
- Tasks, languages and date formats, the waste collection calendar, and background and weather handling.
- Tunnel token extraction from a pasted command, start/stop supervision, token delivered via `TUNNEL_TOKEN` only,
  token absent from HTML and from the encrypted file's plaintext, status `connected`.

### NOT verified — you must check these

1. **Real `cloudflared` failure paths**: error surfacing and behaviour after a token is revoked.
2. **Outlook/Google refresh interval**: subscribing works in both, confirmed by the owner. The refresh interval
   is believed to be hours and not controllable from the server; this was not measured. A subscription
   shows all events in one calendar color. The owner decided against one ICS per label.
3. Scheduler timing and the exporter timeout path have no automated test.
4. **Browsers**: there is no automated browser test. The homepage has been tested in current headless Chromium, and
   by the owner on their screens. Chromium 56 itself was not run here.

---

## 5. Planned work

Planned work is tracked in [GitHub issues](https://github.com/storkakos/daytree/issues). Work in the order their
dependencies give. After a change, update section 4 of this file with what you actually verified.

### Acceptance criteria

- [ ] `docker compose up -d --build` succeeds; container becomes healthy.
- [ ] First start creates `/secrets/secret.key` (600) and `/data/settings.enc`; `grep` for the TimeTree password, ICS token and tunnel token in `/data` and `/secrets` finds nothing in plaintext.
- [ ] Settings → sign-in lists the real calendars; ticking two and saving works; **Sync now** produces one `/data/calendars/<code>.enc` each.
- [ ] Changing the interval in the UI changes the next-sync time without a restart.
- [ ] `GET /ics` → 403 without/with wrong token, 200 with the correct one; `/calendar.ics` → 301 to `/ics`.
- [ ] Area `ics` only: via the public hostname only `/ics?token=…` and `/ping` work; `/`, `/settings`, `/api/status` → 404.
- [ ] Area `homepage`: `/` works read-only (no token, no Settings link, no Sync button); `/settings`, `/api/status` and all POSTs → 404.
- [ ] Area `api`: `/api/tasks` works with a token and gives 401 without one; `/` and `/settings` → 404.
- [ ] Nothing shared: everything on the public side except `/ping` → 404.
- [ ] No password, token or key appears in container logs, HTML responses or process arguments (`ps`).
- [ ] `pytest` passes.
- [ ] Final image runs as non-root and does not contain build tools.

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
- A pull request into `dev` is merged as soon as its checks pass, so the owner can test it on the test box. Check that
  every check reports success (`gh pr checks <n> --json state`) before merging; a piped or filtered watch command can
  hide a failure. Merges into `main` and GitHub releases need the owner's approval.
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

### Model routing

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

### Releases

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
     section 4.
  3. Merge `dev` into `main` by pull request.
  4. Publish a GitHub release for the newest version. Below 1.0.0 name it `vx.y.z (Beta)` and mark it as pre-release.
     From 1.0.0 on name it `vx.y.z` and publish it as a normal release. Use every changelog section since the last
     GitHub release as the text, and add upgrade notes.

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
