"""The homepage: its pages, its config and what it shows - events, weather, background photos and waste bins."""
import json
import random
import time
import urllib.parse
from datetime import date, timedelta, timezone

from flask import Blueprint, jsonify, render_template, request

from daytree import VERSION, calendars
from daytree.auth import is_public
from daytree import settings as setting_rules
from daytree.core import BACKGROUND_FILE
from daytree.settings import DEFAULTS, LANGUAGES, SECRET_KEYS, effective_timezone, needs_setup, settings
from daytree.i18n import _, hours, language
from daytree.calendars import as_json, occurrences
from daytree import network, status, waste, weather

bp = Blueprint("display", __name__)

SYSTEM_FONT = '-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",system-ui,sans-serif'
FONT_NAMES = {"inter": "Inter", "nunito": "Nunito", "poppins": "Poppins", "lora": "Lora", "playfair": "Playfair Display"}
FONTS = {key: FONT_NAMES.get(key) for key in setting_rules.choices("font_family")}     # None = the system font
WASTE_MAX_BYTES = waste.MAX_BYTES          # the limit lives in the Waste calendar module
BACKGROUND_SECONDS = {"hour": 3600, "day": 86400, "fixed": float("inf")}
WEATHER_TEXT = weather.TEXT          # the Weather lives in its own module
WEATHER_ICONS = weather.ICONS


def view():
    """Settings for templates - without secrets (password, tunnel token)."""
    v = {k: val for k, val in settings.items() if k not in SECRET_KEYS}
    v["has_password"] = bool(settings["password"])
    v["has_tunnel_token"] = bool(settings["tunnel_token"])
    v["has_lock_password"] = bool(settings["lock_hash"])
    v["has_notify_url"] = bool(settings["notify_url"])
    v["interval_label"] = hours(settings["interval_minutes"])
    # A calendar URL can hold a private token: pages only see its host
    v["calendars"] = [{**{k: val for k, val in s.items() if k != "url"},
                     "host": urllib.parse.urlsplit(s["url"]).hostname if calendars.is_subscribed(s) else None} for s in calendars.all_calendars()]
    v["calendar_name"] = ", ".join(s["name"] for s in calendars.timetree())
    v["timetree_codes"] = [s["id"] for s in calendars.timetree()]
    return v


def display_config_strings():
    return ("No connection to Daytree", "All day", "Nothing planned today", "No tasks", "Delete task", "Starts at {time} · tap to dismiss",
            "Good morning", "Good afternoon", "Good evening", "Good night", "Photo by {name}")


def display_config():
    """Everything the homepage needs to draw itself. Free of secrets: it also reaches the public read-only view."""
    font = FONTS[settings["font_family"]]
    font_url = None
    if font:
        font_url = f"https://fonts.googleapis.com/css2?family={urllib.parse.quote_plus(font)}:wght@300;400;500;600;700&display=swap"
    return {
        "language": language(),
        "languageAuto": settings["language"] == "auto",
        "languages": LANGUAGES,
        "locale": "de-DE" if language() == "de" else "en-GB",
        "hour12": settings["time_format"] == "12",
        "timeZone": effective_timezone(),
        "dateStyle": settings["date_style"],
        "showSeconds": settings["show_seconds"],
        "clockStyle": settings["clock_style"],
        "clockSize": settings["clock_size"],
        "showTasks": settings["tasks_enabled"] and not is_public(),
        "upcomingDays": settings["upcoming_days"],
        "greeting": settings["greeting_enabled"],
        "name": "" if is_public() else settings["greeting_name"],
        "weather": settings["weather_enabled"],
        "forecast": settings["weather_forecast"],
        "waste": settings["waste_enabled"],
        "wasteStamp": waste.stamp(),
        "backgroundType": settings["background_type"],
        "backgroundColor": settings["background_color"],
        "blur": settings["background_blur"],
        "brightness": settings["background_brightness"],
        "fontFamily": f'"{font}",{SYSTEM_FONT}' if font else SYSTEM_FONT,
        "fontUrl": font_url,
        "fontSize": settings["font_size"],
        "fontWeight": settings["font_weight"],
        "text": {t: _(t) for t in display_config_strings()},
        "version": VERSION,
    }


@bp.route("/")
def dashboard():
    return render_template(
        "kiosk.html", s=view(), setup=needs_setup() and not is_public(), default_minutes=DEFAULTS["interval_minutes"],
        show_tasks=settings["tasks_enabled"] and not is_public(), config=display_config(), read_only=is_public(),
    )


