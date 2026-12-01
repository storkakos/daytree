"""The Calendars module called directly: its questions, creating a Calendar and normalizing stored ones."""
import re
from pathlib import Path

import pytest

from daytree import calendars, core, settings as cfg
from conftest import use_calendar


def _set(*cals):
    cfg.settings["calendars"] = list(cals)


def test_new_calendar_has_the_defaults_and_its_own_token():
    a, b = calendars.new("file", "A"), calendars.new("file", "B")
    assert a["kind"] == "file" and a["feed"] and a["homepage"] and not a["tag"] and a["color"] == ""
    assert a["id"] != b["id"] and a["token"] != b["token"] and calendars.ID.fullmatch(a["id"])
    assert calendars.new("timetree", "T", "fam123")["id"] == "fam123"


def test_questions_split_calendars_by_kind_and_switch():
    tt = calendars.new("timetree", "T", "tt")
    up = calendars.new("file", "U", "up", homepage=False)
    sub = calendars.new("url", "S", "sub", url="https://example.com/a.ics", interval_minutes=60, feed=False)
    _set(tt, up, sub)
    ids = lambda cs: [c["id"] for c in cs]
    assert ids(calendars.all_calendars()) == ["tt", "up", "sub"]
    assert ids(calendars.timetree()) == ["tt"]
    assert ids(calendars.uploaded()) == ["up"] and ids(calendars.subscribed()) == ["sub"]
    assert ids(calendars.added()) == ["up", "sub"]
    assert ids(calendars.homepage()) == ["tt", "sub"]
    assert ids(calendars.combined_feed()) == ["tt", "up"]
    assert calendars.find("up") is up and calendars.find("nope") is None
    assert calendars.is_subscribed(sub) and not calendars.is_subscribed(up)


def test_helper_adds_through_the_module():
    cal = use_calendar(name="Family", code="fam123")
    assert calendars.find("fam123") is cal and cal["kind"] == "timetree"


def _normalize(cals, **extra):
    s = {"timetree_offer": [], "calendars": cals, **extra}
    return s, calendars.normalize(s)


def test_old_single_timetree_calendar_becomes_one_calendar():
    s, dirty = _normalize([], calendar_code="abc", calendar_name="Home")
    assert dirty and [(c["id"], c["kind"], c["name"]) for c in s["calendars"]] == [("abc", "timetree", "Home")]
    assert "calendar_code" not in s and "calendar_name" not in s


def test_old_global_name_tag_switch_sets_every_calendar():
    s, dirty = _normalize([{"id": "a", "kind": "timetree", "name": "A"}, {"id": "b", "kind": "file", "name": "B"}],
                          calendar_tags=True)
    assert dirty and all(c["tag"] for c in s["calendars"]) and "calendar_tags" not in s


def test_clean_calendars_are_not_dirty():
    cal = calendars.new("url", "S", "s1", url="https://example.com/a.ics", interval_minutes=60)
    assert _normalize([cal])[1] is False


@pytest.mark.parametrize("bad", [
    {"id": "../x", "kind": "file", "name": "x"}, {"id": "a", "kind": "shell", "name": "x"},
    {"id": "a", "kind": "file"}, {"id": "a", "kind": "url", "name": "x"}, "text", None,
])
def test_calendars_with_a_broken_identity_are_dropped(bad):
    s, dirty = _normalize([bad, {"id": "ok", "kind": "file", "name": "ok"}])
    assert dirty and [c["id"] for c in s["calendars"]] == ["ok"]


def test_duplicate_ids_keep_the_first():
    s, dirty = _normalize([{"id": "a", "kind": "file", "name": "1"}, {"id": "a", "kind": "file", "name": "2"}])
    assert dirty and [c["name"] for c in s["calendars"]] == ["1"]


