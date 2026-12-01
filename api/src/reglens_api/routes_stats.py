"""GET /stats: public numbers about RegLens for the /recruiter page.

Counts, evaluation headlines and links to showcase documents only: no questions, answers,
organisations, people or notes. Signed requests only, like the rest of the public data.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from reglens_api.routes_admin import headline_evals
from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import (
    Amendment,
    Answer,
    Chunk,
    Document,
    EvalRun,
    Obligation,
    Paragraph,
)
from reglens_core.db.vocab import ReviewStatus

router = APIRouter()
APPROVED = ReviewStatus.APPROVED.value


def _ablation(s: Session) -> dict[str, Any] | None:
    """Newest dev run that compared vector, keyword (fts) and hybrid retrieval."""
    for run in s.scalars(
        select(EvalRun).where(EvalRun.split == "dev").order_by(EvalRun.created_at.desc()).limit(30)
    ):
        modes = {m: run.metrics.get(m) for m in ("vector", "fts", "hybrid")}
        if all(isinstance(v, dict) and "recall@5" in v for v in modes.values()):
            return {
                "at": run.created_at,
                "questions": modes["hybrid"].get("n"),
                "modes": {
                    m: {"recall@5": v["recall@5"], "mrr@5": v.get("mrr@5")}
                    for m, v in modes.items()
                },
            }
    return None


def _versioned_paragraph(s: Session) -> dict[str, Any] | None:
    """The paragraph with the longest reviewed history, to show versioning."""
    row = s.execute(
        select(Paragraph.document_id, Paragraph.para_no, func.count().label("n"))
        .group_by(Paragraph.document_id, Paragraph.para_no)
        .having(func.count() > 1)
        .order_by(func.count().desc(), Paragraph.document_id)
        .limit(1)
    ).first()
    if row is None:
        return None
    doc_id, para_no, n = row
    para = s.scalars(
        select(Paragraph)
        .where(Paragraph.document_id == doc_id, Paragraph.para_no == para_no)
        .order_by(Paragraph.effective_from.desc())
        .limit(1)
    ).one()
    doc = s.get_one(Document, doc_id)
    return {
        "document_id": doc_id,
        "paragraph_id": para.id,
        "para_no": para_no,
        "versions": n,
        "title": doc.title,
    }


def build(get_session) -> APIRouter:  # type: ignore[no-untyped-def]
    SessionDep = Annotated[Session, Depends(get_session)]  # noqa: N806

    @router.get("/stats")
    def stats(s: SessionDep) -> dict[str, Any]:
        in_force = document_in_force()
        repealed = s.execute(
            select(Document.id, Document.title, Document.withdrawn_on)
            .where(~in_force, func.cardinality(Document.topics) > 0)
            .order_by(Document.issued_on)
            .limit(1)
        ).first()
        return {
            "documents_in_force": s.scalar(
                select(func.count(Document.id)).where(
                    in_force,
                    func.cardinality(Document.topics) > 0,
                    select(Paragraph.id).where(Paragraph.document_id == Document.id).exists(),
                )
            ),
            "documents_repealed": s.scalar(select(func.count(Document.id)).where(~in_force)),
            "paragraphs_in_force": s.scalar(
                select(func.count(Paragraph.id))
                .join(Document, Document.id == Paragraph.document_id)
                .where(Paragraph.effective_to.is_(None), in_force)
            ),
            "paragraph_versions": s.scalar(select(func.count(Paragraph.id))),
            "chunks_indexed": s.scalar(select(func.count(Chunk.id))),
            "approved_changes": s.scalar(
                select(func.count(Amendment.id)).where(Amendment.status == APPROVED)
            ),
            "approved_obligations": s.scalar(
                select(func.count(Obligation.id)).where(Obligation.status == APPROVED)
            ),
            "answers_given": s.scalar(select(func.count(Answer.id))),
            "evals": headline_evals(s),
            "ablation": _ablation(s),
            "showcase": {
                "versioned_paragraph": _versioned_paragraph(s),
                "repealed_document": {
                    "document_id": repealed[0],
                    "title": repealed[1],
                    "withdrawn_on": repealed[2],
                }
                if repealed
                else None,
            },
        }

    return router
