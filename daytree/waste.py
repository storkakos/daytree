"""The Waste calendar: the uploaded calendar of waste collection days. The only code that writes its file (core.WASTE_FILE).

It is not a Calendar: it never appears in feeds. A usable Waste calendar is an iCalendar file with at least one event
that has a title (a waste type), at most MAX_BYTES large. An upload switches the waste display on, and removing the file
resets the waste settings; both go through settings.change(). The homepage asks it for waste types, colors, the bins of
the coming days and a change stamp. A file breaking a rule raises WasteError, whose message is shown to the user.
No Flask.
"""
import hashlib
from datetime import date, datetime, timedelta

import recurring_ical_events
from cryptography.fernet import InvalidToken
from icalendar import Calendar

from daytree import settings as setting_rules
from daytree.calendars import local_time
from daytree.core import WASTE_FILE, read_encrypted, write_encrypted
from daytree.settings import settings

MAX_BYTES = 2 * 1024 * 1024
# First match in the lowercase collection name; the user can change every color in the settings
DEFAULT_COLORS = (("bio", "#8b5a2b"), ("papier", "#2f6fde"), ("paper", "#2f6fde"), ("gelb", "#f2c40f"),
                  ("plast", "#f2c40f"), ("rest", "#6b7280"), ("glas", "#2e9e5b"), ("glass", "#2e9e5b"))
FALLBACK_COLOR = "#9ca3af"


class WasteError(ValueError):
    """A file breaks a Waste calendar rule. The message is shown to the user."""


def _types(calendar):
    return sorted({str(event.get("SUMMARY", "")).strip() for event in calendar.walk("VEVENT")} - {""})


def _usable(text):
    """The text if it is a usable Waste calendar, else WasteError."""
    try:
        usable = isinstance(text, str) and bool(_types(Calendar.from_ical(text)))
    except ValueError:
        usable = False
    if not usable:
        raise WasteError("The file is not a usable calendar.")
    return text


def _calendar():
    try:
        return Calendar.from_ical(read_encrypted(WASTE_FILE)["ics"])
    except (OSError, InvalidToken, ValueError, KeyError):
        return None


# ---------------------------------------------------------------- commands
def update(enabled, day_before, color_at, upload=None):
    """Apply the settings form: display switch, day-before reminder and the colors of the waste types.

    upload is the raw bytes of a new file (read at most MAX_BYTES + 1); it replaces the stored file and switches the
    display on. color_at(index) gives the color chosen for the waste type at that position of types(); values that
    are not #rrggbb colors are ignored. A bad upload raises WasteError and changes nothing.
    """
    if upload is not None:
        if len(upload) > MAX_BYTES:
            raise WasteError("The file is too large.")
        write_encrypted(WASTE_FILE, {"ics": _usable(upload.decode("utf-8-sig", "replace"))})
        enabled = True
    colors = dict(settings["waste_colors"])
    for index, title in enumerate(types()):
        color = color_at(index)
        if setting_rules.is_color(color):
            colors[title] = color
    setting_rules.change(waste_colors=colors, waste_enabled=bool(enabled), waste_day_before=bool(day_before))


def remove():
    """Delete the Waste calendar and reset the waste settings."""
    WASTE_FILE.unlink(missing_ok=True)
    setting_rules.change(waste_colors={}, waste_enabled=False, waste_day_before=False)


# ---------------------------------------------------------------- backup
def ics_text():
    """The stored file as text, or None if there is none."""
    return read_encrypted(WASTE_FILE)["ics"] if WASTE_FILE.exists() else None


def check(text):
    """The Waste calendar of a backup: None or a usable calendar. Raises WasteError otherwise."""
    return None if text is None else _usable(text)


def restore(text):
    """Replace the Waste calendar with checked text from a backup, or remove it for None. Settings stay as they are."""
    if text is None:
        WASTE_FILE.unlink(missing_ok=True)
    else:
        write_encrypted(WASTE_FILE, {"ics": check(text)})


# ---------------------------------------------------------------- questions of the homepage
def stamp():
    """Changes with the file, colors and timing, so open homepages know when to redraw the bins. Reveals neither."""
    modified = WASTE_FILE.stat().st_mtime if WASTE_FILE.exists() else 0
    state = f"{modified}{sorted(settings['waste_colors'].items())}{settings['waste_day_before']}"
    return hashlib.sha256(state.encode()).hexdigest()[:12]


def types():
    """The waste types (event titles) of the stored file, sorted; empty without a file."""
    calendar = _calendar()
    return _types(calendar) if calendar else []


def color(title):
    """The color chosen for a waste type, else one guessed from its name."""
    if title in settings["waste_colors"]:
        return settings["waste_colors"][title]
    return next((value for word, value in DEFAULT_COLORS if word in title.lower()), FALLBACK_COLOR)


def days(count, today=None):
    """The bins of `count` days from today, one entry per day; with the reminder a bin shows the day before."""
    today = today or date.today()
    early = timedelta(days=1 if settings["waste_day_before"] else 0)
    result = {today + timedelta(days=i): [] for i in range(count)}
    calendar = _calendar()
    for event in recurring_ical_events.of(calendar).between(today, today + timedelta(days=count) + early) if calendar else []:
        start = local_time(event.decoded("DTSTART"))
        day = (start.date() if isinstance(start, datetime) else start) - early
        title = str(event.get("SUMMARY", "")).strip()
        if day in result and title and title not in [item["title"] for item in result[day]]:
            result[day].append({"title": title, "color": color(title)})
    return [{"date": day.isoformat(), "bins": bins} for day, bins in result.items()]
