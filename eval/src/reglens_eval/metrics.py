"""Deterministic retrieval metrics. These block merges in CI (LLM-judged metrics do not)."""

from collections.abc import Collection, Sequence


def recall_at_k[T](retrieved: Sequence[T], relevant: Collection[T], k: int = 5) -> float:
    """Fraction of relevant items that appear in the top-k retrieved."""
    if not relevant:
        return 0.0
    return len(set(retrieved[:k]) & set(relevant)) / len(relevant)


def mrr_at_k[T](retrieved: Sequence[T], relevant: Collection[T], k: int = 5) -> float:
    """Reciprocal rank of the first relevant hit in the top-k (0 if none)."""
    for rank, item in enumerate(retrieved[:k], start=1):
        if item in relevant:
            return 1.0 / rank
    return 0.0


def group_recall_at_k[T](
    retrieved: Sequence[T], groups: Sequence[Collection[T]], k: int = 5
) -> float:
    """Each group is one supporting paragraph (all its versions, maybe its sub-clauses).
    Recall = share of groups with at least one member in the top k."""
    if not groups:
        return 0.0
    top = set(retrieved[:k])
    return sum(1 for g in groups if top & set(g)) / len(groups)


def group_mrr_at_k[T](retrieved: Sequence[T], groups: Sequence[Collection[T]], k: int = 5) -> float:
    members: set[T] = set()
    for g in groups:
        members |= set(g)
    return mrr_at_k(retrieved, members, k)
