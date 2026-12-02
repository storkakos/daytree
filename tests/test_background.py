"""The Background photo module through its interface: a fake network adapter and a passed-in time, no network and no
Flask."""
import json

import pytest

from daytree import background, core

NOW = 1_800_000_000.0
HOUR = 3600
WIDE = [{"id": "7", "author": "Ann", "width": 300, "height": 200, "url": "https://u/7"}]
TALL = [{"id": "8", "author": "Bo", "width": 200, "height": 300, "url": "https://u/8"}]


class FakeNetwork:
    """Answers every lookup with the next item; an exception item is raised instead."""

    def __init__(self, *answers):
        self.answers, self.urls = list(answers), []

    def __call__(self, url, headers=None):
        self.urls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture(autouse=True)
def no_photos():
    background.refresh()
    yield
    background.refresh()


def test_first_fetch():
    net = FakeNetwork(WIDE)
    photo = background.current("landscape", HOUR, NOW, fetch=net)
    assert photo == {"url": "https://picsum.photos/id/7/2560/1600", "author": "Ann", "link": "https://u/7", "location": ""}
    assert net.urls[0].startswith("https://picsum.photos/v2/list?")


def test_orientation_picks_a_matching_photo():
    photo = background.current("portrait", HOUR, NOW, fetch=FakeNetwork(WIDE + TALL))
    assert photo["url"] == "https://picsum.photos/id/8/1600/2560"


def test_cache_until_the_photo_is_old():
    net = FakeNetwork(WIDE, TALL)
    background.current("landscape", HOUR, NOW, fetch=net)
    assert background.current("landscape", HOUR, NOW + HOUR - 1, fetch=net)["author"] == "Ann"
    assert len(net.urls) == 1
    assert background.current("landscape", HOUR, NOW + HOUR, fetch=net)["author"] == "Bo"


def test_a_fixed_photo_never_changes():
    net = FakeNetwork(WIDE)
    background.current("landscape", float("inf"), NOW, fetch=net)
    assert background.current("landscape", float("inf"), NOW + 365 * 86400, fetch=net)["author"] == "Ann"


def test_failure_before_any_photo_gives_none():
    assert background.current("landscape", HOUR, NOW, fetch=FakeNetwork(OSError("offline"))) is None
    assert not core.BACKGROUND_FILE.exists()


def test_failure_keeps_the_last_photo():
    net = FakeNetwork(WIDE, OSError("offline"), TALL)
    background.current("landscape", HOUR, NOW, fetch=net)
    assert background.current("landscape", HOUR, NOW + HOUR, fetch=net)["author"] == "Ann"
    assert background.current("landscape", HOUR, NOW + HOUR, fetch=net)["author"] == "Bo"    # tries again next time


def test_refresh_fetches_a_new_photo():
    net = FakeNetwork(WIDE, TALL)
    background.current("landscape", HOUR, NOW, fetch=net)
    background.refresh()
    assert not core.BACKGROUND_FILE.exists()
    assert background.current("landscape", HOUR, NOW, fetch=net)["author"] == "Bo"


def test_photos_persist_across_a_reload():
    background.current("landscape", HOUR, NOW, fetch=FakeNetwork(WIDE))
    assert json.loads(core.BACKGROUND_FILE.read_text())["landscape"]["fetched"] == NOW
    background.forget()                                          # as a restart does
    assert background.photos == {}                               # nothing is read until the next call
    assert background.current("landscape", HOUR, NOW + 60, fetch=FakeNetwork())["author"] == "Ann"


def test_an_unreadable_file_means_no_photos():
    core.BACKGROUND_FILE.write_text("not json")
    background.forget()
    assert background.current("landscape", HOUR, NOW, fetch=FakeNetwork(OSError("offline"))) is None


def test_find_replaces_the_lookup():
    photo = {"url": "u", "author": "A", "link": "l", "location": "x"}
    assert background.current("portrait", HOUR, NOW, find=lambda orientation: photo) == photo
