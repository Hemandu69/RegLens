"""The weekly digest without an account: POST /digest/subscribe, /digest/confirm,
/digest/unsubscribe.

Double opt-in: subscribing only sends a confirmation link, and nothing else is sent until
it's clicked, so nobody can sign a stranger up for mail. A given address gets at most one
confirmation email a day, and the reply never says whether an address was already
subscribed. Unsubscribing deletes the row. Signed requests only (the web app calls these).
"""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import require_signed
from reglens_api.notify import deliver, site
from reglens_core import emails
from reglens_core.db.models import DigestSubscriber
from reglens_core.db.vocab import BusinessType

router = APIRouter()
RESEND_AFTER = timedelta(hours=24)
DONE = {"status": "check_your_inbox"}


class SubscribeIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    business_types: list[BusinessType] = Field(default_factory=list, max_length=4)
    website: str | None = Field(default=None, max_length=200)  # honeypot


class TokenIn(BaseModel):
    token: str = Field(min_length=16, max_length=64)


def build(get_factory) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806

    @router.post("/digest/subscribe", status_code=202, dependencies=[Depends(require_signed)])
    def subscribe(body: SubscribeIn, factory: Factory, tasks: BackgroundTasks) -> dict[str, str]:
        if body.website:
            return DONE  # a bot filled the hidden field
        email = body.email.strip().lower()
        types = sorted({t.value for t in body.business_types})
        now = datetime.now(UTC)
        with factory.begin() as s:
            sub = s.scalar(select(DigestSubscriber).where(DigestSubscriber.email == email))
            if sub is None:
                sub = DigestSubscriber(email=email, token=secrets.token_urlsafe(24))
                s.add(sub)
            if sub.confirmed_at is not None:
                sub.business_types = types  # already confirmed: just update what they follow
                return DONE
            if sub.confirm_sent_at and now - sub.confirm_sent_at < RESEND_AFTER:
                return DONE
            sub.business_types = types
            sub.confirm_sent_at = now
            token = sub.token
        link = f"{site()}/digest/subscribe?confirm={token}"
        tasks.add_task(deliver, emails.digest_confirm(email, types, link, site()))
        return DONE

    @router.post("/digest/confirm", dependencies=[Depends(require_signed)])
    def confirm(body: TokenIn, factory: Factory) -> dict[str, object]:
        with factory.begin() as s:
            sub = s.scalar(select(DigestSubscriber).where(DigestSubscriber.token == body.token))
            if sub is None:
                raise HTTPException(
                    404, "This link has expired or was already used to unsubscribe."
                )
            if sub.confirmed_at is None:
                sub.confirmed_at = datetime.now(UTC)
            return {"email": sub.email, "business_types": sub.business_types}

    @router.post("/digest/unsubscribe", dependencies=[Depends(require_signed)])
    def unsubscribe(body: TokenIn, factory: Factory) -> dict[str, str]:
        with factory.begin() as s:
            s.execute(delete(DigestSubscriber).where(DigestSubscriber.token == body.token))
        return {"status": "unsubscribed"}

    return router
