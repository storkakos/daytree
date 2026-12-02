"""The Background photo: the photo behind the homepage, one per orientation (landscape, portrait), from Picsum. This module
owns the photos in memory, the stored photos file (`/data/background.json`, so a restart keeps them), when a new photo
is fetched and the manual refresh. The network is reached only through the adapter passed as `fetch` (default
`network.get_json`), and the current time is passed in as `now`.

Nothing is read at import: the stored file is read on first use. A failed lookup keeps the current photo, or none
before the first one. The homepage routes only map HTTP. No Flask."""
import json
import random

from daytree import network
from daytree.core import BACKGROUND_FILE

ORIENTATIONS = ("landscape", "portrait")
FIELDS = ("url", "author", "link", "location")      # what the homepage gets; "fetched" stays here

photos = {}          # orientation -> {"url", "author", "link", "location", "fetched"}
_loaded = False


def load():
    """The photos in the stored file, or none when it is missing or unreadable."""
    try:
        return json.loads(BACKGROUND_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _ensure_loaded():
    global _loaded
    if not _loaded:
        photos.update(load())
        _loaded = True


def forget():
    """Forgets the photos in memory, as a restart does: the next call reads the stored file again."""
    global _loaded
    photos.clear()
    _loaded = False


def photo(orientation, fetch=network.get_json):
    """A random Picsum photo that suits the orientation, as {url, author, link, location}. A failed lookup raises."""
    found = fetch(f"https://picsum.photos/v2/list?page={random.randint(1, 30)}&limit=30")
    wide = orientation == "landscape"
    matching = [p for p in found if (p["width"] >= p["height"]) == wide] or found
    chosen = random.choice(matching)
    size = "2560/1600" if wide else "1600/2560"
    return {"url": f"https://picsum.photos/id/{chosen['id']}/{size}", "author": chosen["author"], "link": chosen["url"],
            "location": ""}


def current(orientation, seconds, now, fetch=network.get_json, find=None):
    """The photo for an orientation as {url, author, link, location}, or None. A new one is looked up when there is none
    yet or the current one is `seconds` old at `now`, and then stored. `find(orientation)` replaces the Picsum lookup."""
    _ensure_loaded()
    entry = photos.get(orientation)
    if not entry or now - entry["fetched"] >= seconds:
        try:
            entry = {**(find(orientation) if find else photo(orientation, fetch)), "fetched": now}
            photos[orientation] = entry
            BACKGROUND_FILE.write_text(json.dumps(photos))
        except Exception:  # noqa: BLE001
            pass
    if not entry:
        return None
    return {k: entry[k] for k in FIELDS}


def refresh():
    """The manual refresh: forgets every photo and the stored file, so the next call looks up new ones."""
    global _loaded
    photos.clear()
    _loaded = True
    BACKGROUND_FILE.unlink(missing_ok=True)
