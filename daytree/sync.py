"""Fetching: the TimeTree export, calendars from files and URLs, the ICS repair and the scheduler. Fetched events go
to the Calendars module to store.

The Sync timing lives here too: `request()` asks for a Sync (restarts the interval and starts it unless one runs),
`running()` and `next_due_at()` answer the settings page and the API, and `due(now)` decides from a passed-in time.
The scheduler thread is a thin loop around `tick(now)`. The exporter is reached through `run` (default
`subprocess.run`) with a timeout that tests can pass in."""
import os
import re
import subprocess
import threading
import time
from datetime import date, datetime, timedelta, timezone

import requests
from icalendar import Calendar

from daytree import VERSION, calendars, notify, pages, status
from daytree.core import DATA
from daytree.settings import effective_timezone, settings

MAX_SOURCE_BYTES = 5 * 1024 * 1024
fetch_lock = threading.Lock()  # one URL fetch at a time

lock = threading.Lock()          # one sync at a time
next_due = 0.0
EXPORT_TIMEOUT = 600             # seconds; the message below names it
TIMEOUT_MESSAGE = "Timed out after 10 minutes"


# ---------------------------------------------------------------- TimeTree
def fetch_calendars(email, password):
    """Log in to TimeTree and list the active calendars (same API calls as the exporter uses)."""
    from timetree_exporter.api.auth import login
    from timetree_exporter.api.calendar import TimeTreeCalendar

    session_id = login(email, password)
    if not session_id:
        raise RuntimeError("Login returned no session")
    metas = TimeTreeCalendar(session_id).get_metadata()
    return [
        {"name": m.get("name") or "Unnamed", "code": m["alias_code"]}
        for m in metas
        if m.get("deactivated_at") is None and m.get("alias_code")
    ]


_ALLDAY_RE = re.compile(
    rb"^(DTSTART|DTEND|EXDATE|RDATE|RECURRENCE-ID)(?![^:\r\n]*VALUE=)([^:\r\n]*):(\d{8}(?:,\d{8})*)(?=\r?$)", re.M
)


def fix_ics(raw, name=""):
    """Repair defects in the exporter's output: all-day dates lack VALUE=DATE (invalid per RFC 5545), and
    VTIMEZONE only covers the stored start dates, so recurrences miss daylight saving time. Also adds the
    headers calendar subscriptions expect and drops COLOR, which strict RFC 5545 parsers do not know."""
    raw = _ALLDAY_RE.sub(rb"\1\2;VALUE=DATE:\3", raw)
    try:
        cal = Calendar.from_ical(raw)
        cal.subcomponents = [c for c in cal.subcomponents if c.name != "VTIMEZONE"]
        starts = [e.decoded("DTSTART") for e in cal.walk("VEVENT")]
        dates = [s.date() if isinstance(s, datetime) else s for s in starts]
        last = date.today() + timedelta(days=3650)
        cal.add_missing_timezones(min(dates, default=date.today()) - timedelta(days=1), last)
        for tz in cal.walk("VTIMEZONE"):
            tz.pop("COMMENT", None)
        for event in cal.walk("VEVENT"):
            event.pop("COLOR", None)
        cal["CALSCALE"] = "GREGORIAN"
        cal["METHOD"] = "PUBLISH"
        if name:
            cal["X-WR-CALNAME"] = name
        return cal.to_ical()
    except Exception:  # noqa: BLE001
        return raw


def event_colors(raw):
    """TimeTree colors by event UID. The published feed has no COLOR, so the homepage keeps them separately."""
    colors = {}
    for block in raw.replace(b"\r\n ", b"").decode("utf-8", "replace").split("BEGIN:VEVENT")[1:]:
        uid = re.search(r"^UID:(.+?)\r?$", block, re.M)
        color = re.search(r"^COLOR:(#[0-9a-fA-F]{6})\r?$", block, re.M)
        if uid and color:
            colors[uid.group(1)] = color.group(1)
    return colors


def _export(calendar, env, run, timeout):
    """Run timetree-exporter for one calendar and store it only on success. Returns None or the error."""
    tmp = DATA / "timetree.tmp.ics"
    tmp.unlink(missing_ok=True)
    try:
        res = run(
            ["timetree-exporter", "-c", calendar["id"], "-o", str(tmp)],
            env=env, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
        )
        if res.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
            raw = tmp.read_bytes()
            calendars.save(calendar["id"], fix_ics(raw, calendar["name"]).decode("utf-8", "replace"), event_colors(raw))
            return None
        err = (res.stderr or res.stdout or "unknown error").strip().splitlines()[-3:]
        return " | ".join(err)
    except subprocess.TimeoutExpired:
        return TIMEOUT_MESSAGE
    except Exception as e:  # noqa: BLE001
        return str(e)
    finally:
        tmp.unlink(missing_ok=True)


