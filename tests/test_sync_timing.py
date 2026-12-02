"""The Sync module's timing: due, request, running, and the exporter timeout (#169)."""
import subprocess
import sys

import pytest
from conftest import use_calendar

from daytree import sync, settings as cfg, status


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(sync, "start_in_background", lambda: calls.append(True))
    monkeypatch.setattr(sync, "next_due", 0.0)
    return calls


def test_due_before_and_after_the_interval(started):
    interval = cfg.settings["interval_minutes"] * 60
    sync.restart_interval(1000.0)
    assert not sync.due(1000.0 + interval - 1)
    assert sync.due(1000.0 + interval)
    assert sync.next_due_at() == 1000.0 + interval


def test_no_next_sync_before_the_scheduler_starts(started):
    assert sync.next_due_at() is None


def test_a_request_restarts_the_interval_and_starts_a_sync(started):
    interval = cfg.settings["interval_minutes"] * 60
    assert sync.due(5000.0)
    assert sync.request(5000.0) is True
    assert started == [True]
    assert not sync.due(5000.0 + interval - 1) and sync.due(5000.0 + interval)


def test_a_request_while_one_runs_starts_none(started):
    with sync.lock:
        assert sync.running()
        assert sync.request(1.0) is False
    assert started == [] and not sync.running()


def test_tick_runs_a_due_sync_and_restarts_the_interval(started, monkeypatch):
    runs = []
    monkeypatch.setattr(sync, "run_sync", lambda: runs.append(True))
    monkeypatch.setattr(sync, "refresh_due", lambda now=None: None)
    interval = cfg.settings["interval_minutes"] * 60
    sync.restart_interval(0.0)
    sync.tick(interval - 1)
    assert runs == []
    sync.tick(interval)
    assert runs == [True] and sync.next_due_at() == 2 * interval


def test_a_hanging_exporter_is_stopped_with_the_timeout_message():
    use_calendar(None, "fam123", "Family")
    cfg.settings.update(email="a@b.de", password="pw")

    def hanging(args, **kwargs):
        return subprocess.run([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)

    sync.run_sync(run=hanging, timeout=0.5)
    assert status.state["ok"] is False and status.state["message"] == "Timed out after 10 minutes"


def test_a_successful_export_is_recorded(tmp_path):
    use_calendar(None, "fam123", "Family")
    cfg.settings.update(email="a@b.de", password="pw")

    def exporter(args, **kwargs):
        with open(args[args.index("-o") + 1], "w") as out:
            out.write("BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n")
        return subprocess.CompletedProcess(args, 0, "", "")

    sync.run_sync(run=exporter)
    assert status.state["ok"] is True and status.state["message"] == "OK"
