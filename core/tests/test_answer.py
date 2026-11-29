"""answer_question end to end: test DB, fake embedder, scripted LLM."""

import json
import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.answering import ProviderError, ScriptedProvider, answer_question
from reglens_core.answering.log import ensure_demo_org, log_answer
from reglens_core.db.models import Answer, Chunk, Document, Paragraph, Question
from reglens_core.db.session import org_session
from reglens_core.retrieval import Filters, HashEmbedder
from reglens_core.retrieval.chunking import embedding_input, index_version

EMB = HashEmbedder()
Q = "How long must records of customer identification be preserved?"


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> Iterator[sessionmaker[Session]]:
    with session_factory.begin() as s:
        d = Document(
            title="Master Direction - KYC",
            doc_type="master_direction",
            url=f"https://www.rbi.org.in/x/{uuid.uuid4().hex}",
            topics=["kyc"],
            ref_no="RBI/DBR/2015-16/18",
        )
        s.add(d)
        s.flush()
        rows = [
            (
                "46(b)",
                "REs shall preserve records of customer identification for at least five "
                "years after the business relationship is ended.",
                date(2016, 2, 25),
                None,
            ),
            (
                "23(iii)",
                "the balance at any point of time does not exceed rupees 50,000.",
                date(2016, 2, 25),
                date(2024, 1, 1),
            ),
            (
                "23(iii)",
                "the balance at any point of time does not exceed rupees 1,00,000.",
                date(2024, 1, 1),
                None,
            ),
        ]
        for no, body, start, end in rows:
            p = Paragraph(
                document_id=d.id,
                para_no=no,
                text=body,
                position=0,
                effective_from=start,
                effective_to=end,
                heading_path="Chapter VII",
            )
            s.add(p)
            s.flush()
            s.add(
                Chunk(
                    paragraph_id=p.id,
                    heading_path=f"Chapter VII > {no}",
                    text=body,
                    embedding=EMB.embed_documents([embedding_input(no, body)])[0],
                    embedding_model_version=index_version(EMB.version),
                )
            )
        s.execute(text("REFRESH MATERIALIZED VIEW chunk_lexemes"))
    yield session_factory
    with session_factory.begin() as s:
        s.execute(delete(Document))
        s.execute(text("REFRESH MATERIALIZED VIEW chunk_lexemes"))


def _reply(status: str = "answered", claims: list[tuple[str, list[str]]] | None = None) -> str:
    return json.dumps(
        {
            "status": status,
            "missing": "",
            "claims": [{"text": t, "sources": s} for t, s in (claims or [])],
        }
    )


def _ask(factory: sessionmaker[Session], provider, **kw):  # type: ignore[no-untyped-def]
    with factory() as s:
        return answer_question(s, Q, provider, EMB, min_similarity=0.1, **kw)


def test_answered_with_valid_citations(factory: sessionmaker[Session]) -> None:
    llm = ScriptedProvider([_reply(claims=[("Keep them for at least five years.", ["S1"])])])
    r = _ask(factory, llm)
    assert r.status == "answered" and r.llm_calls == 1
    assert [h.para_no for h in r.cited] == ["46(b)"]
    system, user = llm.calls[0]
    assert "ONLY the numbered source paragraphs" in system
    assert "[S1] RBI/DBR/2015-16/18" in user and "Question:" in user


def test_invalid_answer_gets_one_retry_with_feedback(factory: sessionmaker[Session]) -> None:
    llm = ScriptedProvider(
        [
            _reply(claims=[("Keep them for ten years.", ["S9"])]),  # invented citation
            _reply(claims=[("Keep them for at least five years.", ["S1"])]),
        ]
    )
    r = _ask(factory, llm)
    assert r.status == "answered" and r.llm_calls == 2
    assert "S9" in llm.calls[1][1] and "rejected" in llm.calls[1][1]


def test_twice_invalid_is_unsupported_not_shown(factory: sessionmaker[Session]) -> None:
    bad = _reply(claims=[("Keep them for 10 years.", ["S1"])])  # wrong number
    r = _ask(factory, ScriptedProvider([bad, bad]))
    assert r.status == "unsupported" and r.claims == [] and r.sources
    assert "10" in (r.reason or "")


def test_llm_says_not_covered(factory: sessionmaker[Session]) -> None:
    r = _ask(factory, ScriptedProvider([_reply("not_covered")]))
    assert r.status == "not_covered" and r.claims == []


def test_low_similarity_abstains_without_calling_the_llm(factory: sessionmaker[Session]) -> None:
    llm = ScriptedProvider([])
    with factory() as s:
        r = answer_question(s, "What is the repo rate?", llm, EMB, min_similarity=0.99)
    assert r.status == "not_covered" and llm.calls == [] and "threshold" in (r.reason or "")


