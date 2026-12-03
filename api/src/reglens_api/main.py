import json
import logging
import queue
import re
import threading
from datetime import date
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from reglens_api import (
    routes_admin,
    routes_calendar,
    routes_contact,
    routes_digest,
    routes_documents,
    routes_gapcheck,
    routes_orgs,
    routes_overview,
    routes_review,
    routes_share,
    routes_slack,
    routes_stats,
    routes_subscribe,
    routes_tracker,
    routes_watch,
)
from reglens_api.auth import Viewer, membership_role, optional_viewer, rate_key, require_signed
from reglens_api.ratelimit import ask_limiter
from reglens_core.answering import LLMProvider, answer_question, make_provider
from reglens_core.answering.answer import AnswerResult
from reglens_core.answering.cache import DbAnswerCache
from reglens_core.answering.chain import DbUsageStore, FallbackChain
from reglens_core.answering.log import ensure_demo_org, log_answer
from reglens_core.answering.prompt import label
from reglens_core.config import settings
from reglens_core.db import make_engine
from reglens_core.db.vocab import BusinessType, Topic
from reglens_core.retrieval import (
    Embedder,
    Filters,
    Hit,
    Reranker,
    default_embedder,
    default_reranker,
    retrieve,
)

DISCLAIMER = "RegLens is a research assistant, not legal advice."


class RedactTokens(logging.Filter):
    """Calendar feed and share links carry their secret in the path: keep them out of the
    host's access log (anyone who can read the logs could otherwise use them)."""

    PATH = re.compile(r"^(/(?:calendar|shared)/)[^/?\s]+")

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (*args[:2], self.PATH.sub(r"\1[redacted]", args[2]), *args[3:])
        return True


logging.getLogger("uvicorn.access").addFilter(RedactTokens())

# The interactive docs map every endpoint: local development only (API_DOCS=true).
log = logging.getLogger("reglens.api")
_docs = settings.api_docs
app = FastAPI(
    title="RegLens API",
    version="0.1.0",
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)

