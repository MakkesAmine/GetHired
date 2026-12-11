"""Scoring a search, and merging the results of two searches."""

import pytest

from ml.retrieval import reciprocal_rank_fusion, retrieval_scores


def test_scores_a_search_from_the_position_of_each_right_answer():
    scores = retrieval_scores([1, 3, 20])
    assert scores["recall@1"] == pytest.approx(1 / 3)
    assert scores["recall@10"] == pytest.approx(2 / 3)
    assert scores["MRR@10"] == pytest.approx((1 + 1 / 3 + 0) / 3)


def test_scoring_no_search_is_zero_not_a_crash():
    assert retrieval_scores([])["recall@1"] == 0


def test_fusion_favours_what_both_searches_rank_high():
    by_words = ["java", "javascript", "sql"]
    by_meaning = ["sql", "java", "python"]
    assert reciprocal_rank_fusion([by_words, by_meaning])[:2] == ["java", "sql"]


def test_fusion_keeps_everything_found_by_either_search():
    assert sorted(reciprocal_rank_fusion([["a"], ["b"]])) == ["a", "b"]
