"""Following: GET /me/watches, POST /me/watches, DELETE /me/watches/{id}.

Personal: every query is filtered by the signed-in person, so nobody sees or changes
anyone else's list. Emails go out when a change is approved (core/watch.py).
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import Viewer, require_viewer
from reglens_core.db.models import Amendment, Document, Paragraph, Watch
from reglens_core.db.vocab import ReviewStatus
from reglens_core.watch import covers

router = APIRouter()
MAX_WATCHES = 500


class WatchIn(BaseModel):
    document_id: int
    para_no: str = Field(default="", max_length=64)  # "" follows the whole document


class WatchOut(BaseModel):
    id: int
    document_id: int
    document_title: str
    ref_no: str | None
    para_no: str
    paragraph_id: int | None  # the version in force today, for links
    text: str | None
    last_changed: date | None  # latest approved change it covers
    withdrawn_on: date | None


def _out(s: Session, w: Watch) -> WatchOut:
    doc = s.get_one(Document, w.document_id)
    para = None
    if w.para_no:
        para = s.scalars(
            select(Paragraph).where(
                Paragraph.document_id == w.document_id,
                Paragraph.para_no == w.para_no,
                Paragraph.effective_to.is_(None),
            )
        ).first()
    changes = s.execute(
        select(Amendment.target_para_no, Amendment.effective_from).where(
            Amendment.target_document_id == w.document_id,
            Amendment.status == ReviewStatus.APPROVED.value,
        )
    ).all()
    dates = [d for p, d in changes if d and p and covers(w.para_no, p)]
    return WatchOut(
        id=w.id,
        document_id=doc.id,
        document_title=doc.title,
        ref_no=doc.ref_no,
        para_no=w.para_no,
        paragraph_id=para.id if para else None,
        text=para.text if para else None,
        last_changed=max(dates) if dates else None,
        withdrawn_on=doc.withdrawn_on,
    )


def build(get_factory) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806
    ViewerDep = Annotated[Viewer, Depends(require_viewer)]  # noqa: N806

    @router.get("/me/watches", response_model=list[WatchOut])
    def watches(viewer: ViewerDep, factory: Factory, document_id: int | None = None) -> Any:
        with factory() as s:
            q = select(Watch).where(Watch.user_id == viewer.user_id)
            if document_id is not None:
                q = q.where(Watch.document_id == document_id)
            rows = s.scalars(q.order_by(Watch.document_id, Watch.para_no)).all()
            return [_out(s, w) for w in rows]

    @router.post("/me/watches", response_model=WatchOut)
    def follow(body: WatchIn, viewer: ViewerDep, factory: Factory) -> Any:
        para_no = body.para_no.strip()
        with factory.begin() as s:
            if s.get(Document, body.document_id) is None:
                raise HTTPException(404, "no such document")
            if para_no and not s.scalar(
                select(Paragraph.id).where(
                    Paragraph.document_id == body.document_id, Paragraph.para_no == para_no
                )
            ):
                raise HTTPException(404, f"no paragraph {para_no} in this document")
            count = s.scalar(select(func.count()).where(Watch.user_id == viewer.user_id)) or 0
            if count >= MAX_WATCHES:
                raise HTTPException(422, f"You can follow up to {MAX_WATCHES} paragraphs.")
            s.execute(
                insert(Watch)
                .values(user_id=viewer.user_id, document_id=body.document_id, para_no=para_no)
                .on_conflict_do_nothing()
            )
            w = s.scalars(
                select(Watch).where(
                    Watch.user_id == viewer.user_id,
                    Watch.document_id == body.document_id,
                    Watch.para_no == para_no,
                )
            ).one()
            return _out(s, w)

    @router.delete("/me/watches/{watch_id}")
    def unfollow(watch_id: int, viewer: ViewerDep, factory: Factory) -> dict[str, str]:
        with factory.begin() as s:
            s.execute(delete(Watch).where(Watch.id == watch_id, Watch.user_id == viewer.user_id))
        return {"status": "unfollowed"}

    return router
