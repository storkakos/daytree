"""Backup and restore: a password-encrypted file that moves settings, tasks and the waste calendar."""
import io
import json

import pytest
from conftest import ORIGIN

from daytree import backup, calendars, core, i18n, settings as cfg, status

PASSWORD = "backup password"
WASTE = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\nBEGIN:VEVENT\r\nUID:1\r\nDTSTAMP:20260101T000000Z\r\n"
         "DTSTART;VALUE=DATE:20261105\r\nSUMMARY:Papier\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


@pytest.fixture
def state():
    """An installation with credentials, a task and a waste calendar."""
    cfg.settings.update(email="owner@example.com", password="TT-SECRET", calendars=[calendars.new("timetree", "Family", "fam123")], greeting_name="Sam",
                         tunnel_token="eyJTUNNELSECRET", weather_lat=54.3)
    core.write_encrypted(core.TASKS_FILE, [{"id": "a1", "title": "Buy milk", "done": False}])
    core.write_encrypted(core.WASTE_FILE, {"ics": WASTE})
    yield
    core.TASKS_FILE.unlink(missing_ok=True)
    core.WASTE_FILE.unlink(missing_ok=True)


def download(client, password=PASSWORD, confirm=None):
    return client.post("/settings/backup", data={"password": password, "confirm": confirm or password}, headers=ORIGIN)


def upload(client, raw, password=PASSWORD):
    return client.post("/settings/restore", data={"backup_file": (io.BytesIO(raw), "backup.json"), "password": password},
                       headers=ORIGIN, content_type="multipart/form-data", follow_redirects=True)


def test_download_is_encrypted(client, state):
    r = download(client)
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    assert r.headers["Content-Disposition"].startswith('attachment; filename="daytree-backup-')
    envelope = json.loads(r.data)
    assert envelope["format"] == "daytree-backup" and envelope["version"] == 1 and envelope["kdf"]["name"] == "scrypt"
    for secret in (b"TT-SECRET", b"owner@example.com", b"eyJTUNNELSECRET", b"Buy milk", b"Papier", cfg.settings["token"].encode()):
        assert secret not in r.data


def test_password_rules(client, state):
    r = client.post("/settings/backup", data={"password": "short", "confirm": "short"}, headers=ORIGIN, follow_redirects=True)
    assert b"at least 8" in r.data
    r = client.post("/settings/backup", data={"password": PASSWORD, "confirm": "other one"}, headers=ORIGIN, follow_redirects=True)
    assert b"do not match" in r.data


def test_restore_brings_everything_back(client, state):
    raw = download(client).data
    cfg.settings.update(email="someone@else", password="", greeting_name="", tunnel_token="", weather_lat=None)
    core.write_encrypted(core.TASKS_FILE, [])
    core.WASTE_FILE.unlink()
    r = upload(client, raw)
    assert b"Backup restored." in r.data
    assert cfg.settings["email"] == "owner@example.com" and cfg.settings["password"] == "TT-SECRET"
    assert cfg.settings["tunnel_token"] == "eyJTUNNELSECRET" and cfg.settings["weather_lat"] == 54.3
    assert core.read_encrypted(core.TASKS_FILE) == [{"id": "a1", "title": "Buy milk", "done": False}]
    assert core.read_encrypted(core.WASTE_FILE) == {"ics": WASTE}
    assert b"TT-SECRET" not in core.SETTINGS_FILE.read_bytes()


def test_backup_without_waste_removes_it(client, state):
    core.WASTE_FILE.unlink()
    raw = download(client).data
    core.write_encrypted(core.WASTE_FILE, {"ics": WASTE})
    upload(client, raw)
    assert not core.WASTE_FILE.exists()


def unchanged(client, raw, password, message):
    before = (dict(cfg.settings), core.TASKS_FILE.read_bytes(), core.WASTE_FILE.read_bytes())
    r = upload(client, raw, password)
    assert message.encode() in r.data, r.data[:300]
    assert (dict(cfg.settings), core.TASKS_FILE.read_bytes(), core.WASTE_FILE.read_bytes()) == before


def test_wrong_password_changes_nothing(client, state):
    unchanged(client, download(client).data, "wrong password", "Wrong password, or the file is damaged.")


@pytest.mark.parametrize("raw", [b"not json", b"{}", json.dumps({"format": "other"}).encode(), b"x" * (backup.MAX_BYTES + 1)])
def test_other_files_change_nothing(client, state, raw):
    r = upload(client, raw)
    assert b"not a Daytree backup" in r.data or b"too large" in r.data


