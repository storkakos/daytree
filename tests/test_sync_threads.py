"""A sync started in the background must not outlive its test (#123)."""
import threading

from conftest import ORIGIN
from daytree import sync


def test_background_sync_is_finished_by_the_test_teardown(client, monkeypatch, finish_background_syncs):
    release, running = threading.Event(), threading.Event()

    def slow_sync():
        running.set()
        release.wait(5)

    monkeypatch.setattr(sync, "run_sync", slow_sync)
    client.post("/sync", headers=ORIGIN)
    assert running.wait(5)
    (thread,) = finish_background_syncs        # observable: the started sync is tracked and still alive
    assert thread.is_alive()
    release.set()
    thread.join(5)
    assert not thread.is_alive()
