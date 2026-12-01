"""Sync status: the result of the last TimeTree sync and of each Calendar's last fetch, kept in memory and stored in
`state.json`. Sync, the refresh and the Calendars module record results here and readers ask for a summary. The
notification flag lives in the same file for now and is handled by `notify`. No Flask."""
import copy
import json
from datetime import datetime, timezone

from daytree.core import DATA, STATE_FILE

state = {"last_run": None, "last_success": None, "ok": None, "message": "No sync yet", "events": 0}
_INTERNAL = ("alerted",)


def now():
    """The default clock. Callers and tests can pass their own time instead."""
    return datetime.now(timezone.utc)


def stamp(when=None):
    return (when or now()).isoformat(timespec="seconds")


def started(when=None):
    """Notes that a sync run began."""
    state["last_run"] = stamp(when)


def record(ok, message, events=None, when=None):
    """Records the result of a TimeTree sync: ok or a failure message, and the event count when known."""
    state.update(ok=ok, message=message)
    if events is not None:
        state["events"] = events
    if ok:
        state["last_success"] = stamp(when)


def record_calendar(calendar_id, format=None, error=None, when=None):
    """Records the result of fetching a Calendar: its detected format when it worked, else the error (which must never
    carry the Calendar's address). Returns the error or None."""
    when = when or now()
    result = state.setdefault("sources", {}).setdefault(calendar_id, {})
    result["last_run"] = when.timestamp()
    if error is None:
        result.update(ok=True, message="OK", last_success=stamp(when), format=format)
    else:
        result.update(ok=False, message=error)
    save()
    return error


def calendar_ids():
    """The ids of the Calendars that have a recorded status."""
    return set(state.get("sources", {}))


def calendar_status(calendar_id):
    """A copy of one Calendar's status, empty when it has none."""
    return copy.deepcopy(state.get("sources", {}).get(calendar_id, {}))


def last_fetch(calendar_id):
    """When the Calendar was last fetched, as a timestamp (0 when never)."""
    return state.get("sources", {}).get(calendar_id, {}).get("last_run", 0)


def forget(calendar_id):
    """Drops a Calendar's status."""
    state.get("sources", {}).pop(calendar_id, None)
    save()


def summary():
    """A read-only copy of the status for the settings page and the API, without internal bookkeeping."""
    return {k: copy.deepcopy(v) for k, v in state.items() if k not in _INTERNAL}


def save():
    DATA.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state))


def load():
    """Loads `state.json` when it exists and can be read. Keys from older files are kept as they are."""
    if STATE_FILE.exists():
        try:
            state.update(json.loads(STATE_FILE.read_text()))
        except Exception:  # noqa: BLE001
            pass
