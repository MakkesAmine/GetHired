"""The notebook runner stops a run before the computer runs out of memory."""

import subprocess
import sys
import time

import pytest

import run_notebooks

PLENTY = 8 * 1024**3
SLEEP = [sys.executable, "-c", "import time; time.sleep(60)"]


def test_stops_the_run_when_memory_runs_low():
    started = time.monotonic()
    with pytest.raises(MemoryError, match="free memory"):
        run_notebooks.run_guarded(SLEEP, free_bytes=lambda: 0, poll_seconds=0.1)
    assert time.monotonic() - started < 20


def test_lets_a_normal_run_finish():
    run_notebooks.run_guarded(
        [sys.executable, "-c", "pass"], free_bytes=lambda: PLENTY, poll_seconds=0.1
    )


def test_reports_a_run_that_failed():
    command = [sys.executable, "-c", "raise SystemExit(3)"]
    with pytest.raises(subprocess.CalledProcessError):
        run_notebooks.run_guarded(command, free_bytes=lambda: PLENTY, poll_seconds=0.1)
