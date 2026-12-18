"""Starting the models on a computer that has no room for them freezes it: the API refuses first."""

import pytest

from api import __main__ as launcher
from api import memory


@pytest.fixture(autouse=True)
def no_real_models(monkeypatch):
    monkeypatch.setattr(launcher, "preload_models", lambda: None)
    monkeypatch.setattr(launcher, "limit_math_threads", lambda: None)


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


def test_the_models_of_the_application_need_a_tenth_of_what_the_pytorch_ones_need(monkeypatch):
    monkeypatch.delenv("GETHIRED_MODELS", raising=False)
    assert memory.default_minimum() == memory.ONNX_MIN_FREE_GB < 0.5

    monkeypatch.setenv("GETHIRED_MODELS", "torch")
    assert memory.default_minimum() == memory.TORCH_MIN_FREE_GB


def test_a_container_is_held_to_its_own_limit_not_to_the_memory_of_its_computer():
    gb = 1024**3

    assert memory.limited_by(40.0, str(512 * 1024**2), str(32 * 1024**2)) == pytest.approx(0.469, abs=1e-3)
    assert memory.limited_by(0.2, str(4 * gb), "0") == 0.2  # the computer itself has less
    assert memory.limited_by(40.0, "max", str(gb)) == 40.0  # no limit
    assert memory.limited_by(40.0, "garbage", "1") == 40.0


def test_the_server_is_not_started_without_room(monkeypatch):
    started = []
    monkeypatch.delenv("GETHIRED_MODELS", raising=False)
    monkeypatch.setattr(launcher.uvicorn, "run", lambda *args, **kwargs: started.append(kwargs))
    monkeypatch.setattr(memory, "free_gb", lambda: 0.2)

    with pytest.raises(SystemExit):
        launcher.main([])
    assert started == []

    launcher.main(["--min-free-gb", "0"])
    assert len(started) == 1


def test_the_pytorch_models_ask_for_more_than_the_default(monkeypatch):
    """The graphics card holds the models: the computer needs less memory than on the processor."""
    started = []
    monkeypatch.setenv("GETHIRED_MODELS", "torch")
    monkeypatch.setattr(launcher.uvicorn, "run", lambda *args, **kwargs: started.append(kwargs))
    monkeypatch.setattr(memory, "free_gb", lambda: 2.5)

    with pytest.raises(SystemExit):
        launcher.main([])
    launcher.main([], min_free_gb=2.0)

    assert len(started) == 1


def test_the_models_are_prepared_before_the_server_loads_the_rest_of_the_application(monkeypatch):
    """Reading the tokenizer briefly takes 390 MB for the 66 it keeps: that fits in a small container
    only while little else is loaded, and the server loads the application when it starts."""
    calls = []
    monkeypatch.setattr(launcher, "preload_models", lambda: calls.append("models"))
    monkeypatch.setattr(launcher.uvicorn, "run", lambda *args, **kwargs: calls.append("server"))

    launcher.main(["--min-free-gb", "0"])

    assert calls == ["models", "server"]


def test_the_math_threads_are_limited_before_anything_loads_numpy(monkeypatch):
    calls = []
    monkeypatch.setattr(launcher, "limit_math_threads", lambda: calls.append("threads"))
    monkeypatch.setattr(launcher, "preload_models", lambda: calls.append("models"))
    monkeypatch.setattr(launcher.uvicorn, "run", lambda *args, **kwargs: calls.append("server"))

    launcher.main(["--min-free-gb", "0"])

    assert calls == ["threads", "models", "server"]
