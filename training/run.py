"""Runs the GPU notebooks of training/notebooks, gently: same memory guard as the others.

  training/.venv/Scripts/python.exe training/run.py 12

Use the Python of the training environment. First: `cd training && uv sync`, then
`training/.venv/Scripts/python.exe training/download_models.py`.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run_notebooks import free_memory, run_guarded

KERNEL = "gethired-train"

# Never run code downloaded from the Hub; use the models fetched by download_models.py.
os.environ["USE_HUB_KERNELS"] = "NO"
os.environ["HF_HUB_OFFLINE"] = "1"


def run(*args: str) -> None:
    run_guarded([sys.executable, *args])


def main() -> None:
    wanted = sys.argv[1:]
    sources = sorted((HERE / "notebooks").glob("[0-9][0-9]_*.py"))
    chosen = [p for p in sources if not wanted or any(p.name.startswith(w) for w in wanted)]
    if not (Path(sys.prefix) / "share" / "jupyter" / "kernels" / KERNEL).exists():
        run("-m", "ipykernel", "install", "--prefix", sys.prefix, "--name", KERNEL,
            "--display-name", "GetHired (GPU)")
    for source in chosen:
        notebook = source.with_suffix(".ipynb")
        started = time.monotonic()
        print(f"== {source.name} (free memory: {free_memory() / 1024**3:.1f} GB)", flush=True)
        run("-m", "jupytext", "--set-kernel", KERNEL, "--to", "ipynb", str(source))
        run("-m", "nbconvert", "--to", "notebook", "--execute", "--inplace", str(notebook),
            "--ExecutePreprocessor.timeout=14400")
        print(f"== {source.name} done in {time.monotonic() - started:.0f} s", flush=True)


if __name__ == "__main__":
    main()
