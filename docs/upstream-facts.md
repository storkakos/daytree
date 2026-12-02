# Facts learned about upstream tools

Moved out of `AGENTS.md` section 3. Read it before touching the TimeTree export, `fix_ics()` or the `cloudflared` supervisor.

- `timetree-exporter` (PyPI, MIT, Python ≥ 3.11, uses an **unofficial** TimeTree web API):
  - CLI: `timetree-exporter -c <calendar_code> -o <file.ics>`; reads `TIMETREE_EMAIL` / `TIMETREE_PASSWORD`.
  - If the calendar code is not found it falls back to an **interactive prompt** → the app runs it
    with `stdin=DEVNULL` so it fails instead of hanging.
  - The app imports `timetree_exporter.api.auth.login` and `timetree_exporter.api.calendar.TimeTreeCalendar.get_metadata()`
    to list calendars (fields used: `name`, `alias_code`, `deactivated_at`).
  - Accounts without an e-mail/password (Google/Apple-only login) cannot log in.
  - Upstream warns about rate limiting and API breakage; keep the minimum interval conservative.
  - Version 1.0.0 writes all-day dates without `VALUE=DATE` and a VTIMEZONE that only covers the stored
    start dates. `fix_ics()` in `daytree/calendars.py` repairs both after every export and also adds `CALSCALE`, `METHOD`
    and `X-WR-CALNAME` and removes `COLOR`. Keep the header changes when upstream fixes the defects.
- Every `/ics`, `/ics/<id>` and `/calendar.ics` request is logged with method, status and user agent, never with the query string.
- `cloudflared` official image: binary at `/usr/local/bin/cloudflared`, built with `CGO_ENABLED=0`
  (static → runs on Alpine); reads `TUNNEL_TOKEN` from the environment; logs the line
  `Registered tunnel connection` when a connection is established (used for the "connected" status).
- `gottfried1980/timetable-docker` is a separate TV/kiosk dashboard with its own TimeTree sync
  (session cookie, German UI). It is **not integrated**.

---
