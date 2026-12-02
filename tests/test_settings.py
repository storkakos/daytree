"""The settings pages: TimeTree login, calendar and interval, first-time setup, language, time zone and translations."""
import os
import re
import time
from unittest import mock

import pytest
from conftest import ORIGIN, ROOT

from daytree import calendars, VERSION, core, display, i18n, settings as cfg


class Resp:
    def __init__(self, code, js=None, cookies=None):
        self.status_code, self._js, self.cookies, self.text = code, js or {}, cookies or {}, "x"

    def json(self):
        return self._js


CALENDARS = {"calendars": [{"name": "Family", "alias_code": "fam123", "deactivated_at": None},
                           {"name": None, "alias_code": "work9", "deactivated_at": None},
                           {"name": "Old", "alias_code": "old1", "deactivated_at": 1}]}


def timetree():
    """TimeTree's HTTP calls, answered with a session and the calendar list above."""
    return mock.patch("requests.put", return_value=Resp(200, cookies={"_session_id": "S"})), \
        mock.patch("requests.Session.get", return_value=Resp(200, CALENDARS))


def test_login_lists_active_calendars(client):
    put, get = timetree()
    with put, get:
        r = client.post("/settings/login", data={"email": "a@b.de", "password": ""}, headers=ORIGIN, follow_redirects=True)
    assert b"2 calendars found" in r.data and b"old1" not in r.data and b"<small>work9</small>" in r.data
    assert b"PLAINPW-123" not in core.SETTINGS_FILE.read_bytes()


def test_calendar_and_interval(client):
    cfg.settings["timetree_offer"] = [{"name": "Unnamed", "code": "work9"}]
    client.post("/settings/save", data={"calendar_code": "work9", "interval": "2"}, headers=ORIGIN)
    assert [s["id"] for s in cfg.settings["calendars"]] == ["work9"] and cfg.settings["interval_minutes"] == 30   # clamped
    assert cfg.DEFAULTS["interval_minutes"] == 180
    for sent, stored in (("100", 90), ("1440", 1440), ("9999", 1440)):
        client.post("/settings/save", data={"interval": sent}, headers=ORIGIN)
        assert cfg.settings["interval_minutes"] == stored, sent
    page = client.get("/settings", headers={"Accept-Language": "en"}).data
    assert b'<option value="30" >0.5 h</option>' in page and b'<option value="1440" selected>24 h</option>' in page
    assert page.count(b"<option value=") >= 48 and b"Every 24 h" in page
    assert VERSION.encode() in page and b'class="about"' in page


def test_new_ics_token(client):
    old = cfg.settings["token"]
    client.post("/settings/save", data={"interval": "180", "new_token": "1"}, headers=ORIGIN)
    assert cfg.settings["token"] != old and cfg.settings["token"].encode() in client.get("/settings").data


def test_first_time_setup(client):
    cfg.settings.update(calendars=[calendars.new("timetree", "Family", "fam123")])
    page = client.get("/").data
    assert b'id="setup"' not in page and b'id="gear"' in page and b'href="/settings"' in page
    cfg.settings.update(email="", password="", calendars=[], timetree_offer=[])
    page = client.get("/", headers={"Accept-Language": "en"}).data
    assert b'id="setup"' in page and b"Step 1 of 2" in page and b'id="gear"' not in page
    put, get = timetree()
    with put, get:
        r = client.post("/settings/login", data={"email": "a@b.de", "password": "PLAINPW-123", "setup": "1"}, headers=ORIGIN)
    assert r.status_code == 302 and r.location.endswith("/") and cfg.settings["calendars"] == []
    assert b"Step 2 of 2" in client.get("/", headers={"Accept-Language": "en"}).data
    r = client.post("/settings/save", data={"calendar_code": "fam123", "interval": "180", "setup": "1"}, headers=ORIGIN)
    assert r.location.endswith("/") and [s["id"] for s in cfg.settings["calendars"]] == ["fam123"]
    assert b'id="setup"' not in client.get("/").data


