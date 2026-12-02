"""The Weather: the current conditions and forecast for the owner's address, from Open-Meteo. This module owns the cache
and its 30-minute expiry, the geocoding of the address and the forecast lookup. The network is reached only through
the adapter passed as `fetch` (default `network.get_json`), and the current time is passed in as `now`.

The failure rule: a failed lookup before any data has been fetched means "no weather" (`current()` returns None); a
failed lookup with older data keeps that data and tries again on the next call. The homepage route only maps HTTP and
words the conditions. No Flask."""
import urllib.parse

from daytree import network

CACHE_SECONDS = 1800
TEXT = {
    "Clear sky": (0,),
    "Partly cloudy": (1, 2),
    "Overcast": (3,),
    "Fog": (45, 48),
    "Drizzle": (51, 53, 55, 56, 57),
    "Rain": (61, 63, 65, 66, 67, 80, 81, 82),
    "Snow": (71, 73, 75, 77, 85, 86),
    "Thunderstorm": (95, 96, 99),
}
ICONS = {       # names in static/weather-sprites.svg
    "clearsky": (0,), "fewclouds": (1,), "brokenclouds": (2,), "overcastclouds": (3,), "mist": (45, 48),
    "lightrain": (51, 53, 55, 56, 57), "rain": (61, 63, 65, 66, 67), "sunnyrain": (80, 81, 82),
    "snow": (71, 73, 75, 77, 85, 86), "thunderstorm": (95, 96, 99),
}

_cache = {}         # temperature, code, day, hours, days, expires


def clear():
    """Forgets the cached weather, so the next call looks it up again (new address, unit or restored backup)."""
    _cache.clear()


def geocode(city, language, fetch=network.get_json):
    """First match of a place name as (lat, lon, label), or None. A failed lookup raises."""
    query = urllib.parse.urlencode({"name": city, "count": 1, "language": language})
    results = fetch(f"https://geocoding-api.open-meteo.com/v1/search?{query}").get("results")
    if not results:
        return None
    return results[0]["latitude"], results[0]["longitude"], results[0]["name"]


def icon(code, day=True):
    name = next((icon for icon, codes in ICONS.items() if code in codes), "overcastclouds")
    if name == "sunnyrain" and not day:
        name = "rain"                # the sprite has no night version of this one
    return f"weather-{'day' if day else 'night'}-{name}"


def text(code):
    """The English words for a weather code; the caller translates them."""
    return next((t for t, codes in TEXT.items() if code in codes), "Overcast")


def forecast(data):
    """The next 10 hours and every day from an Open-Meteo answer. Times stay local to the place."""
    now = data["current"].get("time", "")[:13]
    hourly, daily = data.get("hourly", {}), data.get("daily", {})
    hours = [
        {"time": t, "temperature": round(value), "icon": icon(code, bool(day))}
        for t, value, code, day in zip(hourly.get("time", []), hourly.get("temperature_2m", []), hourly.get("weather_code", []),
                                       hourly.get("is_day", [1] * len(hourly.get("time", []))))
        if t[:13] >= now and value is not None
    ]
    days = [
        {"date": d, "high": round(high), "low": round(low), "icon": icon(code)}
        for d, high, low, code in zip(daily.get("time", []), daily.get("temperature_2m_max", []),
                                      daily.get("temperature_2m_min", []), daily.get("weather_code", []))
        if high is not None and low is not None
    ]
    return {"hours": hours[:10], "days": days}


def current(lat, lon, unit, now, fetch=network.get_json):
    """The weather at a place as {temperature, code, day, hours, days}, looked up when the cache has expired at `now`
    (seconds since the epoch). None when the first lookup fails; a later failure keeps the last data."""
    if now >= _cache.get("expires", 0):
        query = urllib.parse.urlencode({
            "latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code,is_day",
            "hourly": "temperature_2m,weather_code,is_day", "daily": "weather_code,temperature_2m_max,temperature_2m_min",
            "forecast_days": 15,         # today and the longest upcoming range
            "temperature_unit": unit, "timezone": "auto",
        })
        try:
            data = fetch(f"https://api.open-meteo.com/v1/forecast?{query}")
            conditions = data["current"]
            _cache.update(temperature=round(conditions["temperature_2m"]), code=conditions["weather_code"],
                          expires=now + CACHE_SECONDS, day=bool(conditions.get("is_day", 1)), **forecast(data))
        except Exception:  # noqa: BLE001
            if "code" not in _cache:
                return None
    return {k: _cache[k] for k in ("temperature", "code", "day", "hours", "days")}
