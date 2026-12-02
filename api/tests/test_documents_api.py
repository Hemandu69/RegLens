"""The source viewer's API: a document as it stood on a date, and a paragraph's history."""

import re
import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.main import app, get_session
from reglens_core.db.models import Document, Paragraph


@pytest.fixture
def setup(session_factory: sessionmaker[Session]) -> Iterator[tuple[TestClient, int, int, int]]:
    with session_factory.begin() as s:
        d = Document(
            title="Master Direction - KYC",
            doc_type="master_direction",
            url=f"https://www.rbi.org.in/x/{uuid.uuid4().hex}",
            topics=["kyc"],
        )
        s.add(d)
        s.flush()
        old = Paragraph(
            document_id=d.id,
            para_no="38",
            position=0,
            effective_from=date(2016, 2, 25),
            effective_to=date(2023, 4, 28),
            text="Periodic updation every ten years.",
        )
        new = Paragraph(
            document_id=d.id,
            para_no="38",
            position=0,
            effective_from=date(2023, 4, 28),
            text="Periodic updation every eight years.",
        )
        s.add_all([old, new])
        s.flush()
        ids = (d.id, old.id, new.id)

    def session() -> Iterator[Session]:
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = session
    yield TestClient(app), *ids
    app.dependency_overrides.clear()
    with session_factory.begin() as s:
        s.execute(delete(Document).where(Document.id == ids[0]))


def test_document_shows_the_text_in_force_on_the_date(
    setup: tuple[TestClient, int, int, int],
) -> None:
    client, doc_id, old_id, new_id = setup
    then = client.get(f"/documents/{doc_id}", params={"as_of": "2020-01-01"}).json()
    assert [p["id"] for p in then["paragraphs"]] == [old_id]
    assert then["paragraphs"][0]["versions"] == 2

    now = client.get(f"/documents/{doc_id}").json()
    assert [p["text"] for p in now["paragraphs"]] == ["Periodic updation every eight years."]

    # Before the direction was issued there is nothing in force.
    assert (
        client.get(f"/documents/{doc_id}", params={"as_of": "2010-01-01"}).json()["paragraphs"]
        == []
    )


def test_paragraph_history_lists_every_version(setup: tuple[TestClient, int, int, int]) -> None:
    client, _, old_id, new_id = setup
    hist = client.get(f"/paragraphs/{new_id}/history").json()
    assert [v["id"] for v in hist["versions"]] == [old_id, new_id]
    assert hist["versions"][0]["effective_to"] == "2023-04-28"


def test_unknown_ids_are_404(setup: tuple[TestClient, int, int, int]) -> None:
    client = setup[0]
    assert client.get("/documents/999999999").status_code == 404
    assert client.get("/paragraphs/999999999/history").status_code == 404


def test_stats_are_counts_only(setup: tuple[TestClient, int, int, int]) -> None:
    """The /recruiter page's numbers: public counts and metrics, never anyone's data.
    Uses the test database (through `setup`), never the one in DATABASE_URL."""
    client = setup[0]
    body = client.get("/stats").json()
    for key in ("documents_in_force", "paragraphs_in_force", "approved_changes", "answers_given"):
        assert isinstance(body[key], int)
    text = str(body)
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)  # no email addresses
    assert not {"notes", "query", "email", "org_id", "user_id"} & _keys(body)


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()
