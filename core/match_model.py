"""The matching model trained in notebook 14."""

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np


class MatchModel:
    def __init__(self, folder: Path):
        meta = json.loads((Path(folder) / "meta.json").read_text(encoding="utf-8"))
        self.features: list[str] = meta["features"]
        self.percentiles = np.array(meta["percentiles"])
        self.booster = lgb.Booster(model_file=str(Path(folder) / "model.txt"))

    def _row(self, signals: dict[str, float]) -> np.ndarray:
        return np.array([[signals[name] for name in self.features]])

    def score(self, signals: dict[str, float]) -> int:
        """Where this pair ranks among the pairs the model learned from, out of 100.

        The raw output stays between about 0 and 0.6, which would mean nothing to a reader.
        """
        raw = self.booster.predict(self._row(signals))[0]
        return int(min(100, np.searchsorted(self.percentiles, raw, side="right")))

    def effects(self, signals: dict[str, float]) -> dict[str, float]:
        """How much each signal pushes this score up (positive) or down, compared with the
        average pair. In the model's own units: only the signs and relative sizes matter."""
        parts = self.booster.predict(self._row(signals), pred_contrib=True)[0][:-1]
        return dict(zip(self.features, map(float, parts)))
