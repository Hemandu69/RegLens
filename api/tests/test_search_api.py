import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, text
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.main import (
    DISCLAIMER,
    app,
    get_cache,
    get_embedder,
    get_factory,
    get_reranker,
    get_session,
)
from reglens_core.config import settings
from reglens_core.db.models import Document, Paragraph
from reglens_core.retrieval import HashEmbedder
from reglens_ingest.embed import embed_pending


@pytest.fixture
def client(session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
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
        s.add(
            Paragraph(
                document_id=d.id,
                para_no="46(b)",
                position=0,
                heading_path="Chapter VII",
                effective_from=date(2016, 2, 25),
                text="REs shall preserve customer identification records for at least "
                "five years after the business relationship is ended.",
            )
        )
    embed_pending(session_factory, HashEmbedder())

    def session() -> Iterator[Session]:
        with session_factory() as s:
            yield s

    # Every way the app reaches a database points at the test database: /ask also logs the
    # question (get_factory) and reads the answer cache (get_cache). Missing those once sent
    # test writes to the developer's own database and failed CI, where it doesn't exist.
    app.dependency_overrides.update(
        {
            get_session: session,
            get_factory: lambda: session_factory,
            get_cache: lambda: None,
            get_embedder: HashEmbedder,
            get_reranker: lambda: None,
        }
    )
    yield TestClient(app)
    app.dependency_overrides.clear()
    with session_factory.begin() as s:
        s.execute(delete(Document))
        s.execute(text("REFRESH MATERIALIZED VIEW chunk_lexemes"))


def test_search_returns_cited_paragraphs_with_disclaimer(client: TestClient) -> None:
    res = client.get("/search", params={"q": "how long to keep identification records?"})
    assert res.status_code == 200
    body = res.json()
    assert body["disclaimer"] == DISCLAIMER
    assert body["mode"] == "hybrid"
    hit = body["hits"][0]
    assert hit["para_no"] == "46(b)" and hit["ref_no"] == "RBI/DBR/2015-16/18"
    assert hit["document_url"].startswith("https://www.rbi.org.in/")
    assert hit["scores"]["vector_rank"] == 1


def test_search_respects_as_of(client: TestClient) -> None:
    res = client.get("/search", params={"q": "identification records", "as_of": "2010-01-01"})
    assert res.status_code == 200 and res.json()["hits"] == []  # not yet in force


@pytest.mark.parametrize(
    "params",
    [
        {"q": "x"},  # too short
        {"q": "records", "as_of": "2999-01-01"},  # future
        {"q": "records", "business_type": "crypto_exchange"},
        {"q": "records", "mode": "magic"},
    ],
)
def test_search_validates_input(client: TestClient, params: dict[str, str]) -> None:
    assert client.get("/search", params=params).status_code == 422


def test_ask_answers_with_citations_and_logs(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json as _json

    from reglens_api.main import get_provider
    from reglens_core.answering import ScriptedProvider
    from reglens_core.config import settings

    # HashEmbedder similarities aren't calibrated like bge's: use a test threshold.
    monkeypatch.setattr(settings, "abstain_min_similarity", 0.1)

    reply = {
        "status": "answered",
        "missing": "",
        "claims": [{"text": "Keep them for at least five years.", "sources": ["S1"]}],
    }
    app.dependency_overrides[get_provider] = lambda: ScriptedProvider([_json.dumps(reply)])
    res = client.post("/ask", json={"question": "How long are identification records kept?"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "answered" and body["answer_id"]
    assert body["claims"][0]["sources"] == ["S1"]
    assert body["sources"][0]["label"] == "S1" and body["sources"][0]["para_no"] == "46(b)"
    assert body["disclaimer"] == DISCLAIMER and body["data_notice"]


def test_ask_without_llm_returns_sources(client: TestClient) -> None:
    from reglens_api.main import get_provider

    app.dependency_overrides[get_provider] = lambda: None
    body = client.post("/ask", json={"question": "identification records retention"}).json()
    assert body["status"] in ("unavailable", "not_covered")
    assert body["claims"] == []


def test_llm_health_shows_chain_state_without_secrets(client: TestClient) -> None:
    from reglens_api.main import get_provider
    from reglens_core.answering import ProviderError, ScriptedProvider
    from reglens_core.answering.chain import ChainEntry, FallbackChain

    chain = FallbackChain(
        [
            ChainEntry(ScriptedProvider([ProviderError("429", quota=True)], "groq", "kimi"), 900),
            ChainEntry(ScriptedProvider(["{}"], "gemini", "flash")),
        ]
    )
    chain.complete("s", "u")  # groq gets rate-limited, gemini answers
    app.dependency_overrides[get_provider] = lambda: chain
    body = client.get("/health/llm").json()
    assert body["chain"] is True
    groq, gemini = body["entries"]
    assert (
        groq["entry"] == "groq:kimi" and groq["available"] is False and groq["daily_limit"] == 900
    )
    assert gemini["available"] is True and gemini["requests_today"] == 1


def test_ask_is_rate_limited_per_visitor(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from reglens_api.main import get_provider
    from reglens_api.ratelimit import ask_limiter

    app.dependency_overrides[get_provider] = lambda: None
    monkeypatch.setattr(settings, "ask_per_hour_anonymous", 2)
    ask_limiter.reset()
    try:
        codes = [
            client.post("/ask", json={"question": "identification records"}).status_code
            for _ in range(3)
        ]
    finally:
        ask_limiter.reset()
    assert codes == [200, 200, 429]


def test_api_docs_are_off_and_security_headers_are_set(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
    res = client.get("/health")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in res.headers["content-security-policy"]


def test_ask_stream_sends_sources_first_then_the_checked_answer(client: TestClient) -> None:
    import json as _json

    from reglens_api.main import get_provider

    app.dependency_overrides[get_provider] = lambda: None  # sources only, no LLM
    with client.stream("POST", "/ask/stream", json={"question": "identification records"}) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        raw = "".join(r.iter_text())
    events = [
        (block.split("\n")[0].removeprefix("event: "), _json.loads(block.split("\n")[1][6:]))
        for block in raw.strip().split("\n\n")
    ]
    names = [name for name, _ in events]
    assert names[-1] == "answer" and "error" not in names
    final = events[-1][1]
    assert final["claims"] == []  # nothing unchecked, and here nothing to check
    if "sources" in names:  # found something: the paragraphs arrive before the answer
        sources = dict(events)["sources"]
        assert names.index("sources") < names.index("answer")
        assert [s["paragraph_id"] for s in sources] == [s["paragraph_id"] for s in final["sources"]]


def test_gap_check_validates_and_reports_by_status(client: TestClient) -> None:
    assert client.post("/gap-check", json={"text": "too short", "topic": "kyc"}).status_code == 422
    assert client.post("/gap-check", json={"text": "x " * 200, "topic": "gold"}).status_code == 422
    policy = "Our customer identification records are preserved for five years.\n" * 5
    res = client.post("/gap-check", json={"text": policy, "topic": "kyc", "business_type": "bank"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body["counts"]) == {"covered", "partly", "missing"}
    assert body["total"] == sum(body["counts"].values()) == len(body["items"])
    statuses = [i["status"] for i in body["items"]]
    assert statuses == sorted(statuses, key=["missing", "partly", "covered"].index)  # gaps first
    assert policy.strip().splitlines()[0] not in [i["text"] for i in body["items"]]
    assert client.post("/gap-check/warm", json={"topic": "kyc"}).status_code == 202
