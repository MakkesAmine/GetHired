"""Loading the trained matching model. A tiny model is trained here for the test."""

import json

import lightgbm as lgb
import numpy as np

from core.match_model import MatchModel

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


def test_says_what_raises_and_what_lowers_the_score(tmp_path):
    model = saved_model(tmp_path)

    effects = model.effects({"required_skills": 1.0, "meaning": 0.0})

    assert effects["required_skills"] > 0 > effects["meaning"]
