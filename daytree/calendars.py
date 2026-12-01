"""What a Calendar is: its defaults, kinds and id rule, creating one, normalizing stored Calendars, and the questions
the rest of the app asks about them. A Calendar is a dict in settings["sources"]; code outside this module asks it
which Calendars are TimeTree, uploaded, subscribed, on the homepage or in the Combined feed instead of checking
kind or flags itself. Templates may still read kind for display."""
import hmac
import json
import re
import secrets
from datetime import datetime, timedelta

import recurring_ical_events
from cryptography.fernet import InvalidToken
from icalendar import Calendar

KINDS = ("timetree", "file", "url")        # TimeTree calendar, Uploaded calendar, Subscribed calendar
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")    # ids become file names
DEFAULTS = {"color": "", "feed": True, "homepage": True, "tag": False}
URL_MINUTES = 360               # how often a Subscribed calendar is fetched unless chosen otherwise


def _core():
    from daytree import core        # late: core calls this module while it loads the settings
    return core


def new(kind, name, calendar_id=None, **extra):
    """A Calendar. TimeTree calendars keep their code as id, so API addresses stay the same.
    color: for events that bring none ("" = the homepage default); feed: part of /ics; homepage: shown there;
    tag: the homepage shows the Calendar's name at each of its events.
    token: for its own feed at /ics/<id>, so sharing one Calendar reveals no other.
    kind "file" is an Uploaded calendar; kind "url" also has url (may hold a private token) and interval_minutes."""
    return {"id": calendar_id or secrets.token_hex(4), "kind": kind, "name": name,
            "token": secrets.token_urlsafe(24), **DEFAULTS, **extra}


# ---------------------------------------------------------------- questions
def all_calendars():
    return _core().settings["sources"]


def find(calendar_id):
    return next((c for c in all_calendars() if c["id"] == calendar_id), None)


def timetree():
    return [c for c in all_calendars() if c["kind"] == "timetree"]


def added():
    """Uploaded and Subscribed calendars: the ones the owner adds by hand, not chosen from the TimeTree offer."""
    return [c for c in all_calendars() if c["kind"] != "timetree"]


def uploaded():
    return [c for c in all_calendars() if c["kind"] == "file"]


def subscribed():
    return [c for c in all_calendars() if c["kind"] == "url"]


def is_subscribed(calendar):
    return calendar["kind"] == "url"


def homepage():
    return [c for c in all_calendars() if c["homepage"]]


def combined_feed():
    return [c for c in all_calendars() if c["feed"]]


# ---------------------------------------------------------------- normalizing
def normalize(s):
    """The Calendar part of normalizing stored settings s, in place: legacy formats brought up to date, Calendars with
    a broken identity dropped, wrong-typed fields back to their default. Returns whether anything changed."""
    clamp = _core().clamp
    dirty = False
    tags = s.pop("calendar_tags", False)   # up to 0.32: one switch for every Calendar's name tag
    code, name = s.pop("calendar_code", ""), s.pop("calendar_name", "")
    if code and not s["sources"]:   # up to 0.26: one TimeTree calendar
        s["sources"] = [new("timetree", name or code, code)]
        dirty = True
    # Ids become file names, so anything else than a plain id is dropped (a restored backup is outside data)
    ids = set()
    checked = []
    for c in s["sources"] if isinstance(s["sources"], list) else []:
        if (isinstance(c, dict) and isinstance(c.get("id"), str) and ID.fullmatch(c["id"])
                and c.get("kind") in KINDS and isinstance(c.get("name"), str)
                and c["id"] not in ids and (c["kind"] != "url" or isinstance(c.get("url"), str))):
            ids.add(c["id"])
            checked.append(c)
    dirty = dirty or len(checked) != len(s["sources"])
    s["sources"] = checked
    for c in checked:
        if tags:
            c["tag"] = True
            dirty = True
        if c["kind"] == "url":
            minutes = c.get("interval_minutes", URL_MINUTES)
            if not isinstance(minutes, int) or isinstance(minutes, bool):
                minutes = URL_MINUTES
                dirty = True
            c["interval_minutes"] = clamp(minutes)
        for key, value in DEFAULTS.items():      # a field of the wrong type falls back to its default
            if key in c and not isinstance(c[key], type(value)):
                dirty = True
            if not isinstance(c.get(key), type(value)):
                c[key] = value
        if not isinstance(c.get("token"), str) or not c["token"]:
            c["token"] = secrets.token_urlsafe(24)
            dirty = True
    return dirty


# ---------------------------------------------------------------- stored events
def load(calendar_id):
    """The stored data of one Calendar: {"ics": text, "colors": {uid: color}}, or None."""
    core = _core()
    try:
        return core.read_encrypted(core.calendar_file(calendar_id))
    except (OSError, InvalidToken, ValueError):
        return None


def save(calendar_id, ics, colors=None):
    """Stores fetched events (ICS text and TimeTree colors by event UID) encrypted, replacing the old ones."""
    core = _core()
    core.write_encrypted(core.calendar_file(calendar_id), {"ics": ics, "colors": colors or {}})


def prune():
    """Removes the stored events of Calendars that are gone."""
    directory = _core().CALENDAR_DIR
    keep = {f"{c['id']}.enc" for c in all_calendars()}
    for path in directory.glob("*.enc") if directory.exists() else []:
        if path.name not in keep:
            path.unlink(missing_ok=True)


