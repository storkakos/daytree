"""Sync status: the result of the last TimeTree sync and of each Calendar's last fetch, kept in memory and stored in
`state.json`. Sync, the refresh and the Calendars module record results here and readers ask for a summary. It also
answers how stale the events are and whether a failure or recovery notice is due, and keeps the flag that remembers a
delivered notice. Wording and sending stay with the homepage and `notify`. No Flask."""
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


def staleness(interval_minutes, when=None):
    """How out of date the events may be: None while they are fresh, ("never", 0) when the last sync failed before any
    success, else ("age", minutes) when the last sync failed or the last success is older than two sync intervals
    plus half an hour."""
    last = state["last_success"]
    if last is None:
        return ("never", 0) if state["ok"] is False else None
    age = ((when or now()) - datetime.fromisoformat(last)).total_seconds()
    if state["ok"] is not False and age < interval_minutes * 120 + 1800:
        return None
    return "age", max(1, int(age // 60))


def notice_due(enabled):
    """"failure" or "recovery" when that notice should be sent now, else None. One of each per outage; a notice that
    was not delivered is due again. Without an address or setup (`enabled` False) nothing is due and the memory of a
    delivered notice is cleared."""
    if not enabled:
        state["alerted"] = False
        return None
    if state["ok"] is False and not state.get("alerted"):
        return "failure"
    if state["ok"] and state.get("alerted"):
        return "recovery"
    return None


def delivered(notice):
    """Remembers that a "failure" or "recovery" notice was delivered."""
    state["alerted"] = notice == "failure"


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
