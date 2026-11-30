"""Corrections: repeals and metadata applied by URL, idempotently; repealed documents drop out
of the manual-PDF list."""

import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Document, Paragraph
from reglens_ingest.corrections import CORRECTIONS, Correction, apply_corrections
from reglens_ingest.inbox import documents_needing_files


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> Iterator[sessionmaker[Session]]:
    yield session_factory
    with session_factory.begin() as s:
        s.execute(delete(Paragraph))
        s.execute(delete(Document))


def _doc(s: Session, url: str, **kw: object) -> Document:
    d = Document(
        title=kw.pop("title", "A direction"),
        doc_type="master_direction",
        url=url,
        topics=kw.pop("topics", ["kyc"]),
        **kw,
    )
    s.add(d)
    s.flush()
    return d


def test_corrections_apply_by_url_once(factory: sessionmaker[Session]) -> None:
    old = f"https://example.test/old-{uuid.uuid4().hex}"
    new = f"https://example.test/new-{uuid.uuid4().hex}"
    missing = f"https://example.test/missing-{uuid.uuid4().hex}"
    fixes = [
        Correction(old.upper(), "repealed", withdrawn_on=date(2025, 11, 28)),  # case-insensitive
        Correction(new, "replacement", issued_on=date(2025, 11, 28), applies_to=("bank",)),
        Correction(missing, "not imported yet", track=True),
        Correction(missing + "x", "not tracked", withdrawn_on=date(2020, 1, 1)),
    ]
    with factory.begin() as s:
        old_id = _doc(s, old).id
        new_id = _doc(s, new, applies_to=["bank", "ppi_issuer"]).id

    first = apply_corrections(factory, fixes)
    assert len(first.applied) == 2 and first.to_import == [missing]
    with factory() as s:
        o, n = s.get_one(Document, old_id), s.get_one(Document, new_id)
        assert o.withdrawn_on == date(2025, 11, 28)
        assert n.issued_on == date(2025, 11, 28)
        assert n.applies_to == ["bank"] and n.applies_to_confirmed
    assert apply_corrections(factory, fixes).applied == []  # nothing left to change


def test_shipped_corrections_name_each_document_once() -> None:
    urls = [c.url.lower() for c in CORRECTIONS]
    assert len(urls) == len(set(urls))
    assert all(c.withdrawn_on or c.issued_on or c.applies_to or c.topics for c in CORRECTIONS)


def test_manual_pdf_list_skips_repealed_and_already_read(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        wanted = _doc(s, f"https://example.test/{uuid.uuid4().hex}", file_url="https://x/a.pdf")
        _doc(s, f"https://example.test/{uuid.uuid4().hex}", file_url="https://x/b.pdf",
             withdrawn_on=date(2025, 11, 28))  # fmt: skip
        read = _doc(s, f"https://example.test/{uuid.uuid4().hex}", file_url="https://x/c.pdf")
        s.add(Paragraph(document_id=read.id, para_no="1", text="Read from the HTML page.",
                        position=1, effective_from=date(2020, 1, 1)))  # fmt: skip
        wanted_id = wanted.id
    assert [d.id for d in documents_needing_files(factory)] == [wanted_id]


def test_reparse_only_until_done_and_only_while_unreviewed(
    factory: sessionmaker[Session],
) -> None:
    from datetime import UTC, datetime

    from reglens_core.db.models import Obligation
    from reglens_ingest.corrections import due_reparses

    url = f"https://example.test/{uuid.uuid4().hex}"
    cutoff = datetime(2026, 11, 30, tzinfo=UTC)
    fix = [Correction(url, "parser fix", reparse_if_parsed_before=cutoff)]
    with factory.begin() as s:
        d = _doc(s, url, parsed_at=datetime(2026, 11, 29, tzinfo=UTC))
        p = Paragraph(
            document_id=d.id, para_no="5", text="Definitions.", position=1,
            effective_from=date(2025, 11, 28),
        )  # fmt: skip
        s.add(p)
        s.flush()
        ob = Obligation(
            paragraph_id=p.id, actor="NBFCs", action="keep records", evidence="keep records",
            extracted_by="rule", status="pending_review",
        )  # fmt: skip
        s.add(ob)
        s.flush()
        doc_id, ob_id = d.id, ob.id
    assert due_reparses(factory, fix) == [doc_id]  # parsed before the fix, nothing reviewed

    with factory.begin() as s:
        s.get_one(Obligation, ob_id).status = "approved"
    assert due_reparses(factory, fix) == []  # reviewed work is never thrown away

    with factory.begin() as s:
        s.get_one(Obligation, ob_id).status = "pending_review"
        s.get_one(Document, doc_id).parsed_at = datetime(2026, 12, 1, tzinfo=UTC)
    assert due_reparses(factory, fix) == []  # already re-parsed