def migrate_legacy():
    """Up to 0.26 the one calendar lay unencrypted in timetree.ics. It moves into its encrypted file."""
    core = _core()
    first = timetree()
    if core.LEGACY_ICS.exists() and first and not core.calendar_file(first[0]["id"]).exists():
        try:
            colors = json.loads(core.LEGACY_COLORS.read_text())
        except (OSError, ValueError):
            colors = {}
        save(first[0]["id"], core.LEGACY_ICS.read_bytes().decode("utf-8", "replace"), colors)
    core.LEGACY_ICS.unlink(missing_ok=True)
    core.LEGACY_COLORS.unlink(missing_ok=True)


def count_events():
    total = 0
    for calendar in all_calendars():
        data = load(calendar["id"])
        try:
            total += sum(1 for _ in Calendar.from_ical(data["ics"]).walk("VEVENT")) if data else 0
        except ValueError:
            pass
    return total


# ---------------------------------------------------------------- occurrences
def local_time(value):
    """Event time as naive local time of the container; all-day dates are returned unchanged."""
    if isinstance(value, datetime) and value.tzinfo:
        return value.astimezone().replace(tzinfo=None)
    return value


def occurrences(first, last, calendar_ids=None):
    """Events from first up to last, sorted, with every occurrence of recurring events. Without calendar_ids from
    the calendars shown on the homepage."""
    if calendar_ids is None:
        chosen = homepage()
    else:
        chosen = [c for c in all_calendars() if c["id"] in calendar_ids]
    out = []
    for calendar in chosen:
        out += _occurrences(calendar, first, last)
    out.sort(key=lambda e: e["sort"])
    return out


def _occurrences(calendar, first, last):
    data = load(calendar["id"])
    if not data:
        return []
    try:
        cal = Calendar.from_ical(data["ics"])
        # Expands RRULE/EXDATE, so every occurrence of a recurring event is listed
        events = recurring_ical_events.of(cal).between(first, last)
    except Exception:
        return []
    colors = data.get("colors") or {}
    out = []
    for ev in events:
        start_raw = ev.decoded("DTSTART")
        end_raw = ev.decoded("DTEND") if "DTEND" in ev else start_raw
        start, end = local_time(start_raw), local_time(end_raw)
        timed = isinstance(start, datetime)
        out.append({
            "title": str(ev.get("SUMMARY", "(untitled)")),
            "date": start.date() if timed else start,
            "end_date": end.date() if timed else max(start, end - timedelta(days=1)),  # all-day DTEND is exclusive
            "time": start.strftime("%H:%M") if timed else "",
            "end_time": end.strftime("%H:%M") if timed else "",
            "all_day": not timed,
            "color": colors.get(str(ev.get("UID"))) or calendar["color"] or None,
            "calendar": calendar["name"],
            "tag": calendar["tag"],
            "calendar_id": calendar["id"],
            "start_ts": int(start_raw.timestamp()) if timed else None,
            "end_ts": int(end_raw.timestamp()) if timed else None,
            "sort": start if timed else datetime.combine(start, datetime.min.time()),
        })
    return out


def as_json(events):
    """Events from occurrences() with ISO dates, ready for jsonify."""
    return [{**e, "date": e["date"].isoformat(), "end_date": e["end_date"].isoformat(), "sort": None} for e in events]


# ---------------------------------------------------------------- feeds
class FeedDenied(Exception):
    """The Calendar does not exist or the token is wrong. Both look the same, so ids stay hidden."""


def listing():
    """The Calendars as /api/calendars lists them. TimeTree calendars keep their TimeTree code as id."""
    return [{"id": c["id"], "name": c["name"], "color": c["color"] or None} for c in all_calendars()]


def _combine(calendars_, name):
    """One ICS text from several Calendars: each time zone once, and event IDs that stay unique.
    None when none of them has stored events."""
    stored = [(c, load(c["id"])) for c in calendars_]
    stored = [(c, data) for c, data in stored if data]
    if len(stored) == 1:
        return stored[0][1]["ics"].encode()              # one Calendar is served exactly as it was synced
    if not stored:
        return None
    combined = Calendar()
    for key, value in (("VERSION", "2.0"), ("PRODID", "-//Daytree//EN"), ("CALSCALE", "GREGORIAN"),
                       ("METHOD", "PUBLISH"), ("X-WR-CALNAME", name)):
        combined[key] = value
    zones, events, uids = {}, [], set()
    for calendar, data in stored:
        try:
            cal = Calendar.from_ical(data["ics"])
        except ValueError:
            continue
        for component in cal.subcomponents:
            if component.name == "VTIMEZONE":
                zones.setdefault(str(component.get("TZID")), component)
            elif component.name == "VEVENT":
                uid = str(component.get("UID", ""))
                if uid in uids:
                    component["UID"] = uid = f"{uid}-{calendar['id']}"
                uids.add(uid)
                events.append(component)
    for component in [*zones.values(), *events]:
        combined.add_component(component)
    return combined.to_ical()


def combined_feed_text():
    """The Combined feed: every Calendar with its feed switched on. Named after the Calendar when there is only one."""
    feed = combined_feed()
    return _combine(feed, feed[0]["name"] if len(feed) == 1 else "Daytree")


def feed_text(calendar_id, token):
    """One Calendar's feed after checking its own token. Raises FeedDenied for an unknown Calendar or a wrong or
    missing token; returns None when it has no stored events yet."""
    calendar = find(calendar_id)
    if not calendar or not hmac.compare_digest(token or "", calendar["token"]):
        raise FeedDenied(calendar_id)
    return _combine([calendar], calendar["name"])
