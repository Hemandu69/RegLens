"""The tracker as a calendar: GET /orgs/{id}/calendar-link and GET /calendar/{token}.

Calendar apps (Google, Outlook, Apple) fetch a URL on their own and can't sign in, so the
link carries a token: HMAC-signed organisation and person. Each fetch re-checks that the
person still belongs to the organisation, so leaving it ends the feed. Events are the
team's own due dates for obligations not yet done, repeating when the duty recurs
("at least once in every six months"). Notes are never included.
"""

import base64
import hashlib
import hmac
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import Viewer, _secret, membership_role, require_signed, require_viewer
from reglens_api.notify import site
from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import (
    Document,
    Obligation,
    Organisation,
    OrgMembership,
    OrgObligation,
    Paragraph,
)
from reglens_core.db.session import org_session
from reglens_core.db.vocab import ReviewStatus, TrackerStatus
from reglens_core.obligations import applies_clause
from reglens_core.recurrence import detect

router = APIRouter()


def _mac(body: str) -> str:
    secret = _secret() or b"reglens-dev-only"
    return hmac.new(secret, f"calendar:{body}".encode(), hashlib.sha256).hexdigest()[:32]


def calendar_token(org_id: UUID, user_id: UUID) -> str:
    body = base64.urlsafe_b64encode(f"{org_id}:{user_id}".encode()).decode().rstrip("=")
    return f"{body}.{_mac(body)}"


def read_token(token: str) -> tuple[UUID, UUID]:
    body, _, mac = token.partition(".")
    if not body or not hmac.compare_digest(mac, _mac(body)):
        raise HTTPException(404, "no such calendar")
    try:
        org, user = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode().split(":")
        return UUID(org), UUID(user)
    except ValueError as exc:
        raise HTTPException(404, "no such calendar") from exc


def _escape(text: str) -> str:
    """RFC 5545 TEXT: backslash, semicolon, comma and newlines escaped."""
    return (
        text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )  # fmt: skip


def _fold(line: str) -> str:
    """Lines longer than 75 octets continue on the next line after a space (RFC 5545)."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode()
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode())
            cur = b""
        cur += b
    out.append(cur.decode())
    return "\r\n ".join(out)


def build_ics(name: str, events: list[dict[str, object]]) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//RegLens//Obligations//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(name)}",
        "X-PUBLISHED-TTL:PT6H",
    ]
    for e in events:
        due: date = e["due"]  # type: ignore[assignment]
        lines += [
            "BEGIN:VEVENT",
            f"UID:{e['uid']}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{due:%Y%m%d}",
            f"DTEND;VALUE=DATE:{due + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escape(str(e['summary']))}",
            f"DESCRIPTION:{_escape(str(e['description']))}",
            f"URL:{e['url']}",
            *([f"RRULE:{e['rrule']}"] if e.get("rrule") else []),
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def build(get_factory) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806

    @router.get("/orgs/{org_id}/calendar-link")
    def calendar_link(
        org_id: UUID, viewer: Annotated[Viewer, Depends(require_viewer)], factory: Factory
    ) -> dict[str, str]:
        with factory() as s:
            membership_role(s, viewer, org_id)
        return {"token": calendar_token(org_id, viewer.user_id)}

    @router.get("/calendar/{token}", dependencies=[Depends(require_signed)])
    def calendar(token: str, factory: Factory) -> Response:
        org_id, user_id = read_token(token)
        with factory() as s:
            if s.get(OrgMembership, (org_id, user_id)) is None:
                raise HTTPException(404, "no such calendar")  # left the organisation
            org = s.get_one(Organisation, org_id)
            name, types = org.name, list(org.business_types)
        with org_session(factory, org_id) as s:
            tracked = {
                r.obligation_id: r
                for r in s.execute(
                    select(
                        OrgObligation.obligation_id, OrgObligation.status, OrgObligation.due_date
                    ).where(OrgObligation.due_date.is_not(None))
                ).all()
                if r.status in (TrackerStatus.TODO.value, TrackerStatus.IN_PROGRESS.value)
            }
        events: list[dict[str, object]] = []
        if tracked:
            with factory() as s:
                rows = s.execute(
                    select(Obligation, Paragraph.para_no, Paragraph.id, Document.title, Document.id)
                    .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
                    .join(Document, Document.id == Paragraph.document_id)
                    .where(
                        Obligation.id.in_(list(tracked)),
                        Obligation.status == ReviewStatus.APPROVED.value,
                        applies_clause(types),
                        document_in_force(),
                    )
                ).all()
            for ob, para_no, para_id, title, doc_id in rows:
                rec = detect(ob.action, ob.deadline_text)
                short = title.split(" (Updated")[0]
                events.append(
                    {
                        "uid": f"{org_id}-{ob.id}@reglens",
                        "due": tracked[ob.id].due_date,
                        "summary": f"¶{para_no}: {ob.actor} {ob.action}"[:180],
                        "description": "\n".join(
                            [
                                f"{ob.actor} {ob.action}",
                                f"{short}, paragraph {para_no}",
                                *(
                                    [f"RBI's deadline: {ob.deadline_text}"]
                                    if ob.deadline_text
                                    else []
                                ),
                                *([f"Repeats {rec.label} (as the paragraph says)"] if rec else []),
                                "From your team's RegLens tracker. Not legal advice.",
                            ]
                        ),
                        "url": f"{site()}/documents/{doc_id}?para={para_id}",
                        "rrule": rec.rrule if rec else None,
                    }
                )
        return Response(
            build_ics(f"RegLens: {name}", events),
            media_type="text/calendar; charset=utf-8",
            headers={"Cache-Control": "private, max-age=900"},
        )

    return router
