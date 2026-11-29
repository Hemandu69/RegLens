from reglens_eval.metrics import mrr_at_k, recall_at_k


def test_recall_at_k() -> None:
    assert recall_at_k(["a", "b", "c", "d", "e", "f"], {"b", "f"}, k=5) == 0.5
    assert recall_at_k(["a"], set()) == 0.0


def test_mrr_at_k() -> None:
    assert mrr_at_k(["x", "y", "b"], {"b"}) == 1 / 3
    assert mrr_at_k(["x", "y"], {"b"}) == 0.0


def test_group_metrics_count_each_supporting_paragraph_once() -> None:
    from reglens_eval.metrics import group_mrr_at_k, group_recall_at_k

    groups = [{1, 2}, {9}]  # paragraph A (two versions / sub-clauses), paragraph B
    assert group_recall_at_k([2, 7, 8], groups) == 0.5
    assert group_recall_at_k([1, 2, 9], groups) == 1.0
    assert group_mrr_at_k([7, 9, 1], groups) == 0.5
    assert group_recall_at_k([1], []) == 0.0
