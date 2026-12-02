"""Question -> retrieved paragraphs -> LLM -> validated, cited answer (or an honest refusal).

Outcomes (`status`):
- answered:     every claim cites paragraphs that were in the context and passed validation
- not_covered:  nothing relevant is in force on the as-of date (checked before calling the
                LLM, using the best cosine similarity), or the LLM said the sources don't cover it
- unsupported:  the LLM's answer failed validation twice: we show sources, not a guess
- unavailable:  no LLM configured, or every free provider's quota is used up: we still show
                the sources

A cached answer (same question, date, filters and retrieved paragraphs) is served without an
LLM call, even when every free quota is used up.

Sources are always returned, so a reader can check the paragraphs themselves.
"""

import time
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.orm import Session

from reglens_core.amendments.review import history_gaps
from reglens_core.answering.cache import CachedAnswer, cache_key
from reglens_core.answering.prompt import (
    PROMPT_VERSION,
    SYSTEM,
    build_user_prompt,
    format_source,
    label,
    retry_prompt,
)
from reglens_core.answering.providers import DATA_NOTICES, LLMProvider, ProviderError
from reglens_core.answering.validate import LLMAnswer, check, parse
from reglens_core.config import settings
from reglens_core.retrieval import Embedder, Filters, Hit, Reranker, retrieve
from reglens_core.retrieval.chunking import index_version
from reglens_core.retrieval.search import with_siblings


@dataclass
class Claim:
    text: str
    sources: list[str]  # labels, e.g. ["S1", "S3"]


@dataclass
class AnswerResult:
    status: str
    question: str
    as_of: date
    claims: list[Claim] = field(default_factory=list)
    sources: list[Hit] = field(default_factory=list)  # S1 = sources[0], ...
    missing: str = ""
    warnings: list[str] = field(default_factory=list)
    reason: str | None = None  # why not answered
    top_similarity: float | None = None
    top_rerank_score: float | None = None
    provider: str | None = None
    model: str | None = None
    data_notice: str | None = None
    prompt_version: str = PROMPT_VERSION
    embedding_model: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    llm_calls: int = 0
    cached: bool = False
    timings_ms: dict[str, float] = field(default_factory=dict)

    @property
    def cited(self) -> list[Hit]:
        labels = {s for c in self.claims for s in c.sources}
        return [h for i, h in enumerate(self.sources) if label(i) in labels]

    @property
    def cost_usd(self) -> float:
        return (
            self.prompt_tokens * settings.llm_price_in_per_mtok
            + self.completion_tokens * settings.llm_price_out_per_mtok
        ) / 1_000_000


def _warnings(hits: list[Hit], filters: Filters) -> list[str]:
    out = []
    if filters.as_of < date.today():
        out.append(f"This answer gives the rules in force on {filters.as_of.isoformat()}.")
    for h in hits:
        if h.has_newer_version and h.effective_to:
            out.append(
                f"Paragraph {h.para_no} of {h.ref_no or h.document_title} was replaced on "
                f"{h.effective_to.isoformat()}; a newer version applies after that date."
            )
    if filters.business_type:
        unconfirmed = sorted(
            {h.ref_no or h.document_title for h in hits if not h.applies_to_confirmed}
        )
        if unconfirmed:
            out.append(
                f"Not yet confirmed which business types these documents apply to: "
                f"{', '.join(unconfirmed)}. Check the document's addressees."
            )
    return out


