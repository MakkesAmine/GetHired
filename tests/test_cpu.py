"""A container has a fraction of a processor but its programs see every core of the computer: the
libraries then start far too many threads, which wait for each other. Measured on a tenth of a core:
the search of the skill index took 33 s with 16 threads and 0.8 s with one."""

import pytest

from core import cpu


@pytest.mark.parametrize(
    ("cpu_max", "cores", "expected"),
    [
        ("max 100000", 16, 4),  # no limit: capped, more threads only cost memory and time
        ("max 100000", 2, 2),
        ("10000 100000", 16, 1),  # a tenth of a processor: one thread
        ("150000 100000", 16, 2),  # one and a half: rounded up
        ("200000 100000", 1, 1),  # the machine has one core whatever the limit says
        (None, 8, 4),  # no limit file (Windows, macOS)
        ("garbage", 8, 4),
    ],
)
def test_the_threads_follow_the_processor_limit_of_the_container(cpu_max, cores, expected):
    assert cpu.available_cpus(cpu_max, cores) == expected


def test_the_threads_can_be_set_by_hand(monkeypatch):
    monkeypatch.setenv("GETHIRED_THREADS", "3")

    assert cpu.threads() == 3


def test_the_threads_are_at_least_one_and_never_a_surprise(monkeypatch):
    monkeypatch.delenv("GETHIRED_THREADS", raising=False)

    assert 1 <= cpu.threads() <= 4


def test_the_math_libraries_are_given_the_same_number_of_threads(monkeypatch):
    monkeypatch.setattr(cpu, "threads", lambda: 1)
    environment = {}

    cpu.limit_math_threads(environment)

    assert environment == {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}


def test_a_value_chosen_by_hand_is_kept(monkeypatch):
    monkeypatch.setattr(cpu, "threads", lambda: 1)
    environment = {"OPENBLAS_NUM_THREADS": "8"}

    cpu.limit_math_threads(environment)

    assert environment["OPENBLAS_NUM_THREADS"] == "8"
    assert environment["OMP_NUM_THREADS"] == "1"
