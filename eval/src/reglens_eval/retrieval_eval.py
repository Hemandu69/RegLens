"""Retrieval evaluation: Recall@5 and MRR@5 per mode, per question type (plan D2/D3).

    uv run python -m reglens_eval.retrieval_eval --split dev
    uv run python -m reglens_eval.retrieval_eval --split dev --modes vector,fts,hybrid

Modes compared (plan D3.1): embeddings only, full-text only, hybrid (RRF), hybrid + re-ranker.
Only answerable questions count for retrieval; "not covered" ones are for abstention (step 6).

Supporting paragraphs are written as {"doc": <ref no or URL>, "para_no": "3(a)(xiv)"} so the
test set survives re-parsing (database IDs change, official numbers don't).

Two scores per mode:
- strict: the retrieved paragraph is exactly a supporting paragraph;
- sub-clause (headline): it is a supporting paragraph or one of its sub-clauses. Asking "what
  limits apply to X?" labelled with paragraph 17 is answered by 17(i)-(viii). A *parent* of a
  supporting paragraph never counts.

With ~20 questions, one question is 5 points of recall: the 95% bootstrap interval is printed
so small differences aren't over-read.
"""

import argparse
import json
import random
import statistics
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db import make_engine
from reglens_core.db.models import Document, EvalRun, Paragraph
from reglens_core.retrieval import Embedder, Filters, Reranker, retrieve
from reglens_eval.metrics import group_mrr_at_k, group_recall_at_k

DATA = Path(__file__).resolve().parents[2] / "data"
K = 5


@dataclass
class Question:
    id: str
    question: str
    question_type: str
    answerable: bool
    business_type: str | None
    as_of: date | None
    supporting: list[dict[str, str]]


@dataclass
class ModeResult:
    mode: str
    recall: list[float] = field(default_factory=list)  # sub-clause matching (headline)
    mrr: list[float] = field(default_factory=list)
    recall_strict: list[float] = field(default_factory=list)
    mrr_strict: list[float] = field(default_factory=list)
    latency_ms: list[float] = field(default_factory=list)
    by_type: dict[str, list[float]] = field(default_factory=dict)
    misses: list[str] = field(default_factory=list)


def load_questions(split: str) -> list[Question]:
    path = DATA / f"testset.{split}.jsonl"
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            out.append(Question(
                id=d["id"], question=d["question"], question_type=d["question_type"],
                answerable=d["answerable"], business_type=d.get("business_type"),
                as_of=date.fromisoformat(d["as_of"]) if d.get("as_of") else None,
                supporting=d.get("supporting", []),
            ))  # fmt: skip
    return out


@dataclass(frozen=True)
class Gold:
    strict: list[frozenset[int]]  # per supporting paragraph: all its stored versions
    subtree: list[frozenset[int]]  # ... plus every sub-clause of it


def resolve_supporting(s: Session, q: Question) -> Gold:
    """(doc ref/URL, para_no) -> paragraph IDs, so the test set survives re-parsing."""
    strict, subtree = [], []
    for ref in q.supporting:
        doc_ids = select(Document.id).where(
            or_(Document.ref_no == ref["doc"], Document.url == ref["doc"])
        )
        no = ref["para_no"]
        rows = s.execute(
            select(Paragraph.id, Paragraph.para_no).where(
                Paragraph.document_id.in_(doc_ids),
                or_(Paragraph.para_no == no, Paragraph.para_no.startswith(no + "("),
                    Paragraph.para_no.startswith(no + ".")),
            )
        ).all()  # fmt: skip
        strict.append(frozenset(pid for pid, pno in rows if pno == no))
        subtree.append(frozenset(pid for pid, _ in rows))
    return Gold(strict, subtree)