def test_quota_exhausted_degrades_gracefully(factory: sessionmaker[Session]) -> None:
    r = _ask(factory, ScriptedProvider([ProviderError("429", quota=True)]))
    assert r.status == "unavailable" and "paused" in (r.reason or "") and r.sources


def test_no_provider_still_returns_sources(factory: sessionmaker[Session]) -> None:
    r = _ask(factory, None)
    assert r.status == "unavailable" and r.sources


def test_as_of_uses_old_version_and_warns(factory: sessionmaker[Session]) -> None:
    llm = ScriptedProvider([_reply(claims=[("The balance limit was rupees 50,000.", ["S1"])])])
    with factory() as s:
        r = answer_question(
            s,
            "small account balance limit",
            llm,
            EMB,
            filters=Filters(as_of=date(2020, 6, 1)),
            min_similarity=0.1,
        )
    assert r.status == "answered"
    assert r.cited[0].text.endswith("rupees 50,000.")
    assert any("rules in force on 2020-06-01" in w for w in r.warnings)
    assert any("replaced on 2024-01-01" in w for w in r.warnings)


def test_answers_are_logged_under_rls(factory: sessionmaker[Session]) -> None:
    llm = ScriptedProvider([_reply(claims=[("Keep them for at least five years.", ["S1"])])])
    r = _ask(factory, llm)
    org = ensure_demo_org(factory)
    assert ensure_demo_org(factory) == org  # idempotent
    answer_id = log_answer(factory, org, r, Filters())
    with org_session(factory, org) as s:
        a = s.get_one(Answer, answer_id)
        assert a.answer["status"] == "answered" and not a.abstained
        assert a.cited_paragraph_ids == [r.cited[0].paragraph_id]
        assert a.prompt_version == "answer-v1" and a.llm_provider == "scripted"
        assert s.scalar(select(func.count()).select_from(Question)) >= 1

    refused = _ask(factory, ScriptedProvider([_reply("not_covered")]))
    with org_session(factory, org) as s:
        a = s.get_one(Answer, log_answer(factory, org, refused, Filters()))
        assert a.abstained and a.abstain_reason


def test_chain_attribution_and_cache(factory: sessionmaker[Session]) -> None:
    from reglens_core.answering.cache import MemoryAnswerCache
    from reglens_core.answering.chain import ChainEntry, FallbackChain

    good = _reply(claims=[("Keep them for at least five years.", ["S1"])])
    groq = ScriptedProvider([ProviderError("429", quota=True)], "groq", "kimi")
    gemini = ScriptedProvider([good], "gemini", "flash")
    chain = FallbackChain([ChainEntry(groq), ChainEntry(gemini)])
    cache = MemoryAnswerCache()

    first = _ask(factory, chain, cache=cache)
    assert first.status == "answered" and not first.cached
    assert (first.provider, first.model) == ("gemini", "flash")  # who really answered
    assert first.data_notice and "Gemini" in first.data_notice

    second = _ask(factory, chain, cache=cache)  # no responses left: must come from cache
    assert second.cached and second.status == "answered" and second.llm_calls == 0
    assert [c.text for c in second.claims] == [c.text for c in first.claims]

    offline = _ask(factory, None, cache=cache)  # even with no LLM at all
    assert offline.cached and offline.status == "answered"


def test_failures_are_not_cached(factory: sessionmaker[Session]) -> None:
    from reglens_core.answering.cache import MemoryAnswerCache

    cache = MemoryAnswerCache()
    _ask(factory, ScriptedProvider([ProviderError("429", quota=True)]), cache=cache)
    bad = _reply(claims=[("Keep them for 10 years.", ["S1"])])
    _ask(factory, ScriptedProvider([bad, bad]), cache=cache)
    assert cache.data == {}


def test_cache_key_changes_with_what_the_llm_sees() -> None:
    from reglens_core.answering.cache import cache_key

    base = cache_key("How long?", "2026-11-28", {"topics": []}, [1, 2], "answer-v1")
    assert base == cache_key("  how LONG? ", "2026-11-28", {"topics": []}, [1, 2], "answer-v1")
    assert base != cache_key("How long?", "2020-01-01", {"topics": []}, [1, 2], "answer-v1")
    assert base != cache_key("How long?", "2026-11-28", {"topics": []}, [1, 3], "answer-v1")
    assert base != cache_key("How long?", "2026-11-28", {"topics": []}, [1, 2], "answer-v2")


def test_db_answer_cache_roundtrip(factory: sessionmaker[Session]) -> None:
    from reglens_core.answering.cache import DbAnswerCache
    from reglens_core.db.models import AnswerCache

    cache = DbAnswerCache(factory)
    cache.put("k1", {"status": "answered", "claims": []}, "groq", "kimi")
    hit = cache.get("k1")
    assert hit is not None and hit.provider == "groq" and cache.get("missing") is None
    with factory.begin() as s:
        assert s.get_one(AnswerCache, "k1").hits == 1
        s.execute(delete(AnswerCache))