def test_language_follows_browser_then_setting(client):
    page = client.get("/", headers={"Accept-Language": "de-DE,de;q=0.9"}).data.decode()
    assert 'lang="de"' in page and "Heute" in page and "Aufgaben" in page
    assert b"Today" in client.get("/", headers={"Accept-Language": "fr"}).data     # English is the fallback
    client.post("/settings/display", data={"language": "de"}, headers=ORIGIN)
    page = client.get("/settings", headers={"Accept-Language": "en"}).data.decode()
    assert "Einstellungen" in page and "0,5 Std." in page                          # the setting overrides the browser
    cfg.settings["language"] = "auto"
    client.set_cookie("lang", "de")
    assert client.get("/api/config", headers={"Accept-Language": "en"}).get_json()["language"] == "de"
    client.delete_cookie("lang")
    assert client.get("/api/config", headers={"Accept-Language": "en"}).get_json()["language"] == "en"


def test_time_zone_and_formats(client):
    form = {"timezone": "Asia/Tokyo", "time_format": "12", "date_style": "numeric"}
    assert client.post("/settings/display", data=form, headers=ORIGIN).status_code == 302
    assert os.environ["TZ"] == "Asia/Tokyo"
    if hasattr(time, "tzset"):
        assert time.tzname[0] == "JST"
    page = client.get("/").data.decode()
    assert '"hour12": true' in page and '"timeZone": "Asia/Tokyo"' in page and '"dateStyle": "numeric"' in page
    assert b'id="tasks"' not in client.get("/").data and b"/api/tasks" not in client.get("/").data   # tasks switch off
    client.post("/settings/display", data={"timezone": "", "tasks_enabled": "1"}, headers=ORIGIN)
    assert cfg.settings["timezone"] == "" and b'id="tasks"' in client.get("/").data


@pytest.mark.parametrize("bad", [{"timezone": "Mars/Base"}, {"language": "xx"}, {"background_color": "red"}, {"font_family": "x"},
                                 {"background_every": "x"}, {"clock_size": "abc"}, {"weather_forecast": "minutes"}])
def test_display_settings_validated(client, bad):
    assert client.post("/settings/display", data={"tasks_enabled": "1", **bad}, headers=ORIGIN).status_code == 400


def test_display_numbers_clamped(client):
    client.post("/settings/display", data={"tasks_enabled": "1", "clock_size": "9999"}, headers=ORIGIN)
    assert cfg.settings["clock_size"] == 200
    client.post("/settings/display", data={"tasks_enabled": "1", "background_every": "custom", "background_minutes": "0"}, headers=ORIGIN)
    assert cfg.settings["background_every"] == "custom" and cfg.settings["background_minutes"] == 1


def test_every_ui_string_has_a_german_translation():
    used = set()
    for f in [*(ROOT / "daytree").glob("*.py"), *(ROOT / "templates").glob("*.html")]:
        used |= set(re.findall(r'_\("((?:[^"\\]|\\.)+)"\)', f.read_text(encoding="utf-8")))
    missing = (used | set(display.display_config_strings()) | set(display.WEATHER_TEXT)) - set(i18n.GERMAN)
    assert not missing, missing


def test_menu_lists_every_group(client):
    """The settings open on a menu; every group of the page has an entry, and each entry has a group."""
    page = client.get("/settings", headers={"Accept-Language": "en"}).data.decode()
    entries = set(re.findall(r'<a class="row nav" href="#([a-z]+)"', page))
    groups = set(re.findall(r'data-group="([a-z]+)"', page)) - {"menu"}
    assert entries == groups and {"sync", "calendars", "display", "security", "backup"} <= entries


def test_settings_script_suits_old_wall_browsers(client):
    """The homepage panel opens the settings on wall displays with Chromium 56, where ?. and fromEntries break the script."""
    page = client.get("/settings").data.decode()
    script = page[page.index("<script>"):]
    assert "?." not in script and "fromEntries" not in script and "??" not in script


# Only daytree/calendars.py writes Calendars: the list in settings["calendars"] and the stored-event files.
WRITES_CALENDAR_LIST = re.compile(
    r"""\bsettings\[\s*["']calendars["']\s*\]\s*(?:[-+*|&]?=(?!=)|\.(?:append|extend|insert|remove|pop|clear|sort|reverse)\b|\[)"""
    r"""|\bsettings\.setdefault\(\s*["']calendars["']"""
    r"""|\bsettings\.update\([^)]*\bcalendars\s*=""")