def run_sync(run=None, timeout=EXPORT_TIMEOUT):
    """Export the selected TimeTree calendars one after the other. A calendar that fails keeps its last data.
    `run` replaces `subprocess.run` for the exporter, `timeout` its limit in seconds (tests pass both)."""
    run = run or subprocess.run
    if not lock.acquire(blocking=False):
        return
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        status.started()
        s, timetree_calendars = settings, calendars.timetree()
        if not s["email"] or not s["password"] or not timetree_calendars:
            status.record(False, "Please configure credentials and calendar under Settings")
            return
        # Credentials go to the child process via its environment only - never argv, never disk.
        env = {**os.environ, "TIMETREE_EMAIL": s["email"], "TIMETREE_PASSWORD": s["password"]}
        env.pop("SECRET_KEY", None)
        errors = []
        for calendar in timetree_calendars:
            error = _export(calendar, env, run, timeout)
            if error:
                errors.append(f"{calendar['name']}: {error}" if len(timetree_calendars) > 1 else error)
        calendars.drop_missing()
        if errors:
            status.record(False, " | ".join(errors)[:300], events=calendars.count_events())
        else:
            status.record(True, "OK", events=calendars.count_events())
    finally:
        notify.after_sync()
        status.save()
        lock.release()


# ---------------------------------------------------------------- calendars from files and URLs
def store_calendar(calendar, raw):
    """Stores an uploaded or fetched calendar. Raises ValueError if it is not one."""
    try:
        if Calendar.from_ical(raw.decode("utf-8-sig", "replace")).name != "VCALENDAR":
            raise ValueError
    except ValueError:
        raise ValueError("The file is not a usable calendar.")
    calendars.save(calendar["id"], fix_ics(raw, calendar["name"]).decode("utf-8", "replace"), event_colors(raw))


def fetch_url(calendar):
    """Downloads a URL calendar and stores it. Recognizes an ICS file or an events web page (see pages.py) by its
    content and returns which one it was: "ics" or "page"."""
    url = calendar["url"]
    if url.lower().startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    raw = download(url)
    if raw.decode("utf-8-sig", "replace").lstrip()[:15].upper() == "BEGIN:VCALENDAR":
        store_calendar(calendar, raw)
        return "ics"
    store_calendar(calendar, pages.to_ics(pages.read(url, raw, download), effective_timezone()))
    return "page"


def download(url):
    """The body at url, at most MAX_SOURCE_BYTES. Errors never contain the URL, which can hold a private token."""
    try:
        with requests.get(url, timeout=30, stream=True, headers={"User-Agent": f"Daytree/{VERSION}"}) as response:
            if response.status_code != 200:
                raise ValueError(f"HTTP {response.status_code}")
            raw = response.raw.read(MAX_SOURCE_BYTES + 1, decode_content=True)
    except ValueError:
        raise
    except requests.Timeout:
        raise ValueError("The server did not answer in time.") from None
    except Exception:  # noqa: BLE001 - also errors while reading the body; the message must not carry the URL
        raise ValueError("The server could not be reached.") from None
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("The file is too large.")
    return raw


def refresh(calendar):
    """Fetches one URL calendar now and notes the result for the settings. Returns the error or None."""
    with fetch_lock:
        try:
            return status.record_calendar(calendar["id"], format=fetch_url(calendar))
        except ValueError as e:
            return status.record_calendar(calendar["id"], error=str(e))


def refresh_due(now=None):
    """Fetches every URL calendar whose interval has passed since its last attempt."""
    now = now or time.time()
    for calendar in calendars.subscribed():
        last = status.last_fetch(calendar["id"])
        if now >= last + calendar["interval_minutes"] * 60:
            refresh(calendar)


# ---------------------------------------------------------------- Sync timing
def running():
    """Whether a Sync is running now."""
    return lock.locked()


def next_due_at():
    """When the next Sync is due (a timestamp), or None before the scheduler has started."""
    return next_due or None


def due(now):
    """Whether a Sync is due at `now`."""
    return now >= next_due


def restart_interval(now=None):
    """The next Sync is due one interval after `now`; a changed interval takes effect at once."""
    global next_due
    next_due = (now if now is not None else time.time()) + settings["interval_minutes"] * 60


def request(now=None):
    """Asks for a Sync: restarts the interval and starts a Sync in the background unless one is running. Returns
    whether one was started."""
    restart_interval(now)
    if running():
        return False
    start_in_background()
    return True


def tick(now):
    """One round of the scheduler: the Sync if it is due, then every due Fetch."""
    if due(now):
        restart_interval(now)
        run_sync()
    try:
        refresh_due()  # the Sync may have taken minutes
    except Exception:  # noqa: BLE001 - one broken calendar must not stop the scheduler
        pass


def scheduler():
    """Every 10 s ask whether a Sync or Fetch is due; the first Sync runs right after the start."""
    global next_due
    time.sleep(3)
    next_due = time.time()
    while True:
        tick(time.time())
        time.sleep(10)


def start_in_background():
    """A sync requested from the settings, without waiting for it."""
    threading.Thread(target=run_sync, daemon=True).start()
