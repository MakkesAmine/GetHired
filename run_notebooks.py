"""Builds and runs the notebooks: each notebooks/NN_name.py becomes an executed .ipynb.

  uv run python run_notebooks.py            all of them
  uv run python run_notebooks.py 08 10      only those whose file name starts with 08 or 10

The .py files (jupytext "percent" format) are the source; the .ipynb files are generated, with
their outputs.

The runs are gentle with the computer: low priority, a limited number of threads, and they are
stopped if free memory runs low, before the system starts to freeze.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
KERNEL = "gethired-ml"
THREADS = "6"
MIN_FREE_BYTES = int(1.2 * 1024**3)


def free_memory() -> int:
    return psutil.virtual_memory().available


def _stop_with_children(process: subprocess.Popen) -> None:
    """Stop a process started here, and everything it started (kernel, workers)."""
    with contextlib.suppress(psutil.NoSuchProcess):
        parent = psutil.Process(process.pid)
        for member in [*parent.children(recursive=True), parent]:
            with contextlib.suppress(psutil.NoSuchProcess):
                member.kill()
    process.wait()


def run_guarded(
    command: Sequence[str],
    free_bytes: Callable[[], int] = free_memory,
    poll_seconds: float = 2.0,
) -> None:
    """Run a command at low priority and stop it if free memory runs low."""
    limits = dict.fromkeys(("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"), THREADS)
    process = subprocess.Popen(
        command,
        cwd=HERE,
        env=os.environ | limits,
        creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
    )
    try:
        while process.poll() is None:
            if free_bytes() < MIN_FREE_BYTES:
                raise MemoryError(
                    "stopped: less than 1.2 GB of free memory. Close some programs and retry."
                )
            time.sleep(poll_seconds)
    finally:
        if process.poll() is None:
            _stop_with_children(process)
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command)


def run(*args: str) -> None:
    run_guarded([sys.executable, *args])


def main() -> None:
    wanted = sys.argv[1:]
    sources = sorted((HERE / "notebooks").glob("[0-9][0-9]_*.py"))
    chosen = [p for p in sources if not wanted or any(p.name.startswith(w) for w in wanted)]
    if not (HERE / ".venv" / "share" / "jupyter" / "kernels" / KERNEL).exists():
        run("-m", "ipykernel", "install", "--prefix", str(HERE / ".venv"), "--name", KERNEL,
            "--display-name", "GetHired")
    for source in chosen:
        notebook = source.with_suffix(".ipynb")
        started = time.monotonic()
        print(f"== {source.name} (free memory: {free_memory() / 1024**3:.1f} GB)", flush=True)
        run("-m", "jupytext", "--set-kernel", KERNEL, "--to", "ipynb", str(source))
        run("-m", "nbconvert", "--to", "notebook", "--execute", "--inplace", str(notebook),
            "--ExecutePreprocessor.timeout=3000")
        print(f"== {source.name} done in {time.monotonic() - started:.0f} s", flush=True)


if __name__ == "__main__":
    main()
