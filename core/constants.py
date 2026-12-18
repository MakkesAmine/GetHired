"""What the two ways of running the models (PyTorch in core/models.py, ONNX Runtime in
core/runtime.py) must agree on. No library is needed to read it."""

from pathlib import Path

MODELS = Path(__file__).resolve().parents[1] / "models"

# Below this closeness a mention stays "unrecognised". Measured in notebook 14: links made by
# meaning above 0.75 are about as often right as exact names; below it, precision collapses.
LINK_THRESHOLD = 0.75

MAX_PIECES = 256  # the longest sentence given to the tagger, in word pieces
