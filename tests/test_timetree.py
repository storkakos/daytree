"""The TimeTree module: sign-in and the TimeTree offer, the export, and how a Sync uses it (#171)."""
import subprocess
from unittest import mock

from conftest import use_calendar

from daytree import calendars, settings as cfg, status, sync, timetree


class Resp:
    def __init__(self, code, js=None, cookies=None):
        self.status_code, self._js, self.cookies, self.text = code, js or {}, cookies or {}, "x"

    def json(self):
        return self._js


def test_sign_in_returns_the_active_calendars():
    offer = {"calendars": [{"name": "Family", "alias_code": "fam123", "deactivated_at": None},
                           {"name": None, "alias_code": "work9", "deactivated_at": None},
                           {"name": "Old", "alias_code": "old1", "deactivated_at": 1}]}
    with mock.patch("requests.put", return_value=Resp(200, cookies={"_session_id": "S"})), \
            mock.patch("requests.Session.get", return_value=Resp(200, offer)):
        assert timetree.sign_in("a@b.de", "pw") == [{"name": "Family", "code": "fam123"},
                                                    {"name": "Unnamed", "code": "work9"}]


def test_the_password_reaches_only_the_child_environment(monkeypatch):
    use_calendar(None, "fam123", "Family")
    cfg.settings.update(email="a@b.de", password="SECRET-PW-42")
    monkeypatch.setenv("SECRET_KEY", "app-key")
    seen = {}

    def exporter(args, **kwargs):
        seen.update(args=args, kwargs=kwargs)
        with open(args[args.index("-o") + 1], "w") as out:
            out.write("BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n")
        return subprocess.CompletedProcess(args, 0, "", "")

    assert timetree.export(calendars.timetree()[0], run=exporter) is None
    env = seen["kwargs"]["env"]
    assert env["TIMETREE_PASSWORD"] == "SECRET-PW-42" and env["TIMETREE_EMAIL"] == "a@b.de"
    assert "SECRET_KEY" not in env and seen["kwargs"]["stdin"] is subprocess.DEVNULL
    assert not any("SECRET-PW-42" in str(a) for a in seen["args"])
    assert all("SECRET-PW-42" not in str(v) for k, v in seen["kwargs"].items() if k != "env")


def test_a_failed_export_returns_the_last_lines():
    use_calendar(None, "fam123", "Family")
    cfg.settings.update(email="a@b.de", password="pw")
    failing = mock.MagicMock(return_value=mock.MagicMock(returncode=1, stderr="a\nb\nc\nd", stdout=""))
    assert timetree.export(calendars.timetree()[0], run=failing) == "b | c | d"


def test_a_sync_can_use_a_fake_timetree_module(monkeypatch):
    use_calendar(None, "fam123", "Family")
    exported = []

    class FakeTimeTree:
        @staticmethod
        def ready():
            return True

        @staticmethod
        def export(calendar, run=None, timeout=None):
            exported.append(calendar["id"])
            return "Calendar not found"

    monkeypatch.setattr(sync, "timetree", FakeTimeTree)
    sync.run_sync()
    assert exported == ["fam123"]
    assert status.state["ok"] is False and status.state["message"] == "Calendar not found"


def test_a_sync_without_credentials_asks_for_them(monkeypatch):
    monkeypatch.setattr(sync, "timetree", mock.MagicMock(ready=lambda: False))
    sync.run_sync()
    assert status.state["message"] == "Please configure credentials and calendar under Settings"
