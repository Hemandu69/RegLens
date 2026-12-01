"""The obligations tracker: approved obligations that apply to an organisation, and the
organisation's own owner / status / notes for each.

- GET /orgs/{id}/obligations              the tracker, filtered to the organisation's business
                                          types (an organisation that set none sees all)
- PUT /orgs/{id}/obligations/{obligation} set status, owner or notes

Tracker rows live in org_obligations under row-level security: they are read and written
through org_session, so one organisation can never see another's notes. Notes are never
sent to an LLM (hard rule 7). An obligation whose paragraph has since been amended is
flagged `paragraph_changed` with a link to the current wording, never silently re-pointed.
"""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased, sessionmaker

from reglens_api.auth import Viewer, membership_role, require_viewer
from reglens_core import crypto
from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import (
    Document,
    Obligation,
    Organisation,
    OrgMembership,
    OrgObligation,
    Paragraph,
    User,
)
from reglens_core.db.session import org_session
from reglens_core.db.vocab import TrackerStatus
from reglens_core.obligations import applies_clause
from reglens_core.recurrence import detect

router = APIRouter()


class TrackerItem(BaseModel):
    obligation_id: int
    document_id: int
    document_title: str
    ref_no: str | None
    para_no: str
    paragraph_id: int
    chapter: str | None
    actor: str
    action: str
    deadline_text: str | None
    deadline_date: date | None
    applies_to: list[str]
    paragraph_changed: bool
    current_paragraph_id: int | None
    status: str
    owner_user_id: UUID | None
    owner_name: str | None
    notes: str | None
    due_date: date | None = None  # the team's own date
    recurrence: str | None = None  # "every 6 months", when the duty repeats
    updated_at: datetime | None


class TrackerOut(BaseModel):
    org_id: UUID
    business_types: list[str]
    counts: dict[str, int]
    items: list[TrackerItem]


class TrackerUpdate(BaseModel):
    status: TrackerStatus | None = None
    owner_user_id: UUID | None = None  # send null explicitly to clear the owner
    notes: str | None = Field(default=None, max_length=4000)
    due_date: date | None = None  # send null explicitly to clear it


def build(get_factory) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806
    ViewerDep = Annotated[Viewer, Depends(require_viewer)]  # noqa: N806

    def _org(s: Session, viewer: Viewer, org_id: UUID) -> Organisation:
        membership_role(s, viewer, org_id)
        return s.get_one(Organisation, org_id)

    @router.get("/orgs/{org_id}/obligations", response_model=TrackerOut)
    def tracker(org_id: UUID, viewer: ViewerDep, factory: Factory) -> TrackerOut:
        current = aliased(Paragraph)
        with factory() as s:
            org = _org(s, viewer, org_id)
            types = list(org.business_types)
            rows = s.execute(
                select(Obligation, Paragraph, Document.title, Document.ref_no, current.id)
                .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
                .join(Document, Document.id == Paragraph.document_id)
                .outerjoin(
                    current,
                    and_(
                        current.document_id == Paragraph.document_id,
                        current.para_no == Paragraph.para_no,
                        current.effective_to.is_(None),
                    ),
                )
                .where(applies_clause(types), document_in_force())
                .order_by(Document.issued_on.desc().nulls_last(), Paragraph.position)
            ).all()
            names = dict(
                s.execute(
                    select(User.id, func.coalesce(User.name, User.email))
                    .join(OrgMembership, OrgMembership.user_id == User.id)
                    .where(OrgMembership.org_id == org_id)
                ).all()
            )
        with org_session(factory, org_id) as s:
            # Plain rows: org_session commits on exit, which would expire ORM objects.
            mine = {
                t.obligation_id: t
                for t in s.execute(
                    select(
                        OrgObligation.obligation_id,
                        OrgObligation.status,
                        OrgObligation.owner_user_id,
                        OrgObligation.notes,
                        OrgObligation.due_date,
                        OrgObligation.updated_at,
                    )
                ).all()
            }

        items, counts = [], {t.value: 0 for t in TrackerStatus}
        for ob, para, title, ref_no, current_id in rows:
            t = mine.get(ob.id)
            status = t.status if t else TrackerStatus.TODO.value
            counts[status] += 1
            changed = para.effective_to is not None
            items.append(
                TrackerItem(
                    obligation_id=ob.id,
                    document_id=para.document_id,
                    document_title=title,
                    ref_no=ref_no,
                    para_no=para.para_no,
                    paragraph_id=para.id,
                    chapter=(para.heading_path or "").split(" > ")[0] or None,
                    actor=ob.actor,
                    action=ob.action,
                    deadline_text=ob.deadline_text,
                    deadline_date=ob.deadline_date,
                    applies_to=ob.applies_to,
                    paragraph_changed=changed,
                    current_paragraph_id=current_id if changed else para.id,
                    status=status,
                    owner_user_id=t.owner_user_id if t else None,
                    owner_name=names.get(t.owner_user_id) if t and t.owner_user_id else None,
                    notes=crypto.unseal(t.notes) if t else None,
                    due_date=t.due_date if t else None,
                    recurrence=(
                        rec.label if (rec := detect(ob.action, ob.deadline_text)) else None
                    ),
                    updated_at=t.updated_at if t else None,
                )
            )
        return TrackerOut(org_id=org_id, business_types=types, counts=counts, items=items)

    @router.put("/orgs/{org_id}/obligations/{obligation_id}", response_model=TrackerItem)
    def update(
        org_id: UUID,
        obligation_id: int,
        body: TrackerUpdate,
        viewer: ViewerDep,
        factory: Factory,
    ) -> TrackerItem:
        sent = body.model_fields_set
        if not sent:
            raise HTTPException(422, "send status, owner_user_id, notes or due_date")
        with factory() as s:
            org = _org(s, viewer, org_id)
            visible = s.scalar(
                select(Obligation.id).where(
                    Obligation.id == obligation_id, applies_clause(list(org.business_types))
                )
            )
            if visible is None:
                raise HTTPException(404, "no such obligation in this organisation's tracker")
            owner = body.owner_user_id if "owner_user_id" in sent else None
            if owner is not None and s.get(OrgMembership, (org_id, owner)) is None:
                raise HTTPException(422, "the owner must be a member of the organisation")
        if "status" in sent and body.status is None:
            raise HTTPException(422, "status can't be empty")

        values: dict[str, object] = {"updated_by_id": viewer.user_id}
        if "status" in sent:
            values["status"] = body.status.value  # type: ignore[union-attr]
        if "owner_user_id" in sent:
            values["owner_user_id"] = body.owner_user_id
        if "due_date" in sent:
            values["due_date"] = body.due_date
        if "notes" in sent:
            values["notes"] = crypto.seal((body.notes or "").strip() or None)  # encrypted at rest
        with org_session(factory, org_id) as s:
            stmt = insert(OrgObligation).values(
                org_id=org_id, obligation_id=obligation_id, **values
            )
            s.execute(
                stmt.on_conflict_do_update(
                    index_elements=["org_id", "obligation_id"],
                    set_={**values, "updated_at": func.now()},
                )
            )
        return next(
            i for i in tracker(org_id, viewer, factory).items if i.obligation_id == obligation_id
        )

    return router
