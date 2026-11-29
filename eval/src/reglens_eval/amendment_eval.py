"""Amendment-link evaluation (plan D2): circular-text extraction vs the footnote answer key.

    uv run python -m reglens_eval.amendment_eval --doc 11

Answer key: the footnotes of the consolidated direction (`amendments footnotes DOC`). Each
says "paragraph P was <amended|inserted|deleted> by circular C". Predictions: links that
`amendments extract C` found in circular C's own text.

A link matches when (circular, paragraph) agree; action agreement is reported separately.
Circulars whose changes are only in an attached annex PDF are reported apart: their HTML
text doesn't contain the changes (and the PDF host blocks automated downloads), so no
extractor could find them. Mixing them in would hide what the extractor itself gets wrong.

Caveat: footnotes use today's numbering, circulars the numbering at the time. A paragraph
renumbered since would count as a miss.
"""

import argparse
import re
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from reglens_core.db import make_engine
from reglens_core.db.models import Amendment, Document
from reglens_core.db.vocab import AmendmentOrigin, ReviewStatus

ANNEX_ONLY = re.compile(
    r"(?:provided|furnished|given|placed|detailed|contained)\s+in\s+(?:the\s+)?Annex", re.I
)


@dataclass
class PerCircular:
    doc_id: int
    title: str
    in_text: bool
    truth: set[tuple[str, str]] = field(default_factory=set)  # (para, action)
    predicted: set[tuple[str, str]] = field(default_factory=set)

    @property
    def matched_paras(self) -> set[str]:
        return {p for p, _ in self.truth} & {p for p, _ in self.predicted}

    def branch_hits(self) -> tuple[int, int]:
        """(answer-key paragraphs with a prediction on their branch, predictions on the
        branch of some answer-key paragraph). "38 amended" in a footnote and "insert
        38(a)(iia)" from the circular describe the same change at different levels."""
        truth = {p for p, _ in self.truth}
        pred = {p for p, _ in self.predicted}
        t_hit = sum(1 for t in truth if any(same_branch(t, q) for q in pred))
        p_hit = sum(1 for q in pred if any(same_branch(t, q) for t in truth))
        return t_hit, p_hit


def same_branch(a: str, b: str) -> bool:
    return a == b or b.startswith((a + "(", a + ".")) or a.startswith((b + "(", b + "."))


def _pr(rows: list[PerCircular]) -> tuple[float, float, int, int, int, float]:
    truth = sum(len({p for p, _ in r.truth}) for r in rows)
    pred = sum(len({p for p, _ in r.predicted}) for r in rows)
    hit = sum(len(r.matched_paras) for r in rows)
    actions_ok = sum(
        1
        for r in rows
        for p in r.matched_paras
        if {a for q, a in r.truth if q == p} & {a for q, a in r.predicted if q == p}
    )
    precision = hit / pred if pred else 0.0
    recall = hit / truth if truth else 0.0
    return precision, recall, hit, pred, truth, (actions_ok / hit if hit else 0.0)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="amendment_eval")
    p.add_argument("--doc", type=int, required=True, help="the consolidated direction")
    args = p.parse_args(argv)

    engine = make_engine()
    factory = sessionmaker(bind=engine)
    by_source: dict[int, PerCircular] = {}
    try:
        with factory() as s:
            truth_rows = s.execute(
                select(
                    Amendment.source_document_id, Amendment.target_para_no, Amendment.action
                ).where(
                    Amendment.target_document_id == args.doc,
                    Amendment.origin == AmendmentOrigin.FOOTNOTE.value,
                    Amendment.source_document_id.is_not(None),
                    Amendment.status != ReviewStatus.REJECTED.value,
                )
            ).all()
            grouped: dict[int, set[tuple[str, str]]] = defaultdict(set)
            for src, para, action in truth_rows:
                grouped[src].add((para, action))
            for src, truth in grouped.items():
                doc = s.get_one(Document, src)
                text = " ".join(
                    s.scalars(
                        select(Amendment.evidence_text).where(
                            Amendment.source_document_id == src,
                            Amendment.origin == AmendmentOrigin.CIRCULAR.value,
                        )
                    ).all()
                )
                body = _circular_body(doc.url)
                in_text = not ANNEX_ONLY.search(body or text)
                pred = {
                    (para, action)
                    for para, action in s.execute(
                        select(Amendment.target_para_no, Amendment.action).where(
                            Amendment.source_document_id == src,
                            Amendment.origin == AmendmentOrigin.CIRCULAR.value,
                            Amendment.status != ReviewStatus.REJECTED.value,
                        )
                    ).all()
                }
                by_source[src] = PerCircular(src, doc.title, in_text, truth, pred)
    finally:
        engine.dispose()

    rows = sorted(by_source.values(), key=lambda r: r.doc_id)
    print("| circular | changes in text? | footnote paras | found | matched | wrong/extra |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        truth_p = {p for p, _ in r.truth}
        pred_p = {p for p, _ in r.predicted}
        extra = sorted(pred_p - truth_p)
        print(
            f"| {r.doc_id} {r.title[:45]} | {'yes' if r.in_text else 'annex only'} | "
            f"{len(truth_p)} | {len(pred_p)} | {len(r.matched_paras)} | {', '.join(extra) or '-'} |"
        )

    for label, subset in (
        ("circulars with changes in their text", [r for r in rows if r.in_text]),
        ("all circulars (incl. annex-only)", rows),
    ):
        precision, recall, hit, pred, truth, action_ok = _pr(subset)
        t_hit = sum(r.branch_hits()[0] for r in subset)
        p_hit = sum(r.branch_hits()[1] for r in subset)
        print(f"\n{label}:")
        print(
            f"  same branch: precision {p_hit / pred if pred else 0:.0%} ({p_hit}/{pred}), "
            f"recall {t_hit / truth if truth else 0:.0%} ({t_hit}/{truth})"
        )
        print(
            f"  exact:       precision {precision:.0%} ({hit}/{pred}), recall {recall:.0%} "
            f"({hit}/{truth}), action agrees on {action_ok:.0%} of matches"
        )
    return 0


def _circular_body(url: str) -> str | None:
    try:
        from reglens_ingest.cli import _client
        from reglens_ingest.detail import parse_detail

        with _client() as c:  # cached: no new requests for imported circulars
            return parse_detail(c.get(url).content, url).body_text
    except Exception:  # noqa: BLE001
        return None


if __name__ == "__main__":
    raise SystemExit(main())
