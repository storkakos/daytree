"""Fetching: the TimeTree export, the Fetch of Subscribed calendars and the scheduler. Fetched bytes go to the
Calendars module, which repairs and stores them.

The Sync timing lives here too: `request()` asks for a Sync (restarts the interval and starts it unless one runs),
`running()` and `next_due_at()` answer the settings page and the API, and `due(now)` decides from a passed-in time.
The scheduler thread is a thin loop around `tick(now)`. The exporter is reached through `run` (default
`subprocess.run`) with a timeout that tests can pass in."""
import os
import subprocess
import threading
import time

import requests

from daytree import VERSION, calendars, notify, pages, status
from daytree.core import DATA
from daytree.settings import effective_timezone, settings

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
            calendars.store(calendar, tmp.read_bytes(), check=False)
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


# ---------------------------------------------------------------- Fetch of Subscribed calendars
def fetch_url(calendar):
    """Downloads a URL calendar and stores it. Recognizes an ICS file or an events web page (see pages.py) by its
    content and returns which one it was: "ics" or "page"."""
    url = calendar["url"]
    if url.lower().startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    raw = download(url)
    if raw.decode("utf-8-sig", "replace").lstrip()[:15].upper() == "BEGIN:VCALENDAR":
        calendars.store(calendar, raw)
        return "ics"
    calendars.store(calendar, pages.to_ics(pages.read(url, raw, download), effective_timezone()))
    return "page"


def download(url):
    """The body at url, at most the Calendars module's MAX_BYTES. Errors never contain the URL, which can hold a private token."""
    try:
        with requests.get(url, timeout=30, stream=True, headers={"User-Agent": f"Daytree/{VERSION}"}) as response:
            if response.status_code != 200:
                raise ValueError(f"HTTP {response.status_code}")
            raw = response.raw.read(calendars.MAX_BYTES + 1, decode_content=True)
    except ValueError:
        raise
    except requests.Timeout:
        raise ValueError("The server did not answer in time.") from None
    except Exception:  # noqa: BLE001 - also errors while reading the body; the message must not carry the URL
        raise ValueError("The server could not be reached.") from None
    if len(raw) > calendars.MAX_BYTES:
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
