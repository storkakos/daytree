"""What a Calendar is: its defaults, kinds and id rule, creating one, normalizing stored Calendars, and the questions
the rest of the app asks about them. A Calendar is a dict in settings["calendars"]; code outside this module asks it
which Calendars are TimeTree, uploaded, subscribed, on the homepage or in the Combined feed instead of checking
kind or flags itself. Templates may still read kind for display.

Bytes become a Calendar's stored events only here: `store()` checks them, repairs them (`fix_ics()`) and saves them
with their TimeTree colors. The upload size limit (`MAX_BYTES`, `read_upload()`) is owned here too."""
import hmac
import json
import re
import secrets
import urllib.parse
from datetime import date, datetime, timedelta

import recurring_ical_events
from cryptography.fernet import InvalidToken
from icalendar import Calendar

KINDS = ("timetree", "file", "url")        # TimeTree calendar, Uploaded calendar, Subscribed calendar
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")    # ids become file names
DEFAULTS = {"color": "", "feed": True, "homepage": True, "tag": False}
DEFAULT_COLOR = "#8e8e93"       # what the color picker shows for a Calendar without a color of its own
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
URL_MINUTES = 360               # how often a Subscribed calendar is fetched unless chosen otherwise
MAX_BYTES = 5 * 1024 * 1024     # the largest uploaded or fetched calendar


def _core():
    from daytree import core
    return core


def _settings():
    from daytree import settings    # late: the settings module calls this module while it loads
    return settings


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
    return _settings().settings["calendars"]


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


# ---------------------------------------------------------------- commands
def _save():
    _settings().save()


def drop_missing():
    """After Calendars were dropped: their stored events and sync status go too."""
    from daytree import status
    prune()
    for calendar_id in status.calendar_ids() - {c["id"] for c in all_calendars()}:
        status.forget(calendar_id)


def choose_timetree(offer, codes):
    """Makes the TimeTree calendars with these codes (from the TimeTree offer) the chosen ones, in TimeTree's order.
    Calendars that stay chosen keep their name, color, switches and token; the others are dropped with their data."""
    current = {c["id"]: c for c in timetree()}
    chosen = []
    for entry in offer:
        if entry["code"] in codes:
            chosen.append(current.get(entry["code"]) or new("timetree", entry["name"], entry["code"]))
    _settings().settings["calendars"] = chosen + added()
    _save()
    drop_missing()


def read_upload(stream):
    """The bytes of an uploaded file, at most MAX_BYTES. Raises ValueError if it is larger."""
    raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("The file is too large.")
    return raw


def add_uploaded(name, raw):
    """Adds an Uploaded calendar from the bytes of an .ics file. Raises ValueError if it is not a calendar."""
    calendar = new("file", name)
    try:
        store(calendar, raw)
    except ValueError:
        drop_missing()                  # a half-stored calendar does not stay
        raise
    _settings().settings["calendars"].append(calendar)
    _save()
    return calendar


def add_subscribed(name, url, minutes=None):
    """Adds a Subscribed calendar and fetches it once. Raises ValueError (never carrying the URL) if the address is
    not usable or cannot be fetched."""
    from daytree import status, sync
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() not in ("https", "http", "webcal") or not parts.hostname or len(url) > 2000:
        raise ValueError("Enter an address that starts with https://, http:// or webcal://.")
    calendar = new("url", name or parts.hostname, url=url, interval_minutes=_settings().clamp(minutes or URL_MINUTES))
    try:
        found = sync.fetch_url(calendar)
    except ValueError:
        drop_missing()
        raise
    _settings().settings["calendars"].append(calendar)
    _save()
    status.record_calendar(calendar["id"], format=found)
    return calendar


def update_options(changes):
    """Changes options of Calendars from plain values: {id: {"name", "color", "interval", "homepage", "feed",
    "tag"}}, every key optional. An empty name and a color that is no #rrggbb are ignored, and the picker's default
    color does not replace "no color". interval counts for Subscribed calendars only. Raises ValueError for an
    interval that is not a number, before anything changes."""
    clamp = _settings().clamp
    minutes = {}
    for calendar_id, values in changes.items():
        calendar = find(calendar_id)
        if calendar and is_subscribed(calendar) and values.get("interval"):
            minutes[calendar_id] = clamp(values["interval"])
    for calendar_id, values in changes.items():
        calendar = find(calendar_id)
        if not calendar:
            continue
        if values.get("name"):
            calendar["name"] = values["name"][:60]
        color = values.get("color", "")
        if HEX_COLOR.fullmatch(color) and not (color == DEFAULT_COLOR and not calendar["color"]):
            calendar["color"] = color.lower()
        if calendar_id in minutes:
            calendar["interval_minutes"] = minutes[calendar_id]
        for key in ("homepage", "feed", "tag"):
            if key in values:
                calendar[key] = bool(values[key])
    _save()


