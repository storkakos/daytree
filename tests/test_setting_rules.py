"""The settings module through its interface: rules, the change command, correcting versus refusing, migrations."""
import copy
import os
import time
from unittest import mock

import pytest

from daytree import core, display, settings as cfg


def test_every_setting_has_a_rule_and_a_default_that_follows_it():
    assert set(cfg.RULES) == set(cfg.DEFAULTS)
    for key, rule in cfg.RULES.items():
        assert rule.kind in {"flag", "text", "data", "number", "choice", "subset", "color", "colors", "url", "timezone", "tunnel_token", "hostname"}, key
        if key != "calendars":
            assert cfg._valid(key, copy.deepcopy(rule.default)) == rule.default, key
        if rule.kind == "number":
            assert rule.low <= rule.default <= rule.high, key
        if rule.kind == "choice":
            assert rule.default in rule.options, key


def test_every_normalized_setting_has_a_rule():
    s, _ = cfg.normalize({"surprise": 1})
    assert set(s) - {"surprise"} == set(cfg.RULES)


def test_numbers_are_clamped_and_wrong_types_refused():
    cfg.change(clock_size=5000, upcoming_days=0, font_weight=1)
    assert (cfg.settings["clock_size"], cfg.settings["upcoming_days"], cfg.settings["font_weight"]) == (200, 3, 300)
    for bad in ("100", 1.5, True, None):
        with pytest.raises(cfg.SettingError):
            cfg.change(clock_size=bad)


def test_intervals_snap_to_the_half_hour_grid():
    assert cfg.clamp(1) == 30 and cfg.clamp(100) == 90 and cfg.clamp(99999) == 1440 and cfg.clamp("200") == 210
    cfg.change(interval_minutes=100)
    assert cfg.settings["interval_minutes"] == 90


def test_choices_color_and_time_zone_are_refused_when_wrong():
    for key, bad in [("font_family", "comic"), ("appearance", "neon"), ("background_color", "red"),
                     ("background_color", "#12345"), ("timezone", "Mars/Base")]:
        with pytest.raises(cfg.SettingError):
            cfg.change(**{key: bad})
    cfg.change(font_family="lora", background_color="#AbCdEf", timezone="Europe/Vienna")
    assert cfg.settings["font_family"] == "lora" and cfg.settings["timezone"] == "Europe/Vienna"
    cfg.change(timezone="")
    assert cfg.settings["timezone"] == ""


def test_text_is_cut_and_flags_must_be_flags():
    cfg.change(greeting_name="x" * 100)
    assert cfg.settings["greeting_name"] == "x" * 40
    with pytest.raises(cfg.SettingError):
        cfg.change(show_seconds="yes")


def test_unknown_settings_and_calendars_are_not_changed_here():
    for key in ("nonsense", "calendars"):
        with pytest.raises(cfg.SettingError):
            cfg.change(**{key: []})


def test_a_change_is_all_or_nothing():
    before = copy.deepcopy(cfg.settings)
    with mock.patch.object(cfg.core, "write_encrypted") as write:
        with pytest.raises(cfg.SettingError):
            cfg.change(clock_size=120, font_family="comic")
        write.assert_not_called()
    assert cfg.settings == before


def test_a_change_saves_once():
    with mock.patch.object(cfg.core, "write_encrypted") as write:
        cfg.change(clock_size=120, font_size=110, show_seconds=True)
    assert write.call_count == 1 and cfg.settings["clock_size"] == 120


def test_stored_values_are_corrected_not_refused():
    s, dirty = cfg.normalize({"font_family": "comic", "upcoming_days": 999, "appearance": "neon", "background_color": "red",
                              "timezone": "Mars/Base", "clock_size": "big", "public_areas": ["ics", "ftp"], "token": "t"})
    assert dirty and s["font_family"] == "system" and s["upcoming_days"] == 14 and s["appearance"] == "auto"
    assert s["background_color"] == cfg.DEFAULTS["background_color"] and s["timezone"] == ""
    assert s["clock_size"] == 100 and s["public_areas"] == ["ics"]


def test_good_settings_are_not_dirty():
    s, _ = cfg.normalize({"token": "t"})
    assert cfg.normalize(s) == (s, False)


def test_wrong_types_are_refused_for_backups():
    cfg.check_types({"font_family": "inter", "weather_lat": None, "weather_lon": 9.5, "clock_size": 90})
    for bad in ({"font_family": 5}, {"clock_size": "9"}, {"clock_size": True}, {"tunnel_enabled": 1}):
        with pytest.raises(cfg.SettingError):
            cfg.check_types(bad)


def test_old_keys_migrate_and_a_token_is_made():
    s, dirty = cfg.normalize({"public_mode": "dashboard"})
    assert dirty and s["public_areas"] == ["ics", "homepage"] and "public_mode" not in s and s["token"]
    assert cfg.normalize({"public_mode": "bogus", "token": "t"})[0]["public_areas"] == []


def test_the_time_zone_is_applied_by_a_change(monkeypatch):
    cfg.change(timezone="Asia/Tokyo")
    assert os.environ["TZ"] == "Asia/Tokyo" and cfg.effective_timezone() == "Asia/Tokyo"
    assert time.localtime(0).tm_hour == 9
    cfg.change(timezone="America/New_York")
    assert time.localtime(0).tm_hour == 19
    cfg.settings["timezone"] = "Mars/Base"
    assert cfg.effective_timezone() == "UTC"


def test_theme_follows_the_appearance_rule():
    for value, theme in (("auto", ""), ("light", "light"), ("dark", "dark")):
        cfg.change(appearance=value)
        assert cfg.theme() == theme


def test_the_homepage_knows_every_allowed_font_and_background_period():
    assert tuple(display.FONTS) == cfg.choices("font_family")
    assert set(cfg.choices("background_every")) == {*display.BACKGROUND_SECONDS, "custom"}


def test_every_setting_the_code_reads_has_a_rule():
    import re
    from pathlib import Path
    used = set()
    for path in (Path(cfg.__file__).parent).glob("*.py"):
        used |= set(re.findall(r'\bsettings\["([a-z_]+)"\]', path.read_text()))
    assert used and used <= set(cfg.RULES), used - set(cfg.RULES)
