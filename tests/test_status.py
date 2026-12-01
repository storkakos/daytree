"""The sync status module: recording, the summary, and storage in state.json, with the time passed in."""
import json
from datetime import datetime, timezone

import pytest

from daytree import core, status

T1 = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)
T2 = datetime(2026, 12, 1, 11, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def clean():
    saved = {k: (dict(v) if isinstance(v, dict) else v) for k, v in status.state.items()}
    status.state.clear()
    status.state.update(last_run=None, last_success=None, ok=None, message="No sync yet", events=0)
    yield
    status.state.clear()
    status.state.update(saved)
    core.STATE_FILE.unlink(missing_ok=True)


def test_starts_empty():
    s = status.summary()
    assert s == {"last_run": None, "last_success": None, "ok": None, "message": "No sync yet", "events": 0}


def test_record_success():
    status.started(T1)
    status.record(True, "OK", events=7, when=T1)
    s = status.summary()
    assert s["ok"] is True and s["message"] == "OK" and s["events"] == 7
    assert s["last_run"] == s["last_success"] == "2026-12-01T08:00:00+00:00"


def test_failure_keeps_last_success():
    status.record(True, "OK", events=7, when=T1)
    status.started(T2)
    status.record(False, "Login failed", events=7, when=T2)
    s = status.summary()
    assert s["ok"] is False and s["message"] == "Login failed"
    assert s["last_success"] == "2026-12-01T08:00:00+00:00" and s["last_run"] == "2026-12-01T11:00:00+00:00"


def test_failure_without_count_keeps_events():
    status.record(True, "OK", events=3, when=T1)
    status.record(False, "Please configure")
    assert status.summary()["events"] == 3


def test_summary_hides_alert_flag_and_is_a_copy():
    status.state["alerted"] = True
    status.state["sources"] = {"a": {"ok": True}}
    s = status.summary()
    assert "alerted" not in s
    s["sources"]["a"]["ok"] = False
    s["ok"] = "changed"
    assert status.state["sources"]["a"]["ok"] is True and status.state["ok"] is None


def test_save_and_reload():
    status.record(False, "Boom", events=2, when=T1)
    status.state["alerted"] = True
    status.save()
    status.state.clear()
    status.load()
    assert status.state["message"] == "Boom" and status.state["alerted"] is True and status.state["events"] == 2


def test_old_file_loads_and_unknown_keys_are_kept():
    core.STATE_FILE.write_text(json.dumps({"last_run": "x", "ok": True, "message": "OK", "legacy": 1}))
    status.load()
    assert status.summary()["ok"] is True and status.summary()["events"] == 0


def test_broken_file_is_ignored():
    core.STATE_FILE.write_text("{not json")
    status.load()
    assert status.summary()["message"] == "No sync yet"


def test_record_calendar_ok_and_failure(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    monkeypatch.setattr(status, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(status, "DATA", tmp_path)
    status.state.pop("sources", None)
    when = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    assert status.record_calendar("c1", format="ics", when=when) is None
    got = status.calendar_status("c1")
    assert got["ok"] is True and got["format"] == "ics" and got["last_success"] == "2026-12-01T08:00:00+00:00"
    assert status.last_fetch("c1") == when.timestamp()
    assert status.record_calendar("c1", error="The server could not be reached.", when=when) == "The server could not be reached."
    got = status.calendar_status("c1")
    assert got["ok"] is False and got["message"] == "The server could not be reached."
    assert "https://" not in (tmp_path / "state.json").read_text()


def test_forget_and_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(status, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(status, "DATA", tmp_path)
    status.state.pop("sources", None)
    status.record_calendar("a", format="page")
    status.record_calendar("b", format="ics")
    status.forget("a")
    status.state.pop("sources")
    status.load()
    assert status.calendar_ids() == {"b"} and status.calendar_status("a") == {}
    assert status.last_fetch("a") == 0
