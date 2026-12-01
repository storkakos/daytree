"""Storage: data paths, the encryption key and encrypted files. The settings are in settings.py. No Flask in here."""
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet


DATA = Path(os.environ.get("DATA_DIR", "/data"))
KEY_FILE = Path(os.environ.get("SECRET_KEY_FILE", "/secrets/secret.key"))
CALENDAR_DIR = DATA / "calendars"          # one fully encrypted file per calendar: its ICS and the TimeTree colors
LEGACY_ICS = DATA / "timetree.ics"         # up to 0.26: the one calendar, unencrypted -> migrated, then deleted
LEGACY_COLORS = DATA / "event_colors.json"
STATE_FILE = DATA / "state.json"
SETTINGS_FILE = DATA / "settings.enc"      # fully encrypted (Fernet)
BACKGROUND_FILE = DATA / "background.json"   # current photos, so a restart does not change them
WASTE_FILE = DATA / "waste.enc"            # waste collection calendar, fully encrypted (Fernet)
TASKS_FILE = DATA / "tasks.enc"            # fully encrypted (Fernet)
LEGACY_FILE = DATA / "settings.json"       # old plaintext format -> migrated, then deleted


# ---------------------------------------------------------------- encryption
def _load_key() -> bytes:
    """Key from SECRET_KEY (environment) or the key file; generated on first start.
    The key file deliberately lives outside the data directory (separate volume)."""
    env = os.environ.get("SECRET_KEY")
    if env:
        return env.strip().encode()
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes().strip()
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


FERNET = Fernet(_load_key())


def write_encrypted(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(FERNET.encrypt(json.dumps(value, ensure_ascii=False).encode()))
    tmp.replace(path)


def read_encrypted(path):
    return json.loads(FERNET.decrypt(path.read_bytes()))


def calendar_file(calendar_id):
    return CALENDAR_DIR / f"{calendar_id}.enc"
