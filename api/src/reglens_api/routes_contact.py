"""POST /contact: questions and feedback from the site, delivered to the owner (CONTACT_TO).

Guarding a public form that sends email:
- only the web app can call it (signed requests, REQUIRE_SIGNED_REQUESTS in production);
- `website` is a honeypot: people never see it, bots fill it in, and those posts are dropped
  quietly (a 200, so the bot learns nothing);
- three messages an hour per address;
- nothing is ever emailed to the address a visitor types (that would let anyone use RegLens
  to send mail to a stranger): the owner gets the message, with Reply-To set to the visitor.
Every message is stored first, so it isn't lost if the email fails or CONTACT_TO is unset.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import require_signed
from reglens_api.notify import deliver, site
from reglens_core import crypto, emails
from reglens_core.config import settings
from reglens_core.db.models import ContactMessage
from reglens_core.mailer import Message

router = APIRouter()
PER_HOUR = 3


class ContactIn(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    message: str = Field(min_length=10, max_length=4000)
    website: str | None = Field(default=None, max_length=200)  # honeypot


def build(get_factory) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806

    def send_and_mark(factory: sessionmaker[Session], message_id: int, msg: Message) -> None:
        if deliver(msg):
            with factory.begin() as s:
                s.execute(
                    update(ContactMessage)
                    .where(ContactMessage.id == message_id)
                    .values(emailed=True)
                )

    @router.post("/contact", status_code=202, dependencies=[Depends(require_signed)])
    def contact(body: ContactIn, factory: Factory, tasks: BackgroundTasks) -> dict[str, str]:
        if body.website:
            return {"status": "received"}  # a bot filled the hidden field
        email = body.email.strip().lower()
        name = (body.name or "").strip() or None
        with factory.begin() as s:
            recent = s.scalar(
                select(func.count(ContactMessage.id)).where(
                    func.lower(ContactMessage.email) == email,
                    ContactMessage.created_at >= datetime.now(UTC) - timedelta(hours=1),
                )
            )
            if (recent or 0) >= PER_HOUR:
                raise HTTPException(429, "Thanks, we've got your messages. Try again in an hour.")
            # The message is encrypted at rest; the address stays plain for the hourly limit.
            row = ContactMessage(name=name, email=email, message=crypto.seal(body.message.strip()))
            s.add(row)
            s.flush()
            message_id = row.id
        if settings.contact_to.strip():
            msg = emails.contact(
                settings.contact_to.strip(),
                name,
                email,
                body.message.strip(),
                site(),
                number=message_id,
            )
            tasks.add_task(send_and_mark, factory, message_id, msg)
        return {"status": "received"}

    return router
