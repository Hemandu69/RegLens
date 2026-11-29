"""GET /digest: the weekly change digest as data, for the public /digest page.

Regulations are public, so the digest is too. It never includes anything an organisation
wrote (tracker notes, questions).
"""

from dataclasses import asdict
from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from reglens_core import digest
from reglens_core.db.vocab import BusinessType

router = APIRouter()


def build(get_session) -> APIRouter:  # type: ignore[no-untyped-def]
    @router.get("/digest")
    def weekly(
        session: Annotated[Session, Depends(get_session)],
        week: date | None = None,
        business_type: Annotated[list[BusinessType] | None, Query()] = None,
    ) -> dict[str, Any]:
        latest = digest.last_full_week() + timedelta(days=7)  # the week in progress
        start = week or latest
        start = start - timedelta(days=start.weekday())  # any day picks its week
        if start > latest:
            raise HTTPException(422, "that week hasn't started yet")
        d = digest.build(session, start, [b.value for b in business_type or []])
        return {
            **asdict(d),
            "summary": d.summary(),
            "audience": digest.audience(d.business_types),
            "history_note": digest.history_note(d)
            if d.older_changes or d.older_documents
            else None,
            "previous_week": (start - timedelta(days=7)).isoformat(),
            "next_week": (start + timedelta(days=7)).isoformat() if start < latest else None,
            "latest_week": latest.isoformat(),
            "in_progress": start == latest,
            "disclaimer": digest.DISCLAIMER,
        }

    return router
