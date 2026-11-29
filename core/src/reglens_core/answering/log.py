"""Store questions and answers (organisation data: row-level security applies).

Logged per answer: the question and filters, retrieved chunk IDs, cited paragraph IDs, the
validated claims, why it abstained, provider/model/prompt and embedding versions, latency,
tokens and cost. That is what the admin dashboard and the evaluation read.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.answering.answer import AnswerResult
from reglens_core.answering.prompt import label
from reglens_core.config import settings
from reglens_core.db.models import Answer, Organisation, Question
from reglens_core.db.session import org_session
from reglens_core.retrieval import Filters


def ensure_demo_org(factory: sessionmaker[Session]) -> UUID:
    """The organisation anonymous questions belong to until sign-in exists (owner role)."""
    with factory.begin() as s:
        org_id = s.scalar(
            select(Organisation.id).where(Organisation.slug == settings.demo_org_slug)
        )
        if org_id is None:
            org = Organisation(name="Public demo", slug=settings.demo_org_slug)
            s.add(org)
            s.flush()
            org_id = org.id
        return org_id


def log_answer(
    factory: sessionmaker[Session],
    org_id: UUID,
    result: AnswerResult,
    filters: Filters,
    user_id: UUID | None = None,
) -> int:
    with org_session(factory, org_id) as s:
        q = Question(
            org_id=org_id,
            user_id=user_id,
            query=result.question,
            business_type=filters.business_type,
            as_of=filters.as_of,
            filters={"topics": list(filters.topics)},
        )
        s.add(q)
        s.flush()
        a = Answer(
            question_id=q.id,
            org_id=org_id,
            retrieved_chunk_ids=[h.chunk_id for h in result.sources],
            cited_paragraph_ids=[h.paragraph_id for h in result.cited],
            answer={
                "status": result.status,
                "claims": [
                    {
                        "text": c.text,
                        "paragraph_ids": [
                            h.paragraph_id
                            for i, h in enumerate(result.sources)
                            if label(i) in c.sources
                        ],
                    }
                    for c in result.claims
                ],
                "missing": result.missing,
                "warnings": result.warnings,
                "top_similarity": result.top_similarity,
                "llm_calls": result.llm_calls,
                "cached": result.cached,
            },
            abstained=result.status != "answered",
            abstain_reason=result.reason if result.status != "answered" else None,
            top_rerank_score=result.top_rerank_score,
            llm_provider=result.provider,
            llm_model=result.model,
            embedding_model_version=result.embedding_model,
            prompt_version=result.prompt_version,
            latency_ms=int(sum(result.timings_ms.values())),
            prompt_tokens=result.prompt_tokens or None,
            completion_tokens=result.completion_tokens or None,
            cost_usd=result.cost_usd,
        )
        if a.abstained and not a.abstain_reason:
            a.abstain_reason = result.status
        s.add(a)
        s.flush()
        return a.id
