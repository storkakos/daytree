"""Shared test setup. No network, no Docker, no real TimeTree or Cloudflare.

The app reads its key and settings on import, so the temporary data and key directories, a fake `cloudflared`
and an old plaintext settings file (to migrate) are prepared here before anything imports the app.
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp())
DATA, SECRETS, BIN = TMP / "data", TMP / "secrets", TMP / "bin"
for folder in (DATA, SECRETS, BIN):
    folder.mkdir()
os.environ.update(DATA_DIR=str(DATA), SECRET_KEY_FILE=str(SECRETS / "secret.key"))
os.environ.pop("SECRET_KEY", None)

# Fake cloudflared: reports a connection and writes the token it received via the environment
TOKEN_SEEN = TMP / "tunnel_token_seen"
fake = BIN / "cloudflared"
fake.write_text('#!/bin/sh\necho "2026 INF Registered tunnel connection connIndex=0"\n'
                f'echo "$TUNNEL_TOKEN" > {TOKEN_SEEN}\nexec sleep 300\n')
fake.chmod(0o755)
os.environ["PATH"] = f"{BIN}{os.pathsep}{os.environ['PATH']}"

LEGACY = {"email": "a@b.de", "password": "PLAINPW-123", "token": "legacytoken-ABC"}
(DATA / "settings.json").write_text(json.dumps(LEGACY))

from daytree import auth, calendars, core, display, sync, settings as cfg  # noqa: E402
from daytree.web import app  # noqa: E402

ORIGIN = {"Origin": "http://localhost"}        # same-site header that passes the CSRF check
PUBLIC = {"HTTP_CF_CONNECTING_IP": "203.0.113.9"}   # environ_overrides for a request through the tunnel


@pytest.fixture
def client():
    return app.test_client()


def use_calendar(ics=None, code="fam123", name="Family", colors=None, **options):
    """Adds a selected TimeTree calendar and, with ics, stores its data as a sync would."""
    source = {**calendars.new("timetree", name, code), **options}
    calendars.replace_all([c for c in calendars.all_calendars() if c["id"] != code] + [source])
    if ics is not None:
        calendars.save(code, ics, colors)
    return source


@pytest.fixture(autouse=True)
def restore_settings():
    """Every test starts from the settings after the migration, and nothing it changes leaks into the next one."""
    saved = copy.deepcopy(cfg.settings)
    yield
    cfg.settings.clear()
    cfg.settings.update(saved)
    cfg.save()
    cfg.apply_timezone()
    shutil.rmtree(core.CALENDAR_DIR, ignore_errors=True)
    display.backgrounds.clear()
    display.weather.clear()
    auth._sessions.clear()
    auth._failures.update(count=0, until=0.0)


@pytest.fixture(autouse=True)
def finish_background_syncs(restore_settings, monkeypatch):
    """A sync a test starts through `sync.start_in_background()` ends before the test's data is removed.

    Without this the thread outlives its test and prunes or stores calendars while a later test runs (#123).
    Depends on `restore_settings` so it tears down first.
    """
    started = []

    def start():
        thread = threading.Thread(target=sync.run_sync, daemon=True)
        started.append(thread)
        thread.start()

    monkeypatch.setattr(sync, "start_in_background", start)
    yield started
    for thread in started:
        thread.join(timeout=30)
    leaked = [t for t in started if t.is_alive()]
    assert not leaked, "a sync started by the test is still running"