TOUCHES_EVENT_FILES = re.compile(r"\b(?:calendar_file|CALENDAR_DIR|LEGACY_ICS|LEGACY_COLORS)\b")


def single_writer_violations(files):
    found = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), 1):
            code = line.split("#")[0]
            if f.name != "calendars.py" and WRITES_CALENDAR_LIST.search(code):
                found.append(f"{f.name}:{number}: writes the calendar list: {line.strip()}")
            if f.name not in ("calendars.py", "core.py") and TOUCHES_EVENT_FILES.search(code):
                found.append(f"{f.name}:{number}: touches stored-event files: {line.strip()}")
    return found


# Only daytree/settings.py writes the shared settings (calendars.py only for Calendars, checked above).
WRITES_SETTINGS = re.compile(
    r"""\bsettings\[[^\]]+\]\s*(?:[-+*|&]?=(?!=)|\.(?:append|extend|insert|remove|pop|clear|sort|reverse)\b|\[[^\]]+\]\s*[-+*|&]?=(?!=))"""
    r"""|\bsettings\.(?:update|clear|pop|popitem|setdefault|save)\("""
    r"""|\bdel\s+(?:\w+\.)?settings\b|\b_save_new\(|\bSETTINGS_FILE\b""")


def settings_writer_violations(files):
    found = []
    for f in files:
        if f.name in ("settings.py", "calendars.py", "core.py"):
            continue
        for number, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if WRITES_SETTINGS.search(line.split("#")[0]):
                found.append(f"{f.name}:{number}: writes settings: {line.strip()}")
    return found


def test_only_the_settings_module_writes_settings():
    assert not settings_writer_violations(sorted((ROOT / "daytree").glob("*.py")))


def test_settings_writer_scan_catches_violations(tmp_path):
    bad = tmp_path / "other.py"
    bad.write_text('settings["x"] = 1\nsettings.update(a)\nsettings.clear()\nsettings.save()\ndel settings["x"]\n'
                   'settings["x"] += 1\nwrite_encrypted(SETTINGS_FILE, s)\n', encoding="utf-8")
    assert len(settings_writer_violations([bad])) == 7
    ok = tmp_path / "fine.py"
    ok.write_text('x = settings["a"]\nif settings["a"] == 1:\n    settings.get("b")\n', encoding="utf-8")
    assert not settings_writer_violations([ok])


def test_only_the_calendars_module_writes_calendars():
    assert not single_writer_violations(sorted((ROOT / "daytree").glob("*.py")))


def test_single_writer_scan_catches_violations(tmp_path):
    bad = tmp_path / "other.py"
    bad.write_text('settings["calendars"] = []\nsettings["calendars"].append(c)\nsettings.update(x, calendars=[])\n'
                   'core.calendar_file(i).unlink()\n', encoding="utf-8")
    assert len(single_writer_violations([bad])) == 4
    ok = tmp_path / "fine.py"
    ok.write_text('for c in settings["calendars"]:\n    pass\nx = settings["calendars"]\nsettings.update(x, timetree_offer=[])\n', encoding="utf-8")
    assert not single_writer_violations([ok])


# Only daytree/tasks.py writes the Tasks file (core.py only defines where it is).
TOUCHES_TASKS_FILE = re.compile(r"\bTASKS_FILE\b")


def tasks_writer_violations(files):
    found = []
    for f in files:
        if f.name in ("tasks.py", "core.py"):
            continue
        for number, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if TOUCHES_TASKS_FILE.search(line.split("#")[0]):
                found.append(f"{f.name}:{number}: touches the Tasks file: {line.strip()}")
    return found


def test_only_the_tasks_module_writes_tasks():
    assert not tasks_writer_violations(sorted((ROOT / "daytree").glob("*.py")))


