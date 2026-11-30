"""Read-only regulation data for the UI: coverage list, source viewer, paragraph history.

Regulations are public and shared, so these read with the owner role (no organisation).
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from reglens_core.db.models import Amendment, Document, Paragraph
from reglens_core.db.vocab import ReviewStatus

router = APIRouter()


class DocumentSummary(BaseModel):
    id: int
    title: str
    ref_no: str | None
    doc_type: str
    issued_on: date | None
    withdrawn_on: date | None = None  # repealed or withdrawn by RBI on this date
    topics: list[str]
    applies_to: list[str]
    applies_to_confirmed: bool
    url: str
    paragraphs: int
    amendments_approved: int
    amendments_pending: int


class ParagraphOut(BaseModel):
    id: int
    para_no: str
    heading_path: str | None
    text: str
    is_table: bool
    table_data: Any | None
    effective_from: date
    effective_to: date | None
    footnotes: list[dict[str, Any]]
    versions: int


class DocumentOut(BaseModel):
    document: DocumentSummary
    as_of: date
    paragraphs: list[ParagraphOut]


class VersionOut(BaseModel):
    id: int
    text: str
    effective_from: date
    effective_to: date | None


class ChangeOut(BaseModel):
    action: str
    effective_from: date | None
    status: str
    origin: str
    source: str | None
    source_url: str | None
    has_old_text: bool


class HistoryOut(BaseModel):
    document_id: int
    para_no: str
    versions: list[VersionOut]
    changes: list[ChangeOut]
    gap: bool  # changed at least once, earliest wording unknown


def _summaries(s: Session, ids: list[int] | None = None) -> list[DocumentSummary]:
    paras = (
        select(Paragraph.document_id, func.count().label("n"))
        .where(Paragraph.effective_to.is_(None))
        .group_by(Paragraph.document_id)
        .subquery()
    )
    approved = func.count().filter(Amendment.status == ReviewStatus.APPROVED.value)
    pending = func.count().filter(Amendment.status == ReviewStatus.PENDING_REVIEW.value)
    changes = (
        select(Amendment.target_document_id.label("doc"), approved.label("a"), pending.label("p"))
        .group_by(Amendment.target_document_id)
        .subquery()
    )
    q = (
        select(
            Document,
            func.coalesce(paras.c.n, 0),
            func.coalesce(changes.c.a, 0),
            func.coalesce(changes.c.p, 0),
        )
        .outerjoin(paras, paras.c.document_id == Document.id)
        .outerjoin(changes, changes.c.doc == Document.id)
        .order_by(Document.issued_on.desc().nulls_last())
    )
    if ids is not None:
        q = q.where(Document.id.in_(ids))
    return [
        DocumentSummary(
            id=d.id,
            title=d.title,
            ref_no=d.ref_no,
            doc_type=d.doc_type,
            issued_on=d.issued_on,
            withdrawn_on=d.withdrawn_on,
            topics=d.topics,
            applies_to=d.applies_to,
            applies_to_confirmed=d.applies_to_confirmed,
            url=d.url,
            paragraphs=n,
            amendments_approved=a,
            amendments_pending=p,
        )
        for d, n, a, p in s.execute(q).all()
    ]


def build(get_session) -> APIRouter:  # type: ignore[no-untyped-def]
    @router.get("/documents", response_model=list[DocumentSummary])
    def documents(
        session: Annotated[Session, Depends(get_session)],
        parsed_only: bool = True,
    ) -> list[DocumentSummary]:
        """What RegLens covers: the coverage page."""
        docs = _summaries(session)
        return [d for d in docs if d.paragraphs > 0] if parsed_only else docs

    @router.get("/documents/{document_id}", response_model=DocumentOut)
    def document(
        document_id: int,
        session: Annotated[Session, Depends(get_session)],
        as_of: date | None = None,
    ) -> DocumentOut:
        """The document as it stood on `as_of` (default today): the source viewer."""
        when = as_of or date.today()
        summary = _summaries(session, [document_id])
        if not summary:
            raise HTTPException(404, "document not found")
        versions = (
            select(Paragraph.para_no, func.count().label("v"))
            .where(Paragraph.document_id == document_id)
            .group_by(Paragraph.para_no)
            .subquery()
        )
        rows = session.execute(
            select(Paragraph, versions.c.v)
            .join(versions, versions.c.para_no == Paragraph.para_no)
            .where(
                Paragraph.document_id == document_id,
                Paragraph.effective_from <= when,
                or_(Paragraph.effective_to.is_(None), Paragraph.effective_to > when),
            )
            .order_by(Paragraph.position, Paragraph.id)
        ).all()
        return DocumentOut(
            document=summary[0],
            as_of=when,
            paragraphs=[
                ParagraphOut(
                    id=p.id,
                    para_no=p.para_no,
                    heading_path=p.heading_path,
                    text=p.text,
                    is_table=p.is_table,
                    table_data=p.table_data,
                    effective_from=p.effective_from,
                    effective_to=p.effective_to,
                    footnotes=p.footnotes or [],
                    versions=v,
                )
                for p, v in rows
            ],
        )

    @router.get("/paragraphs/{paragraph_id}/history", response_model=HistoryOut)
    def history(paragraph_id: int, session: Annotated[Session, Depends(get_session)]) -> HistoryOut:
        """Every stored version of a paragraph, and the amendments that touched it."""
        p = session.get(Paragraph, paragraph_id)
        if p is None:
            raise HTTPException(404, "paragraph not found")
        versions = session.scalars(
            select(Paragraph)
            .where(Paragraph.document_id == p.document_id, Paragraph.para_no == p.para_no)
            .order_by(Paragraph.effective_from)
        ).all()
        changes = session.scalars(
            select(Amendment)
            .where(
                Amendment.target_document_id == p.document_id,
                Amendment.target_para_no == p.para_no,
                Amendment.status != ReviewStatus.REJECTED.value,
            )
            .order_by(Amendment.effective_from.nulls_last())
        ).all()
        earliest_known = versions[0].effective_from if versions else None
        gap = any(
            c.action in ("amend", "substitute")
            and c.effective_from is not None
            and earliest_known is not None
            and c.effective_from <= earliest_known
            for c in changes
        )
        return HistoryOut(
            document_id=p.document_id,
            para_no=p.para_no,
            versions=[
                VersionOut(
                    id=v.id,
                    text=v.text,
                    effective_from=v.effective_from,
                    effective_to=v.effective_to,
                )
                for v in versions
            ],
            changes=[
                ChangeOut(
                    action=c.action,
                    effective_from=c.effective_from,
                    status=c.status,
                    origin=c.origin,
                    source=c.source_ref_text,
                    source_url=c.source_url,
                    has_old_text=bool(c.old_text),
                )
                for c in changes
            ],
            gap=gap,
        )

    return router
