"""The Waste calendar module called directly: upload and removal with their setting changes, restore and the homepage questions."""
from datetime import date, timedelta

import pytest

from daytree import core, settings as cfg, waste

TODAY = date(2026, 3, 2)
ICS = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\n"
    "BEGIN:VEVENT\r\nUID:1\r\nDTSTAMP:20260101T000000Z\r\nDTSTART;VALUE=DATE:20260302\r\nSUMMARY:Biotonne\r\n"
    "RRULE:FREQ=DAILY;INTERVAL=2;COUNT=9\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:2\r\nDTSTAMP:20260101T000000Z\r\nDTSTART;VALUE=DATE:20260303\r\nSUMMARY: Altpapier \r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:3\r\nDTSTAMP:20260101T000000Z\r\nDTSTART;VALUE=DATE:20260303\r\nSUMMARY:Gelber Sack\r\nEND:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)
NO_TITLES = ICS.replace("SUMMARY:Biotonne", "SUMMARY:").replace("SUMMARY: Altpapier ", "SUMMARY: ").replace("SUMMARY:Gelber Sack", "SUMMARY:")
NO_COLOR = lambda index: ""     # noqa: E731


@pytest.fixture(autouse=True)
def no_waste():
    core.WASTE_FILE.unlink(missing_ok=True)
    yield
    core.WASTE_FILE.unlink(missing_ok=True)


def test_no_file_means_no_types_and_empty_days():
    assert waste.types() == [] and waste.ics_text() is None
    assert waste.days(3, TODAY) == [{"date": (TODAY + timedelta(days=i)).isoformat(), "bins": []} for i in range(3)]


def test_upload_stores_the_file_encrypted_and_switches_the_display_on():
    waste.update(enabled=False, day_before=False, color_at=NO_COLOR, upload=("﻿" + ICS).encode())
    assert cfg.settings["waste_enabled"] is True and waste.types() == ["Altpapier", "Biotonne", "Gelber Sack"]
    assert b"Biotonne" not in core.WASTE_FILE.read_bytes() and waste.ics_text() == ICS


@pytest.mark.parametrize("body,message", [
    (b"x" * (waste.MAX_BYTES + 1), "The file is too large."),
    (b"not a calendar", "The file is not a usable calendar."),
    (NO_TITLES.encode(), "The file is not a usable calendar."),
])
def test_a_bad_upload_changes_nothing(body, message):
    waste.update(enabled=False, day_before=True, color_at=NO_COLOR, upload=ICS.encode())
    before = dict(cfg.settings)
    with pytest.raises(waste.WasteError, match=message):
        waste.update(enabled=True, day_before=False, color_at=lambda i: "#000000", upload=body)
    assert waste.ics_text() == ICS and cfg.settings == before


def test_a_file_of_exactly_the_limit_is_checked_as_a_calendar():
    with pytest.raises(waste.WasteError, match="usable"):
        waste.update(enabled=True, day_before=False, color_at=NO_COLOR, upload=b" " * waste.MAX_BYTES)


def test_update_sets_switch_reminder_and_valid_colors_by_position():
    waste.update(enabled=True, day_before=False, color_at=NO_COLOR, upload=ICS.encode())
    colors = {0: "#112233", 1: "red", 2: "#AABBCC"}
    waste.update(enabled=False, day_before=True, color_at=lambda i: colors.get(i, ""))
    assert cfg.settings["waste_enabled"] is False and cfg.settings["waste_day_before"] is True
    assert cfg.settings["waste_colors"] == {"Altpapier": "#112233", "Gelber Sack": "#AABBCC"}
    waste.update(enabled=True, day_before=False, color_at=lambda i: "#445566" if i == 1 else "")
    assert cfg.settings["waste_colors"] == {"Altpapier": "#112233", "Biotonne": "#445566", "Gelber Sack": "#AABBCC"}


def test_remove_deletes_the_file_and_resets_the_waste_settings():
    waste.update(enabled=True, day_before=True, color_at=lambda i: "#112233", upload=ICS.encode())
    waste.remove()
    assert not core.WASTE_FILE.exists() and waste.types() == []
    assert (cfg.settings["waste_enabled"], cfg.settings["waste_day_before"], cfg.settings["waste_colors"]) == (False, False, {})
    waste.remove()      # nothing left to remove is fine


def test_colors_chosen_then_guessed_then_gray():
    cfg.change(waste_colors={"Biotonne": "#010203"})
    assert waste.color("Biotonne") == "#010203"
    assert waste.color("Gelber Sack") == "#f2c40f" and waste.color("Glass bottles") == "#2e9e5b"
    assert waste.color("Sperrmüll") == waste.FALLBACK_COLOR


def test_days_and_the_day_before_reminder():
    waste.update(enabled=True, day_before=False, color_at=NO_COLOR, upload=ICS.encode())
    days = waste.days(4, TODAY)
    assert [d["date"] for d in days] == ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05"]
    assert [[b["title"] for b in d["bins"]] for d in days] == [["Biotonne"], ["Altpapier", "Gelber Sack"], ["Biotonne"], []]
    assert days[0]["bins"][0]["color"] == waste.color("Biotonne")
    waste.update(enabled=True, day_before=True, color_at=NO_COLOR)
    early = waste.days(4, TODAY)
    assert [[b["title"] for b in d["bins"]] for d in early] == [["Altpapier", "Gelber Sack"], ["Biotonne"], [], ["Biotonne"]]


def test_stamp_changes_with_file_colors_and_reminder():
    first = waste.stamp()
    waste.update(enabled=True, day_before=False, color_at=NO_COLOR, upload=ICS.encode())
    second = waste.stamp()
    waste.update(enabled=True, day_before=False, color_at=lambda i: "#123456")
    third = waste.stamp()
    waste.update(enabled=True, day_before=True, color_at=NO_COLOR)
    assert len({first, second, third, waste.stamp()}) == 4 and "Bio" not in waste.stamp()
    cfg.change(waste_enabled=False)
    assert waste.stamp() == waste.stamp()


@pytest.mark.parametrize("bad", ["not a calendar", NO_TITLES, 5, ["x"]])
def test_check_for_a_restore_refuses_unusable_calendars(bad):
    with pytest.raises(waste.WasteError):
        waste.check(bad)


def test_restore_writes_or_removes_and_leaves_settings_alone():
    assert waste.check(None) is None and waste.check(ICS) == ICS
    before = dict(cfg.settings)
    waste.restore(ICS)
    assert waste.ics_text() == ICS and cfg.settings == before
    waste.restore(None)
    assert not core.WASTE_FILE.exists() and cfg.settings == before
    with pytest.raises(waste.WasteError):
        waste.restore("not a calendar")
    assert not core.WASTE_FILE.exists()
