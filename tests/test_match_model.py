"""Loading the trained matching model. A tiny model is trained here for the test."""

import json
import subprocess
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pytest

from core.match_model import Forest, MatchModel

ROOT = Path(__file__).resolve().parents[1]

FEATURES = ["required_skills", "meaning"]


def saved_model(folder):
    rng = np.random.default_rng(0)
    features = rng.random((400, 2))
    target = features @ [0.7, 0.3]
    booster = lgb.train(
        {"objective": "regression", "monotone_constraints": [1, 1], "verbose": -1},
        lgb.Dataset(features, target, feature_name=FEATURES),
        num_boost_round=50,
    )
    booster.save_model(str(folder / "model.txt"))
    percentiles = np.quantile(booster.predict(features), np.linspace(0, 1, 101)).tolist()
    meta = {"features": FEATURES, "percentiles": percentiles}
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return MatchModel(folder)


def test_the_score_is_a_rank_out_of_a_hundred(tmp_path):
    model = saved_model(tmp_path)

    low = model.score({"required_skills": 0.0, "meaning": 0.0})
    high = model.score({"required_skills": 1.0, "meaning": 1.0})

    assert 0 <= low <= 5
    assert 95 <= high <= 100


def test_it_reads_the_signals_by_name_and_ignores_the_others(tmp_path):
    model = saved_model(tmp_path)
    signals = {"required_skills": 0.8, "meaning": 0.4}

    assert model.score({"degree": 1.0, "meaning": 0.4, "required_skills": 0.8}) == model.score(
        signals
    )


def trained_with(folder, *, gaps=False, **params):
    """A small model; `gaps` leaves values out of the training data, as an offer that asks for no
    degree does: LightGBM then learns what to do with a missing value."""
    rng = np.random.default_rng(0)
    features = rng.random((600, 3))
    if gaps:
        features[rng.random(features.shape) < 0.2] = np.nan
    target = np.nan_to_num(features) @ [0.6, 0.3, 0.1]
    booster = lgb.train(
        {"objective": "regression", "verbose": -1, **params},
        lgb.Dataset(features, target),
        num_boost_round=40,
    )
    booster.save_model(str(folder / "model.txt"))
    return booster


def points_to_try(forest, width):
    """Random points, points with gaps, and each threshold with the numbers just around it: where
    "<=" and "<" would differ."""
    rng = np.random.default_rng(1)
    rows = [rng.random((300, width)), rng.integers(0, 2, (50, width)).astype(float)]
    gapped = rng.random((300, width))
    gapped[rng.random(gapped.shape) < 0.3] = np.nan
    gapped[rng.random(gapped.shape) < 0.1] = 0.0
    rows.append(gapped)
    for tree in forest.trees:
        for feature, threshold in zip(tree.features, tree.thresholds, strict=True):
            for value in (threshold, np.nextafter(threshold, 0), np.nextafter(threshold, 2)):
                row = rng.random(width)
                row[feature] = value
                rows.append(row[None, :])
    return np.vstack(rows)


@pytest.mark.parametrize(
    "kind",
    [
        {},  # no gap in the training: a missing value is read as 0
        {"gaps": True},  # a missing value goes the way the training found best
        {"gaps": True, "zero_as_missing": True},  # a zero too
    ],
)
def test_the_forest_gives_exactly_the_scores_of_lightgbm(tmp_path, kind):
    booster = trained_with(tmp_path, **kind)
    forest = Forest(tmp_path / "model.txt")
    rows = points_to_try(forest, 3)

    got = [forest.predict(row.tolist()) for row in rows]

    assert got == booster.predict(rows).tolist()


@pytest.mark.skipif(not (ROOT / "models" / "matching" / "model.txt").exists(), reason="no trained model here")
def test_the_trained_model_of_the_application_is_scored_like_lightgbm_with_gaps_in_the_signals():
    path = ROOT / "models" / "matching" / "model.txt"
    forest, booster = Forest(path), lgb.Booster(model_file=str(path))
    rows = points_to_try(forest, booster.num_feature())

    assert [forest.predict(row.tolist()) for row in rows] == booster.predict(rows).tolist()


def test_a_missing_signal_is_scored_not_refused(tmp_path):
    saved_model(tmp_path)
    forest = Forest(tmp_path / "model.txt")

    assert isinstance(forest.predict([0.5, float("nan")]), float)


def test_a_model_that_is_not_a_plain_regression_is_refused(tmp_path):
    (tmp_path / "model.txt").write_text(
        "tree\nversion=v4\nnum_class=3\nobjective=multiclass num_class:3\n\n", encoding="utf-8"
    )

    with pytest.raises(ValueError, match="regression"):
        Forest(tmp_path / "model.txt")


def test_the_application_does_not_load_lightgbm_to_score():
    code = (
        f"import sys; sys.path.insert(0, {str(ROOT)!r}); import core.match_model; "
        "sys.exit(1 if 'lightgbm' in sys.modules else 0)"
    )

    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