def renew_tokens():
    """Gives every Calendar a new feed token."""
    for calendar in all_calendars():
        calendar["token"] = secrets.token_urlsafe(24)
    _save()


def remove(calendar_id):
    """Removes a Calendar with its stored events and sync status."""
    _settings().settings["calendars"] = [c for c in all_calendars() if c["id"] != calendar_id]
    _save()
    drop_missing()


def replace_all(new_calendars):
    """Replaces every Calendar (a restore). The new ones are checked like stored ones; the dropped lose their data."""
    cfg = _settings()
    cfg.settings["calendars"] = new_calendars
    normalize(cfg.settings)
    _save()
    drop_missing()


# ---------------------------------------------------------------- normalizing
def normalize(s):
    """The Calendar part of normalizing stored settings s, in place: legacy formats brought up to date, Calendars with
    a broken identity dropped, wrong-typed fields back to their default. Returns whether anything changed."""
    clamp = _settings().clamp
    dirty = False
    tags = s.pop("calendar_tags", False)   # up to 0.32: one switch for every Calendar's name tag
    code, name = s.pop("calendar_code", ""), s.pop("calendar_name", "")
    if code and not s["calendars"]:   # up to 0.26: one TimeTree calendar
        s["calendars"] = [new("timetree", name or code, code)]
        dirty = True
    # Ids become file names, so anything else than a plain id is dropped (a restored backup is outside data)
    ids = set()
    checked = []
    for c in s["calendars"] if isinstance(s["calendars"], list) else []:
        if (isinstance(c, dict) and isinstance(c.get("id"), str) and ID.fullmatch(c["id"])
                and c.get("kind") in KINDS and isinstance(c.get("name"), str)
                and c["id"] not in ids and (c["kind"] != "url" or isinstance(c.get("url"), str))):
            ids.add(c["id"])
            checked.append(c)
    dirty = dirty or len(checked) != len(s["calendars"])
    s["calendars"] = checked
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
_ALLDAY_RE = re.compile(
    rb"^(DTSTART|DTEND|EXDATE|RDATE|RECURRENCE-ID)(?![^:\r\n]*VALUE=)([^:\r\n]*):(\d{8}(?:,\d{8})*)(?=\r?$)", re.M
)


def fix_ics(raw, name=""):
    """Repair defects in the exporter's output: all-day dates lack VALUE=DATE (invalid per RFC 5545), and
    VTIMEZONE only covers the stored start dates, so recurrences miss daylight saving time. Also adds the
    headers calendar subscriptions expect and drops COLOR, which strict RFC 5545 parsers do not know."""
    raw = _ALLDAY_RE.sub(rb"\1\2;VALUE=DATE:\3", raw)
    try:
        cal = Calendar.from_ical(raw)
        cal.subcomponents = [c for c in cal.subcomponents if c.name != "VTIMEZONE"]
        starts = [e.decoded("DTSTART") for e in cal.walk("VEVENT")]
        dates = [s.date() if isinstance(s, datetime) else s for s in starts]
        last = date.today() + timedelta(days=3650)
        cal.add_missing_timezones(min(dates, default=date.today()) - timedelta(days=1), last)
        for tz in cal.walk("VTIMEZONE"):
            tz.pop("COMMENT", None)
        for event in cal.walk("VEVENT"):
            event.pop("COLOR", None)
        cal["CALSCALE"] = "GREGORIAN"
        cal["METHOD"] = "PUBLISH"
        if name:
            cal["X-WR-CALNAME"] = name
        return cal.to_ical()
    except Exception:  # noqa: BLE001
        return raw


def event_colors(raw):
    """TimeTree colors by event UID. The published feed has no COLOR, so the homepage keeps them separately."""
    colors = {}
    for block in raw.replace(b"\r\n ", b"").decode("utf-8", "replace").split("BEGIN:VEVENT")[1:]:
        uid = re.search(r"^UID:(.+?)\r?$", block, re.M)
        color = re.search(r"^COLOR:(#[0-9a-fA-F]{6})\r?$", block, re.M)
        if uid and color:
            colors[uid.group(1)] = color.group(1)
    return colors


def store(calendar, raw, check=True):
    """Repairs the raw iCalendar bytes of a Calendar and stores them, replacing its old events. With check, raises
    ValueError first if the bytes are not a calendar (uploads and Fetches); the TimeTree export is stored as it comes."""
    if check:
        try:
            if Calendar.from_ical(raw.decode("utf-8-sig", "replace")).name != "VCALENDAR":
                raise ValueError
        except ValueError:
            raise ValueError("The file is not a usable calendar.")
    save(calendar["id"], fix_ics(raw, calendar["name"]).decode("utf-8", "replace"), event_colors(raw))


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
