"""The review queues, for admins (ADMIN_EMAILS): nothing extracted is trusted until a person
approves it (hard rule 3). This is the browser version of `reglens-ingest review` and
`reglens-ingest obligations`.

- GET  /admin/review/summary                     counts per queue
- GET  /admin/review/obligations?document_id=&status=&offset=&limit=
- POST /admin/review/obligations/{id}            approve | reject | edit
- POST /admin/review/obligations/bulk            approve or reject many at once
- POST /admin/review/obligations/matching        everything the queue shows for a filter
- GET  /admin/review/approvals                   recent approval batches
- POST /admin/review/approvals/reopen            send one batch back to review
- GET  /admin/review/amendments?status=
- POST /admin/review/amendments/{id}             approve | reject | edit
- GET  /admin/review/documents                   which businesses each document binds
- POST /admin/review/documents/{id}              set and confirm applies_to

Approving an amendment can add paragraph versions; their search chunks are built straight
away so search never lags behind a reviewer's decision.
"""

import logging
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import Viewer, require_viewer
from reglens_api.notify import deliver, site
from reglens_api.routes_admin import is_admin
from reglens_core import obligations as ob_review
from reglens_core.amendments import ReviewError
from reglens_core.amendments import approve as am_approve
from reglens_core.amendments import edit as am_edit
from reglens_core.amendments import reject as am_reject
from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import Amendment, Document, Obligation, Paragraph, User
from reglens_core.db.vocab import BusinessType, ReviewStatus
from reglens_core.watch import send_change_alerts

log = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/review")

Status = Literal["pending_review", "approved", "rejected"]


class ObligationEdit(BaseModel):
    actor: str | None = Field(default=None, max_length=200)
    action: str | None = Field(default=None, max_length=2000)
    deadline_text: str | None = Field(default=None, max_length=200)
    deadline_date: date | None = None
    applies_to: list[BusinessType] | None = None


class Decision(BaseModel):
    decision: Literal["approve", "reject", "edit"]
    note: str | None = Field(default=None, max_length=1000)
    fields: ObligationEdit | None = None


class BulkDecision(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)


class ChapterDecision(BaseModel):
    """Decide every pending obligation in one chapter of one direction. `expected` is the
    count the reviewer saw: if the queue changed since, nothing is decided."""

    document_id: int
    chapter: str = Field(max_length=300)  # "" = paragraphs outside any chapter
    decision: Literal["approve", "reject"]
    expected: int = Field(ge=1, le=2000)
    note: str | None = Field(default=None, max_length=1000)


class MatchingDecision(BaseModel):
    """Decide every pending obligation the queue shows for a filter (all of them, one
    direction, or one chapter of it), across every page. `expected` is the total the
    reviewer saw: if the queue changed since, nothing is decided."""

    document_id: int | None = None
    chapter: str | None = Field(default=None, max_length=300)
    decision: Literal["approve", "reject"]
    expected: int = Field(ge=1, le=5000)
    note: str | None = Field(default=None, max_length=1000)


class Reopen(BaseModel):
    """Send one approval batch back to review. `expected` is the count the admin saw."""

    start: datetime
    end: datetime
    reviewer_id: UUID | None
    expected: int = Field(ge=1, le=5000)


def _chapter():  # type: ignore[no-untyped-def]
    """The top heading of a paragraph ("Chapter III: Digital Lending"), "" when none."""
    # Constants written inline (not bound) so SELECT and GROUP BY are the same expression.
    return func.coalesce(
        func.split_part(Paragraph.heading_path, literal_column("' > '"), literal_column("1")),
        literal_column("''"),
    )


class AmendmentEdit(BaseModel):
    new_text: str | None = None
    target_para_no: str | None = Field(default=None, max_length=60)
    effective_from: date | None = None
    action: Literal["amend", "substitute", "insert", "delete"] | None = None


class AmendmentDecision(BaseModel):
    decision: Literal["approve", "reject", "edit"]
    note: str | None = Field(default=None, max_length=1000)
    fields: AmendmentEdit | None = None


class Applicability(BaseModel):
    applies_to: list[BusinessType]


_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def _chapter_order(chapter: str) -> tuple[int, str]:
    """Chapter II before Chapter X: order by the roman numeral when there is one."""
    import re

    m = re.match(r"(?:Chapter|Part)\s+([IVXLC]+)", chapter, re.I)
    if not m:
        return (10_000 if chapter else -1, chapter)
    total, prev = 0, 0
    for ch in reversed(m.group(1).upper()):
        v = _ROMAN[ch]
        total, prev = (total - v, prev) if v < prev else (total + v, v)
    return (total, chapter)


