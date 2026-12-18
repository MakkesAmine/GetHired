"""Runs the API with the two local models (PyTorch) on the graphics card.

    training\\.venv\\Scripts\\python.exe scripts\\run_api_gpu.py

The training environment holds PyTorch for the graphics card; the libraries of the API are taken
from the project's environment, added last, so that the card's PyTorch is the one loaded. The models
are then the PyTorch ones (GETHIRED_MODELS=torch), on the card, and the API refuses to start when
less than 2 GB of memory is free. Without a card, `python -m api` runs the lighter ONNX models.
"""

import os
import sys
from pathlib import Path

os.environ["GETHIRED_MODELS"] = "torch"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.append(str(ROOT / ".venv" / "Lib" / "site-packages"))

import torch

from api.__main__ import main

if __name__ == "__main__":
    if not torch.cuda.is_available():
        sys.exit("No graphics card is usable here: run the API with .venv\\Scripts\\python.exe -m api")
    main(sys.argv[1:], min_free_gb=2.0)
