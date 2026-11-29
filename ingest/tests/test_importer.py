"""End-to-end import against a migrated test database and a fake RBI site."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from rbi_fakes import PDF_BYTES, FakeRBI
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Document, Job
from reglens_ingest.http import PoliteClient
from reglens_ingest.importer import JOB_TYPE, import_feeds
from reglens_ingest.inbox import documents_needing_files, import_inbox


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> Iterator[sessionmaker[Session]]:
    yield session_factory
    with session_factory.begin() as s:  # each test starts from an empty regulations table
        s.execute(delete(Document))
        s.execute(delete(Job).where(Job.job_type == JOB_TYPE))


def _client(fake: FakeRBI) -> PoliteClient:
    return PoliteClient(
        user_agent="RegLens-test", delay_seconds=0, transport=fake.transport(), sleep=lambda _: None
    )


def test_import_is_rerunnable_and_logs_jobs(factory: sessionmaker[Session], tmp_path: Path) -> None:
    fake = FakeRBI(pdfs_blocked=False)
    with _client(fake) as c:
        first = import_feeds(factory, c, tmp_path)
        second = import_feeds(factory, c, tmp_path)

    assert (first.new, first.pdf_downloaded) == (2, 2)
    assert (second.new, second.already_known) == (0, 2)

    with factory() as s:
        docs = s.scalars(select(Document).order_by(Document.url)).all()
        jobs = s.scalars(select(Job).where(Job.job_type == JOB_TYPE)).all()
    assert len(docs) == 2
    kyc = next(d for d in docs if "Know Your Customer" in d.title)
    assert kyc.topics == ["kyc"] and kyc.doc_type == "notification"  # an amendment direction
    assert kyc.applies_to == [] and not kyc.applies_to_confirmed  # confirmed by hand only
    assert kyc.file_path and (tmp_path / kyc.file_path).read_bytes().startswith(b"%PDF")
    assert [j.status for j in jobs] == ["succeeded", "succeeded"]
    assert jobs[1].result["already_known"] == 2


def test_blocked_pdfs_stop_after_first_attempt_and_queue_for_manual(
    factory: sessionmaker[Session], tmp_path: Path
) -> None:
    fake = FakeRBI(pdfs_blocked=True)
    with _client(fake) as c:
        stats = import_feeds(factory, c, tmp_path)

    assert stats.new == 2 and stats.pdf_blocked
    assert stats.pdf_needs_manual == 2 and stats.pdf_downloaded == 0
    pdf_hits = sum(n for k, n in fake.hits.items() if k.lower().endswith(".pdf"))
    assert pdf_hits == 1  # polite: one attempt, then stop for the rest of the run

    needing = documents_needing_files(factory)  # MVP topics only -> just the KYC one
    assert [d.file_url.rsplit("/", 1)[-1] for d in needing] == ["NOTI900.PDF"]


def test_inbox_attaches_hand_downloaded_pdfs_and_dedupes(
    factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with _client(FakeRBI(pdfs_blocked=True)) as c:
        import_feeds(factory, c, tmp_path)

    inbox = tmp_path / "raw" / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "NOTI900 (1).PDF").write_bytes(PDF_BYTES + b"900")  # browser-renamed copy
    (inbox / "saved-page.pdf").write_bytes(b"<html>TSPD</html>")  # not really a PDF
    (inbox / "random.pdf").write_bytes(PDF_BYTES + b"unknown")

    stats = import_inbox(factory, tmp_path)
    assert len(stats.attached) == 1
    assert stats.not_pdf == ["saved-page.pdf"] and stats.unmatched == ["random.pdf"]

    (inbox / "NOTI900.PDF").write_bytes(PDF_BYTES + b"900")  # same file again
    again = import_inbox(factory, tmp_path)
    assert again.duplicates == ["NOTI900.PDF"]
    assert (inbox / "duplicates" / "NOTI900.PDF").exists()
    assert documents_needing_files(factory) == []