def bootstrap_ci(values: list[float], n: int = 2000, seed: int = 7) -> tuple[float, float]:
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def evaluate(
    factory: sessionmaker[Session],
    questions: list[Question],
    embedder: Embedder,
    reranker: Reranker | None,
    modes: list[str],
) -> list[ModeResult]:
    results = []
    with factory() as s:
        relevant = {q.id: resolve_supporting(s, q) for q in questions if q.answerable}
    for q in questions:
        if q.answerable and not all(relevant[q.id].strict):
            raise ValueError(f"{q.id}: supporting paragraphs not found in the database")
    for mode in modes:
        base, _, rr = mode.partition("+")
        r = ModeResult(mode)
        for q in questions:
            if not q.answerable:
                continue
            f = Filters(as_of=q.as_of or date.today(), business_type=q.business_type)
            with factory() as s:
                res = retrieve(s, q.question, embedder, reranker if rr else None, f, K, base)
            got = [h.paragraph_id for h in res.hits]
            gold = relevant[q.id]
            rec = group_recall_at_k(got, gold.subtree, K)
            r.recall.append(rec)
            r.mrr.append(group_mrr_at_k(got, gold.subtree, K))
            r.recall_strict.append(group_recall_at_k(got, gold.strict, K))
            r.mrr_strict.append(group_mrr_at_k(got, gold.strict, K))
            r.latency_ms.append(sum(res.timings_ms.values()))
            r.by_type.setdefault(q.question_type, []).append(rec)
            if rec < 1:
                r.misses.append(f"{q.id} ({rec:.0%}) top: {[h.para_no for h in res.hits]}")
        results.append(r)
    return results


def _git_sha() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, check=True)  # fmt: skip
        dirty = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
        return out.stdout.strip() + ("-dirty" if dirty.stdout.strip() else "")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "uncommitted"


def report(results: list[ModeResult]) -> str:
    lines = [
        "| Mode | Recall@5 (95% CI) | MRR@5 | strict Recall@5 | strict MRR@5 | p50 | p95 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lo, hi = bootstrap_ci(r.recall)
        lat = sorted(r.latency_ms)
        p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
        lines.append(
            f"| {r.mode} | {statistics.fmean(r.recall):.1%} ({lo:.0%}-{hi:.0%}) | "
            f"{statistics.fmean(r.mrr):.3f} | {statistics.fmean(r.recall_strict):.1%} | "
            f"{statistics.fmean(r.mrr_strict):.3f} | {statistics.median(lat):.0f} ms | "
            f"{p95:.0f} ms |"
        )
    types = sorted({t for r in results for t in r.by_type})
    lines += ["", "| Mode | " + " | ".join(types) + " |", "|---" * (len(types) + 1) + "|"]
    for r in results:
        cells = [f"{statistics.fmean(r.by_type[t]):.0%} (n={len(r.by_type[t])})"
                 if t in r.by_type else "-" for t in types]  # fmt: skip
        lines.append(f"| {r.mode} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def save_run(factory: sessionmaker[Session], split: str, results: list[ModeResult],
             config: dict[str, Any]) -> None:  # fmt: skip
    metrics = {
        r.mode: {
            "recall@5": statistics.fmean(r.recall),
            "recall@5_ci95": bootstrap_ci(r.recall),
            "mrr@5": statistics.fmean(r.mrr),
            "strict_recall@5": statistics.fmean(r.recall_strict),
            "strict_mrr@5": statistics.fmean(r.mrr_strict),
            "latency_p50_ms": statistics.median(r.latency_ms),
            "n": len(r.recall),
            "by_type": {t: statistics.fmean(v) for t, v in r.by_type.items()},
        }
        for r in results
    }
    with factory.begin() as s:
        s.add(EvalRun(git_sha=_git_sha(), split=split, config=config, metrics=metrics))


def main(argv: list[str] | None = None) -> int:
    import logging
    import os

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    logging.disable(logging.WARNING)
    from reglens_core.retrieval import default_embedder, default_reranker

    p = argparse.ArgumentParser(prog="retrieval_eval")
    p.add_argument("--split", default="dev", choices=["dev", "heldout"])
    p.add_argument("--modes", default="vector,fts,hybrid,hybrid+rerank")
    p.add_argument("--no-save", action="store_true")
    args = p.parse_args(argv)
    modes = args.modes.split(",")

    engine = make_engine()
    factory = sessionmaker(bind=engine)
    embedder = default_embedder()
    reranker = default_reranker() if any("+rerank" in m for m in modes) else None
    try:
        questions = load_questions(args.split)
        results = evaluate(factory, questions, embedder, reranker, modes)
        print(f"{args.split}: {sum(q.answerable for q in questions)} answerable questions\n")
        print(report(results))
        for r in results:
            if r.misses:
                print(f"\n{r.mode} misses:")
                for m in r.misses:
                    print(f"  - {m}")
        if not args.no_save:
            save_run(factory, args.split, results, {
                "embedding_model": embedder.version,
                "reranker_model": reranker.version if reranker else None, "k": K,
            })  # fmt: skip
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
