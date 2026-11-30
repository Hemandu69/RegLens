"""The held-out test run: once per milestone, never used for tuning.

  uv run python -m reglens_eval.heldout --check     validate the file (no search, no LLM)
  uv run python -m reglens_eval.heldout             score retrieval + answers, save the run

The run refuses to start on uncommitted code (a result must point at the exact code that
produced it) or on a commit that already has a held-out run. Results are split by question
author, because questions written by the person who built the system are weaker evidence
than questions written blind.
"""

import argparse
import json
import logging
import os
import statistics
import time
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from reglens_core.db import make_engine
from reglens_core.db.models import EvalRun
from reglens_eval.retrieval_eval import (
    DATA,
    K,
    bootstrap_ci,
    evaluate,
    load_questions,
    resolve_supporting,
)

MODES = ["hybrid", "vector"]


def _authors() -> dict[str, str]:
    path = DATA / "testset.heldout.jsonl"
    return {
        (row := json.loads(line))["id"]: row.get("author", "unknown")
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def check(factory: sessionmaker) -> int:  # type: ignore[type-arg]
    questions = load_questions("heldout")
    authors = _authors()
    dev_paras = {
        (s["doc"], s["para_no"])
        for line in (DATA / "testset.dev.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
        for s in json.loads(line)["supporting"]
    }
    problems = 0
    ids = [q.id for q in questions]
    for dup in {i for i in ids if ids.count(i) > 1}:
        print(f"! duplicate id {dup}")
        problems += 1
    with factory() as s:
        for q in questions:
            if q.answerable:
                if not q.supporting:
                    print(f"! {q.id}: answerable but no supporting paragraphs")
                    problems += 1
                    continue
                if not all(resolve_supporting(s, q).strict):
                    print(f"! {q.id}: a supporting paragraph isn't in the database")
                    problems += 1
                overlap = {(x["doc"], x["para_no"]) for x in q.supporting} & dev_paras
                if overlap:
                    print(f"  {q.id}: also in the dev set: {sorted(overlap)} (allowed, not ideal)")
            elif q.supporting:
                print(f"! {q.id}: not answerable but has supporting paragraphs")
                problems += 1
    by_author: dict[str, int] = defaultdict(int)
    for q in questions:
        by_author[authors.get(q.id, "unknown")] += 1
    print(f"{len(questions)} questions: " + ", ".join(f"{a} {n}" for a, n in by_author.items()))
    print("OK" if not problems else f"{problems} problem(s)")
    return 1 if problems else 0


def _ci(values: list[float]) -> str:
    if not values:
        return "n/a"
    lo, hi = bootstrap_ci(values)
    return f"{statistics.fmean(values):.1%} ({lo:.0%}-{hi:.0%}, n={len(values)})"


def run(factory: sessionmaker, again: bool) -> int:  # type: ignore[type-arg]
    from reglens_core.answering import make_provider
    from reglens_core.answering.answer import answer_question
    from reglens_core.retrieval import Filters, default_embedder
    from reglens_eval.retrieval_eval import _git_sha

    sha = _git_sha()
    if sha == "uncommitted" or sha.endswith("-dirty"):
        print("Commit your changes first: a held-out result must point at exact code.")
        return 1
    with factory() as s:
        done = s.scalar(
            select(EvalRun.id).where(EvalRun.split == "heldout", EvalRun.git_sha == sha)
        )
    if done and not again:
        print(f"Commit {sha[:10]} already has a held-out run. It runs once per milestone.")
        return 1
    if check(factory):
        return 1

    questions = load_questions("heldout")
    authors = _authors()
    embedder = default_embedder()

    # Retrieval, per author.
    results = evaluate(factory, questions, embedder, None, MODES)
    answerable = [q for q in questions if q.answerable]
    retrieval: dict[str, dict[str, object]] = {}
    for r in results:
        per = defaultdict(list)
        for q, rec in zip(answerable, r.recall, strict=True):
            per[authors.get(q.id, "unknown")].append(rec)
        retrieval[r.mode] = {
            "recall@5": statistics.fmean(r.recall),
            "recall@5_ci95": bootstrap_ci(r.recall),
            "mrr@5": statistics.fmean(r.mrr),
            "strict_recall@5": statistics.fmean(r.recall_strict),
            "by_author": {a: statistics.fmean(v) for a, v in per.items()},
            "by_type": {t: statistics.fmean(v) for t, v in r.by_type.items()},
            "misses": r.misses,
        }

    # Answers, per author.
    provider = make_provider()
    rows = []
    if provider is None:
        print("No LLM configured: answers are skipped (retrieval is still scored).")
    else:
        for i, q in enumerate(questions, 1):
            f = Filters(as_of=q.as_of or date.today(), business_type=q.business_type)
            with factory() as s:
                gold = resolve_supporting(s, q) if q.answerable else None
                res = answer_question(s, q.question, provider, embedder, None, f)
            hit = bool(gold and any({h.paragraph_id for h in res.cited} & g for g in gold.subtree))
            rows.append((q, res, hit))
            print(f"[{i}/{len(questions)}] {q.id} {res.status} hit={hit if q.answerable else '-'}")
            if res.llm_calls:
                time.sleep(4)

    def answer_metrics(subset: list) -> dict[str, object]:  # type: ignore[type-arg]
        ans = [(q, r, h) for q, r, h in subset if q.answerable]
        nc = [r for q, r, _ in subset if not q.answerable]
        answered = [h for _, r, h in ans if r.status == "answered"]
        declined_nc = sum(r.status != "answered" for r in nc)
        declined = sum(r.status != "answered" for _, r, _ in subset)
        return {
            "answered_rate": len(answered) / len(ans) if ans else None,
            "citation_hit_rate": statistics.fmean(answered) if answered else None,
            "abstention_recall": declined_nc / len(nc) if nc else None,
            "abstention_precision": declined_nc / declined if declined else None,
            "unavailable": sum(r.status == "unavailable" for _, r, _ in subset),
            "n": len(subset),
        }

    answers: dict[str, object] = {}
    if rows:
        answers["all"] = answer_metrics(rows)
        for a in sorted({authors.get(q.id, "unknown") for q, _, _ in rows}):
            answers[a] = answer_metrics([x for x in rows if authors.get(x[0].id) == a])

    # Report.
    print(f"\nHeld-out run at {sha[:10]}: {len(questions)} questions, Recall@{K}")
    for mode, m in retrieval.items():
        print(f"  {mode}: {_ci(next(r.recall for r in results if r.mode == mode))}")
        for a, v in m["by_author"].items():  # type: ignore[attr-defined]
            print(f"    written by {a}: {v:.1%}")
    for who, m in answers.items():
        print(f"  answers ({who}): " + ", ".join(
            f"{k} {v:.0%}" if isinstance(v, float) else f"{k} {v}" for k, v in m.items()  # type: ignore[attr-defined]
        ))  # fmt: skip

    with factory.begin() as s:
        s.add(
            EvalRun(
                git_sha=sha,
                split="heldout",
                metrics={"hybrid": retrieval["hybrid"], "vector": retrieval["vector"],
                         "answer": answers.get("all") or {}, "answer_by_author": answers},
                config={"embedding_model": embedder.version,
                        "provider": getattr(provider, "name", None), "k": K},
            )
        )  # fmt: skip
    print("Saved to eval_runs.")
    return 0


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    logging.disable(logging.WARNING)
    p = argparse.ArgumentParser(prog="heldout")
    p.add_argument("--check", action="store_true", help="validate only (no search, no LLM)")
    p.add_argument("--again", action="store_true", help="allow a second run on this commit")
    args = p.parse_args(argv)
    engine = make_engine()
    try:
        factory = sessionmaker(bind=engine)
        return check(factory) if args.check else run(factory, args.again)
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