def answer_question(
    s: Session,
    question: str,
    provider: LLMProvider | None,
    embedder: Embedder,
    reranker: Reranker | None = None,
    filters: Filters | None = None,
    top_k: int | None = None,
    min_similarity: float | None = None,
    min_rerank_score: float | None = None,
    cache=None,  # type: ignore[no-untyped-def]  # DbAnswerCache / MemoryAnswerCache
    on_stage=None,  # type: ignore[no-untyped-def]  # (stage, AnswerResult) -> None, for streaming
) -> AnswerResult:
    """Retrieve, draft with the LLM, check every citation; abstain when not covered.

    `on_stage` (optional) hears progress for a streaming UI: "sources" once the paragraphs
    are found, "drafting" before the LLM is asked, "checking" before its reply is validated.
    Nothing it receives is an unchecked answer: claims only exist on the final result.
    """

    def stage(name: str) -> None:
        if on_stage is not None:
            on_stage(name, result)

    f = filters or Filters()
    found = retrieve(s, question, embedder, reranker, f, top_k or settings.answer_top_k)
    top_rerank = max((h.rerank_score for h in found.hits if h.rerank_score is not None),
                     default=None)  # fmt: skip
    if reranker is not None and top_rerank is not None:
        signal, best = "re-ranker score", top_rerank
        threshold = (
            settings.abstain_min_rerank_score if min_rerank_score is None else min_rerank_score
        )
    else:
        signal, best = "similarity", found.top_similarity or 0.0
        threshold = settings.abstain_min_similarity if min_similarity is None else min_similarity
    result = AnswerResult(
        status="answered",
        question=question,
        as_of=f.as_of,
        sources=found.hits,
        top_similarity=found.top_similarity,
        top_rerank_score=top_rerank,
        embedding_model=found.embedding_model,
        timings_ms=dict(found.timings_ms),
        provider=provider.name if provider else None,
        model=provider.model if provider else None,
        data_notice=provider.data_notice if provider else None,
    )

    gaps = _gap_warnings(s, question, embedder, f)
    result.warnings = list(gaps)

    if not found.hits or best < threshold:
        result.status, result.sources = "not_covered", []
        result.reason = (
            "No paragraph in force on this date is close enough to the question "
            f"(best {signal} {best:.2f}, threshold {threshold:.2f})."
        )
        return result
    # The clauses next to the top list items: a rule's number often sits in a sibling.
    hits = found.hits + with_siblings(s, found.hits, f.as_of, index_version(embedder.version))
    result.sources = hits
    key = cache_key(
        question,
        f.as_of.isoformat(),
        {"topics": sorted(f.topics), "business_type": f.business_type},
        [h.chunk_id for h in hits],
        PROMPT_VERSION,
    )
    stage("sources")
    if cache is not None and (hit := cache.get(key)) is not None:
        return _from_cache(result, hit, f)

    if provider is None:
        result.status = "unavailable"
        result.reason = "Answering is switched off (no LLM configured). Showing the sources."
        return result

    sources = {label(i): format_source(i, h) for i, h in enumerate(hits)}
    user = build_user_prompt(question, f.as_of, hits)
    t0 = time.perf_counter()
    reply: LLMAnswer | None = None
    problems: list[str] = []
    raw = ""
    try:
        for attempt in range(2):
            prompt = user if attempt == 0 else f"{user}\n\n{retry_prompt(raw, problems)}"
            stage("drafting")
            response = _complete(provider, prompt)
            result.llm_calls += 1
            result.prompt_tokens += response.prompt_tokens or 0
            result.completion_tokens += response.completion_tokens or 0
            raw = response.text
            result.provider = response.provider or provider.name
            result.model = response.model
            result.data_notice = DATA_NOTICES.get(result.provider, provider.data_notice)
            stage("checking")
            try:
                candidate = parse(raw)
                problems = check(candidate, sources)
            except ValueError as exc:
                candidate, problems = None, [str(exc)]
            if not problems:
                reply = candidate
                break
    except ProviderError as exc:
        result.status = "unavailable"
        result.reason = (
            "Answering is paused: the free LLM quota is used up. Try again later."
            if exc.quota
            else f"The answering service failed ({exc}). Showing the sources."
        )
        return result
    finally:
        result.timings_ms["llm"] = round((time.perf_counter() - t0) * 1000, 1)

    if reply is None:
        result.status = "unsupported"
        result.reason = "Couldn't produce an answer supported by the sources: " + "; ".join(
            problems
        )
        return result
    if reply.status == "not_covered":
        result.status = "not_covered"
        result.reason = reply.missing or "The retrieved paragraphs don't answer this question."
    else:
        result.claims = [Claim(c.text, list(dict.fromkeys(c.sources))) for c in reply.claims]
        result.missing = reply.missing
        result.warnings = gaps + _warnings(result.cited, f)
    if cache is not None:
        cache.put(key, {
            "status": result.status, "reason": result.reason, "missing": result.missing,
            "claims": [{"text": c.text, "sources": c.sources} for c in result.claims],
        }, result.provider, result.model)  # fmt: skip
    return result


def _from_cache(result: AnswerResult, hit: CachedAnswer, f: Filters) -> AnswerResult:
    data = hit.result
    result.cached = True
    result.status = data["status"]
    result.reason = data.get("reason")
    result.missing = data.get("missing", "")
    result.claims = [Claim(c["text"], list(c["sources"])) for c in data.get("claims", [])]
    result.provider, result.model = hit.provider, hit.model
    result.data_notice = DATA_NOTICES.get(hit.provider or "", result.data_notice)
    gaps = [w for w in result.warnings if "doesn't hold the wording" in w]
    result.warnings = gaps + _warnings(result.cited, f)  # recomputed: depend on today's date
    return result


def _gap_warnings(s: Session, question: str, embedder: Embedder, f: Filters) -> list[str]:
    """For past dates: relevant paragraphs that were amended after `as_of` and whose earlier
    wording RegLens doesn't have. They are (correctly) not used, but the reader must know."""
    if f.as_of >= date.today():
        return []
    today = Filters(topics=f.topics, business_type=f.business_type)
    current = retrieve(s, question, embedder, None, today, settings.answer_top_k)
    out = []
    for p in history_gaps(s, [h.paragraph_id for h in current.hits], f.as_of):
        out.append(
            f"Paragraph {p.para_no} was amended on {p.effective_from.isoformat()}, and RegLens "
            f"doesn't hold the wording in force on {f.as_of.isoformat()}, so it isn't used. "
            "Check the official amendment history."
        )
    return out


def _complete(provider: LLMProvider, prompt: str):  # type: ignore[no-untyped-def]
    try:
        return provider.complete(SYSTEM, prompt)
    except ProviderError as exc:
        if not exc.retryable:
            raise
        time.sleep(1.0)
        return provider.complete(SYSTEM, prompt)  # one retry for timeouts / 5xx
