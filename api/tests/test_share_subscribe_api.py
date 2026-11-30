"""Share links (only the asker can share; the snapshot comes from the database) and the
email-only weekly digest (double opt-in, one confirmation a day, unsubscribe deletes)."""

import time
import uuid
from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import sign
from reglens_api.main import app, get_factory
from reglens_api.routes_share import share_key
from reglens_core.answering.log import ensure_demo_org
from reglens_core.config import settings
from reglens_core.db.models import (
    Answer,
    DigestSubscriber,
    Document,
    Paragraph,
    Question,
    SharedAnswer,
)
from reglens_core.digest_job import subscribers
from reglens_core.mailer import Message

SECRET = "test-internal-secret"


def anon() -> dict[str, str]:
    payload = {"exp": int(time.time()) + 120, "anon": True}
    return {"X-RegLens-User": sign(payload, SECRET.encode())}


@pytest.fixture
def client(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "internal_api_secret", SecretStr(SECRET))
    monkeypatch.setattr(settings, "site_url", "https://reglens.example")
    app.dependency_overrides[get_factory] = lambda: session_factory
    yield TestClient(app)
    app.dependency_overrides.clear()
    with session_factory.begin() as s:
        s.execute(delete(SharedAnswer))
        s.execute(
            delete(DigestSubscriber).where(DigestSubscriber.email.like("%@mail.example.test"))
        )


def _answer(factory: sessionmaker[Session], *, abstained: bool = False) -> int:
    org = ensure_demo_org(factory)
    with factory.begin() as s:
        d = Document(title="KYC Directions", doc_type="master_direction",
                     url=f"https://example.test/{uuid.uuid4().hex}", topics=["kyc"])  # fmt: skip
        s.add(d)
        s.flush()
        p = Paragraph(document_id=d.id, para_no="23(iii)", position=1,
                      text="The balance shall not exceed rupees fifty thousand.",
                      effective_from=date(2016, 2, 25))  # fmt: skip
        s.add(p)
        q = Question(org_id=org, query="What is the small account limit?", as_of=date.today())
        s.add(q)
        s.flush()
        claims = [] if abstained else [{"text": "At most Rs 50,000.", "paragraph_ids": [p.id]}]
        a = Answer(
            question_id=q.id,
            org_id=org,
            retrieved_chunk_ids=[],
            cited_paragraph_ids=[] if abstained else [p.id],
            answer={"status": "not_covered" if abstained else "answered", "claims": claims},
            abstained=abstained,
            abstain_reason="not_covered" if abstained else None,
        )
        s.add(a)
        s.flush()
        return a.id


def test_only_the_asker_can_share_and_the_page_shows_stored_citations(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    answer_id = _answer(session_factory)
    url = f"/answers/{answer_id}/share"
    assert client.post(url, json={"key": "0" * 32}, headers=anon()).status_code == 404
    assert (
        client.post(url, json={"key": share_key(answer_id + 1)}, headers=anon()).status_code == 404
    )

    res = client.post(url, json={"key": share_key(answer_id)}, headers=anon())
    assert res.status_code == 200, res.text
    token = res.json()["token"]
    again = client.post(url, json={"key": share_key(answer_id)}, headers=anon())
    assert again.json()["token"] == token  # one link per answer

    page = client.get(f"/shared/{token}", headers=anon()).json()
    assert page["question"] == "What is the small account limit?"
    assert page["claims"] == [{"text": "At most Rs 50,000.", "sources": ["S1"]}]
    assert page["sources"][0]["para_no"] == "23(iii)"
    assert "org_id" not in page and "user_id" not in page
    assert client.get("/shared/nope", headers=anon()).status_code == 404


def test_declined_answers_cannot_be_shared(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    answer_id = _answer(session_factory, abstained=True)
    res = client.post(f"/answers/{answer_id}/share", json={"key": share_key(answer_id)},
                      headers=anon())  # fmt: skip
    assert res.status_code == 422


def test_digest_signup_is_double_opt_in(
    client: TestClient,
    session_factory: sessionmaker[Session],
    _mail_in_memory: list[Message],  # noqa: PT019
) -> None:
    email = f"{uuid.uuid4().hex[:8]}@mail.example.test"
    body = {"email": email.upper(), "business_types": ["bank"]}
    assert (
        client.post("/digest/subscribe", json={**body, "website": "x"}, headers=anon()).status_code
        == 202
    )
    assert _mail_in_memory == []  # honeypot: nothing sent

    assert client.post("/digest/subscribe", json=body, headers=anon()).status_code == 202
    assert client.post("/digest/subscribe", json=body, headers=anon()).status_code == 202
    assert [m.subject for m in _mail_in_memory] == ["Confirm your RegLens weekly digest"]
    with session_factory() as s:
        sub = s.scalar(select(DigestSubscriber).where(DigestSubscriber.email == email))
        assert sub is not None and sub.confirmed_at is None
        token = sub.token
        assert email not in subscribers(s)  # not confirmed: no digest
    assert token in _mail_in_memory[0].html

    with session_factory.begin() as s:  # a day later another confirmation may go out
        s.execute(
            update(DigestSubscriber)
            .where(DigestSubscriber.email == email)
            .values(confirm_sent_at=DigestSubscriber.confirm_sent_at - timedelta(days=2))
        )
    client.post("/digest/subscribe", json=body, headers=anon())
    assert len(_mail_in_memory) == 2

    ok = client.post("/digest/confirm", json={"token": token}, headers=anon())
    assert ok.status_code == 200 and ok.json()["business_types"] == ["bank"]
    with session_factory() as s:
        assert subscribers(s)[email] == (["bank"], token)

    assert (
        client.post("/digest/unsubscribe", json={"token": token}, headers=anon()).status_code == 200
    )
    with session_factory() as s:
        assert email not in subscribers(s)
    assert client.post("/digest/confirm", json={"token": token}, headers=anon()).status_code == 404