def build(get_factory, get_embedder) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806

    def admin(viewer: Annotated[Viewer, Depends(require_viewer)], factory: Factory) -> UUID:
        with factory() as s:
            if not is_admin(s, viewer):
                raise HTTPException(403, "admins only (ADMIN_EMAILS)")
        return viewer.user_id

    Admin = Annotated[UUID, Depends(admin)]  # noqa: N806

    @router.get("/summary")
    def summary(_: Admin, factory: Factory) -> dict[str, Any]:
        with factory() as s:
            pending = ReviewStatus.PENDING_REVIEW.value
            per_doc = s.execute(
                select(Document.id, Document.title, func.count(Obligation.id))
                .join(Paragraph, Paragraph.document_id == Document.id)
                .join(Obligation, Obligation.paragraph_id == Paragraph.id)
                .where(Obligation.status == pending, document_in_force())
                .group_by(Document.id, Document.title)
                .order_by(func.count(Obligation.id).desc())
            ).all()
            return {
                "obligations": s.scalar(
                    select(func.count(Obligation.id))
                    .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
                    .join(Document, Document.id == Paragraph.document_id)
                    .where(Obligation.status == pending, document_in_force())
                ),
                "amendments": s.scalar(
                    select(func.count(Amendment.id))
                    .outerjoin(Document, Document.id == Amendment.target_document_id)
                    .where(Amendment.status == pending, document_in_force())
                ),
                "documents_unconfirmed": s.scalar(
                    select(func.count(Document.id)).where(
                        func.cardinality(Document.topics) > 0,
                        Document.applies_to_confirmed.is_(False),
                        document_in_force(),
                    )
                ),
                "obligations_by_document": [
                    {"document_id": i, "title": t, "pending": n} for i, t, n in per_doc
                ],
            }

    def _queue(columns: Any, status: str, document_id: int | None, chapter: str | None) -> Any:
        """The review queue's query: the list and "decide all matching" share it, so the
        count a reviewer sees is exactly what gets decided."""
        q = (
            select(*columns)
            .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
            .join(Document, Document.id == Paragraph.document_id)
            .where(Obligation.status == status, document_in_force())
        )
        if document_id is not None:
            q = q.where(Paragraph.document_id == document_id)
        if chapter is not None:
            q = q.where(_chapter() == chapter)
        return q

    @router.get("/obligations")
    def obligations(
        _: Admin,
        factory: Factory,
        status: Status = "pending_review",
        document_id: int | None = None,
        chapter: str | None = None,
        offset: int = 0,
        limit: int = 30,
    ) -> dict[str, Any]:
        limit = min(max(limit, 1), 100)
        with factory() as s:
            q = _queue((Obligation, Paragraph, Document.title), status, document_id, chapter)
            total = s.scalar(select(func.count()).select_from(q.subquery()))
            rows = s.execute(
                q.order_by(Paragraph.document_id, Paragraph.position, Obligation.id)
                .offset(max(offset, 0))
                .limit(limit)
            ).all()
            return {
                "total": total,
                "items": [
                    {
                        "id": o.id,
                        "actor": o.actor,
                        "action": o.action,
                        "deadline_text": o.deadline_text,
                        "deadline_date": o.deadline_date,
                        "applies_to": o.applies_to,
                        "extracted_by": o.extracted_by,
                        "status": o.status,
                        "review_note": o.review_note,
                        "document_id": p.document_id,
                        "document_title": title,
                        "paragraph_id": p.id,
                        "para_no": p.para_no,
                        "chapter": (p.heading_path or "").split(" > ")[0] or None,
                        "paragraph_text": p.text,
                    }
                    for o, p, title in rows
                ],
            }

    def _decide(factory: sessionmaker[Session], oid: int, body: Decision, reviewer: UUID) -> None:
        if body.decision == "edit" or body.fields:
            fields = body.fields.model_dump(exclude_unset=True) if body.fields else {}
            if "applies_to" in fields:
                fields["applies_to"] = [b.value for b in fields["applies_to"] or []]
            if fields:
                ob_review.edit(factory, oid, **fields)
        if body.decision == "approve":
            ob_review.approve(factory, oid, body.note, reviewer)
        elif body.decision == "reject":
            ob_review.reject(factory, oid, body.note or "", reviewer)

    @router.post("/obligations/bulk")
    def obligations_bulk(body: BulkDecision, reviewer: Admin, factory: Factory) -> dict[str, int]:
        done = 0
        try:
            for oid in body.ids:
                _decide(factory, oid, Decision(decision=body.decision, note=body.note), reviewer)
                done += 1
        except ob_review.ObligationReviewError as exc:
            raise HTTPException(422, f"stopped after {done}: {exc}") from exc
        return {"done": done}

    @router.post("/obligations/matching")
    def obligations_matching(
        body: MatchingDecision, reviewer: Admin, factory: Factory
    ) -> dict[str, int]:
        if body.decision == "reject" and not (body.note or "").strip():
            raise HTTPException(422, "say why they're rejected")
        pending = ReviewStatus.PENDING_REVIEW.value
        with factory() as s:
            q = _queue((Obligation.id,), pending, body.document_id, body.chapter)
            q = q.order_by(Paragraph.document_id, Paragraph.position, Obligation.id)
            ids = s.scalars(q).all()
        if len(ids) != body.expected:
            raise HTTPException(
                409, f"{len(ids)} are waiting now, not {body.expected}: reload and check again."
            )
        done = 0
        try:
            for oid in ids:
                _decide(factory, oid, Decision(decision=body.decision, note=body.note), reviewer)
                done += 1
        except ob_review.ObligationReviewError as exc:
            raise HTTPException(422, f"stopped after {done}: {exc}") from exc
        log.info(
            "all matching (document %s, chapter %r): %s %d",
            body.document_id, body.chapter, body.decision, done,
        )  # fmt: skip
        return {"done": done}

    @router.get("/approvals")
    def approvals(_: Admin, factory: Factory) -> list[dict[str, Any]]:
        """Approval batches from the last 30 days, newest first."""
        batches = ob_review.approval_batches(factory)
        ids = {b["reviewer_id"] for b in batches if b["reviewer_id"]}
        with factory() as s:
            emails = dict(s.execute(select(User.id, User.email).where(User.id.in_(ids))).all())
        return [
            {
                "start": b["start"],
                "end": b["end"],
                "count": b["count"],
                "reviewer_id": b["reviewer_id"],
                "reviewer": emails.get(b["reviewer_id"]),  # type: ignore[arg-type]
            }
            for b in batches
        ]

    @router.post("/approvals/reopen")
    def reopen(body: Reopen, reviewer: Admin, factory: Factory) -> dict[str, int]:
        try:
            done = ob_review.reopen_approved(
                factory, body.start, body.end, body.expected, body.reviewer_id
            )
        except ob_review.ObligationReviewError as exc:
            raise HTTPException(409, str(exc)) from exc
        log.info("reopened %d approvals (%s to %s) by %s", done, body.start, body.end, reviewer)
        return {"done": done}

    @router.get("/progress")
    def progress(_: Admin, factory: Factory) -> list[dict[str, Any]]:
        """Per direction in force: approved / rejected / pending, and what's left by chapter."""
        with factory() as s:
            rows = s.execute(
                select(Document.id, Document.title, Obligation.status, _chapter(), func.count())
                .join(Paragraph, Paragraph.document_id == Document.id)
                .join(Obligation, Obligation.paragraph_id == Paragraph.id)
                .where(document_in_force())
                .group_by(Document.id, Document.title, Obligation.status, _chapter())
            ).all()
        docs: dict[int, dict[str, Any]] = {}
        for doc_id, title, status, chapter, n in rows:
            d = docs.setdefault(
                doc_id,
                {"document_id": doc_id, "title": title, "approved": 0, "rejected": 0,
                 "pending": 0, "chapters": {}},
            )  # fmt: skip
            key = {"pending_review": "pending"}.get(status, status)
            d[key] = d.get(key, 0) + n
            if status == ReviewStatus.PENDING_REVIEW.value:
                d["chapters"][chapter] = d["chapters"].get(chapter, 0) + n
        out = []
        for d in docs.values():
            d["total"] = d["approved"] + d["rejected"] + d["pending"]
            d["chapters"] = [{"chapter": c, "pending": n} for c, n in d["chapters"].items()]
            d["chapters"].sort(key=lambda c: _chapter_order(c["chapter"]))
            out.append(d)
        return sorted(out, key=lambda d: (-d["pending"], d["title"]))

    @router.post("/obligations/chapter")
    def obligations_chapter(
        body: ChapterDecision, reviewer: Admin, factory: Factory
    ) -> dict[str, int]:
        if body.decision == "reject" and not (body.note or "").strip():
            raise HTTPException(422, "say why they're rejected")
        with factory() as s:
            ids = s.scalars(
                select(Obligation.id)
                .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
                .where(
                    Paragraph.document_id == body.document_id,
                    _chapter() == body.chapter,
                    Obligation.status == ReviewStatus.PENDING_REVIEW.value,
                )
                .order_by(Paragraph.position, Obligation.id)
            ).all()
        if len(ids) != body.expected:
            raise HTTPException(
                409,
                f"This chapter now has {len(ids)} waiting, not {body.expected}: "
                "reload and check again.",
            )
        done = 0
        try:
            for oid in ids:
                _decide(factory, oid, Decision(decision=body.decision, note=body.note), reviewer)
                done += 1
        except ob_review.ObligationReviewError as exc:
            raise HTTPException(422, f"stopped after {done}: {exc}") from exc
        log.info(
            "chapter %s of document %s: %s %d", body.chapter, body.document_id, body.decision, done
        )
        return {"done": done}

    @router.post("/obligations/{obligation_id}")
    def obligation_decide(
        obligation_id: int, body: Decision, reviewer: Admin, factory: Factory
    ) -> dict[str, str]:
        try:
            _decide(factory, obligation_id, body, reviewer)
        except ob_review.ObligationReviewError as exc:
            raise HTTPException(422, str(exc)) from exc
        with factory() as s:
            return {"status": s.get_one(Obligation, obligation_id).status}

    @router.get("/amendments")
    def amendments(_: Admin, factory: Factory, status: Status = "pending_review") -> list[Any]:
        with factory() as s:
            rows = s.scalars(
                select(Amendment)
                .outerjoin(Document, Document.id == Amendment.target_document_id)
                .where(Amendment.status == status, document_in_force())
                .order_by(Amendment.effective_from.nulls_last(), Amendment.id)
                .limit(200)
            ).all()
            titles = dict(s.execute(select(Document.id, Document.title)).all())
            out = []
            for a in rows:
                current = None
                if a.target_document_id and a.target_para_no:
                    current = s.scalar(
                        select(Paragraph.text).where(
                            Paragraph.document_id == a.target_document_id,
                            Paragraph.para_no == a.target_para_no,
                            Paragraph.effective_to.is_(None),
                        )
                    )
                out.append(
                    {
                        "id": a.id,
                        "origin": a.origin,
                        "action": a.action,
                        "status": a.status,
                        "effective_from": a.effective_from,
                        "target_document_id": a.target_document_id,
                        "target_document_title": titles.get(a.target_document_id),
                        "target_para_no": a.target_para_no,
                        "source": a.source_ref_text or titles.get(a.source_document_id),
                        "source_url": a.source_url,
                        "evidence": a.evidence_text,
                        "new_text": a.new_text,
                        "old_text": a.old_text,
                        "current_text": current,
                        "confidence": a.confidence,
                        "extracted_by": a.extracted_by,
                        "review_note": a.review_note,
                    }
                )
            return out

    @router.post("/amendments/{amendment_id}")
    def amendment_decide(
        amendment_id: int,
        body: AmendmentDecision,
        reviewer: Admin,
        factory: Factory,
        tasks: BackgroundTasks,
    ) -> dict[str, Any]:
        outcome = None
        try:
            if body.fields:
                fields = body.fields.model_dump(exclude_unset=True)
                if fields:
                    am_edit(factory, amendment_id, **fields)
            if body.decision == "approve":
                outcome = am_approve(factory, amendment_id, reviewer, body.note).outcome
            elif body.decision == "reject":
                if not (body.note or "").strip():
                    raise ReviewError("say why it's rejected")
                am_reject(factory, amendment_id, body.note or "", reviewer)
        except ReviewError as exc:
            raise HTTPException(422, str(exc)) from exc
        indexed = 0
        if body.decision == "approve":
            # New paragraph versions need search chunks now, not at the next daily job.
            from reglens_ingest.embed import embed_pending

            indexed = embed_pending(factory, get_embedder()).chunks_embedded
            # Followers of this paragraph hear about it now (once; the daily job catches up).
            tasks.add_task(send_change_alerts, factory, deliver, site())
        with factory() as s:
            status = s.get_one(Amendment, amendment_id).status
        return {"status": status, "outcome": outcome, "chunks_indexed": indexed}

    @router.get("/documents")
    def documents(_: Admin, factory: Factory) -> list[Any]:
        with factory() as s:
            rows = s.execute(
                select(Document)
                .where(func.cardinality(Document.topics) > 0, document_in_force())
                .order_by(Document.applies_to_confirmed, Document.issued_on.desc().nulls_last())
            ).scalars()
            return [
                {
                    "id": d.id,
                    "title": d.title,
                    "ref_no": d.ref_no,
                    "doc_type": d.doc_type,
                    "issued_on": d.issued_on,
                    "url": d.url,
                    "topics": d.topics,
                    "applies_to": d.applies_to,
                    "applies_to_confirmed": d.applies_to_confirmed,
                }
                for d in rows
            ]

    @router.post("/documents/{document_id}")
    def confirm_document(
        document_id: int, body: Applicability, _: Admin, factory: Factory
    ) -> dict[str, Any]:
        with factory.begin() as s:
            d = s.get(Document, document_id)
            if d is None:
                raise HTTPException(404, "no such document")
            d.applies_to = sorted({b.value for b in body.applies_to})
            d.applies_to_confirmed = True
            return {"id": d.id, "applies_to": d.applies_to, "applies_to_confirmed": True}

    return router
