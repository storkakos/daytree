"""The Weather module through its interface: a fake network adapter and a passed-in time, no network and no Flask."""
import pytest

from daytree import weather

NOW = 1_800_000_000.0
ANSWER = {"current": {"temperature_2m": 9.6, "weather_code": 61, "is_day": 0}}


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
def empty_cache():
    weather.clear()
    yield
    weather.clear()


def test_first_fetch():
    net = FakeNetwork(ANSWER)
    now = weather.current(54.3, 9.7, "celsius", NOW, fetch=net)
    assert now == {"temperature": 10, "code": 61, "day": False, "hours": [], "days": []}
    assert "latitude=54.3" in net.urls[0] and "temperature_unit=celsius" in net.urls[0]


def test_cache_hit_until_expiry():
    net = FakeNetwork(ANSWER, {"current": {"temperature_2m": 2.0, "weather_code": 0}})
    weather.current(54.3, 9.7, "celsius", NOW, fetch=net)
    assert weather.current(54.3, 9.7, "celsius", NOW + weather.CACHE_SECONDS - 1, fetch=net)["temperature"] == 10
    assert len(net.urls) == 1
    assert weather.current(54.3, 9.7, "celsius", NOW + weather.CACHE_SECONDS, fetch=net)["temperature"] == 2
    assert len(net.urls) == 2


def test_failure_without_data_means_no_weather():
    assert weather.current(54.3, 9.7, "celsius", NOW, fetch=FakeNetwork(OSError("offline"))) is None
    assert weather.current(54.3, 9.7, "celsius", NOW, fetch=FakeNetwork({"unexpected": 1})) is None


def test_failure_with_old_data_keeps_it_and_tries_again():
    net = FakeNetwork(ANSWER, OSError("offline"), OSError("offline"), {"current": {"temperature_2m": 2.0, "weather_code": 0}})
    weather.current(54.3, 9.7, "celsius", NOW, fetch=net)
    later = NOW + weather.CACHE_SECONDS
    assert weather.current(54.3, 9.7, "celsius", later, fetch=net)["temperature"] == 10
    assert weather.current(54.3, 9.7, "celsius", later + 1, fetch=net)["temperature"] == 10     # no new expiry after a failure
    assert weather.current(54.3, 9.7, "celsius", later + 2, fetch=net)["temperature"] == 2
    assert len(net.urls) == 4


def test_clear_forgets_the_cache():
    net = FakeNetwork(ANSWER, OSError("offline"))
    weather.current(54.3, 9.7, "celsius", NOW, fetch=net)
    weather.clear()
    assert weather.current(54.3, 9.7, "celsius", NOW, fetch=net) is None


def test_geocode():
    net = FakeNetwork({"results": [{"latitude": 54.3, "longitude": 9.6, "name": "Rendsburg"}]}, {"results": []}, {})
    assert weather.geocode("rendsburg", "de", fetch=net) == (54.3, 9.6, "Rendsburg")
    assert "name=rendsburg" in net.urls[0] and "language=de" in net.urls[0]
    assert weather.geocode("nowhere", "en", fetch=net) is None and weather.geocode("nowhere", "en", fetch=net) is None
    with pytest.raises(OSError):
        weather.geocode("x", "en", fetch=FakeNetwork(OSError("offline")))


def test_text_and_icon():
    assert weather.text(61) == "Rain" and weather.text(1234) == "Overcast"
    assert weather.icon(80) == "weather-day-sunnyrain" and weather.icon(80, False) == "weather-night-rain"