# JSON only: nothing here should ever render as a page, be framed or be sniffed as HTML.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-site",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "Cache-Control": "no-store",
}
if not _docs:  # the docs pages load scripts from a CDN; the JSON API needs none
    SECURITY_HEADERS["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"


@app.middleware("http")
async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    return response


@lru_cache
def _factory() -> sessionmaker[Session]:
    return sessionmaker(bind=make_engine())


def get_session():  # type: ignore[no-untyped-def]
    # Regulations are public and shared, so search reads them with the owner role.
    # Organisation data (questions, tracker) will use org_session() with RLS.
    with _factory()() as s:
        yield s


@lru_cache
def get_embedder() -> Embedder:
    return default_embedder()


@lru_cache
def get_reranker() -> Reranker | None:
    return default_reranker()


@lru_cache
def get_provider() -> LLMProvider | None:
    # Free providers only; with LLM_CHAIN set this is a fallback chain whose daily request
    # counts live in Postgres.
    return make_provider(usage=DbUsageStore(_factory()))


def get_cache() -> DbAnswerCache | None:
    if settings.answer_cache_days <= 0:
        return None
    return DbAnswerCache(_factory(), settings.answer_cache_days)


def get_factory() -> sessionmaker[Session]:
    return _factory()


# Public data, but only through the web app: nobody scrapes the parsed corpus directly.
SIGNED = [Depends(require_signed)]
app.include_router(routes_documents.build(get_session), dependencies=SIGNED)
app.include_router(routes_digest.build(get_session), dependencies=SIGNED)
app.include_router(routes_stats.build(get_session), dependencies=SIGNED)
app.include_router(routes_admin.build(get_session))
app.include_router(routes_orgs.build(get_factory))
app.include_router(routes_tracker.build(get_factory))
app.include_router(routes_review.build(get_factory, get_embedder))
app.include_router(routes_contact.build(get_factory))
app.include_router(routes_share.build(get_factory))
app.include_router(routes_subscribe.build(get_factory))
app.include_router(routes_watch.build(get_factory))
app.include_router(routes_calendar.build(get_factory))
app.include_router(routes_overview.build(get_factory))
app.include_router(routes_gapcheck.build(get_factory, get_embedder))
app.include_router(
    routes_slack.build(get_factory, get_embedder, get_reranker, get_provider, get_cache)
)


class SearchHit(BaseModel):
    paragraph_id: int
    para_no: str
    heading_path: str | None
    text: str
    document_title: str
    document_url: str
    ref_no: str | None
    effective_from: date
    effective_to: date | None
    has_newer_version: bool
    applies_to_confirmed: bool
    scores: dict[str, float | int | None]


class SearchResponse(BaseModel):
    query: str
    as_of: date
    mode: str
    hits: list[SearchHit]
    timings_ms: dict[str, float]
    models: dict[str, str | None]
    disclaimer: str = DISCLAIMER


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/llm", dependencies=[Depends(require_signed)])
def health_llm(
    provider: Annotated[LLMProvider | None, Depends(get_provider)],
) -> dict[str, object]:
    """Which free LLM providers can answer right now (no keys or secrets)."""
    if provider is None:
        return {"configured": False, "entries": []}
    if isinstance(provider, FallbackChain):
        return {"configured": True, "chain": True, "entries": provider.status()}
    return {
        "configured": True,
        "chain": False,
        "entries": [{"entry": f"{provider.name}:{provider.model}", "available": True}],
    }


@app.get("/meta")
def meta() -> dict[str, str]:
    return {"name": "RegLens", "disclaimer": DISCLAIMER}


@app.get("/search", response_model=SearchResponse, dependencies=[Depends(require_signed)])
def search(
    q: Annotated[str, Query(min_length=3, max_length=500)],
    session: Annotated[Session, Depends(get_session)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    reranker: Annotated[Reranker | None, Depends(get_reranker)],
    as_of: date | None = None,
    business_type: BusinessType | None = None,
    topic: Annotated[list[Topic] | None, Query()] = None,
    mode: Literal["hybrid", "vector", "fts"] = "hybrid",
    rerank: bool = True,
    top_k: Annotated[int, Query(ge=1, le=20)] = 8,
) -> SearchResponse:
    """Retrieval only (no LLM): the paragraphs an answer would be built from."""
    when = as_of or date.today()
    if when > date.today():
        raise HTTPException(422, "as_of can't be in the future")
    filters = Filters(
        as_of=when,
        topics=tuple(t.value for t in topic or []),
        business_type=business_type.value if business_type else None,
    )
    result = retrieve(
        session, q, embedder, reranker if rerank else None, filters, top_k=top_k, mode=mode
    )
    return SearchResponse(
        query=q,
        as_of=when,
        mode=result.mode,
        hits=[
            SearchHit(
                **{k: getattr(h, k) for k in SearchHit.model_fields if k != "scores"},
                scores={
                    "vector_rank": h.vector_rank,
                    "fts_rank": h.fts_rank,
                    "rrf": round(h.rrf_score, 5),
                    "rerank": None if h.rerank_score is None else round(h.rerank_score, 4),
                },
            )
            for h in result.hits
        ],
        timings_ms=result.timings_ms,
        models={"embedding": result.embedding_model, "reranker": result.reranker_model},
    )


# --------------------------------------------------------------------------- /ask


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    as_of: date | None = None
    business_type: BusinessType | None = None
    topics: list[Topic] = Field(default_factory=list)


class Source(BaseModel):
    label: str
    paragraph_id: int
    document_id: int
    para_no: str
    heading_path: str | None
    text: str
    document_title: str
    document_url: str
    ref_no: str | None
    effective_from: date
    effective_to: date | None
    has_newer_version: bool


class AnswerClaim(BaseModel):
    text: str
    sources: list[str]  # labels into `sources`


class AskResponse(BaseModel):
    answer_id: int | None
    share_key: str | None = None  # lets the asker (only) make a public share link
    status: Literal["answered", "not_covered", "unsupported", "unavailable"]
    question: str
    as_of: date
    claims: list[AnswerClaim]
    missing: str
    sources: list[Source]
    warnings: list[str]
    reason: str | None
    cached: bool
    provider: str | None
    model: str | None
    data_notice: str | None
    timings_ms: dict[str, float]
    disclaimer: str = DISCLAIMER


def _source(i: int, h: Hit) -> Source:
    return Source(label=label(i), **{k: getattr(h, k) for k in Source.model_fields if k != "label"})


def _admit(who: tuple[str, bool]) -> None:
    """The /ask rate limit: per visitor or person, and all anonymous visitors together."""
    key, signed_in = who
    per_hour = settings.ask_per_hour_signed_in if signed_in else settings.ask_per_hour_anonymous
    if not ask_limiter.allow(key, per_hour) or (
        not signed_in
        and not ask_limiter.allow("all-anonymous", settings.ask_per_hour_all_anonymous)
    ):
        raise HTTPException(
            429,
            "That's a lot of questions in an hour. Try again later"
            + ("." if signed_in else ", or sign in for a higher limit."),
        )


def _filters(body: AskRequest) -> Filters:
    when = body.as_of or date.today()
    if when > date.today():
        raise HTTPException(422, "as_of can't be in the future")
    return Filters(
        as_of=when,
        topics=tuple(t.value for t in body.topics),
        business_type=body.business_type.value if body.business_type else None,
    )


def _log_org(factory: sessionmaker[Session], viewer: Viewer | None) -> tuple[UUID, UUID | None]:
    """Signed in with an organisation: log there (membership checked); else the demo org."""
    if viewer is not None and viewer.org_id is not None:
        with factory() as s:
            membership_role(s, viewer, viewer.org_id)
        return viewer.org_id, viewer.user_id
    return ensure_demo_org(factory), viewer.user_id if viewer else None


def _respond(
    result: AnswerResult, filters: Filters, factory: sessionmaker[Session], org: tuple
) -> AskResponse:
    answer_id = log_answer(factory, org[0], result, filters, user_id=org[1])
    return AskResponse(
        answer_id=answer_id,
        share_key=routes_share.share_key(answer_id) if answer_id else None,
        status=result.status,  # type: ignore[arg-type]
        question=result.question,
        as_of=result.as_of,
        claims=[AnswerClaim(text=c.text, sources=c.sources) for c in result.claims],
        missing=result.missing,
        sources=[_source(i, h) for i, h in enumerate(result.sources)],
        warnings=result.warnings,
        reason=result.reason,
        cached=result.cached,
        provider=result.provider,
        model=result.model,
        data_notice=result.data_notice,
        timings_ms=result.timings_ms,
    )


@app.post("/ask", response_model=AskResponse, dependencies=[Depends(require_signed)])
def ask(
    body: AskRequest,
    session: Annotated[Session, Depends(get_session)],
    factory: Annotated[sessionmaker[Session], Depends(get_factory)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    reranker: Annotated[Reranker | None, Depends(get_reranker)],
    provider: Annotated[LLMProvider | None, Depends(get_provider)],
    cache: Annotated[DbAnswerCache | None, Depends(get_cache)],
    viewer: Annotated[Viewer | None, Depends(optional_viewer)],
    who: Annotated[tuple[str, bool], Depends(rate_key)],
) -> AskResponse:
    """Answer from the indexed paragraphs only, with a citation on every claim."""
    _admit(who)
    filters = _filters(body)
    org = _log_org(factory, viewer)
    result = answer_question(
        session, body.question, provider, embedder, reranker, filters, cache=cache
    )
    return _respond(result, filters, factory, org)


def _sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@app.post("/ask/stream", dependencies=[Depends(require_signed)])
def ask_stream(
    body: AskRequest,
    factory: Annotated[sessionmaker[Session], Depends(get_factory)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    reranker: Annotated[Reranker | None, Depends(get_reranker)],
    provider: Annotated[LLMProvider | None, Depends(get_provider)],
    cache: Annotated[DbAnswerCache | None, Depends(get_cache)],
    viewer: Annotated[Viewer | None, Depends(optional_viewer)],
    who: Annotated[tuple[str, bool], Depends(rate_key)],
) -> StreamingResponse:
    """/ask as Server-Sent Events: progress first, then the same checked answer.

    Events: "sources" (the paragraphs found, as soon as search finishes), "drafting",
    "checking", then "answer" (exactly what /ask returns) or "error". No answer text is
    streamed before it has passed every citation check.
    """
    _admit(who)
    filters = _filters(body)
    org = _log_org(factory, viewer)
    events: queue.Queue[tuple[str, object]] = queue.Queue()

    def on_stage(name: str, result: AnswerResult) -> None:
        if name == "sources":
            events.put(
                ("sources", [_source(i, h).model_dump() for i, h in enumerate(result.sources)])
            )
        else:
            events.put((name, {}))

    def work() -> None:
        try:
            with factory() as s:  # its own session: this runs in a worker thread
                result = answer_question(
                    s, body.question, provider, embedder, reranker, filters, cache=cache,
                    on_stage=on_stage,
                )  # fmt: skip
            events.put(("answer", _respond(result, filters, factory, org).model_dump()))
        except Exception as exc:  # noqa: BLE001 - reported to the client, never swallowed silently
            log.warning("streamed answer failed: %s", exc.__class__.__name__)
            events.put(("error", {"detail": "Something went wrong on our side. Try again."}))

    def stream():  # type: ignore[no-untyped-def]
        threading.Thread(target=work, daemon=True).start()
        while True:
            try:
                name, data = events.get(timeout=120)
            except queue.Empty:
                yield _sse("error", {"detail": "The answer took too long. Try again."})
                return
            yield _sse(name, data)
            if name in ("answer", "error"):
                return

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
