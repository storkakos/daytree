"""The settings: every setting's default and rule, migrations, load and save, the change command and the time zone.

A rule says what a value may be. A person's input that breaks a rule is refused (SettingError); a value from storage
or a backup is corrected instead: numbers are clamped, unknown choices fall back to their default. Calendars are the
Calendars module's: the setting `calendars` is only normalized by it. No Flask in here.
"""
import json
import os
import re
import secrets
import threading
import time
from collections import namedtuple
from zoneinfo import ZoneInfo, available_timezones

from cryptography.fernet import InvalidToken

from daytree import calendars
from daytree import core

PUBLIC_AREAS = ("ics", "homepage", "api")                  # what the tunnel may reach, chosen in the settings
SECRET_KEYS = ("password", "tunnel_token", "lock_hash", "api_tokens", "notify_url")   # never passed to templates as they are
LANGUAGES = ("en", "de")
DEFAULT_TZ = os.environ.get("TZ", "")                      # from docker-compose / .env
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
URL = re.compile(r"https?://\S+")
TUNNEL_TOKEN = re.compile(r"eyJ[A-Za-z0-9+/_=\-]+")
HOSTNAME = re.compile(r"[a-z0-9]([a-z0-9.\-]*[a-z0-9])?")

# kind: flag | text (limit = longest) | data (a list, dict or number whose content is checked elsewhere)
#       | number (low, high, step) | choice (options) | subset (options) | color | colors (name -> color) | url | timezone
#       | tunnel_token | hostname (both may be empty)
Rule = namedtuple("Rule", "kind default options limit low high step", defaults=(None,) * 4 + (1,))


def _flag(default):
    return Rule("flag", default)


def _text(default="", limit=None):
    return Rule("text", default, limit=limit)


def _data(default):
    return Rule("data", default)


def _number(default, low, high, step=1):
    return Rule("number", default, low=low, high=high, step=step)


def _choice(default, *options):
    return Rule("choice", default, options=options)


RULES = {
    "email": _text(), "password": _text(),
    "timetree_offer": _data([]),       # [{"name": ..., "code": ...}] the TimeTree offer, from the last sign-in
    "calendars": _data([]),            # the Calendars Daytree syncs, shows and serves; see calendars.new()
    "interval_minutes": _number(180, 30, 1440, step=30),
    "token": _text(),                  # token embedded in the ICS URL
    "public_areas": Rule("subset", [], options=PUBLIC_AREAS),   # for requests through the tunnel; empty = only /ping
    "public_hostname": Rule("hostname", ""), "tunnel_enabled": _flag(False), "tunnel_token": Rule("tunnel_token", ""),
    "lock_hash": _text(),              # scrypt hash of the settings padlock password
    "notify_url": Rule("url", "", limit=500),             # ntfy topic or webhook for sync failures; the URL itself is the secret
    "notify_format": _choice("ntfy", "ntfy", "json"),
    "api_tokens": _data([]),           # [{"id", "name", "hash" (SHA-256), "write", "created", "last_used"}]
    "language": _choice("auto", "auto", *LANGUAGES),
    "appearance": _choice("auto", "auto", "light", "dark"),     # for the settings pages and the setup popup
    "timezone": Rule("timezone", ""),  # empty = DEFAULT_TZ
    "time_format": _choice("24", "24", "12"),
    "date_style": _choice("long", "long", "numeric"),
    "tasks_enabled": _flag(True),      # shows the tasks panel on the homepage
    "upcoming_days": _number(7, 3, 14),    # days after today in the "Next days" list
    "show_seconds": _flag(False),
    "clock_style": _choice("digital", "digital", "analog"),
    "clock_size": _number(100, 50, 200),   # percent
    "greeting_enabled": _flag(True), "greeting_name": _text(limit=40),
    "weather_enabled": _flag(False), "weather_city": _text(limit=80),
    "weather_lat": _data(None), "weather_lon": _data(None),
    "weather_unit": _choice("celsius", "celsius", "fahrenheit"),
    "weather_forecast": _choice("off", "off", "hours", "days"),
    "waste_enabled": _flag(False),
    "waste_colors": Rule("colors", {}),         # collection name -> #rrggbb
    "waste_day_before": _flag(False),  # show a bin the day before the collection instead of on it
    "background_type": _choice("photo", "photo", "color"),
    "background_color": Rule("color", "#1c2733"),
    "background_every": _choice("hour", "hour", "day", "fixed", "custom"),
    "background_minutes": _number(30, 1, 1440),   # used by "custom"
    "background_blur": _number(0, 0, 50),         # pixels
    "background_brightness": _number(60, 20, 100),    # percent
    "font_family": _choice("system", "system", "inter", "nunito", "poppins", "lora", "playfair"),
    "font_size": _number(100, 70, 150),           # percent
    "font_weight": _number(300, 300, 700),
}
DEFAULTS = {key: rule.default for key, rule in RULES.items()}

_lock = threading.Lock()


class SettingError(ValueError):
    """A value breaks its setting's rule."""


def choices(key):
    """The allowed values of a choice setting."""
    return RULES[key].options


def clamp(value, key="interval_minutes"):
    """A number limited to its setting's range and snapped to its step (the 30-minute grid for intervals)."""
    rule = RULES[key]
    return max(rule.low, min(rule.high, round(int(value) / rule.step) * rule.step))


def is_color(value):
    return bool(COLOR.fullmatch(value))


