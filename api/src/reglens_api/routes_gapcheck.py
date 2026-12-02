"""POST /gap-check and POST /gap-check/warm: compare a pasted policy with RBI requirements.

The policy text is never stored, logged or sent to an LLM (see reglens_core.gapcheck).
Embedding a topic's requirements takes ~20 s the first time after a restart, so the page
asks for /warm as soon as a topic is chosen; checks after that take well under a second.
Rate-limited like /ask, with its own bucket.
"""

import threading
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import rate_key, require_signed
from reglens_api.ratelimit import ask_limiter
from reglens_core import gapcheck
from reglens_core.db.vocab import BusinessType, Topic
from reglens_core.retrieval.models import Embedder

router = APIRouter()
PER_HOUR_ANONYMOUS = 10
PER_HOUR_SIGNED_IN = 40
_warming = threading.Lock()  # one warm-up at a time: it is CPU-heavy on a small server


class GapIn(BaseModel):
    text: str = Field(min_length=200, max_length=gapcheck.MAX_POLICY_CHARS)
    topic: Topic
    business_type: BusinessType | None = None
    as_of: date | None = None


class WarmIn(BaseModel):
    topic: Topic
    business_type: BusinessType | None = None


def build(get_factory, get_embedder) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806
    EmbedderDep = Annotated[Embedder, Depends(get_embedder)]  # noqa: N806

    @router.post("/gap-check", dependencies=[Depends(require_signed)])
    def gap_check(
        body: GapIn,
        factory: Factory,
        embedder: EmbedderDep,
        who: Annotated[tuple[str, bool], Depends(rate_key)],
    ) -> dict[str, Any]:
        key, signed_in = who
        if not ask_limiter.allow(
            f"gap:{key}", PER_HOUR_SIGNED_IN if signed_in else PER_HOUR_ANONYMOUS
        ):
            raise HTTPException(429, "That's a lot of checks in an hour. Try again later.")
        when = body.as_of or date.today()
        if when > date.today():
            raise HTTPException(422, "as_of can't be in the future")
        btype = body.business_type.value if body.business_type else None
        with factory() as s:
            report = gapcheck.check(s, embedder, body.text, body.topic.value, btype, when)
        order = {"missing": 0, "partly": 1, "covered": 2}
        findings = sorted(report.findings, key=lambda f: order[f.status])
        return {
            "as_of": when,
            "topic": body.topic.value,
            "business_type": btype,
            "passages": report.passages,
            "total": len(findings),
            "counts": {k: report.count(k) for k in ("covered", "partly", "missing")},
            "thresholds": {"covered": gapcheck.COVERED, "partly": gapcheck.PARTLY},
            "items": [
                {
                    "status": f.status,
                    "score": f.score,
                    "passage": f.passage,
                    "paragraph_id": f.requirement.paragraph_id,
                    "document_id": f.requirement.document_id,
                    "document_title": f.requirement.document_title,
                    "ref_no": f.requirement.ref_no,
                    "para_no": f.requirement.para_no,
                    "chapter": f.requirement.chapter,
                    "text": f.requirement.text,
                }
                for f in findings
            ],
        }

    @router.post("/gap-check/warm", status_code=202, dependencies=[Depends(require_signed)])
    def warm(body: WarmIn, factory: Factory, embedder: EmbedderDep) -> dict[str, str]:
        """Embed a topic's requirements in the background, so the check itself is quick."""

        if not _warming.acquire(blocking=False):
            return {"status": "busy"}

        def run() -> None:
            try:
                btype = body.business_type.value if body.business_type else None
                with factory() as s:
                    reqs = gapcheck.requirements(s, body.topic.value, btype, date.today())
                gapcheck.warm(embedder, reqs)
            finally:
                _warming.release()

        threading.Thread(target=run, daemon=True).start()
        return {"status": "warming"}

    return router