@bp.get("/kiosk")
def kiosk():
    """The homepage for a fixed screen: tasks can be read but not changed, and there is no way into the settings."""
    return render_template(
        "kiosk.html", s=view(), setup=False, show_tasks=settings["tasks_enabled"] and not is_public(),
        config=display_config(), read_only=True,
    )


@bp.get("/api/config")
def api_config():
    return jsonify(display_config())


@bp.get("/api/events")
def api_events():
    today = date.today()
    last = today + timedelta(days=settings["upcoming_days"] + 1)
    return jsonify(events=as_json(occurrences(today, last)), stale=freshness())


def freshness():
    """A note for the homepage when its events may be out of date: the last sync failed, or the last success is older
    than two sync intervals. Empty while everything is fresh."""
    if needs_setup():
        return ""
    stale = status.staleness(settings["interval_minutes"])
    if stale is None:
        return ""
    if stale[0] == "never":
        return _("Calendar not updated yet")
    minutes = stale[1]
    if minutes < 120:
        return _("Last updated {count} min ago").format(count=minutes)
    if minutes < 48 * 60:
        return _("Last updated {count} h ago").format(count=minutes // 60)
    return _("Last updated {count} days ago").format(count=minutes // 1440)


# ---------------------------------------------------------------- waste collection
@bp.get("/api/waste")
def api_waste():
    if not settings["waste_enabled"]:
        return jsonify(enabled=False)
    return jsonify(enabled=True, days=waste.days(settings["upcoming_days"] + 1))


# ---------------------------------------------------------------- background photos
def fetch_json(url, headers=None):
    """The homepage's lookups go through the network adapter; tests can replace this name with a fake."""
    return network.get_json(url, headers)


def background_seconds():
    every = settings["background_every"]
    return settings["background_minutes"] * 60 if every == "custom" else BACKGROUND_SECONDS[every]


def load_backgrounds():
    try:
        return json.loads(BACKGROUND_FILE.read_text())
    except (OSError, ValueError):
        return {}


backgrounds = load_backgrounds()      # orientation -> {"url", "author", "link", "location", "fetched"}


def picsum_photo(orientation):
    photos = fetch_json(f"https://picsum.photos/v2/list?page={random.randint(1, 30)}&limit=30")
    wide = orientation == "landscape"
    matching = [p for p in photos if (p["width"] >= p["height"]) == wide] or photos
    photo = random.choice(matching)
    size = "2560/1600" if wide else "1600/2560"
    return {"url": f"https://picsum.photos/id/{photo['id']}/{size}", "author": photo["author"], "link": photo["url"], "location": ""}


@bp.get("/api/background")
def api_background():
    orientation = "portrait" if request.args.get("orientation") == "portrait" else "landscape"
    entry = backgrounds.get(orientation)
    if not entry or time.time() - entry["fetched"] >= background_seconds():
        try:
            entry = {**picsum_photo(orientation), "fetched": time.time()}
            backgrounds[orientation] = entry
            BACKGROUND_FILE.write_text(json.dumps(backgrounds))
        except Exception:  # noqa: BLE001
            pass
    if not entry:
        return jsonify(url=None)
    return jsonify({k: entry[k] for k in ("url", "author", "link", "location")})


@bp.post("/api/background/refresh")
def api_background_refresh():
    backgrounds.clear()
    BACKGROUND_FILE.unlink(missing_ok=True)
    return "", 204


# ---------------------------------------------------------------- weather
weather_icon = weather.icon


def geocode(city):
    """First match of a place name as (lat, lon, label), or None. A failed lookup raises."""
    return weather.geocode(city, language(), fetch=fetch_json)


@bp.get("/api/weather")
def api_weather():
    lat, lon = settings["weather_lat"], settings["weather_lon"]
    if not settings["weather_enabled"] or lat is None:
        return jsonify(enabled=False)
    now = weather.current(lat, lon, settings["weather_unit"], time.time(), fetch=fetch_json)
    if now is None:
        return jsonify(enabled=False)
    return jsonify(enabled=True, temperature=now["temperature"], text=_(weather.text(now["code"])), city=settings["weather_city"],
                   icon=weather.icon(now["code"], now["day"]),
                   hours=now["hours"], days=now["days"][:settings["upcoming_days"]])
