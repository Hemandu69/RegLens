"""Review queue for amendment links, and turning approved links into paragraph versions.

Nothing an extractor finds is trusted until a person approves it (hard rule 3). Approving:

Footnote links (the current text of a consolidated direction already includes the change):
- with old text ("Deleted portion read as: ..."): rebuild the earlier version, valid from
  the previous known change (or the document's issue date) up to the amendment date;
- without old text: link only. The earlier wording is unknown, so questions about dates
  before the amendment get a "history gap" warning instead of a guess (never silently use
  superseded or made-up text: hard rule 2).

Circular links (a new circular changes a paragraph we already hold):
- amend / substitute: close the current version at the effective date, add the new wording
  from that date (needs new_text: fill it in with edit() if extraction didn't get it);
- insert: add the new paragraph from the effective date (needs new_text);
- delete: close the current version and add a "Deleted." version from that date.

New paragraph versions have no chunks yet: run `reglens-ingest embed` after approving.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Amendment, Document, Paragraph
from reglens_core.db.vocab import AmendmentOrigin, ReviewStatus

DELETED_TEXT = "Deleted."


class ReviewError(Exception):
    pass


@dataclass
class Applied:
    amendment_id: int
    outcome: str  # "version created", "link only", ...
    paragraph_id: int | None


def pending(
    factory: sessionmaker[Session],
    document_id: int | None = None,
    status: str = ReviewStatus.PENDING_REVIEW.value,
) -> list[Amendment]:
    with factory() as s:
        q = select(Amendment).where(Amendment.status == status)
        if document_id is not None:
            q = q.where(
                (Amendment.target_document_id == document_id)
                | (Amendment.source_document_id == document_id)
            )
        return list(s.scalars(q.order_by(Amendment.effective_from.nulls_last(), Amendment.id)))


def edit(factory: sessionmaker[Session], amendment_id: int, **fields: object) -> None:
    """Correct a pending link before approving: new_text, old_text, target_para_no,
    target_document_id, effective_from, action."""
    allowed = {
        "new_text",
        "old_text",
        "target_para_no",
        "target_document_id",
        "effective_from",
        "action",
    }
    if bad := set(fields) - allowed:
        raise ReviewError(f"can't edit {sorted(bad)}")
    with factory.begin() as s:
        a = s.get_one(Amendment, amendment_id)
        if a.status != ReviewStatus.PENDING_REVIEW.value:
            raise ReviewError(f"amendment {amendment_id} is already {a.status}")
        for k, v in fields.items():
            setattr(a, k, v)
        if {"target_para_no", "target_document_id"} & set(fields):
            a.target_paragraph_id = None  # re-resolved on approval


def reject(
    factory: sessionmaker[Session], amendment_id: int, note: str, reviewer_id: UUID | None = None
) -> None:
    with factory.begin() as s:
        a = s.get_one(Amendment, amendment_id)
        if a.status != ReviewStatus.PENDING_REVIEW.value:
            raise ReviewError(f"amendment {amendment_id} is already {a.status}")
        a.status = ReviewStatus.REJECTED.value
        a.review_note = note
        a.reviewed_by_id = reviewer_id
        a.reviewed_at = datetime.now(UTC)


def _current(s: Session, doc_id: int, para_no: str) -> Paragraph | None:
    return s.scalar(
        select(Paragraph).where(
            Paragraph.document_id == doc_id,
            Paragraph.para_no == para_no,
            Paragraph.effective_to.is_(None),
        )
    )


def _copy(p: Paragraph, text: str, start: date, end: date | None) -> Paragraph:
    return Paragraph(
        document_id=p.document_id,
        para_no=p.para_no,
        heading_path=p.heading_path,
        text=text,
        is_table=False,
        position=p.position,
        page=p.page,
        effective_from=start,
        effective_to=end,
    )


def _previous_change(s: Session, a: Amendment, before: date) -> date:
    """Start of the version that ended at `before`: the latest earlier approved change to the
    same paragraph, else the document's issue date."""
    earlier = s.scalar(
        select(func.max(Amendment.effective_from)).where(
            Amendment.target_document_id == a.target_document_id,
            Amendment.target_para_no == a.target_para_no,
            Amendment.status == ReviewStatus.APPROVED.value,
            Amendment.effective_from < before,
        )
    )
    if earlier:
        return earlier
    issued = s.scalar(select(Document.issued_on).where(Document.id == a.target_document_id))
    return issued or date(1900, 1, 1)


