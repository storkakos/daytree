"""Stale data on the homepage and notifications when syncs fail or recover."""
import json
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest
from conftest import ORIGIN

from daytree import calendars, core, display, notify, sync, settings as cfg, status

NTFY = "https://ntfy.example.com/daytree-secret-topic"


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    cfg.settings.update(calendars=[calendars.new("timetree", "Family", "fam123")], interval_minutes=180, language="en")
    saved = dict(status.state)
    yield
    status.state.clear()
    status.state.update(saved)


def synced(minutes_ago, ok=True):
    when = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    status.state.update(ok=ok, last_success=when.isoformat(timespec="seconds"))


def test_freshness_note_over_http(client):
    synced(20, False)
    assert client.get("/api/events", headers={"Accept-Language": "en"}).get_json()["stale"] == "Last updated 20 min ago"
    synced(10, True)
    assert client.get("/api/events").get_json()["stale"] == ""


NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def at(minutes_ago, ok):
    status.state.update(ok=ok, last_success=(NOW - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds"))


@pytest.mark.parametrize("minutes, ok, expected", [
    (10, True, None), (6 * 60 + 29, True, None),
    (6 * 60 + 31, True, ("age", 391)),
    (20, False, ("age", 20)),
    (3 * 24 * 60, False, ("age", 4320)),
])
def test_staleness(minutes, ok, expected):
    at(minutes, ok)
    assert status.staleness(180, when=NOW) == expected


def test_staleness_before_the_first_success():
    status.state.update(ok=None, last_success=None)
    assert status.staleness(180, when=NOW) is None
    status.state["ok"] = False
    assert status.staleness(180, when=NOW) == ("never", 0)


def test_notice_sequence():
    status.state.update(ok=False, alerted=False)
    assert status.notice_due(True) == "failure"
    status.delivered("failure")
    assert status.notice_due(True) is None
    status.state["ok"] = True
    assert status.notice_due(True) == "recovery"
    status.delivered("recovery")
    assert status.notice_due(True) is None
    status.state["ok"] = False
    assert status.notice_due(True) == "failure"      # a not delivered notice stays due


def test_nothing_due_without_address_or_setup():
    status.state.update(ok=False, alerted=True)
    assert status.notice_due(False) is None and status.state["alerted"] is False


def test_freshness_before_the_first_success(client):
    status.state.update(ok=None, last_success=None)
    assert client.get("/api/events").get_json()["stale"] == ""
    status.state["ok"] = False
    assert client.get("/api/events", headers={"Accept-Language": "en"}).get_json()["stale"] == "Calendar not updated yet"
    cfg.settings["calendars"] = []                            # not set up: the setup popup explains enough
    assert client.get("/api/events").get_json()["stale"] == ""


def test_homepage_has_the_note_and_its_offline_text(client):
    cfg.settings["language"] = "auto"
    page = client.get("/", headers={"Accept-Language": "de"}).data.decode()
    assert 'id="stale"' in page and "Keine Verbindung zu Daytree" in page


class Sent(list):
    def __call__(self, request, timeout):
        self.append(request)
        return mock.MagicMock()


@pytest.fixture
def sent(monkeypatch):
    calls = Sent()
    monkeypatch.setattr(notify.urllib.request, "urlopen", calls)
    cfg.settings.update(notify_url=NTFY, notify_format="ntfy")
    status.state["alerted"] = False
    return calls


def run(ok):
    status.state["ok"] = ok
    notify.after_sync()


def test_one_message_per_failure_and_one_on_recovery(sent):
    run(False)
    run(False)
    assert len(sent) == 1 and sent[0].full_url == NTFY and sent[0].get_header("Title") == "Daytree: sync failed"
    assert b"could not be synced" in sent[0].data
    run(True)
    run(True)
    assert len(sent) == 2 and sent[1].get_header("Title") == "Daytree: sync works again"
    run(False)
    assert len(sent) == 3


def test_failed_delivery_is_tried_again(sent, monkeypatch):
    monkeypatch.setattr(notify.urllib.request, "urlopen", mock.MagicMock(side_effect=OSError("offline")))
    run(False)
    assert status.state["alerted"] is False
    monkeypatch.setattr(notify.urllib.request, "urlopen", sent)
    run(False)
    assert len(sent) == 1 and status.state["alerted"] is True


def test_json_webhook_and_language(sent):
    cfg.settings.update(notify_format="json", language="de")
    run(False)
    assert sent[0].get_header("Content-type") == "application/json"
    assert json.loads(sent[0].data) == {"title": "Daytree: Sync fehlgeschlagen",
                                        "message": "TimeTree konnte nicht synchronisiert werden. Die Startseite zeigt weiter die letzten Termine."}


def test_nothing_without_address_or_setup(sent):
    cfg.settings["notify_url"] = ""
    run(False)
    cfg.settings.update(notify_url=NTFY, calendars=[])
    run(False)
    assert sent == [] and status.state["alerted"] is False


def test_the_error_itself_is_not_sent(sent):
    status.state["message"] = "Login failed for a@b.de"
    run(False)
    assert b"a@b.de" not in sent[0].data


def test_settings_store_the_address_encrypted(client, sent):
    cfg.settings["notify_url"] = ""
    r = client.post("/settings/notify", data={"notify_url": NTFY, "notify_format": "json"}, headers=ORIGIN)
    assert r.status_code == 302 and cfg.settings["notify_url"] == NTFY and cfg.settings["notify_format"] == "json"
    assert NTFY.encode() not in core.SETTINGS_FILE.read_bytes()
    page = client.get("/settings", headers={"Accept-Language": "en"}).data
    assert NTFY.encode() not in page and b"Address is stored" in page and b"Send test message" in page
    r = client.post("/settings/notify", data={"test": "1", "notify_format": "ntfy"}, headers=ORIGIN, follow_redirects=True)
    assert b"Test message sent." in r.data and len(sent) == 1 and cfg.settings["notify_url"] == NTFY
    client.post("/settings/notify", data={"clear_notify": "1"}, headers=ORIGIN)
    assert cfg.settings["notify_url"] == ""


@pytest.mark.parametrize("url", ["ftp://x", "ntfy.sh/topic", "https://a b", "https://" + "x" * 500])
def test_settings_reject_bad_addresses(client, url):
    r = client.post("/settings/notify", data={"notify_url": url}, headers=ORIGIN, follow_redirects=True)
    assert b"must start with" in r.data and cfg.settings["notify_url"] == ""


def test_run_sync_notifies(sent, monkeypatch, tmp_path):
    """The whole path: a failing exporter run sends one message."""
    monkeypatch.setattr(sync.subprocess, "run", mock.MagicMock(return_value=mock.MagicMock(returncode=1, stderr="boom", stdout="")))
    cfg.settings.update(email="a@b.de", password="x")
    sync.run_sync()
    assert status.state["ok"] is False and len(sent) == 1
