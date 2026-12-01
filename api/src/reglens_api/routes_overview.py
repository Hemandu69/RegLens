"""GET /me/overview: "what changed for me", the signed-in home page.

One call for one screen: this week's reviewed RBI changes for the team's business, recent
approved changes to what the person follows, the team's items due soon, and how much of
the tracker is open. Organisation data is read through org_session (row-level security).
"""

from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import Viewer, membership_role, require_viewer
from reglens_core import digest
from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import (
    Amendment,
    Document,
    Obligation,
    Organisation,
    OrgObligation,
    Paragraph,
    Watch,
)
from reglens_core.db.session import org_session
from reglens_core.db.vocab import ReviewStatus, TrackerStatus
from reglens_core.obligations import applies_clause
from reglens_core.recurrence import detect
from reglens_core.watch import covers

router = APIRouter()
DUE_WITHIN_DAYS = 30
FOLLOWED_WITHIN_DAYS = 30
OPEN = (TrackerStatus.TODO.value, TrackerStatus.IN_PROGRESS.value)


def _followed_changes(s: Session, viewer: Viewer, today: date) -> list[dict[str, Any]]:
    watches = s.execute(
        select(Watch.document_id, Watch.para_no).where(Watch.user_id == viewer.user_id)
    ).all()
    if not watches:
        return []
    by_doc: dict[int, list[str]] = {}
    for doc_id, para in watches:
        by_doc.setdefault(doc_id, []).append(para)
    since = datetime.now(UTC) - timedelta(days=FOLLOWED_WITHIN_DAYS)
    rows = s.execute(
        select(Amendment, Document.title)
        .join(Document, Document.id == Amendment.target_document_id)
        .where(
            Amendment.status == ReviewStatus.APPROVED.value,
            Amendment.reviewed_at >= since,
            Amendment.target_document_id.in_(list(by_doc)),
        )
        .order_by(Amendment.reviewed_at.desc())
        .limit(50)
    ).all()
    out = []
    for a, title in rows:
        if a.target_para_no and any(
            covers(w, a.target_para_no) for w in by_doc[a.target_document_id]
        ):
            out.append(
                {
                    "document_id": a.target_document_id,
                    "document_title": title,
                    "para_no": a.target_para_no,
                    "paragraph_id": a.resulting_paragraph_id or a.target_paragraph_id,
                    "action": a.action,
                    "effective_from": a.effective_from,
                    "approved_at": a.reviewed_at,
                }
            )
    return out[:10]


def build(get_factory) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806

    @router.get("/me/overview")
    def overview(
        viewer: Annotated[Viewer, Depends(require_viewer)], factory: Factory
    ) -> dict[str, Any]:
        today = datetime.now(digest.IST).date()
        with factory() as s:
            followed = _followed_changes(s, viewer, today)
            following = s.scalar(select(Watch.id).where(Watch.user_id == viewer.user_id).limit(1))
            if viewer.org_id is None:
                return {"org": None, "followed_changes": followed, "following": bool(following)}
            membership_role(s, viewer, viewer.org_id)
            org = s.get_one(Organisation, viewer.org_id)
            types = list(org.business_types)
            week_start = digest.last_full_week(today) + timedelta(days=7)
            week = digest.build(s, week_start, types)

        with org_session(factory, viewer.org_id) as s:
            mine = {
                r.obligation_id: r
                for r in s.execute(
                    select(
                        OrgObligation.obligation_id,
                        OrgObligation.status,
                        OrgObligation.due_date,
                        OrgObligation.owner_user_id,
                    )
                ).all()
            }

        with factory() as s:
            approved = s.execute(
                select(
                    Obligation,
                    Paragraph.para_no,
                    Paragraph.effective_to,
                    Document.id,
                    Document.title,
                )
                .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
                .join(Document, Document.id == Paragraph.document_id)
                .where(
                    Obligation.status == ReviewStatus.APPROVED.value,
                    applies_clause(types),
                    document_in_force(),
                )
            ).all()

        counts = {"todo": 0, "in_progress": 0, "done": 0, "not_applicable": 0, "changed": 0}
        due: list[dict[str, Any]] = []
        horizon = today + timedelta(days=DUE_WITHIN_DAYS)
        for ob, para_no, effective_to, doc_id, title in approved:
            t = mine.get(ob.id)
            status = t.status if t else TrackerStatus.TODO.value
            counts[status] += 1
            if status in OPEN and effective_to is not None:
                counts["changed"] += 1  # its paragraph was amended after review
            if t and t.due_date and status in OPEN and t.due_date <= horizon:
                rec = detect(ob.action, ob.deadline_text)
                due.append(
                    {
                        "obligation_id": ob.id,
                        "document_id": doc_id,
                        "document_title": title,
                        "para_no": para_no,
                        "actor": ob.actor,
                        "action": ob.action,
                        "due_date": t.due_date,
                        "overdue": t.due_date < today,
                        "mine": t.owner_user_id == viewer.user_id,
                        "recurrence": rec.label if rec else None,
                    }
                )
        due.sort(key=lambda d: d["due_date"])
        return {
            "org": {"name": org.name, "business_types": types},
            "today": today,
            "week": {
                "start": week.week_start,
                "summary": week.summary(),
                "documents": [asdict(d) for d in week.documents[:3]],
                "changes": [asdict(c) for c in week.changes[:5]],
                "obligations": len(week.obligations),
                "empty": week.empty,
            },
            "followed_changes": followed,
            "following": bool(following),
            "due": due[:8],
            "due_total": len(due),
            "counts": counts,
            "total": len(approved),
        }

    return router
