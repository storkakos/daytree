"""What a Calendar is: its defaults, kinds and id rule, creating one, normalizing stored Calendars, and the questions
the rest of the app asks about them. A Calendar is a dict in settings["sources"]; code outside this module asks it
which Calendars are TimeTree, uploaded, subscribed, on the homepage or in the Combined feed instead of checking
kind or flags itself. Templates may still read kind for display."""
import re
import secrets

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
