"""Parsing into the database: sources, effective dates, re-parse safety."""

import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker
from test_html_source import PAGE
from test_pdf_source import make_pdf

from reglens_core.db.models import Document, Job, Obligation, Paragraph
from reglens_ingest.http import FetchResult
from reglens_ingest.parse.store import ParseRefused, documents_to_parse, parse_document


class FakeClient:
    """Stands in for PoliteClient: serves one cached HTML page."""

    def __init__(self, html: bytes) -> None:
        self.html = html

    def get(self, url: str, **_: object) -> FetchResult:
        return FetchResult(url, 200, self.html, "text/html")


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> Iterator[sessionmaker[Session]]:
    yield session_factory
    with session_factory.begin() as s:
        s.execute(delete(Document))
        s.execute(delete(Job).where(Job.job_type == "parse_document"))


def _doc(factory: sessionmaker[Session], **kw: object) -> int:
    with factory.begin() as s:
        doc = Document(
            title="Master Direction - KYC",
            doc_type="master_direction",
            url=f"https://www.rbi.org.in/x/{uuid.uuid4().hex}",
            issued_on=date(2016, 2, 25),
            topics=["kyc"],
            **kw,
        )
        s.add(doc)
        s.flush()
        return doc.id


def test_html_parse_sets_effective_dates_from_amendment_footnotes(
    factory: sessionmaker[Session], tmp_path: Path
) -> None:
    doc_id = _doc(factory)
    result = parse_document(factory, doc_id, FakeClient(PAGE), tmp_path)  # type: ignore[arg-type]
    assert result.source == "html" and result.paragraphs > 10 and result.tables == 1

    with factory() as s:
        paras = {p.para_no: p for p in s.scalars(select(Paragraph).where(
            Paragraph.document_id == doc_id))}  # fmt: skip
        doc = s.get_one(Document, doc_id)
    assert paras["1(b)"].effective_from == date(2023, 10, 17)  # amended
    assert paras["1(a)"].effective_from == date(2016, 2, 25)  # original
    assert paras["1(b)"].footnotes[0]["date"] == "2023-10-17"
    assert doc.parser_version == "1" and doc.parsed_at is not None
    assert documents_to_parse(factory) == []


def test_pdf_parse_when_html_has_no_body(factory: sessionmaker[Session], tmp_path: Path) -> None:
    make_pdf(tmp_path / "raw" / "pdf" / "x.pdf") if (tmp_path / "raw" / "pdf").mkdir(
        parents=True
    ) is None else None
    doc_id = _doc(factory, file_path="raw/pdf/x.pdf")
    title_only = b"<html><table class='tablebg'><tr class='tablecontent2'><td></td></tr></table>"
    result = parse_document(factory, doc_id, FakeClient(title_only), tmp_path)  # type: ignore[arg-type]
    assert result.source == "pdf" and result.paragraphs >= 6


def test_missing_source_raises(factory: sessionmaker[Session], tmp_path: Path) -> None:
    doc_id = _doc(factory)
    with pytest.raises(FileNotFoundError, match="needs-files"):
        parse_document(factory, doc_id, FakeClient(b"<html></html>"), tmp_path)  # type: ignore[arg-type]


def test_reparse_replaces_but_refuses_to_orphan_reviewed_obligations(
    factory: sessionmaker[Session], tmp_path: Path
) -> None:
    doc_id = _doc(factory)
    client = FakeClient(PAGE)
    first = parse_document(factory, doc_id, client, tmp_path)  # type: ignore[arg-type]
    second = parse_document(factory, doc_id, client, tmp_path)  # type: ignore[arg-type]
    with factory() as s:
        count = len(s.scalars(select(Paragraph.id).where(Paragraph.document_id == doc_id)).all())
    assert count == first.paragraphs == second.paragraphs  # replaced, not duplicated

    with factory.begin() as s:
        pid = s.scalars(select(Paragraph.id).where(Paragraph.document_id == doc_id)).first()
        s.add(Obligation(paragraph_id=pid, actor="RE", action="keep records", extracted_by="rule"))
    with pytest.raises(ParseRefused):
        parse_document(factory, doc_id, client, tmp_path)  # type: ignore[arg-type]
    forced = parse_document(factory, doc_id, client, tmp_path, force=True)  # type: ignore[arg-type]
    assert forced.paragraphs == first.paragraphs
