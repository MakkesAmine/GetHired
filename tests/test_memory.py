"""Starting the models on a computer that has no room for them freezes it: the API refuses first."""

import pytest

from api import __main__ as launcher
from api import memory


def test_it_refuses_when_less_memory_is_free_than_asked():
    with pytest.raises(SystemExit, match=r"2\.0 GB.*--min-free-gb 0"):
        memory.require_free(3.5, free=lambda: 2.0)


def test_it_goes_on_when_there_is_room():
    memory.require_free(3.5, free=lambda: 8.0)


@pytest.mark.parametrize("reading", [None, 0.5])
def test_a_minimum_of_zero_never_stops_it_and_an_unreadable_memory_does_not_either(reading):
    memory.require_free(0, free=lambda: reading)
    memory.require_free(3.5, free=lambda: None)


def test_the_memory_of_this_computer_can_be_read():
    free = memory.free_gb()

    assert free is None or free > 0


def test_the_server_is_not_started_without_room(monkeypatch):
    started = []
    monkeypatch.setattr(launcher.uvicorn, "run", lambda *args, **kwargs: started.append(kwargs))
    monkeypatch.setattr(memory, "free_gb", lambda: 1.0)

    with pytest.raises(SystemExit):
        launcher.main([])
    assert started == []

    launcher.main(["--min-free-gb", "0"])
    assert len(started) == 1


def test_a_launcher_can_ask_for_less_than_the_default(monkeypatch):
    """The graphics card holds the models: the computer needs less memory than on the processor."""
    started = []
    monkeypatch.setattr(launcher.uvicorn, "run", lambda *args, **kwargs: started.append(kwargs))
    monkeypatch.setattr(memory, "free_gb", lambda: 2.5)

    with pytest.raises(SystemExit):
        launcher.main([])
    launcher.main([], min_free_gb=2.0)

    assert len(started) == 1