def test_tasks_writer_scan_catches_violations(tmp_path):
    bad = tmp_path / "other.py"
    bad.write_text('write_encrypted(TASKS_FILE, [])\ncore.TASKS_FILE.unlink()\nfrom daytree.core import TASKS_FILE\n',
                   encoding="utf-8")
    assert len(tasks_writer_violations([bad])) == 3
    ok = tmp_path / "fine.py"
    ok.write_text('tasks.add("Milk")\nx = tasks.all_tasks()  # not TASKS_FILE\n', encoding="utf-8")
    assert not tasks_writer_violations([ok])


def test_rules_for_notification_address_and_waste_colors(monkeypatch):
    monkeypatch.setattr(cfg, "save", lambda: None)
    for bad in ("ftp://x", "no scheme", "https://a b", "https://" + "a" * 500):
        with pytest.raises(cfg.SettingError):
            cfg.change(notify_url=bad)
    with pytest.raises(cfg.SettingError):
        cfg.change(waste_colors={"Bin": "red"})
    with pytest.raises(cfg.SettingError):
        cfg.change(notify_format="sms")
    cfg.change(notify_url="https://ntfy.example/topic", notify_format="json", waste_colors={"Bin": "#aabbcc"})
    assert cfg.settings["notify_url"] == "https://ntfy.example/topic" and cfg.settings["waste_colors"] == {"Bin": "#aabbcc"}
    cfg.change(notify_url="")
    assert cfg.settings["notify_url"] == ""


def test_interval_snaps_to_the_grid_through_change(monkeypatch):
    monkeypatch.setattr(cfg, "save", lambda: None)
    cfg.change(interval_minutes=47)
    assert cfg.settings["interval_minutes"] == 60
    cfg.change(interval_minutes=1)
    assert cfg.settings["interval_minutes"] == 30


def test_everyday_forms_do_not_save_settings_themselves():
    source = (ROOT / "daytree" / "admin.py").read_text()
    for name in ("settings_login", "settings_save", "settings_waste", "settings_notify", "settings_tunnel",
                 "settings_unlock", "settings_password", "settings_token_create", "settings_token_revoke"):
        body = source.split(f"def {name}(")[1].split("\n@bp.", 1)[0]
        assert "save_settings(" not in body and not re.search(r'settings\[[^\]]+\]\s*=', body), name
        assert "api_tokens\"].append" not in body, name
    assert "save_settings" not in source and "save_settings" not in (ROOT / "daytree" / "auth.py").read_text()


def test_security_rules(monkeypatch):
    monkeypatch.setattr(cfg, "save", lambda: None)
    cfg.change(tunnel_token="eyJabc-_=", public_hostname="a.example.com", public_areas=["api", "ics"])
    assert cfg.settings["public_areas"] == ["ics", "api"]
    for bad in ({"tunnel_token": "abc"}, {"public_hostname": "Bad Host"}, {"public_areas": ["settings"]}):
        with pytest.raises(cfg.SettingError):
            cfg.change(**bad)


# Only daytree/waste.py writes the Waste calendar file (core.py only defines where it is).
TOUCHES_WASTE_FILE = re.compile(r"\bWASTE_FILE\b")


def waste_writer_violations(files):
    found = []
    for f in files:
        if f.name in ("waste.py", "core.py"):
            continue
        for number, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if TOUCHES_WASTE_FILE.search(line.split("#")[0]):
                found.append(f"{f.name}:{number}: touches the Waste calendar file: {line.strip()}")
    return found


def test_only_the_waste_module_writes_the_waste_calendar():
    assert not waste_writer_violations(sorted((ROOT / "daytree").glob("*.py")))


def test_waste_writer_scan_catches_violations(tmp_path):
    bad = tmp_path / "other.py"
    bad.write_text('write_encrypted(WASTE_FILE, {"ics": x})\ncore.WASTE_FILE.unlink()\nfrom daytree.core import WASTE_FILE\n',
                   encoding="utf-8")
    assert len(waste_writer_violations([bad])) == 3
    ok = tmp_path / "fine.py"
    ok.write_text('waste.remove()\nx = waste.ics_text()  # not WASTE_FILE\n', encoding="utf-8")
    assert not waste_writer_violations([ok])