def theme():
    """"light" or "dark" when the appearance fixes the look, "" when the page follows the device."""
    return settings["appearance"] if settings["appearance"] != DEFAULTS["appearance"] else ""


def _same_type(value, default):
    if default is None:                       # weather coordinates
        return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool))
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, type(default))


def check_types(stored):
    """Raises SettingError if a stored value has the wrong type for its setting. Values are not corrected here."""
    for key, rule in RULES.items():
        if key in stored and not _same_type(stored[key], rule.default):
            raise SettingError(key)


def _valid(key, value):
    """The value if it follows the rule of its setting; SettingError if not. Numbers are clamped, text is cut."""
    rule = RULES[key]
    if not _same_type(value, rule.default):
        raise SettingError(key)
    if rule.kind == "number":
        return max(rule.low, min(rule.high, round(value / rule.step) * rule.step)) if rule.step > 1 else \
            max(rule.low, min(rule.high, value))
    if rule.kind == "choice" and value not in rule.options:
        raise SettingError(key)
    if rule.kind == "subset":
        if not all(v in rule.options for v in value):
            raise SettingError(key)
        return [v for v in rule.options if v in value]
    if rule.kind == "color" and not COLOR.fullmatch(value):
        raise SettingError(key)
    if rule.kind == "colors" and not all(COLOR.fullmatch(c) for c in value.values()):
        raise SettingError(key)
    if rule.kind == "url" and value and (len(value) > rule.limit or not URL.fullmatch(value)):
        raise SettingError(key)
    if rule.kind == "tunnel_token" and value and not TUNNEL_TOKEN.fullmatch(value):
        raise SettingError(key)
    if rule.kind == "hostname" and value and not HOSTNAME.fullmatch(value):
        raise SettingError(key)
    if rule.kind == "timezone" and value and value not in available_timezones():
        raise SettingError(key)
    if rule.kind == "text" and rule.limit:
        return value[:rule.limit]
    return value


def _corrected(key, value):
    """Like _valid, for values from storage: whatever cannot be made to follow the rule becomes the default."""
    try:
        return _valid(key, value)
    except SettingError:
        rule = RULES[key]
        if rule.kind == "subset" and isinstance(value, list):
            return [v for v in rule.options if v in value]
        return json.loads(json.dumps(rule.default))


def normalize(stored):
    """Stored settings with defaults for missing keys, old formats brought up to date and values corrected.
    Also used for backups. Returns the settings and whether they differ from what was stored."""
    s = json.loads(json.dumps(DEFAULTS))
    dirty = False
    if "timetree_offer" not in stored and ("sources" in stored or "calendars" in stored):
        # up to 0.33.5: `sources` held the Calendars and `calendars` the TimeTree offer
        stored = dict(stored)
        stored["timetree_offer"] = stored.pop("calendars", [])
        stored["calendars"] = stored.pop("sources", [])
        dirty = True
    s.update(stored)
    if "public_mode" in s:      # up to 0.15: one mode instead of areas
        s["public_areas"] = {"ics": ["ics"], "dashboard": ["ics", "homepage"]}.get(s.pop("public_mode"), [])
        dirty = True
    for key in RULES:
        if key == "calendars":
            continue            # the Calendars module's
        value = s[key]
        fixed = _corrected(key, value)
        if fixed != value or type(fixed) is not type(value):
            s[key] = fixed
            dirty = True
    if not s["token"]:
        s["token"] = secrets.token_urlsafe(24)
        dirty = True
    dirty = calendars.normalize(s) or dirty
    return s, dirty


def save():
    with _lock:
        core.write_encrypted(core.SETTINGS_FILE, settings)


def _save_new(s):
    with _lock:
        core.write_encrypted(core.SETTINGS_FILE, s)


def load():
    stored, dirty = {}, False
    if core.SETTINGS_FILE.exists():
        try:
            stored = core.read_encrypted(core.SETTINGS_FILE)
        except InvalidToken:
            raise SystemExit(
                "settings.enc cannot be decrypted with the available key. "
                "Restore the matching key, or delete settings.enc and set everything up again."
            )
    elif core.LEGACY_FILE.exists():
        try:
            stored = json.loads(core.LEGACY_FILE.read_text())
            dirty = True
        except Exception:
            pass
    s, changed = normalize(stored)
    if dirty or changed:
        _save_new(s)
        core.LEGACY_FILE.unlink(missing_ok=True)
    return s


def change(**values):
    """Change several settings at once from plain values: all are checked first and applied together, or none is
    (SettingError names the setting that broke its rule). Saves once and applies the time zone."""
    new = {}
    for key, value in values.items():
        if key not in RULES or key == "calendars":
            raise SettingError(key)
        new[key] = _valid(key, value)
    settings.update(new)
    save()
    apply_timezone()


def replace(new):
    """Replace every setting with the normalized dict new (a restore), in place. Does not save: the restore goes on
    to calendars.replace_all(), which saves."""
    settings.clear()
    settings.update(new)


settings = load()      # changed in place only, so every module shares the same dict


def needs_setup():
    return not (settings["email"] and settings["password"] and calendars.timetree())


# ---------------------------------------------------------------- time zone
def effective_timezone():
    name = settings["timezone"] or DEFAULT_TZ or "UTC"
    try:
        ZoneInfo(name)
        return name
    except (KeyError, ValueError, OSError):
        return "UTC"


def apply_timezone():
    """Local time of this process and its child processes follows the configured time zone."""
    os.environ["TZ"] = effective_timezone()
    if hasattr(time, "tzset"):
        time.tzset()


apply_timezone()
