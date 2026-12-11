"""Scoring a search, and merging two searches (by words and by meaning)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Sequence


def retrieval_scores(ranks: Sequence[int]) -> dict[str, float]:
    """`ranks[i]` is the position (1 = first) of the right answer to query i.

    recall@k: share of queries whose answer is in the first k results.
    MRR@10: average of 1/position, counting 0 beyond the tenth result.
    """
    n = len(ranks) or 1
    return {
        "recall@1": sum(rank <= 1 for rank in ranks) / n,
        "recall@10": sum(rank <= 10 for rank in ranks) / n,
        "MRR@10": sum(1 / rank for rank in ranks if rank <= 10) / n,
    }


def reciprocal_rank_fusion(rankings: Sequence[Sequence[Hashable]], k: int = 60) -> list:
    """Merge ranked lists: each list gives an item 1 / (k + position); the best total comes first.

    Only positions matter, so lists scored on different scales can be combined.
    """
    totals: dict[Hashable, float] = defaultdict(float)
    for ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            totals[item] += 1 / (k + position)
    return sorted(totals, key=totals.get, reverse=True)
