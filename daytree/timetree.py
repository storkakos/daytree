"""TimeTree: the sign-in that lists the TimeTree offer, and the export of one TimeTree calendar.

This is the only code that hands the TimeTree credentials to the exporter, and only through the child's environment
(`TIMETREE_EMAIL`, `TIMETREE_PASSWORD`), never argv or disk; `SECRET_KEY` is removed from it. The exporter runs
non-interactively (stdin closed). It is reached through `run` (default `subprocess.run`) with a timeout, so tests
pass a fake. The exported bytes go to the Calendars module, which repairs and stores them. No Flask."""
import os
import subprocess

from daytree import calendars
from daytree.core import DATA
from daytree.settings import settings

EXPORT_TIMEOUT = 600             # seconds; the message below names it
TIMEOUT_MESSAGE = "Timed out after 10 minutes"


def sign_in(email, password):
    """Sign in to TimeTree and return the TimeTree offer: the active calendars (same API calls as the exporter)."""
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


def ready():
    """Whether credentials are stored and at least one TimeTree calendar is chosen."""
    return bool(settings["email"] and settings["password"] and calendars.timetree())


def _child_env():
    """The exporter's environment: the credentials, without the app's key."""
    env = {**os.environ, "TIMETREE_EMAIL": settings["email"], "TIMETREE_PASSWORD": settings["password"]}
    env.pop("SECRET_KEY", None)
    return env


def export(calendar, run=None, timeout=EXPORT_TIMEOUT):
    """Run timetree-exporter for one TimeTree calendar and store it only on success. Returns None or the error.
    `run` replaces `subprocess.run`, `timeout` its limit in seconds."""
    run = run or subprocess.run
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = DATA / "timetree.tmp.ics"
    tmp.unlink(missing_ok=True)
    try:
        res = run(
            ["timetree-exporter", "-c", calendar["id"], "-o", str(tmp)],
            env=_child_env(), capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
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
