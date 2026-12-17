"""Runs the API with the two local models on the graphics card, for a computer short of memory.

    training\\.venv\\Scripts\\python.exe scripts\\run_api_gpu.py

The training environment holds PyTorch for the graphics card; the libraries of the API are taken
from the project's environment, added last, so that the card's PyTorch is the one loaded. On the
processor (python -m api in the project's environment), the models take about 2.6 GB of memory:
the API refuses to start when less than 3.5 GB is free (here 2 GB, the models being on the card).
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.append(str(ROOT / ".venv" / "Lib" / "site-packages"))

import torch

from api.__main__ import main

if __name__ == "__main__":
    if not torch.cuda.is_available():
        sys.exit("No graphics card is usable here: run the API with .venv\\Scripts\\python.exe -m api")
    main(sys.argv[1:], min_free_gb=2.0)
