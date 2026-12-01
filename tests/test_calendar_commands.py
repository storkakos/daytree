"""The Calendars module's commands called directly: what they change, what they drop and what they refuse."""
import io
from datetime import timedelta
from unittest import mock

import pytest
import requests
from conftest import use_calendar
from test_sources import SECRET_URL, TODAY, answer, fetched, holidays  # noqa: F401 - fetched is a fixture

from daytree import calendars, core, sync, status

OFFER = [{"name": "Family", "code": "fam123"}, {"name": "Work", "code": "work9"}]
ids = lambda: [c["id"] for c in calendars.all_calendars()]


def test_choose_keeps_chosen_calendars_and_drops_the_rest_with_their_data():
    family = use_calendar("BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", "fam123", color="#112233")
    use_calendar("BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", "work9")
    status.state.setdefault("sources", {})["work9"] = {"ok": True}
    calendars.choose_timetree(OFFER, {"fam123"})
    assert ids() == ["fam123"] and calendars.find("fam123")["token"] == family["token"]
    assert calendars.find("fam123")["color"] == "#112233"
    assert calendars.load("work9") is None and "work9" not in status.state["sources"]
    calendars.choose_timetree(OFFER, {"work9", "fam123", "bogus"})
    assert ids() == ["fam123", "work9"]                                      # TimeTree's order


def test_choose_keeps_calendars_added_by_hand():
    calendars.add_uploaded("Mine", holidays())
    calendars.choose_timetree(OFFER, {"fam123"})
    assert [c["kind"] for c in calendars.all_calendars()] == ["timetree", "file"]
    calendars.choose_timetree(OFFER, set())
    assert [c["kind"] for c in calendars.all_calendars()] == ["file"]


def test_add_uploaded_stores_events_and_refuses_what_is_no_calendar():
    calendar = calendars.add_uploaded("Mine", holidays())
    assert calendars.find(calendar["id"])["kind"] == "file" and calendars.load(calendar["id"])
    with pytest.raises(ValueError, match="not a usable calendar"):
        calendars.add_uploaded("Bad", b"nonsense")
    assert ids() == [calendar["id"]] and len(list(core.CALENDAR_DIR.glob("*.enc"))) == 1


def test_add_subscribed_records_its_status_like_a_refresh(fetched):
    answers, _ = fetched
    answers += [answer(holidays()), answer(holidays())]
    calendar = calendars.add_subscribed("", SECRET_URL, "720")
    assert calendar["name"] == "holidays.example.com" and calendar["interval_minutes"] == 720
    added = dict(status.state["sources"][calendar["id"]])
    assert sync.refresh(calendar) is None
    refreshed = status.state["sources"][calendar["id"]]
    assert set(added) == set(refreshed) == {"last_run", "ok", "message", "last_success", "format"}
    assert added["format"] == refreshed["format"] == "ics" and added["ok"] and added["message"] == "OK"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/x.ics", "https://", "not a url", "https://a.b/" + "x" * 2000])
def test_add_subscribed_refuses_other_addresses(fetched, url):
    with pytest.raises(ValueError, match="https://"):
        calendars.add_subscribed("", url)
    assert not fetched[1].called and ids() == []


@pytest.mark.parametrize("failure, message", [
    (lambda: answer(status=404), "HTTP 404"),
    (lambda: requests.ConnectionError(f"Max retries exceeded with url: {SECRET_URL}"), "The server could not be reached."),
    (lambda: requests.Timeout(SECRET_URL), "The server did not answer in time."),
    (lambda: answer(b"BEGIN:VCALENDAR broken"), "The file is not a usable calendar."),
])
def test_fetch_errors_never_carry_the_url(fetched, failure, message):
    answers, _ = fetched
    answers.append(failure())
    with pytest.raises(ValueError) as e:
        calendars.add_subscribed("", SECRET_URL)
    assert str(e.value) == message and ids() == [] and not list(core.CALENDAR_DIR.glob("*.enc"))
    answers.extend([answer(holidays())])
    calendar = calendars.add_subscribed("", SECRET_URL)
    answers.append(failure())
    assert sync.refresh(calendar) == message
    assert status.state["sources"][calendar["id"]]["message"] == message
    assert "PRIVATE-KEY-123" not in core.STATE_FILE.read_text()
    assert [o["title"] for o in calendars.occurrences(TODAY, TODAY + timedelta(days=5), [calendar["id"]])] == ["Autumn holidays"]


def test_update_options_from_plain_values():
    use_calendar(code="fam123")
    use_calendar(code="work9", color="#aabbcc")
    calendars.update_options({"fam123": {"name": "  x  ", "color": "#8e8e93", "tag": True, "feed": False},
                              "work9": {"name": "", "color": "nope", "homepage": False}, "gone": {"name": "z"}})
    family, work = calendars.find("fam123"), calendars.find("work9")
    assert family["name"] == "  x  " and family["color"] == "" and family["tag"] and not family["feed"]
    assert work["name"] == "Family"                                          # an empty name changes nothing
    assert work["color"] == "#aabbcc" and not work["homepage"]
    calendars.update_options({"fam123": {"name": "x" * 99, "color": "#AABBCC"}})
    assert calendars.find("fam123")["name"] == "x" * 60 and calendars.find("fam123")["color"] == "#aabbcc"


def test_update_options_interval_counts_for_subscribed_only_and_is_clamped(fetched):
    fetched[0].append(answer(holidays()))
    sub = calendars.add_subscribed("", SECRET_URL, "60")
    use_calendar(code="fam123")
    calendars.update_options({sub["id"]: {"interval": "9999"}, "fam123": {"interval": "9999"}})
    assert calendars.find(sub["id"])["interval_minutes"] == 1440 and "interval_minutes" not in calendars.find("fam123")
    with pytest.raises(ValueError):
        calendars.update_options({sub["id"]: {"interval": "x"}, "fam123": {"name": "Changed"}})
    assert calendars.find("fam123")["name"] == "Family"                      # nothing changed


def test_remove_drops_events_and_status(fetched):
    fetched[0].append(answer(holidays()))
    sub = calendars.add_subscribed("", SECRET_URL)
    other = use_calendar("BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", "fam123")
    calendars.remove(sub["id"])
    assert ids() == ["fam123"] and calendars.load(sub["id"]) is None and sub["id"] not in status.state["sources"]
    assert calendars.load(other["id"])


def test_replace_all_prunes_and_checks_the_new_ones():
    use_calendar("BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", "old1")
    status.state.setdefault("sources", {})["old1"] = {"ok": True}
    calendars.replace_all([calendars.new("file", "New", "new1"), {"id": "../x", "kind": "file", "name": "bad"},
                           {"id": "n2", "kind": "file", "name": "Odd", "color": 5}])
    assert ids() == ["new1", "n2"] and calendars.find("n2")["color"] == ""
    assert calendars.load("old1") is None and "old1" not in status.state["sources"]


def test_renew_tokens_changes_every_token():
    use_calendar(code="a1")
    use_calendar(code="b2")
    before = [c["token"] for c in calendars.all_calendars()]
    calendars.renew_tokens()
    assert all(a != b for a, b in zip(before, [c["token"] for c in calendars.all_calendars()]))
