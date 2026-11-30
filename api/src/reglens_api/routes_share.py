"""Share links for answers: POST /answers/{id}/share, GET /shared/{token}.

Only the person who asked can share: /ask returns a `share_key` (an HMAC of the answer id
under INTERNAL_API_SECRET) and sharing needs it. Answer ids are sequential, so without the
key anyone could publish other people's anonymous questions.

The public snapshot is rebuilt here from the stored answer and its paragraphs, never taken
from the browser, so a shared page can only show what RegLens actually said and cited. It
holds the question, the answer, the cited paragraphs and the date: no organisation, user or
tracker data. Only cited answers can be shared ("not covered" has nothing to show).
"""

import hashlib
import hmac
import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import _secret, require_signed
from reglens_core.answering.prompt import label
from reglens_core.db.models import Answer, Document, Paragraph, Question, SharedAnswer

router = APIRouter()


def share_key(answer_id: int) -> str:
    secret = _secret() or b"reglens-dev-only"  # production always has INTERNAL_API_SECRET
    mac = hmac.new(secret, f"share:{answer_id}".encode(), hashlib.sha256).hexdigest()
    return mac[:32]


class ShareIn(BaseModel):
    key: str = Field(min_length=16, max_length=64)


def snapshot(s: Session, answer: Answer, question: Question) -> dict[str, Any]:
    body = answer.answer or {}
    cited: list[int] = []
    for claim in body.get("claims", []):
        for pid in claim.get("paragraph_ids", []):
            if pid not in cited:
                cited.append(pid)
    rows = {
        p.id: (p, d)
        for p, d in s.execute(
            select(Paragraph, Document)
            .join(Document, Document.id == Paragraph.document_id)
            .where(Paragraph.id.in_(cited))
        ).all()
    }
    labels = {pid: label(i) for i, pid in enumerate(cited)}
    return {
        "question": question.query,
        "as_of": question.as_of.isoformat(),
        "business_type": question.business_type,
        "claims": [
            {"text": c["text"], "sources": [labels[p] for p in c.get("paragraph_ids", [])]}
            for c in body.get("claims", [])
        ],
        "missing": body.get("missing") or "",
        "sources": [
            {
                "label": labels[pid],
                "paragraph_id": pid,
                "document_id": d.id,
                "para_no": p.para_no,
                "heading_path": p.heading_path,
                "text": p.text,
                "document_title": d.title,
                "document_url": d.url,
                "ref_no": d.ref_no,
                "effective_from": p.effective_from.isoformat(),
                "effective_to": (
                    (p.effective_to or d.withdrawn_on).isoformat()
                    if (p.effective_to or d.withdrawn_on)
                    else None
                ),
            }
            for pid in cited
            if pid in rows
            for p, d in [rows[pid]]
        ],
        "answered_at": answer.created_at.isoformat(),
    }


def build(get_factory) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806

    @router.post("/answers/{answer_id}/share", dependencies=[Depends(require_signed)])
    def share(answer_id: int, body: ShareIn, factory: Factory) -> dict[str, str]:
        if not hmac.compare_digest(body.key, share_key(answer_id)):
            raise HTTPException(404, "no such answer")
        with factory.begin() as s:
            existing = s.scalar(
                select(SharedAnswer.token).where(SharedAnswer.answer_id == answer_id)
            )
            if existing:
                return {"token": existing}
            answer = s.get(Answer, answer_id)
            if answer is None:
                raise HTTPException(404, "no such answer")
            if answer.abstained or not (answer.answer or {}).get("claims"):
                raise HTTPException(422, "Only answers with citations can be shared.")
            question = s.get_one(Question, answer.question_id)
            token = secrets.token_urlsafe(9)
            s.add(
                SharedAnswer(
                    token=token, answer_id=answer_id, snapshot=snapshot(s, answer, question)
                )
            )
            return {"token": token}

    @router.get("/shared/{token}", dependencies=[Depends(require_signed)])
    def shared(token: str, factory: Factory, count: bool = True) -> dict[str, Any]:
        with factory.begin() as s:
            row = s.get(SharedAnswer, token)
            if row is None:
                raise HTTPException(404, "This shared answer doesn't exist.")
            if count:
                s.execute(
                    update(SharedAnswer)
                    .where(SharedAnswer.token == token)
                    .values(views=SharedAnswer.views + 1)
                )
            return {**row.snapshot, "token": token, "created_at": row.created_at.isoformat()}

    return router
