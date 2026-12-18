"""The matching model trained in notebook 14.

The model is a LightGBM file, but only its trees are needed to score a pair: a few hundred
comparisons. They are read here directly, so the application does not load LightGBM (and, with it,
scikit-learn, scipy and pandas: about 100 MB of memory for a model of 250 KB). The scores are
exactly LightGBM's, missing values included (tests/test_match_model.py checks them on every threshold
of the model, and with gaps: an offer that asks for no degree leaves that signal empty).
"""

import json
from dataclasses import dataclass
from math import isnan
from pathlib import Path

import numpy as np

DEFAULT_LEFT = 2  # in a decision's type: a value that is missing goes left
MISSING_NONE, MISSING_ZERO, MISSING_NAN = 0, 1, 2  # what a decision counts as "missing"
ZERO = float(np.float32(1e-35))  # LightGBM's own limit for "zero"


@dataclass(frozen=True)
class Tree:
    features: list[int]  # the variable looked at by each decision
    thresholds: list[float]  # a value up to this one goes left
    kinds: list[int]  # how each decision treats a missing value (LightGBM's decision type)
    left: list[int]  # the next decision, or the leaf as -(number + 1)
    right: list[int]
    leaves: list[float]

    def leaf_for(self, row: list[float]) -> float:
        if not self.features:  # a tree that is one single leaf
            return self.leaves[0]
        node = 0
        while node >= 0:
            value, kind = row[self.features[node]], self.kinds[node]
            missing = (kind >> 2) & 3
            if isnan(value) and missing != MISSING_NAN:
                value = 0.0  # a decision that has no rule for a gap reads it as zero
            if (missing == MISSING_ZERO and abs(value) <= ZERO) or (missing == MISSING_NAN and isnan(value)):
                left = bool(kind & DEFAULT_LEFT)
            else:
                left = value <= self.thresholds[node]
            node = self.left[node] if left else self.right[node]
        return self.leaves[~node]


class Forest:
    """The trees of a LightGBM regression saved as text; the score is the sum of their leaves."""

    def __init__(self, path: Path):
        text = Path(path).read_text(encoding="utf-8")
        head = dict(line.split("=", 1) for line in text.split("\n\n")[0].split("\n") if "=" in line)
        if head.get("num_class") != "1" or not head.get("objective", "").startswith("regression"):
            raise ValueError("only a regression with one output is handled")
        self.trees = [self._tree(block) for block in text.split("\nTree=")[1:]]

    @staticmethod
    def _tree(block: str) -> Tree:
        fields = dict(
            line.split("=", 1) for line in block.split("\n\n")[0].split("\n")[1:] if "=" in line
        )
        if int(fields.get("num_cat", 0)):
            raise ValueError("categorical variables are not handled")
        leaves = [float(value) for value in fields["leaf_value"].split()]
        if int(fields["num_leaves"]) == 1:
            return Tree([], [], [], [], [], leaves)
        return Tree(
            [int(value) for value in fields["split_feature"].split()],
            [float(value) for value in fields["threshold"].split()],
            [int(value) for value in fields["decision_type"].split()],
            [int(value) for value in fields["left_child"].split()],
            [int(value) for value in fields["right_child"].split()],
            leaves,
        )

    def predict(self, row: list[float]) -> float:
        total = 0.0
        for tree in self.trees:
            total += tree.leaf_for(row)
        return total


class MatchModel:
    def __init__(self, folder: Path):
        meta = json.loads((Path(folder) / "meta.json").read_text(encoding="utf-8"))
        self.features: list[str] = meta["features"]
        self.percentiles = np.array(meta["percentiles"])
        self.forest = Forest(Path(folder) / "model.txt")

    def _row(self, signals: dict[str, float]) -> list[float]:
        return [float(signals[name]) for name in self.features]

    def score(self, signals: dict[str, float]) -> int:
        """Where this pair ranks among the pairs the model learned from, out of 100.

        The raw output stays between about 0 and 0.6, which would mean nothing to a reader.
        """
        raw = self.forest.predict(self._row(signals))
        return int(min(100, np.searchsorted(self.percentiles, raw, side="right")))
