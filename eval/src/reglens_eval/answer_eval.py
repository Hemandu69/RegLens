"""Answer evaluation on a split (needs an LLM key; non-blocking, plan D4).

    uv run python -m reglens_eval.answer_eval --split dev
    uv run python -m reglens_eval.answer_eval --split dev --provider groq:qwen/qwen3.8-27b

Score each free model on its own (--provider) before putting it in LLM_CHAIN: a chain is
only as good as its weakest link. Without --provider it runs whatever answers in production
(the chain), and reports which provider answered each question. The answer cache is not
used here, so every question really reaches an LLM.

Deterministic metrics (no LLM judge):
- answered rate: answerable questions that got a validated, cited answer
- abstention precision / recall: on "not covered" questions (abstained = anything but answered)
- supporting-citation hit rate: answered questions whose citations include a gold paragraph
  (or a sub-clause of one)
- retried / unsupported: how often validation forced a retry, or refused after it
- latency p50/p95, tokens and cost per question

Citation precision (does each cited paragraph really support its claim?) and key-point
coverage need an LLM judge or a human: the nightly job and the 50-answer review (plan D1).
Free tiers rate-limit, so questions are spaced out (--delay).
"""

import argparse
import json
import logging
import os
import statistics
import time
from collections import Counter
from datetime import date
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from reglens_core.answering import answer_question, make_provider
from reglens_core.answering.prompt import PROMPT_VERSION
from reglens_core.config import settings
from reglens_core.db import make_engine
from reglens_core.db.models import EvalRun
from reglens_core.retrieval import Filters
from reglens_eval.retrieval_eval import _git_sha, load_questions, resolve_supporting


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    logging.disable(logging.WARNING)
    from reglens_core.retrieval import default_embedder, default_reranker

    p = argparse.ArgumentParser(prog="answer_eval")
    p.add_argument("--split", default="dev", choices=["dev", "heldout"])
    p.add_argument("--delay", type=float, default=4.0, help="seconds between LLM questions")
    p.add_argument("--limit", type=int, default=0, help="only the first N questions")
    p.add_argument(
        "--provider", default="", help='one free model, e.g. "gemini:gemini-3.5-flash-lite"'
    )
    p.add_argument("--no-save", action="store_true")
    p.add_argument("--json-out", help="also write the metrics to this file (for the CI gate)")
    args = p.parse_args(argv)

    if args.provider:
        from reglens_core.answering.chain import parse_chain_spec
        from reglens_core.answering.providers import build_provider

        name, model, _ = parse_chain_spec(args.provider)[0]
        try:
            provider = build_provider(name, model)
        except ValueError as exc:  # missing key, or NotFreeError
            print(f"Can't use {args.provider}: {exc}")
            return 1
    else:
        provider = make_provider()
    if provider is None:
        print("No LLM configured. Set LLM_PROVIDER and its API key in .env, then run")
        print("  uv run python -m reglens_core.answering.check")
        return 1

    engine = make_engine()
    factory = sessionmaker(bind=engine)
    embedder, reranker = default_embedder(), default_reranker()
    questions = load_questions(args.split)[: args.limit or None]
    rows = []
    try:
        for i, q in enumerate(questions, start=1):
            f = Filters(as_of=q.as_of or date.today(), business_type=q.business_type)
            with factory() as s:
                gold = resolve_supporting(s, q) if q.answerable else None
                r = answer_question(s, q.question, provider, embedder, reranker, f)
            cited = {h.paragraph_id for h in r.cited}
            hit = bool(gold and any(cited & g for g in gold.subtree))
            rows.append((q, r, hit))
            print(
                f"[{i}/{len(questions)}] {q.id} {r.status:<12} calls={r.llm_calls} "
                f"hit={hit if q.answerable else '-'} {r.reason or ''}"[:160]
            )
            if r.llm_calls:
                time.sleep(args.delay)
    finally:
        engine.dispose()

    ans = [(q, r, h) for q, r, h in rows if q.answerable]
    nc = [(q, r) for q, r, _ in rows if not q.answerable]
    answered = [(q, r, h) for q, r, h in ans if r.status == "answered"]
    abstained_nc = sum(r.status != "answered" for _, r in nc)
    abstained_all = sum(r.status != "answered" for _, r, _ in rows)
    unavailable = sum(r.status == "unavailable" for _, r, _ in rows)
    lat = sorted(sum(r.timings_ms.values()) for _, r, _ in rows) or [0.0]
    called = [r for _, r, _ in rows if r.llm_calls]
    metrics = {
        "answered_rate": len(answered) / len(ans) if ans else 0.0,
        "abstention_recall": abstained_nc / len(nc) if nc else 0.0,
        "abstention_precision": abstained_nc / abstained_all if abstained_all else 0.0,
        "citation_hit_rate": statistics.fmean(h for _, _, h in answered) if answered else 0.0,
        "retried_rate": sum(r.llm_calls > 1 for r in called) / len(called) if called else 0.0,
        "unsupported": sum(r.status == "unsupported" for _, r, _ in rows),
        "unavailable": unavailable,
        "abstained_before_llm": sum(
            r.llm_calls == 0 and r.status == "not_covered" for _, r, _ in rows
        ),
        "latency_p50_ms": statistics.median(lat),
        "latency_p95_ms": lat[min(len(lat) - 1, int(0.95 * len(lat)))],
        "tokens_per_question": statistics.fmean(
            r.prompt_tokens + r.completion_tokens for r in called
        )
        if called
        else 0.0,
        "cost_usd_total": sum(r.cost_usd for _, r, _ in rows),
        "n_answerable": len(ans),
        "n_not_covered": len(nc),
        "answered_by": dict(Counter(f"{r.provider}:{r.model}" for r in called)),
    }
    print()
    for k, v in metrics.items():
        print(f"  {k:<22} {v:.3f}" if isinstance(v, float) else f"  {k:<22} {v}")
    if unavailable:
        print(f"\n{unavailable} questions hit quota/errors: metrics are incomplete.")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    if not args.no_save:
        with factory.begin() as s:
            s.add(
                EvalRun(
                    git_sha=_git_sha(),
                    split=args.split,
                    metrics={"answer": metrics},
                    config={
                        "provider": provider.name,
                        "model": provider.model,
                        "prompt_version": PROMPT_VERSION,
                        "reranker": reranker is not None,
                        "abstain_min_similarity": settings.abstain_min_similarity,
                        "abstain_min_rerank_score": settings.abstain_min_rerank_score,
                    },
                )
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
