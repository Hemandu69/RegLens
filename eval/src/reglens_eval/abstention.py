"""Tune the abstention threshold (plan C2.6) on the dev split. Retrieval only: no LLM calls.

    uv run python -m reglens_eval.abstention              # cosine similarity (re-ranker off)
    uv run python -m reglens_eval.abstention --reranker   # cross-encoder score (re-ranker on)

For each question: the best score between the question and any paragraph in force, i.e. the
number answer_question compares with the threshold. Then sweep the threshold:
- answerable kept:     answerable questions that would still reach the LLM (want ~100%)
- not-covered caught:  not-covered questions refused before the LLM (want high)

Recommendation: the highest threshold that keeps every answerable dev question, minus a small
margin. Wrongly refusing a real question is worse than letting a not-covered one through:
the LLM and the validator get a second chance to say "not covered".
Never tune on the held-out split.
"""

import argparse
import logging
import os
from datetime import date

from sqlalchemy.orm import sessionmaker

from reglens_core.db import make_engine
from reglens_core.retrieval import Filters, retrieve
from reglens_eval.retrieval_eval import load_questions

MARGIN = 0.02


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    logging.disable(logging.WARNING)
    from reglens_core.config import settings
    from reglens_core.retrieval import default_embedder
    from reglens_core.retrieval.models import CrossEncoderReranker

    p = argparse.ArgumentParser(prog="abstention")
    p.add_argument("--split", default="dev", choices=["dev"])  # never tune on held-out
    p.add_argument("--reranker", action="store_true", help="tune the re-ranker score instead")
    args = p.parse_args(argv)
    signal = "re-ranker score" if args.reranker else "similarity"
    setting = "ABSTAIN_MIN_RERANK_SCORE" if args.reranker else "ABSTAIN_MIN_SIMILARITY"

    engine = make_engine()
    factory = sessionmaker(bind=engine)
    embedder = default_embedder()
    reranker = CrossEncoderReranker(settings.reranker_model) if args.reranker else None
    rows: list[tuple[str, bool, float]] = []
    try:
        for q in load_questions(args.split):
            f = Filters(as_of=q.as_of or date.today(), business_type=q.business_type)
            with factory() as s:
                res = retrieve(s, q.question, embedder, reranker, f, top_k=1)
            if reranker is not None:
                best = (res.hits[0].rerank_score or 0.0) if res.hits else 0.0
            else:
                best = res.top_similarity or 0.0
            rows.append((q.id, q.answerable, best))
    finally:
        engine.dispose()

    answerable = sorted(v for _, ok, v in rows if ok)
    not_covered = sorted(v for _, ok, v in rows if not ok)
    print(f"{len(answerable)} answerable, {len(not_covered)} not covered\n")
    print(f"| id | answerable | best {signal} |\n|---|---|---|")
    for qid, ok, v in sorted(rows, key=lambda r: r[2]):
        print(f"| {qid} | {'yes' if ok else 'no'} | {v:.3f} |")

    print("\n| threshold | answerable kept | not-covered caught |\n|---|---|---|")
    steps = range(0, 100, 5) if args.reranker else range(40, 86, 3)
    for t in [x / 100 for x in steps]:
        kept = sum(v >= t for v in answerable) / len(answerable)
        caught = sum(v < t for v in not_covered) / len(not_covered) if not_covered else 0.0
        print(f"| {t:.2f} | {kept:.0%} | {caught:.0%} |")

    lowest = answerable[0] if answerable else 0.0
    recommended = max(0.0, round(lowest - MARGIN, 2))
    caught_n = sum(v < recommended for v in not_covered)
    print(
        f"\nLowest answerable {signal}: {lowest:.3f}. Recommended {setting}={recommended:.2f}: "
        f"keeps all answerable dev questions, catches {caught_n}/{len(not_covered)} "
        "not-covered ones before the LLM."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
