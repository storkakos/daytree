# Verification records

Moved out of `AGENTS.md` section 4. Read it before changing something these records cover, and add a record after every real-app check (`tools/release_check.py` prints the table). The list of what is **not** verified stays in `AGENTS.md`.

The original author worked in a sandbox without a Docker daemon, without access to PyPI and without real TimeTree/Cloudflare credentials.

## Verified on real Docker (2026-11-01, Debian 13, Docker 29.9, `timetree-exporter` 1.0.0)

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

## `tools/release_check.py` against `dev` (2026-12-02, #186)

Real run of the script on `dev` at 0.33.17 (throwaway container, TimeTree test account, two Subscribed calendars, real
waste ICS, Cloudflare test tunnel): 34 passed, 0 failed. The ten failures of its first run were faults of the script,
not the app:

- Cloudflare answered 403 to every public request because of urllib's default `Python-urllib` user agent; the script
  now sends its own.
- The waste calendar's remove button (`value="1"`) was taken for a third Subscribed calendar; only "Update now"
  buttons are read now.
- `/ics/<id>` was called with the main ICS token instead of the Calendar's own token, and `/api/tasks/1` with a task
  that did not exist; the script now uses the Calendar token and adds a task first.
- The HTML check counted the feed tokens and the TimeTree e-mail on the internal settings page, which shows them by
  design. They are allowed there only; every other page is checked for every secret, and a finding names the secret.

## Verified for 0.33.9 in the real app (2026-12-02, Docker, built from `dev`, before the release to `main`)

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

## Verified for 0.33.2 (2026-12-01, pytest only; not run in the real app or on Docker)

- A restore clamps numbers and resets unknown choices to their default with the limits of the settings form (the rules in `daytree/settings.py`, applied by `settings.normalize()`); the homepage and `/kiosk` answer 200 after restoring `font_family: comic` (tests in `tests/test_backup.py`). Wrong types are still refused.

## Verified for 0.33.1 (2026-12-01, pytest only; not run in the real app or on Docker)

- A restore prunes event files and sync status of calendars missing from the backup, and a per-calendar field of the
  wrong type falls back to its default (tests in `tests/test_backup.py`).

## Verified (by the pytest suite in `tests/`, with TimeTree HTTP mocked and a fake `cloudflared` script)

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