def test_wrong_typed_fields_fall_back_and_intervals_snap_to_the_grid():
    s, dirty = _normalize([{"id": "a", "kind": "url", "name": "x", "url": "https://e.com/a", "color": 5, "feed": "yes",
                            "homepage": None, "tag": 1, "token": 7, "interval_minutes": 100}])
    c = s["calendars"][0]
    assert dirty and c["color"] == "" and c["feed"] is True and c["homepage"] is True and c["tag"] is False
    assert isinstance(c["token"], str) and c["token"] and c["interval_minutes"] == 90
    assert _normalize([{"id": "a", "kind": "url", "name": "x", "url": "u", "interval_minutes": True}])[0]["calendars"][0][
        "interval_minutes"] == calendars.URL_MINUTES


def test_only_the_module_decides_by_kind_or_flags():
    """Outside calendars.py nothing compares a Calendar's kind in Python or filters by its flags."""
    pattern = re.compile(r'\["kind"\]\s*[!=]=|\.get\("kind"\)|if s\["(homepage|feed)"\]|SOURCE_KINDS|new_source')
    hits = [f"{p.name}: {m.group(0)}" for p in Path(core.__file__).parent.glob("*.py") if p.name != "calendars.py"
            for m in pattern.finditer(p.read_text())]
    assert hits == []


# ---------------------------------------------------------------- feeds
def _ics(uid, summary, tz=True):
    zone = "BEGIN:VTIMEZONE\r\nTZID:Europe/Vienna\r\nEND:VTIMEZONE\r\n" if tz else ""
    return (f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\n{zone}BEGIN:VEVENT\r\nUID:{uid}\r\n"
            f"DTSTAMP:20260101T000000Z\r\nDTSTART:20260105T100000Z\r\nSUMMARY:{summary}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


def _feed_uids(raw):
    from icalendar import Calendar
    return sorted(str(e["UID"]) for e in Calendar.from_ical(raw).walk("VEVENT"))


def test_listing_has_id_name_and_color_or_none():
    _set(calendars.new("file", "A", "a", color="#112233"), calendars.new("file", "B", "b"))
    assert calendars.listing() == [{"id": "a", "name": "A", "color": "#112233"},
                                   {"id": "b", "name": "B", "color": None}]


def test_combined_feed_keeps_uids_unique_and_leaves_feed_off_out():
    use_calendar(_ics("same", "One"), code="one", name="One")
    use_calendar(_ics("same", "Two"), code="two", name="Two")
    use_calendar(_ics("other", "Off"), code="off", name="Off", feed=False)
    raw = calendars.combined_feed_text()
    assert _feed_uids(raw) == ["same", "same-two"] and b"X-WR-CALNAME:Daytree" in raw
    assert raw.count(b"BEGIN:VTIMEZONE") == 1


def test_combined_feed_of_one_calendar_is_served_as_synced():
    use_calendar(_ics("a", "One"), code="one", name="One")
    use_calendar(_ics("b", "Off"), code="off", name="Off", feed=False)
    assert calendars.combined_feed_text() == calendars.load("one")["ics"].encode()


def test_combined_feed_is_none_without_stored_events():
    use_calendar(code="empty", name="Empty")
    assert calendars.combined_feed_text() is None
    _set()
    assert calendars.combined_feed_text() is None


def test_calendar_feed_checks_its_own_token():
    one = use_calendar(_ics("a", "One"), code="one", name="One", feed=False)   # the feed switch is about /ics only
    two = use_calendar(_ics("b", "Two"), code="two", name="Two")
    assert _feed_uids(calendars.feed_text("one", one["token"])) == ["a"]
    for call in (("one", two["token"]), ("one", "wrong"), ("one", None), ("one", ""), ("nope", one["token"])):
        with pytest.raises(calendars.FeedDenied):
            calendars.feed_text(*call)


def test_calendar_feed_without_stored_events_is_none():
    cal = use_calendar(code="empty", name="Empty")
    assert calendars.feed_text("empty", cal["token"]) is None