def _apply_footnote(s: Session, a: Amendment, target: Paragraph) -> Applied:
    when = a.effective_from
    if a.old_text and when:
        start = _previous_change(s, a, when)
        exists = s.scalar(
            select(Paragraph.id).where(
                Paragraph.document_id == target.document_id,
                Paragraph.para_no == target.para_no,
                Paragraph.effective_from == start,
            )
        )
        if start < when and exists is None:
            old = _copy(target, a.old_text, start, when)
            old.superseded_by_id = target.id
            s.add(old)
            s.flush()
            return Applied(a.id, f"earlier version rebuilt ({start} to {when})", old.id)
    return Applied(a.id, "link only (earlier wording unknown: history gap)", target.id)


def _apply_circular(s: Session, a: Amendment, current: Paragraph | None) -> Applied:
    when = a.effective_from
    if when is None:
        raise ReviewError("set effective_from before approving")
    if a.action == "insert":
        if current is not None:
            raise ReviewError(f"paragraph {a.target_para_no} already exists: use 'substitute'")
        if not a.new_text:
            raise ReviewError("an insert needs new_text: edit it in first")
        siblings = s.scalar(
            select(func.max(Paragraph.position)).where(
                Paragraph.document_id == a.target_document_id
            )
        )
        new = Paragraph(
            document_id=a.target_document_id,
            para_no=a.target_para_no,
            text=a.new_text,
            position=(siblings or 0) + 1,
            effective_from=when,
        )
        s.add(new)
        s.flush()
        return Applied(a.id, "paragraph inserted", new.id)

    if current is None:
        raise ReviewError(f"no current paragraph {a.target_para_no} in the target document")
    if when <= current.effective_from:
        return Applied(
            a.id, "link only (current text already dated on/after this change)", current.id
        )
    if a.action in ("amend", "substitute") and not a.new_text:
        raise ReviewError("an amend/substitute needs new_text: edit it in first")
    text = DELETED_TEXT if a.action == "delete" else a.new_text or ""
    current.effective_to = when
    s.flush()
    new = _copy(current, text, when, None)
    s.add(new)
    s.flush()
    current.superseded_by_id = new.id
    return Applied(a.id, f"new version from {when}", new.id)


def approve(
    factory: sessionmaker[Session],
    amendment_id: int,
    reviewer_id: UUID | None = None,
    note: str | None = None,
) -> Applied:
    with factory.begin() as s:
        a = s.get_one(Amendment, amendment_id)
        if a.status != ReviewStatus.PENDING_REVIEW.value:
            raise ReviewError(f"amendment {amendment_id} is already {a.status}")
        if a.target_document_id is None or not a.target_para_no:
            raise ReviewError("set the target document and paragraph before approving")
        if a.origin == AmendmentOrigin.FOOTNOTE.value:
            target = s.get(Paragraph, a.target_paragraph_id) if a.target_paragraph_id else None
            target = target or _current(s, a.target_document_id, a.target_para_no)
            if target is None:
                raise ReviewError(f"paragraph {a.target_para_no} not found")
            result = _apply_footnote(s, a, target)
        else:
            result = _apply_circular(s, a, _current(s, a.target_document_id, a.target_para_no))
        a.status = ReviewStatus.APPROVED.value
        a.resulting_paragraph_id = result.paragraph_id
        a.reviewed_by_id = reviewer_id
        a.reviewed_at = datetime.now(UTC)
        a.review_note = note or result.outcome
        return result


def history_gaps(s: Session, paragraph_ids: list[int], as_of: date) -> list[Paragraph]:
    """Paragraphs (current versions) that started after `as_of` because of an approved or
    pending amendment, with no earlier version stored: the wording in force on `as_of` is
    unknown to RegLens."""
    if not paragraph_ids:
        return []
    rows = s.scalars(
        select(Paragraph).where(Paragraph.id.in_(paragraph_ids), Paragraph.effective_from > as_of)
    )
    gaps = []
    for p in rows:
        earlier = s.scalar(
            select(func.count())
            .select_from(Paragraph)
            .where(
                Paragraph.document_id == p.document_id,
                Paragraph.para_no == p.para_no,
                Paragraph.effective_from <= as_of,
            )
        )
        changed = s.scalar(
            select(func.count())
            .select_from(Amendment)
            .where(
                Amendment.target_document_id == p.document_id,
                Amendment.target_para_no == p.para_no,
                Amendment.action.in_(["amend", "substitute"]),
                Amendment.status != ReviewStatus.REJECTED.value,
            )
        )
        if not earlier and changed:
            gaps.append(p)
    return gaps
