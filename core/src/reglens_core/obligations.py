"""The obligation review queue, and which approved obligations apply to a business.

Extracted obligations are not shown to anyone's tracker until a person approves them
(hard rule 3). An obligation belongs to one paragraph *version*: when the paragraph is later
amended, the obligation is flagged as "paragraph changed" in the tracker instead of being
silently carried over to text it was never checked against (hard rule 2).
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Obligation
from reglens_core.db.vocab import BusinessType, ReviewStatus

EDITABLE = ("actor", "action", "deadline_text", "deadline_date", "applies_to")


class ObligationReviewError(Exception):
    pass


def pending(
    factory: sessionmaker[Session],
    document_id: int | None = None,
    status: str = ReviewStatus.PENDING_REVIEW.value,
    limit: int | None = None,
) -> list[Obligation]:
    from reglens_core.db.models import Paragraph

    with factory() as s:
        q = (
            select(Obligation)
            .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
            .where(Obligation.status == status)
            .order_by(Paragraph.document_id, Paragraph.position, Obligation.id)
        )
        if document_id is not None:
            q = q.where(Paragraph.document_id == document_id)
        if limit:
            q = q.limit(limit)
        return list(s.scalars(q).all())


def _get(s: Session, obligation_id: int) -> Obligation:
    ob = s.get(Obligation, obligation_id)
    if ob is None:
        raise ObligationReviewError(f"no obligation {obligation_id}")
    return ob


def edit(factory: sessionmaker[Session], obligation_id: int, **fields: object) -> None:
    unknown = set(fields) - set(EDITABLE)
    if unknown:
        raise ObligationReviewError(f"can't edit {sorted(unknown)}")
    if "applies_to" in fields:
        allowed = {b.value for b in BusinessType}
        bad = set(fields["applies_to"] or []) - allowed  # type: ignore[arg-type]
        if bad:
            raise ObligationReviewError(f"unknown business types {sorted(bad)}")
    for key in ("actor", "action"):
        if key in fields and not str(fields[key] or "").strip():
            raise ObligationReviewError(f"{key} can't be empty")
    with factory.begin() as s:
        ob = _get(s, obligation_id)
        for key, value in fields.items():
            setattr(ob, key, value)


def _decide(
    factory: sessionmaker[Session],
    obligation_id: int,
    status: ReviewStatus,
    note: str | None,
    reviewer: UUID | None,
) -> None:
    with factory.begin() as s:
        ob = _get(s, obligation_id)
        if ob.status == status.value:
            return
        ob.status = status.value
        ob.review_note = note
        ob.reviewed_by_id = reviewer
        ob.reviewed_at = datetime.now(UTC)


def approve(
    factory: sessionmaker[Session],
    obligation_id: int,
    note: str | None = None,
    reviewer: UUID | None = None,
) -> None:
    _decide(factory, obligation_id, ReviewStatus.APPROVED, note, reviewer)


def reject(
    factory: sessionmaker[Session],
    obligation_id: int,
    note: str,
    reviewer: UUID | None = None,
) -> None:
    if not note.strip():
        raise ObligationReviewError("say why it's rejected (the note helps measure precision)")
    _decide(factory, obligation_id, ReviewStatus.REJECTED, note, reviewer)


def applies_clause(business_types: list[str]):  # type: ignore[no-untyped-def]
    """SQL filter: approved obligations for an organisation with these business types.
    An obligation with no applies_to binds every regulated entity; an organisation that
    hasn't said what it is sees everything."""
    approved = Obligation.status == ReviewStatus.APPROVED.value
    if not business_types:
        return approved
    return approved & or_(
        func.cardinality(Obligation.applies_to) == 0,
        Obligation.applies_to.overlap(business_types),
    )