def test_expensive_key_parameters_are_refused(client, state):
    envelope = json.loads(download(client).data)
    envelope["kdf"]["n"] = 2 ** 22
    unchanged(client, json.dumps(envelope).encode(), PASSWORD, "This is not a Daytree backup.")


@pytest.mark.parametrize("change", [
    {"settings": "not a dict"}, {"settings": {"interval_minutes": "often"}}, {"settings": {"tasks_enabled": "yes"}},
    {"tasks": [{"id": "x", "title": "", "done": False}]}, {"tasks": [{"id": 1, "title": "x", "done": False}]},
    {"waste": "not a calendar"},
])
def test_damaged_content_changes_nothing(client, state, change):
    content = {"settings": dict(cfg.settings), "tasks": [], "waste": None}
    content.update(change)
    n, r, p = backup.SCRYPT
    salt = b"s" * 16
    data = backup._fernet(PASSWORD, salt, n, r, p).encrypt(json.dumps(content).encode()).decode()
    raw = json.dumps({"format": "daytree-backup", "version": 1, "kdf": {"name": "scrypt", "n": n, "r": r, "p": p,
                                                                         "salt": salt.hex()}, "data": data}).encode()
    unchanged(client, raw, PASSWORD, "The backup is incomplete.")


def test_old_settings_in_a_backup_are_brought_up_to_date(client, state):
    content = {"settings": {"email": "a@b.de", "public_mode": "dashboard", "interval_minutes": 7}, "tasks": [], "waste": None}
    backup.restore(backup._checked(content))
    assert cfg.settings["public_areas"] == ["ics", "homepage"] and cfg.settings["interval_minutes"] == 30
    assert "public_mode" not in cfg.settings and cfg.settings["token"]


def test_messages_are_translated():
    for text in ("This is not a Daytree backup.", "Wrong password, or the file is damaged.", "The backup is incomplete.",
                 "The file is too large."):
        assert text in i18n.GERMAN


def test_restore_removes_calendars_missing_from_the_backup(client, state):
    from daytree import sync
    raw = download(client).data
    cfg.settings["calendars"].append(calendars.new("file", "Gone", "gone1"))
    calendars.save("gone1", "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
    status.state.setdefault("sources", {})["gone1"] = {"ok": True}
    assert core.calendar_file("gone1").exists()
    upload(client, raw)
    assert not core.calendar_file("gone1").exists()
    assert "gone1" not in status.state.get("sources", {})


def test_restored_calendar_fields_of_the_wrong_type_fall_back():
    source = calendars.new("url", "Feed", "feed1", url="https://example.com/a.ics")
    source.update(tag="yes", homepage=1, feed="no", color=5, token=7, interval_minutes="soon")
    broken = calendars.new("file", "Broken", "bad id")
    new, dirty = cfg.normalize({"timetree_offer": [], "calendars": [source, broken]})
    assert dirty
    assert [s["id"] for s in new["calendars"]] == ["feed1"]
    got = new["calendars"][0]
    assert got["tag"] is False and got["homepage"] is True and got["feed"] is True and got["color"] == ""
    assert isinstance(got["token"], str) and got["token"]
    assert got["interval_minutes"] == cfg.clamp(calendars.URL_MINUTES)


def test_restored_values_outside_the_allowed_ones_are_limited(client, state):
    """Issue #109: an unknown font broke the homepage; numbers and choices follow the settings form's limits."""
    content = {"settings": {"font_family": "comic", "upcoming_days": 999, "appearance": "neon", "time_format": "13",
                            "clock_size": 5000, "font_weight": 1, "background_color": "red", "language": "xx"},
               "tasks": [], "waste": None}
    backup.restore(backup._checked(content))
    s = cfg.settings
    assert s["font_family"] == "system" and s["appearance"] == "auto" and s["time_format"] == "24"
    assert s["language"] == "auto" and s["background_color"] == cfg.DEFAULTS["background_color"]
    assert s["upcoming_days"] == 14 and s["clock_size"] == 200 and s["font_weight"] == 300
    assert client.get("/").status_code == 200 and client.get("/kiosk").status_code == 200


def test_restore_still_refuses_values_of_the_wrong_type():
    with pytest.raises(backup.BackupError):
        backup._checked({"settings": {"font_family": 5}, "tasks": [], "waste": None})
    with pytest.raises(backup.BackupError):
        backup._checked({"settings": {"upcoming_days": "many"}, "tasks": [], "waste": None})


def test_choices_match_what_the_homepage_knows():
    from daytree import display
    assert cfg.choices("font_family") == tuple(display.FONTS)
    assert cfg.choices("background_every") == (*display.BACKGROUND_SECONDS, "custom")
