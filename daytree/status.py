"""Sync status: the result of the last TimeTree sync, kept in memory and stored in `state.json`. Sync records its
result here and readers ask for a summary. The per-calendar fetch results and the notification flag live in the same
file for now and are handled by their own callers. No Flask."""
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
